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
    db.add(
        AuditLog(
            tenant_id=app.tenant_id,
            actor=SCHEDULER_OPERATOR,
            action="app.deploy_stalled",
            target=app.id,
            detail={
                "sync": actual.sync_status,
                "health": actual.health_status,
                "status": app.status.value if hasattr(app.status, "value") else str(app.status),
                "reason": "rollout not ready and no error condition",
                "pods": _pod_diagnostics(app),
            },
        )
    )
    db.commit()
    summary["stalled"] += 1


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


def run_once(db: Session | None = None, runner=None) -> dict:
    """單輪同步。``db`` 省略時自建 SessionLocal（呼叫端无需 close）。"""
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        summary: dict = {
            "checked": 0, "mirrored": 0, "applied": 0,
            "running": 0, "errored": 0, "stalled": 0, "errors": [],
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

        # Pass C：狀態回寫
        for app in apps:
            name = names.get(app.id)
            if name is None:
                continue
            actual = actuals.get(name)
            if actual is not None:
                _writeback(db, app, actual, summary)
        db.commit()
        logger.info(
            "app deploy sync run_once: checked=%s mirrored=%s applied=%s "
            "running=%s errored=%s stalled=%s errors=%s",
            summary["checked"], summary["mirrored"], summary["applied"],
            summary["running"], summary["errored"], summary["stalled"],
            summary["errors"][-5:],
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