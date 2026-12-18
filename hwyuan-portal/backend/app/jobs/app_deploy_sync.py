"""WORKPKG-BO1：app 部署狀態同步排程器（image ECR mirror → ArgoCD reconcile → status 回寫）。

根因（詳見 docs/WORKPKG-BO1.md）：portal 建立 app 只寫 DB；後端產出的 ArgoCD
Application spec 不完整（缺 ``source.path`` → InvalidSpecError；helm parameters
只有 image／replicas → 無 hostname／ports／TLS／imagePullSecrets），且没有任何
机制把集群狀態寫回 DB → app 永遠卡 CREATING、URL 404。本 job 把闭环補上
（每輪 ``run_once``）：

1. 每筆未刪除 App：``image_mirror.ensure_ecr_image``（驗證→鏡像→EXPOSE ports
   回填）；解析不了的 image → ``app.status=ERROR``＋audit（不再無聲猜測）。
2. DB desired vs ArgoCD actual（annotation tracked 欄位＋health／conditions）有
   漂移、或 Application 不健康且 status 卡 CREATING／ERROR → ``sync_app``
   （apply 完整 manifest；``create``／``update`` 同走 kubectl apply upsert）。
3. 狀態回寫：Application Healthy 且無 error condition → ``RUNNING``（僅從
   CREATING／ERROR 转入，不碰 STOPPED）；有 error condition 或 Degraded →
   ``ERROR``（detail 記錄 condition message，如 InvalidSpecError）。

防 spam：apply 成功後同輪重新 list（回寫用新狀態）；「不健康但無漂移」的
app apply 冷卻 ``APPLY_COOLDOWN_SECONDS``（30s），避免每輪重打。

WORKPKG-PR1（UJ2 P1-1／P1-2）：狀態回寫不再只看 ArgoCD health——Pass D
``_pod_phase_sync`` 每輪以集群真實 pod phase 回寫：RUNNING 但 pod 全非 Running
且無 ready 副本（節點容量額滿等）→ ``ERROR``＋audit／SSE 帶可讀中文原因（例
「等待節點資源：CPU 不足」）；有 ready 副本 → ``RUNNING``；帳單停用
（``replicas=0``）→ ``STOPPED``。``app.deploy_stalled`` 等狀態事件同時 publish
到 SSE bus，詳情頁事件區即時可見（不再只有 audit、要開設定頁才 seed 到）。

env：``APP_DEPLOY_SYNC_ENABLED``（預設關）、``APP_DEPLOY_SYNC_INTERVAL_SECONDS``
（預設 45）、``APP_IMAGE_MIRROR_ENABLED``（見 image_mirror）。
CLI：``python -m app.jobs.app_deploy_sync``（``--once`` 預設最安全／``--loop``）。
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import threading
import time
from typing import Optional

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import App, AppStatus, AuditLog
from app.services import image_mirror
from app.services.app_reconciler import (
    ActualApplication,
    get_argocd_client,
    spec_for,
    sync_app,
)

logger = logging.getLogger(__name__)

SCHEDULER_OPERATOR = "system"
DEFAULT_INTERVAL_SECONDS = 45
APPLY_COOLDOWN_SECONDS = 30.0  # 「不健康但無漂移」的 apply 冷卻（防每輪重打）

# app.id → 上次 apply 的 monotonic 時間（程序內；重啟即清空，無副作用）
_last_apply: dict[str, float] = {}

# CS1：app.id → 上次「卡住」（stalled）audit 的 monotonic 時間。Progressing／
# Unknown 且 live 無 ready 副本時，每只留一條 audit（預設 10 分鐘一次），
# 避免 image_mirrored 之後時間線完全無事件、也避免每輪洗 audit。
_stall_notified: dict[str, float] = {}
STALL_NOTIFY_INTERVAL_SECONDS = 600.0


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _interval_seconds() -> int:
    raw = os.environ.get("APP_DEPLOY_SYNC_INTERVAL_SECONDS", "")
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_INTERVAL_SECONDS
    return value if value >= 5 else DEFAULT_INTERVAL_SECONDS


def _note(summary: dict, message: str) -> None:
    errors = summary.setdefault("errors", [])
    errors.append(message)
    del errors[:-20]  # 只留最近 20 條，避免 memory 無限長


def _list_actual(client, summary: dict) -> dict[str, ActualApplication]:
    try:
        return {a.name: a for a in client.list_applications()}
    except Exception as exc:  # noqa: BLE001
        logger.warning("list_applications 失败：%s", exc)
        _note(summary, f"list_applications: {str(exc)[:200]}")
        return {}


def _drift(spec, actual: ActualApplication | None) -> bool:
    if actual is None:
        return True  # Application 不存在
    return (
        actual.image != spec.image
        or int(actual.replicas) != int(spec.replicas)
        or dict(actual.values or {}) != dict(spec.values or {})
    )


def _mark_error(db: Session, app: App, action: str, detail: str, summary: dict) -> None:
    if app.status != AppStatus.ERROR:
        app.status = AppStatus.ERROR
        db.add(
            AuditLog(
                tenant_id=app.tenant_id,
                actor=SCHEDULER_OPERATOR,
                action=action,
                target=app.id,
                detail={"error": detail[:500]},
            )
        )
        db.commit()
    summary["errored"] += 1


def _live_ready(app: App) -> bool:
    """CH1：集群 live 是否仍有 ready 副本（mock backend／查询失败 → False）。

    ArgoCD 可能因 ProgressDeadlineExceeded 标 Degraded，但 Deployment 实际
    readyReplicas ≥ 1（旧 RS 仍在服务）——此时不应误标 ERROR。
    """
    try:
        from app.services import k8s_app_ops
        from app.services.k8s_exec_real import resolve_namespace

        ops = k8s_app_ops.get_app_ops()
        if not getattr(ops, "implements_real_ops", False):
            return False
        return bool(ops.deployment_ready(app, resolve_namespace(app)))
    except Exception:  # noqa: BLE001 — 状态核对 best-effort，失败退回原判定
        return False


def _pod_diagnostics(app: App) -> list[dict]:
    """WORKPKG-CW1：deploy_stalled audit 的 pod 實際狀態（best-effort）。

    mock backend／查詢失敗回空列表——audit 增強不能中斷狀態回寫。回傳每個
    pod 的 phase／waiting reason／exit code／排程訊息（見 pod_diagnostics）。
    """
    try:
        from app.services import k8s_app_ops
        from app.services.k8s_exec_real import resolve_namespace

        ops = k8s_app_ops.get_app_ops()
        if not getattr(ops, "implements_real_ops", False):
            return []
        return ops.app_pod_diagnostics(app, resolve_namespace(app))
    except Exception:  # noqa: BLE001
        return []


def _workload_failure(app: App) -> Optional[str]:
    """WORKPKG-DD1：pods 為空時的工作負載層失敗原因（best-effort）。

    Pod 建立被准入拒絕（VAP）時 pod 不存在、``_pod_diagnostics`` 回空 list——
    audit 只有 ``pods: []`` 將無從查起。補 Deployment 的 ReplicaFailure 原因
    （實測：tenant-image-source VAP 拒 tenant 自建映像 → RS 持續 FailedCreate）。
    """
    try:
        from app.services import k8s_app_ops
        from app.services.k8s_exec_real import resolve_namespace

        ops = k8s_app_ops.get_app_ops()
        if not getattr(ops, "implements_real_ops", False):
            return None
        return ops.app_workload_failure_reason(app, resolve_namespace(app))
    except Exception:  # noqa: BLE001
        return None


# PR1：排程失敗訊息 → 可讀中文提示（依關鍵字優先序；實測 J18：
# "0/6 nodes are available: 2 Insufficient cpu, …"）
_CAPACITY_HINTS = (
    ("Insufficient cpu", "等待節點資源：CPU 不足"),
    ("Insufficient memory", "等待節點資源：記憶體不足"),
    ("Insufficient", "等待節點資源：資源不足"),
)


def _humanize_pod_issue(pods: list[dict], workload_failure: Optional[str] = None) -> str:
    """PR1：把 pod 診斷轉成一句可讀中文原因（audit ``message``／SSE payload 用）。

    例：FailedScheduling＋"Insufficient cpu" → 「等待節點資源：CPU 不足」；
    CrashLoopBackOff → 「容器反覆崩潰重啟」；pods 空 → 工作負載失敗原因或
    「尚未建立任何 Pod」。dedupe 保序，最長 300 字元。
    """
    if not pods:
        if workload_failure:
            return f"工作負載建立失敗：{workload_failure}"[:200]
        return "尚未建立任何 Pod，請稍後再查看事件"
    reasons: list[str] = []
    for pod in pods:
        phase = str(pod.get("phase") or "")
        schedule_reason = str(pod.get("schedule_reason") or "")
        schedule_message = str(pod.get("schedule_message") or "")
        waiting = str(pod.get("waiting_reason") or "")
        scheduling_failed = "FailedScheduling" in f"{schedule_reason} {schedule_message}"
        if scheduling_failed or (phase == "Pending" and schedule_reason):
            for needle, hint in _CAPACITY_HINTS:
                if needle in schedule_message:
                    reasons.append(hint)
                    break
            else:
                if scheduling_failed:
                    reasons.append("等待節點調度：排程失敗")
                elif phase == "Pending":
                    reasons.append("Pod 等待中（Pending）")
        elif waiting == "CrashLoopBackOff":
            reasons.append("容器反覆崩潰重啟（CrashLoopBackOff）")
        elif waiting in ("ImagePullBackOff", "ErrImagePull"):
            reasons.append("映像拉取失敗，請確認映像網址與 pull secret")
        elif pod.get("last_exit_code") == 0:
            reasons.append("容器啟動後立即結束（exit 0），指令可能非常駐")
        elif phase == "Pending":
            reasons.append("Pod 等待中（Pending）")
        elif phase == "Failed":
            reasons.append("Pod 失敗（Failed）")
    if not reasons:
        return "Pod 尚未就緒"
    return "；".join(dict.fromkeys(reasons))[:300]


def _publish_event(event_type: str, app: App, payload: dict) -> None:
    """PR1：把狀態事件推到 SSE bus（詳情頁事件區即時更新，不必開設定頁 seed）。

    lazy import 避免循環依賴；payload 不帶 node 等集群內部欄位
    （``events.sanitize_payload`` 會剝 NODE_KEYS，但能不傳就不傳）。
    推送失敗不影響狀態回寫（best-effort）。
    """
    try:
        from app.services.events import Event, bus

        bus.publish(Event(type=event_type, tenant_id=app.tenant_id, payload=payload))
    except Exception:  # noqa: BLE001
        logger.debug("SSE publish 失败：%s", event_type)


def _note_stalled(db: Session, app: App, actual: ActualApplication, summary: dict) -> None:
    """CS1：不健康（Progressing／Unknown）、無 ready 副本、又無 error condition 的
    app——state machine 兩條既有路徑（Healthy→RUNNING／Degraded→ERROR 或 live-ready）
    都不命中，app 會無聲卡在原狀態（實測：卡 CREATING，時間線停在 image_mirrored）。
    每只 app 每 STALL_NOTIFY_INTERVAL_SECONDS 留一條 ``app.deploy_stalled`` audit，
    讓使用者看得到「部署卡住＋原因摘要」。

    WORKPKG-CW1：detail 帶 pod 實際狀態（phase、CrashLoopBackOff、exit 0、
    restarts、FailedScheduling 訊息等），不再只有 ArgoCD 的 sync/health 字樣——
    使用者（或管理員）可直接從 audit 看出卡在哪一層。
    """
    now = time.monotonic()
    if now - _stall_notified.get(app.id, 0.0) < STALL_NOTIFY_INTERVAL_SECONDS:
        return
    _stall_notified[app.id] = now
    pods = _pod_diagnostics(app)
    # WORKPKG-DD1：pods 空時補 workload 失敗原因（如 VAP 准入拒絕的
    # FailedCreate），讓 audit 能解釋「為什麼沒有 pod」。
    failure = _workload_failure(app) if not pods else None
    # PR1：可讀中文原因（例「等待節點資源：CPU 不足」）——detail.message 與
    # SSE payload 都用它，使用者不必解讀原始 JSON。
    message = _humanize_pod_issue(pods, failure)
    detail: dict = {
        "sync": actual.sync_status,
        "health": actual.health_status,
        "status": app.status.value if hasattr(app.status, "value") else str(app.status),
        "reason": "rollout not ready and no error condition",
        "message": message,
        "pods": pods,
    }
    if failure:
        detail["workload_failure"] = failure
    db.add(
        AuditLog(
            tenant_id=app.tenant_id,
            actor=SCHEDULER_OPERATOR,
            action="app.deploy_stalled",
            target=app.id,
            detail=detail,
        )
    )
    db.commit()
    summary["stalled"] += 1
    # PR1：同時 publish 到 SSE bus——詳情頁事件區即時看得到卡住原因
    #（不再只有 audit、要開「事件與設定」頁才 seed 到）。
    _publish_event(
        "app.deploy_stalled",
        app,
        {
            "app_id": app.id,
            "app_name": app.name,
            "message": message,
            "sync": actual.sync_status,
            "health": actual.health_status,
        },
    )


def _writeback(db: Session, app: App, actual: ActualApplication, summary: dict) -> bool:
    """ArgoCD 狀態 → app.status。只從 CREATING／ERROR／RUNNING 轉，不碰 STOPPED。"""
    healthy = not actual.error and actual.health_status == "Healthy"
    bad = bool(actual.error) or actual.health_status == "Degraded"
    if healthy and app.status in (AppStatus.CREATING, AppStatus.ERROR):
        app.status = AppStatus.RUNNING
        db.add(
            AuditLog(
                tenant_id=app.tenant_id,
                actor=SCHEDULER_OPERATOR,
                action="app.status_running",
                target=app.id,
                detail={"sync": actual.sync_status, "health": actual.health_status},
            )
        )
        db.commit()
        summary["running"] += 1
        return True
    if bad and app.status in (AppStatus.CREATING, AppStatus.RUNNING, AppStatus.ERROR):
        # CH1：ArgoCD health 不是唯一真相——live 集群仍有 ready 副本（舊 RS 还在
        # 服務、新 RS 卡 progress deadline）时，维持／标回 RUNNING，不誤標 ERROR。
        if _live_ready(app):
            if app.status != AppStatus.RUNNING:
                app.status = AppStatus.RUNNING
                db.add(
                    AuditLog(
                        tenant_id=app.tenant_id,
                        actor=SCHEDULER_OPERATOR,
                        action="app.status_running",
                        target=app.id,
                        detail={
                            "sync": actual.sync_status,
                            "health": actual.health_status,
                            "note": "argo degraded but live ready",
                        },
                    )
                )
                db.commit()
                summary["running"] += 1
            return True
        _mark_error(
            db, app, "app.status_error", actual.error or actual.health_status, summary
        )
        return True
    # CS1：Progressing／Unknown（不 healthy 也不 bad）——既有路徑全部不命中，
    # app 無聲卡住。live 仍有 ready 副本（rollout 卡住但舊 RS 在服務）→ RUNNING；
    # live 無 ready 副本 → 留 app.deploy_stalled audit（節流），不再零事件。
    if app.status in (AppStatus.CREATING, AppStatus.ERROR) and not healthy and not bad:
        if _live_ready(app):
            app.status = AppStatus.RUNNING
            db.add(
                AuditLog(
                    tenant_id=app.tenant_id,
                    actor=SCHEDULER_OPERATOR,
                    action="app.status_running",
                    target=app.id,
                    detail={
                        "sync": actual.sync_status,
                        "health": actual.health_status,
                        "note": "progressing but live ready",
                    },
                )
            )
            db.commit()
            summary["running"] += 1
            return True
        _note_stalled(db, app, actual, summary)
    return False


def _pod_phase_sync(db: Session, app: App, summary: dict) -> bool:
    """PR1（P1-1）：集群真實 pod phase → app.status 回寫。

    ``_writeback`` 只看 ArgoCD health：Application Progressing（甚至 Healthy
    但 pod 實際全 Pending，例節點容量額滿）時，RUNNING 的 app 永遠不被降級——
    列表／詳情頁顯示「執行中」但服務實際不可用（實測：t-test/rz-pvc-check、
    ubuntu3/ubuntu5）。規則（保守、避免抖動）：

    - 帳單停用（``replicas == 0``，全 repo 只有 suspension.py 會這樣寫）→
      ``STOPPED``（純 DB 判斷，不需集群）。
    - 無 ready 副本且 pod 全非 Running → ``ERROR``＋audit 記可讀原因（例
      「等待節點資源：CPU 不足」）＋SSE 事件。
    - 有 ready 副本（readyReplicas ≥ 1）→ ``RUNNING``（CREATING／ERROR／
      STOPPED 恢复；覆盖 Application 不存在但 pod 已在服务的缺口）。
    - mock backend（``implements_real_ops=False``）→ 跳過，不打集群。
    """
    if app.status == AppStatus.DELETING:
        return False
    if app.replicas == 0 and app.status != AppStatus.STOPPED:
        app.status = AppStatus.STOPPED
        db.add(
            AuditLog(
                tenant_id=app.tenant_id,
                actor=SCHEDULER_OPERATOR,
                action="app.status_stopped",
                target=app.id,
                detail={"note": "replicas=0（帳單停用）"},
            )
        )
        db.commit()
        summary["stopped"] += 1
        _publish_event(
            "app.status_stopped",
            app,
            {"app_id": app.id, "app_name": app.name, "note": "帳單停用，應用已停止"},
        )
        return True
    try:
        from app.services import k8s_app_ops
        from app.services.k8s_exec_real import resolve_namespace

        ops = k8s_app_ops.get_app_ops()
        if not getattr(ops, "implements_real_ops", False):
            return False
        namespace = resolve_namespace(app)
        pods = ops.app_pod_diagnostics(app, namespace)
        ready = bool(ops.deployment_ready(app, namespace))
    except Exception:  # noqa: BLE001 — 状态核对 best-effort，失败退回原判定
        return False
    if ready and app.status in (AppStatus.CREATING, AppStatus.ERROR, AppStatus.STOPPED):
        app.status = AppStatus.RUNNING
        db.add(
            AuditLog(
                tenant_id=app.tenant_id,
                actor=SCHEDULER_OPERATOR,
                action="app.status_running",
                target=app.id,
                detail={"note": "pod phase: live ready replicas"},
            )
        )
        db.commit()
        summary["running"] += 1
        _publish_event(
            "app.status_running",
            app,
            {"app_id": app.id, "app_name": app.name, "note": "Pod 已就緒，狀態恢复为执行中"},
        )
        return True
    if (
        app.status == AppStatus.RUNNING
        and pods
        and not ready
        and not any(p.get("phase") == "Running" for p in pods)
    ):
        message = _humanize_pod_issue(pods)
        app.status = AppStatus.ERROR
        db.add(
            AuditLog(
                tenant_id=app.tenant_id,
                actor=SCHEDULER_OPERATOR,
                action="app.status_error",
                target=app.id,
                detail={
                    "reason": message,
                    "note": "all pods not Running and no ready replicas",
                    "pods": pods,
                },
            )
        )
        db.commit()
        summary["errored"] += 1
        _publish_event(
            "app.status_error",
            app,
            {"app_id": app.id, "app_name": app.name, "reason": message},
        )
        return True
    return False


def run_once(db: Session | None = None, runner=None) -> dict:
    """單輪同步。``db`` 省略時自建 SessionLocal（呼叫端无需 close）。"""
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        summary: dict = {
            "checked": 0, "mirrored": 0, "applied": 0,
            "running": 0, "errored": 0, "stalled": 0, "stopped": 0, "errors": [],
        }
        apps = db.query(App).filter(App.deleted_at.is_(None)).all()
        try:
            client = get_argocd_client()
        except Exception as exc:  # noqa: BLE001 - ARGOCD_BACKEND 未接線等
            _note(summary, f"get_argocd_client: {str(exc)[:200]}")
            return summary
        actuals = _list_actual(client, summary)
        now = time.monotonic()

        # Pass A：image 驗證／鏡像／ports 回填＋收集需要 apply 的 app
        pending: list[tuple[App, str, str]] = []  # (app, spec.name, operation)
        names: dict[str, str] = {}  # app.id → Application name（回寫用）
        for app in apps:
            summary["checked"] += 1
            if app.status == AppStatus.DELETING:
                continue
            try:
                if image_mirror.ensure_ecr_image(db, app, runner=runner):
                    summary["mirrored"] += 1
            except image_mirror.ImageUnavailableError as exc:
                _mark_error(db, app, "app.image_unavailable", str(exc), summary)
                continue
            except Exception:  # noqa: BLE001
                logger.exception("app %s image 檢查例外", app.id)
                _note(summary, f"{app.name}: image check crashed")
                continue
            spec = spec_for(db, app)
            if spec is None:
                continue  # 租戶不存在（理論上不該发生）
            names[app.id] = spec.name
            actual = actuals.get(spec.name)
            drift = _drift(spec, actual)
            stuck = (
                app.status in (AppStatus.CREATING, AppStatus.ERROR)
                and (
                    actual is None
                    or actual.error
                    or actual.health_status != "Healthy"
                )
            )
            cooldown_ok = (
                now - _last_apply.get(app.id, 0.0)
            ) >= APPLY_COOLDOWN_SECONDS
            if drift or (stuck and cooldown_ok):
                pending.append(
                    (app, spec.name, "create" if actual is None else "update")
                )

        # Pass B：apply（sync_app 內部 best-effort：失败寫 audit，不中斷本輪）
        applied = False
        for app, _name, operation in pending:
            res = sync_app(db, app, operation, client=client)
            if res.get("synced"):
                summary["applied"] += 1
                _last_apply[app.id] = time.monotonic()
                applied = True
            else:
                _note(summary, f"{app.name}: sync failed: {res.get('reason')}")
        if applied:
            actuals = _list_actual(client, summary)  # 回寫用 apply 後的新狀態

        # Pass C：狀態回寫（ArgoCD health）
        for app in apps:
            name = names.get(app.id)
            if name is None:
                continue
            actual = actuals.get(name)
            if actual is not None:
                _writeback(db, app, actual, summary)

        # Pass D（PR1，P1-1）：集群 pod phase → 狀態回寫。放在 Pass C 之後：
        # ArgoCD health 判定先行，pod phase 負責纠正「顯示執行中、實際 Pending」。
        # image 檢查失敗（不在 names）的 app 跳過，避免 ERROR↔RUNNING 振荡。
        for app in apps:
            if names.get(app.id) is None:
                continue
            try:
                _pod_phase_sync(db, app, summary)
            except Exception:  # noqa: BLE001
                logger.exception("app %s pod phase 回寫例外", app.id)
        db.commit()
        logger.info(
            "app deploy sync run_once: checked=%s mirrored=%s applied=%s "
            "running=%s errored=%s stalled=%s stopped=%s errors=%s",
            summary["checked"], summary["mirrored"], summary["applied"],
            summary["running"], summary["errored"], summary["stalled"],
            summary["stopped"], summary["errors"][-5:],
        )
        return summary
    finally:
        if own_session:
            db.close()


def run_forever(
    stop_event: threading.Event | None = None,
    runner=None,
    interval: int | None = None,
    max_iterations: int | None = None,
) -> list[dict]:
    stop_event = stop_event or threading.Event()
    interval = interval or _interval_seconds()
    runs: list[dict] = []
    iterations = 0
    while not stop_event.is_set():
        try:
            runs.append(run_once(runner=runner))
        except Exception:  # noqa: BLE001
            logger.exception("app deploy sync 本輪失敗，繼續下一輪")
        iterations += 1
        if max_iterations is not None and iterations >= max_iterations:
            break
        stop_event.wait(interval)
    return runs


def start_background_scheduler() -> threading.Event | None:
    """API lifespan 鉤子：``APP_DEPLOY_SYNC_ENABLED=true`` 時啟動背景執行緒。

    回傳 stop_event（lifespan 結束時 set 以停機）；未啟用時回傳 None。
    """
    if not _env_flag("APP_DEPLOY_SYNC_ENABLED"):
        return None
    stop_event = threading.Event()

    def _loop() -> None:
        try:
            run_forever(stop_event=stop_event)
        except Exception:  # noqa: BLE001
            logger.exception("app deploy sync background scheduler crashed")

    thread = threading.Thread(target=_loop, name="app-deploy-sync", daemon=True)
    thread.start()
    logger.info(
        "app deploy sync background scheduler started (interval=%ss)",
        _interval_seconds(),
    )
    return stop_event


def main(argv: list[str] | None = None) -> int:
    """CLI 進入點（``python -m app.jobs.app_deploy_sync``）。"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    parser = argparse.ArgumentParser(
        prog="python -m app.jobs.app_deploy_sync",
        description="WORKPKG-BO1：app 部署狀態同步排程器",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", default=True,
                      help="單輪後退出（預設，最安全）")
    mode.add_argument("--loop", action="store_true", help="常駐回圈")
    parser.add_argument("--interval", type=int, default=None,
                        help=f"loop 間隔秒（預設 {DEFAULT_INTERVAL_SECONDS}）")
    args = parser.parse_args(argv)
    if args.loop:
        run_forever(interval=args.interval)
        return 0
    summary = run_once()
    print(json.dumps(
        {k: v for k, v in summary.items() if k != "errors"}, ensure_ascii=False
    ))
    for message in summary["errors"][:10]:
        print(f"error: {message}")
    return 0 if not summary["errors"] else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())