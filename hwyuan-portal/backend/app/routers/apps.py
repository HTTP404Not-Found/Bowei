"""App CRUD (task 1.38) + resource change preview (task 1.53).

DB is the source of truth for tenant desired state; in production the
app-reconciler turns changes into Argo CD Applications. Here we persist
the record and allocate/release the subdomain (1.39).

1.53: PATCH/POST /v1/apps/{id}:preview returns the cost delta and quota
checks for a candidate change without applying it; over-quota changes are
rejected (403) and manual replica changes are rejected (400) while HPA is
enabled on the app.
"""
import json
import threading

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.config import settings
from app.db import get_db
from app.models import App, AuditLog, JobRun, JobRunStatus, Tenant, TrustLevel, UsageRecord
from app.schemas import (
    DEFAULT_TARGET_UTILIZATION,
    AppCreate,
    AppEventOut,
    AppMetricsOut,
    AppOut,
    AppRestartOut,
    AppUpdate,
    CostDelta,
    JobRunOut,
    MetricsPoint,
    PreviewOut,
    PreviewRequest,
    QuotaCheck,
    RunJobRequest,
    UsageTotalsOut,
)
from app.services import app_reconciler
from app.services import image_mirror
from app.services import k8s_app_ops
from app.services import quotas as quota_svc
from app.services import subdomains as sub_svc
from app.services.plans_data import get_plan
from app.services.abuse import check_high_risk_image
from app.services.alerts import notify_alert
from app.services.events import Event, bus
from app.routers.docker_run import decide_dispatch_for_app

router = APIRouter(prefix="/v1/apps", tags=["apps"])


def _sync_to_argo_allowed(app: App) -> bool:
    """WORKPKG-PL1：image 是否已是集群准入形（ECR host＋@sha256 digest）。

    PK1 根因：create/update 就把 Docker Hub 參照送 ArgoCD 會被 Kyverno VAP
    （tenant-images）拒 → OutOfSync/Missing 窗口。只有
    ``image_mirror.is_ecr_digest_ref`` 為真才 sync；否則等 ``app_deploy_sync``
    job：Pass A ``ensure_ecr_image`` mirror 到 ECR 並寫回 ``app.image``，
    Pass B 偵測漂移（Application 不存在）再 sync。注意 ``App.image_digest``
    只有 BuildJob 路徑會寫、app 路徑恒空，故闸門條件看 ``app.image``。
    """
    return image_mirror.is_ecr_digest_ref(app.image or "")


def _get_tenant_for(principal, db: Session) -> Tenant:
    tenant = db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


@router.post("", response_model=AppOut, status_code=201)
def create_app(
    body: AppCreate,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)

    # 工作包 Z／2.3：高風險映像清單擋線（命中拒絕＋audit 紀錄）
    matched = check_high_risk_image(body.image)
    if matched is not None:
        db.add(
            AuditLog(
                tenant_id=tenant.id,
                actor=principal.sub,
                action="app.create_blocked_high_risk_image",
                target=body.image,
                detail={"pattern": matched["pattern"], "reason": matched["reason"]},
            )
        )
        db.commit()
        # 工作包 IZ（2.3）：擋線事件也經 notifier 發外部通知（best-effort）
        notify_alert(
            "high_risk_image_blocked",
            tenant.id,
            {"image": body.image, "pattern": matched["pattern"],
             "reason": matched["reason"], "actor": principal.sub},
        )
        raise HTTPException(
            status_code=403,
            detail=f"映像命中高風險清單（{matched['reason']}），已拒絕部署",
        )

    # 工作包 Z／1.11a：映像大小超過方案上限 → 部署精靈拒絕（422）
    if body.image_size_mb is not None:
        try:
            quota_svc.check_image_size(tenant, body.image_size_mb)
        except quota_svc.QuotaViolation as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    # 工作包 UC：方案選择驗証（權威來源 data/plans.yaml，與 GET /v1/plans 同源）：
    # - 方案必须存在（422，不猜測、不 fallback 默认方案）
    # - requires_verification 方案 × 未驗證租戶（trust_level=new）→ 403
    #   （语义：plans.yaml／docs/ops/plans-and-quotas.md「新帳號未完成付款驗證
    #    只能使用 shared-mini」）
    # - 每副本資源不得超过方案 limits.container.max（422）
    if body.plan:
        plan_entry = get_plan(body.plan)
        if plan_entry is None:
            raise HTTPException(status_code=422, detail=f"方案不存在：{body.plan}")
        if plan_entry.get("requires_verification") and tenant.trust_level == TrustLevel.NEW:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"方案「{plan_entry['name']}」需完成身分／付款驗證後才能使用"
                    "（新帳号僅可使用 shared-mini）"
                ),
            )
        try:
            quota_svc.check_app_resources(body.plan, body.cpu_millicores, body.memory_mb)
        except quota_svc.QuotaViolation as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Quota / balance / trust-level checks (architecture.md data flow).
    app_count = db.query(App).filter(
        App.tenant_id == tenant.id, App.deleted_at.is_(None)
    ).count()
    if app_count >= tenant.quota_apps:
        raise HTTPException(status_code=403, detail="已達應用數量配額")

    # 工作包 W4b／1.53：租戶現有應用總量（含欲新增）不得超過方案 max_apps
    # （plans.yaml 權威；tenant.quota_apps 為 DB 層預設，方案層再驗一道）
    try:
        quota_svc.check_app_count(tenant, app_count + 1, plan_id=body.plan)
    except quota_svc.QuotaViolation as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # 工作包 JE／1.37a：docker run 指令 → 後端權威解析＋派送決策
    # （host 層級參數自動改派專屬節點；決策寫入 run_options["dispatch"]）
    run_options_dict = body.run_options.model_dump()
    # 工作包 UC：所選方案随應用記錄（App 無独立 plan 欄；與 autoscaling／
    # rebalance 同一 run_options JSON 模式，详情頁／reconciler 可讀）
    if body.plan:
        run_options_dict["plan"] = body.plan
    dispatch_decision = None
    if body.docker_run_command:
        result = decide_dispatch_for_app(body.docker_run_command, body.os.value)
        dispatch_decision = result.dispatch
        if dispatch_decision.get("status") == "rejected":
            raise HTTPException(
                status_code=422,
                detail="派送決策拒絕：" + "；".join(dispatch_decision.get("reasons", [])),
            )
        parsed = result.run_options
        run_options_dict["dispatch"] = dispatch_decision
        run_options_dict["host_level"] = bool(parsed.get("host_level"))
        run_options_dict["gpu_required"] = bool(parsed.get("gpu_required"))
        run_options_dict["dedicated_reasons"] = list(parsed.get("dedicated_reasons", []))

    app = App(
        tenant_id=tenant.id,
        name=body.name,
        image=body.image,
        os=body.os,
        mode=body.mode,
        run_options=run_options_dict,
        replicas=body.replicas,
        cpu_millicores=body.cpu_millicores,
        memory_mb=body.memory_mb,
        persistent=body.persistent,
    )
    db.add(app)
    db.flush()

    try:
        sub = sub_svc.allocate_subdomain(db, tenant, app)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    app.subdomain = sub.fqdn

    audit_detail = {"name": app.name, "subdomain": sub.fqdn}
    if body.plan:
        # 工作包 UC：記錄所選方案（审計 trail）
        audit_detail["plan"] = body.plan
    if dispatch_decision is not None:
        # 工作包 JE／1.37a：記錄 host 參數自動改派結果（圖 2 派送決策）
        audit_detail["dispatch_pool"] = dispatch_decision.get("pool")
        audit_detail["dispatch_status"] = dispatch_decision.get("status")
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="app.create",
            target=app.id,
            detail=audit_detail,
        )
    )
    db.commit()
    db.refresh(app)
    bus.publish(
        Event(
            type="app.created",
            tenant_id=tenant.id,
            payload={"app_id": app.id, "name": app.name},
        )
    )
    # 1.38／PL1: sync to Argo CD (best-effort; failure only logged, CRUD stands).
    # PL1: 只有 image 已是 ECR＋digest 才 sync；Docker Hub 參照等
    # app_deploy_sync job Pass A mirror → Pass B sync（見 _sync_to_argo_allowed）。
    if _sync_to_argo_allowed(app):
        app_reconciler.sync_app(db, app, "create")
    return app


@router.get("", response_model=list[AppOut])
def list_apps(
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    return (
        db.query(App)
        .filter(App.tenant_id == tenant.id, App.deleted_at.is_(None))
        .order_by(App.created_at)
        .all()
    )


@router.patch("/{app_id}:preview", response_model=PreviewOut)
@router.post("/{app_id}:preview", response_model=PreviewOut)
def preview_app(
    app_id: str,
    body: PreviewRequest,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """1.53 preview: cost delta + quota check for a candidate change.

    Registered before /{app_id} on purpose: Starlette matches routes in
    registration order and /{app_id} would otherwise swallow "<id>:preview".

    Nothing is written. Over-quota candidates are rejected with 403;
    manual replica changes are rejected with 400 while HPA (autoscaling)
    is enabled on the app.
    """
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="應用不存在")

    hpa_enabled = bool((app.run_options or {}).get("autoscaling", {}).get("enabled"))
    if hpa_enabled and body.replicas is not None and body.replicas != app.replicas:
        raise HTTPException(
            status_code=400,
            detail="HPA 已開啟，不接受手動副本數調整",
        )

    # Candidate values (unset = keep current).
    cand_replicas = body.replicas if body.replicas is not None else app.replicas
    cand_cpu = body.cpu_millicores if body.cpu_millicores is not None else app.cpu_millicores
    cand_mem = body.memory_mb if body.memory_mb is not None else app.memory_mb

    # Tenant-wide usage with this app replaced by its candidate values.
    others = (
        db.query(App)
        .filter(
            App.tenant_id == tenant.id,
            App.deleted_at.is_(None),
            App.id != app.id,
        )
        .all()
    )
    used_cpu = sum(a.cpu_millicores * a.replicas for a in others) + cand_cpu * cand_replicas
    used_mem = sum(a.memory_mb * a.replicas for a in others) + cand_mem * cand_replicas
    app_count = len(others) + 1

    def _check(resource: str, current: int, proposed: int, quota: int) -> QuotaCheck:
        return QuotaCheck(
            resource=resource,
            current_total=current,
            proposed_total=proposed,
            quota=quota,
            ok=proposed <= quota,
            over_by=max(0, proposed - quota),
        )

    cur_cpu = (
        sum(a.cpu_millicores * a.replicas for a in others) + app.cpu_millicores * app.replicas
    )
    cur_mem = (
        sum(a.memory_mb * a.replicas for a in others) + app.memory_mb * app.replicas
    )
    checks = [
        _check("cpu", cur_cpu, used_cpu, tenant.quota_cpu),
        _check("memory", cur_mem, used_mem, tenant.quota_memory_mb),
        _check("apps", app_count - 1, app_count, tenant.quota_apps),
    ]
    quota_ok = all(c.ok for c in checks)
    if not quota_ok:
        over = [c for c in checks if not c.ok]
        detail = "、".join(f"{c.resource} 超出配額 {c.over_by}" for c in over)
        raise HTTPException(status_code=403, detail=f"變更超出配額：{detail}")

    def _monthly_cents(replicas: int, cpu_millicores: int, memory_mb: int) -> int:
        cpu_cores = cpu_millicores / 1000
        mem_gb = memory_mb / 1024
        per_replica = (
            cpu_cores * settings.price_cpu_core_hour_cents
            + mem_gb * settings.price_memory_gb_hour_cents
        ) * settings.hours_per_month
        return round(per_replica * replicas)

    current_cost = _monthly_cents(app.replicas, app.cpu_millicores, app.memory_mb)
    proposed_cost = _monthly_cents(cand_replicas, cand_cpu, cand_mem)
    return PreviewOut(
        app_id=app.id,
        quota_checks=checks,
        cost=CostDelta(
            current_cents=current_cost,
            proposed_cents=proposed_cost,
            delta_cents=proposed_cost - current_cost,
        ),
        quota_ok=quota_ok,
        hpa_enabled=hpa_enabled,
        rejected_reason=None,
    )


def _spawn_background(fn, *args) -> None:
    """CH1：启动背景 worker thread（测试可 monkeypatch 捕获／同步执行）。"""
    threading.Thread(target=fn, args=args, daemon=True, name="ch1-restart-worker").start()


def _restart_worker(
    app_id: str,
    tenant_id: str,
    namespace: str,
    trigger: dict,
    timeout_s: int,
    session_factory=None,
) -> None:
    """CH1：背景等待重啟完成＋驗證 UID；寫 audit、發 SSE 事件、best-effort sync。

    用独立 SessionLocal（request 的 Session 已关闭）；任何失败只记
    app.restart_failed audit＋事件，不影响已返回的 202。session_factory 供测试注入。
    """
    from datetime import datetime, timezone

    from app.db import SessionLocal

    factory = session_factory or SessionLocal
    db = factory()
    try:
        app = db.query(App).filter(App.id == app_id).one_or_none()
        if app is None:
            return
        ops = k8s_app_ops.get_app_ops()
        try:
            result = ops.await_restart(app, namespace, trigger, timeout_s=timeout_s)
            run_options = dict(app.run_options or {})
            run_options["last_restart_result"] = {
                "ok": True,
                "cluster": result,
                "at": datetime.now(timezone.utc).isoformat(),
            }
            app.run_options = run_options
            db.add(
                AuditLog(
                    tenant_id=tenant_id,
                    actor="system",
                    action="app.restart_verified",
                    target=app.id,
                    detail={"cluster": result},
                )
            )
            db.commit()
            bus.publish(
                Event(
                    type="app.restarted",
                    tenant_id=tenant_id,
                    payload={
                        "app_id": app.id,
                        "name": app.name,
                        "restart_count": run_options.get("restart_count"),
                        "cluster": result,
                    },
                )
            )
        except k8s_app_ops.RestartTimeoutError as exc:
            # QF1：逾時≠失敗——重啟已觸發成功，pod 還沒就緒（例如等待節點資源，
            # 稍後可能自行就緒）。回報「重啟中／pending」：記 app.restart_pending
            # audit＋SSE 事件，不記 app.restart_failed。
            run_options = dict(app.run_options or {})
            run_options["last_restart_result"] = {
                "ok": False,
                "pending": True,
                "reason": str(exc)[:300],
                "at": datetime.now(timezone.utc).isoformat(),
            }
            app.run_options = run_options
            db.add(
                AuditLog(
                    tenant_id=tenant_id,
                    actor="system",
                    action="app.restart_pending",
                    target=app.id,
                    detail={"message": str(exc)[:300], "state": "pending", "timeout_s": timeout_s},
                )
            )
            db.commit()
            bus.publish(
                Event(
                    type="app.restart_pending",
                    tenant_id=tenant_id,
                    payload={
                        "app_id": app.id,
                        "name": app.name,
                        "state": "pending",
                        "message": str(exc)[:300],
                        "restart_count": run_options.get("restart_count"),
                    },
                )
            )
        except Exception as exc:  # noqa: BLE001 — 背景任何失败都要记录，不能 crash thread
            db.add(
                AuditLog(
                    tenant_id=tenant_id,
                    actor="system",
                    action="app.restart_failed",
                    target=app.id,
                    detail={"error": str(exc)[:500]},
                )
            )
            db.commit()
            bus.publish(
                Event(
                    type="app.restart_failed",
                    tenant_id=tenant_id,
                    payload={"app_id": app.id, "error": str(exc)[:300]},
                )
            )
        try:
            app_reconciler.sync_app(db, app, "update")
        except Exception:  # noqa: BLE001 — best-effort，失败不影响已验证的重启结果
            pass
    finally:
        db.close()


@router.post("/{app_id}:restart", response_model=AppRestartOut)
def restart_app(
    app_id: str,
    principal: CurrentPrincipal,
    response: Response,
    db: Session = Depends(get_db),
):
    """重啟應用（工作包 MJ＋V4＋CH1：真集群重啟改**非同步 202**）。

    CH1 根因：舊版同步等 ``rollout status``（最長 90s）＋sync，超過前端 15s
    request timeout → 使用者永遠看到「請求逾時（超過 15 秒）」，但後端其實
    已觸發重啟（假性失敗、事件區也看不到結果）。

    新語意：
    - 真集群（``implements_real_ops``）：同步只 *trigger*（``rollout restart``／
      刪 pod，秒級）→ 回 **202**（``pending=True``）；等待 completion＋UID 驗證
      交給背景 worker（``_restart_worker``），結果寫 audit
      （``app.restart_verified``／``app.restart_failed``）＋SSE 事件
      （``app.restarted``／``app.restart_failed``），詳情頁事件區即時可見。
    - trigger 失败（找不到 workload、裸 pod、kubectl 錯誤）→ 502 且**不改 DB**。
    - mock backend（本機預設）保持原同步行為（200、``cluster=None``）。
    """
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="應用不存在")

    ops = k8s_app_ops.get_app_ops()
    cluster_result: dict | None = None
    pending = False
    namespace: str | None = None
    if getattr(ops, "implements_real_ops", False):
        from app.services.k8s_exec_real import resolve_namespace

        namespace = resolve_namespace(app)
        try:
            cluster_result = ops.trigger_restart(app, namespace)
        except k8s_app_ops.AppOpsError as exc:
            raise HTTPException(status_code=502, detail=f"集群重啟失敗：{exc}") from exc
        pending = True

    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    # JSON 欄位需整包重新賦值，SQLAlchemy 才偵測到變更
    run_options = dict(app.run_options or {})
    restart_count = int(run_options.get("restart_count") or 0) + 1
    run_options["restart_count"] = restart_count
    run_options["last_restarted_at"] = now.isoformat()
    app.run_options = run_options

    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="app.restart",
            target=app.id,
            detail={
                "restart_count": restart_count,
                "name": app.name,
                "cluster": cluster_result,
                "pending": pending,
            },
        )
    )
    db.commit()
    db.refresh(app)

    if pending:
        bus.publish(
            Event(
                type="app.restart_started",
                tenant_id=tenant.id,
                payload={"app_id": app.id, "name": app.name, "restart_count": restart_count},
            )
        )
        _spawn_background(
            _restart_worker,
            app.id,
            tenant.id,
            namespace,
            dict(cluster_result or {}),
            k8s_app_ops.restart_timeout_s(),
        )
        response.status_code = 202
        return AppRestartOut(
            app_id=app.id,
            status=app.status,
            restart_count=restart_count,
            restarted_at=now,
            synced=False,
            cluster={**(cluster_result or {}), "pending": True},
            pending=True,
        )

    bus.publish(
        Event(
            type="app.restarted",
            tenant_id=tenant.id,
            payload={"app_id": app.id, "name": app.name, "restart_count": restart_count},
        )
    )
    # 1.38 同款 best-effort 同步鉤子（重啟＝重新 apply spec；mock 路徑保留同步）
    sync = app_reconciler.sync_app(db, app, "update")
    return AppRestartOut(
        app_id=app.id,
        status=app.status,
        restart_count=restart_count,
        restarted_at=now,
        synced=bool(sync.get("synced")),
        cluster=cluster_result,
    )


# ---------- WORKPKG-PA1: 埠狀態（唯讀 kubectl；失敗 graceful 降級，不 5xx） ----------
def _kubectl_port_status(namespace: str, resource_name: str) -> dict:
    """kubectl 唯讀 Service／IngressRoute 狀態；任何失敗 → available=False。"""
    import subprocess

    out = {
        "available": False,
        "namespace": namespace,
        "resource_name": resource_name,
        "service": None,
        "ingress_route": None,
        "error": None,
    }

    def _get(kind: str):
        proc = subprocess.run(
            ["kubectl", "-n", namespace, "get", kind, resource_name, "-o", "json"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        if proc.returncode != 0:
            return None
        try:
            return json.loads(proc.stdout)
        except (ValueError, TypeError):
            return None

    try:
        svc = _get("service")
        ing = _get("ingressroutes.traefik.io")
        if svc is not None:
            out["service"] = {
                "ports": [
                    {
                        "name": p.get("name"),
                        "port": p.get("port"),
                        "protocol": p.get("protocol"),
                        "target_port": p.get("targetPort"),
                    }
                    for p in (svc.get("spec") or {}).get("ports") or []
                ]
            }
        if ing is not None:
            spec = ing.get("spec") or {}
            out["ingress_route"] = {
                "entry_points": spec.get("entryPoints") or [],
                "routes": [
                    {
                        "match": r.get("match"),
                        "services": [
                            {"name": s.get("name"), "port": s.get("port")}
                            for s in (r.get("services") or [])
                        ],
                    }
                    for r in (spec.get("routes") or [])
                ],
            }
        out["available"] = svc is not None or ing is not None
        if not out["available"]:
            out["error"] = "kubectl 读不到 Service／IngressRoute（未部署或无权限）"
    except Exception as exc:  # noqa: BLE001 — kubectl 不存在／逾時等，唯讀查詢不擋請求
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


@router.get("/{app_id}/ports")
def get_app_ports(app_id: str, principal: CurrentPrincipal, db: Session = Depends(get_db)):
    """WORKPKG-PA1: 埠設定＋生效狀態（Service ports、IngressRoute 目標）。

    設定來自 run_options.ports（權威）；生效狀態用 kubectl 唯讀读取，
    任何失敗（無 kubectl／無集群／無权限）graceful 降級為 available=False。
    """
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None:
        raise HTTPException(status_code=404, detail="应用不存在")
    run_options = app.run_options or {}
    try:
        resource_name = app_reconciler.application_name(tenant, app)
        namespace = tenant.namespace or f"tenant-{tenant.id}"
        effective = _kubectl_port_status(namespace, resource_name)
    except Exception as exc:  # noqa: BLE001
        effective = {
            "available": False,
            "service": None,
            "ingress_route": None,
            "error": f"{type(exc).__name__}: {exc}",
        }
    return {
        "app_id": app.id,
        "configured": run_options.get("ports") or [],
        "primary_port": run_options.get("primary_port"),
        "effective": effective,
    }


@router.get("/{app_id}/events", response_model=list[AppEventOut])
def list_app_events(
    app_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
    limit: int = 50,
):
    """CH1：應用事件 history（真來源＝AuditLog）。

    前端事件區原本只靠 SSE push（無 history、bus history 只在記憶體），重新
    整理後永遠空白。此端點回該應用最近的 audit 事件（部署／擴縮／重啟／狀態
    轉換等动作都写 audit_logs），前端用此 seeding＋SSE 补即时事件。租戸隔离：
    只能看自己租户的 app（404 同款語意）。
    """
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="應用不存在")
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.tenant_id == tenant.id, AuditLog.target == app.id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(min(max(limit, 1), 200))
        .all()
    )
    return [
        AppEventOut(
            id=row.id,
            time=row.created_at.isoformat(),
            type=row.action,
            detail=json.dumps(row.detail, ensure_ascii=False, default=str),
        )
        for row in reversed(rows)
    ]


@router.get("/{app_id}/pods")
def list_app_pods(
    app_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """DB1：列出此應用的 pods（GET /v1/apps/{id}/pods）。

    真集群：沿用 ``app_pod_diagnostics``（phase／node／restarts／waiting
    reason 摘要，best-effort）；mock backend 回空列表（骨架後端無集群可查）。
    租戶範圍：app 必须属于当前租户，否则 404（与其他端点同语义）。
    """
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="应用不存在")
    ops = k8s_app_ops.get_app_ops()
    if not getattr(ops, "implements_real_ops", False):
        return []
    from app.services.k8s_exec_real import resolve_namespace

    return ops.app_pod_diagnostics(app, resolve_namespace(app))


@router.delete("/{app_id}/pods/{pod_name}")
def delete_app_pod(
    app_id: str,
    pod_name: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """DB1：後台直接刪除單一 pod（使用者清腳屍）。

    - 租戶範圍：app 必须属于当前租户（找不到→404，与其他端点同语义）。
    - Ownership：pod 必须属于此 app（``filter_app_pods`` 三段比对）；
      找不到→404；跨租户 pod 天然不可达（namespace 按租户隔离）。
    - 真集群：``kubectl delete pod --wait=false``（秒级返回）；
      Deployment 管理的 pod 删除后由 controller 自动重建。
    - mock backend：骨架回应（mock=true，不动集群）。
    """
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="应用不存在")
    ops = k8s_app_ops.get_app_ops()
    if not getattr(ops, "implements_real_ops", False):
        db.add(
            AuditLog(
                tenant_id=tenant.id,
                actor=principal.sub,
                action="app.delete_pod",
                target=app.id,
                detail={"pod": pod_name, "mock": True},
            )
        )
        db.commit()
        return {"app_id": app.id, "pod": pod_name, "namespace": "", "deleted": True, "mock": True}
    from app.services.k8s_exec_real import resolve_namespace

    namespace = resolve_namespace(app)
    try:
        ops.delete_pod(app, namespace, pod_name)
    except k8s_app_ops.PodNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except k8s_app_ops.AppOpsError as exc:
        raise HTTPException(status_code=502, detail=f"刪除 pod 失败：{exc}") from exc
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="app.delete_pod",
            target=app.id,
            detail={"pod": pod_name, "namespace": namespace},
        )
    )
    db.commit()
    bus.publish(
        Event(type="app.pod_deleted", tenant_id=tenant.id, payload={"app_id": app.id, "pod": pod_name})
    )
    return {"app_id": app.id, "pod": pod_name, "namespace": namespace, "deleted": True, "mock": False}


@router.post("/{app_id}:run-job", response_model=JobRunOut, status_code=201)
def run_job(
    app_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
    body: RunJobRequest | None = None,
):
    """1.43／工作包 MJ＋V4：對应用触发一次 job 執行。

    骨架行為（mock backend，本機預設）：建立一筆 ``JobRun``（status=
    queued）作為执行記錄，audit ``app.run_job``＋事件 ``app.job_queued``；
    實際執行由 operator／排程端接手。

    V4 真操作（``K8S_APP_OPS_BACKEND=kubectl``）：queued 記錄落地後，
    同步建真 ``batch/v1`` Job（``kubectl apply -f -``；image＝app.image、
    command 可由请求_body 覆寫、backoffLimit=0）→ 標記 running（事件
    ``app.job_started``）→ 輪詢 ``kubectl get job`` 至終態或 ``timeout_s``
    逾時：succeeded／failed 寫回 ``JobRun.status``＋finished_at（事件
    ``app.job_finished``），detail.result 含集群狀態摘要；逾時则保持
    running（detail.result.timeout=true，Job 续於集群跑）。建 Job 失敗
    回 502，JobRun 標記 failed（detail.error 含原因）留記錄。
    不限 mode（service 应用亦可以其映像跑一次性 job）。
    """
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="應用不存在")

    from datetime import datetime, timezone

    command = body.command if body else None
    timeout_s = body.timeout_s if body else k8s_app_ops.DEFAULT_JOB_WAIT_TIMEOUT_S

    job = JobRun(
        tenant_id=tenant.id,
        app_id=app.id,
        status=JobRunStatus.QUEUED,
        detail={
            "name": app.name,
            "mode": app.mode.value,
            "image": app.image,
            "replicas": app.replicas,
            "triggered_by": principal.sub,
            "command": command,
        },
    )
    db.add(job)
    db.flush()  # 取得 job.id 後一併寫入 audit
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="app.run_job",
            target=app.id,
            detail={"job_run_id": job.id, "name": app.name, "mode": app.mode.value},
        )
    )
    db.commit()
    db.refresh(job)
    bus.publish(
        Event(
            type="app.job_queued",
            tenant_id=tenant.id,
            payload={"app_id": app.id, "job_run_id": job.id, "name": app.name},
        )
    )

    # --- V4：真建 K8s Job 並同步等待結果（mock backend 跳过） ---
    ops = k8s_app_ops.get_app_ops()
    if getattr(ops, "implements_real_ops", False):
        from app.services.k8s_exec_real import resolve_namespace

        namespace = resolve_namespace(app)
        job_name = f"jobrun-{job.id}"
        try:
            ops.create_job(app, namespace, job_name, app.image, command=command)
        except k8s_app_ops.AppOpsError as exc:
            job.status = JobRunStatus.FAILED
            job.detail = {**(job.detail or {}), "error": f"建立 K8s Job 失敗：{exc}"}
            job.finished_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(job)
            raise HTTPException(status_code=502, detail=f"建立 K8s Job 失敗：{exc}") from exc

        job.status = JobRunStatus.RUNNING
        job.started_at = datetime.now(timezone.utc)
        job.detail = {
            **(job.detail or {}),
            "k8s": {
                "namespace": namespace,
                "job": job_name,
                "image": app.image,
                "command": command,
            },
        }
        db.commit()
        db.refresh(job)
        bus.publish(
            Event(
                type="app.job_started",
                tenant_id=tenant.id,
                payload={"app_id": app.id, "job_run_id": job.id, "job": job_name},
            )
        )

        result = k8s_app_ops.wait_for_job(
            ops, namespace, job_name, timeout_s=timeout_s
        )
        phase = result.get("phase")
        if phase == "succeeded":
            job.status = JobRunStatus.SUCCEEDED
            job.finished_at = datetime.now(timezone.utc)
        elif phase == "failed":
            job.status = JobRunStatus.FAILED
            job.finished_at = datetime.now(timezone.utc)
        # phase == running（逾時）：保持 RUNNING，detail.result.timeout=true
        job.detail = {**(job.detail or {}), "result": result}
        db.commit()
        db.refresh(job)
        bus.publish(
            Event(
                type="app.job_finished",
                tenant_id=tenant.id,
                payload={
                    "app_id": app.id,
                    "job_run_id": job.id,
                    "status": job.status.value,
                    "phase": phase,
                },
            )
        )
    return job


@router.get("/{app_id}/metrics", response_model=AppMetricsOut)
def app_metrics(
    app_id: str,
    principal: CurrentPrincipal,
    days: int = 30,
    db: Session = Depends(get_db),
):
    """1.43／工作包 MJ：应用資源用量指標（從 DB 聚合，无即時叢集指標）。

    資料來源：``usage_records``（計費管線已聚合的週期記錄）＋ ``App``
    当前配置。與 ``GET /v1/usage/summary`` 同一「portal reads its own DB
    only」原則；``series`` 依 ``period_start`` 排序供前端畫曲線。
    ``days``（1–365，預設 30）界定查詢視窗。
    """
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="應用不存在")

    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    window_start = now - timedelta(days=days)
    records = (
        db.query(UsageRecord)
        .filter(
            UsageRecord.tenant_id == tenant.id,
            UsageRecord.app_id == app.id,
            UsageRecord.period_end >= window_start,
        )
        .order_by(UsageRecord.period_start)
        .all()
    )
    totals = UsageTotalsOut(
        cpu_core_hours=round(sum(r.cpu_core_hours for r in records), 4),
        memory_gb_hours=round(sum(r.memory_gb_hours for r in records), 4),
        storage_gb_hours=round(sum(r.storage_gb_hours for r in records), 4),
        network_gb=round(sum(r.network_gb for r in records), 4),
        cost_cents=sum(r.cost_cents for r in records),
    )
    return AppMetricsOut(
        app_id=app.id,
        app_name=app.name,
        status=app.status,
        window_start=window_start,
        window_end=now,
        days=days,
        allocation={
            "replicas": app.replicas,
            "cpu_millicores": app.cpu_millicores,
            "memory_mb": app.memory_mb,
            "persistent": app.persistent,
            "mode": app.mode.value,
        },
        totals=totals,
        series=[
            MetricsPoint(
                period_start=r.period_start,
                period_end=r.period_end,
                cpu_core_hours=r.cpu_core_hours,
                memory_gb_hours=r.memory_gb_hours,
                storage_gb_hours=r.storage_gb_hours,
                network_gb=r.network_gb,
                cost_cents=r.cost_cents,
            )
            for r in records
        ],
    )


@router.get("/{app_id}", response_model=AppOut)
def get_app(app_id: str, principal: CurrentPrincipal, db: Session = Depends(get_db)):
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="應用不存在")
    return app


@router.patch("/{app_id}", response_model=AppOut)
def update_app(
    app_id: str,
    body: AppUpdate,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="應用不存在")
    if (app.run_options or {}).get("stack_id"):
        raise HTTPException(
            status_code=409,
            detail="此應用屬於堆疊「"+str((app.run_options or {}).get("stack_name",""))+"」，請到「我的應用 → 堆疊服務」編輯或刪除",
        )

    # 1.53: PATCH applies the same guards as :preview — HPA blocks manual
    # replica changes and candidate values must fit the tenant quota.
    hpa_enabled = bool((app.run_options or {}).get("autoscaling", {}).get("enabled"))
    if body.autoscaling is not None and body.autoscaling.enabled:
        hpa_enabled = True
    if hpa_enabled and body.replicas is not None and body.replicas != app.replicas:
        raise HTTPException(
            status_code=400,
            detail="HPA 已開啟，不接受手動副本數調整",
        )

    cand_replicas = body.replicas if body.replicas is not None else app.replicas
    cand_cpu = body.cpu_millicores if body.cpu_millicores is not None else app.cpu_millicores
    cand_mem = body.memory_mb if body.memory_mb is not None else app.memory_mb
    others = (
        db.query(App)
        .filter(App.tenant_id == tenant.id, App.deleted_at.is_(None), App.id != app.id)
        .all()
    )
    used_cpu = sum(a.cpu_millicores * a.replicas for a in others) + cand_cpu * cand_replicas
    used_mem = sum(a.memory_mb * a.replicas for a in others) + cand_mem * cand_replicas
    over = []
    if used_cpu > tenant.quota_cpu:
        over.append(f"cpu 超出配額 {used_cpu - tenant.quota_cpu}")
    if used_mem > tenant.quota_memory_mb:
        over.append(f"memory 超出配額 {used_mem - tenant.quota_memory_mb}")
    if over:
        raise HTTPException(status_code=403, detail=f"變更超出配額：{'、'.join(over)}")

    changed_fields = []
    ports_diff = None
    if body.run_options is not None:
        # WORKPKG-PA1: 先驗證 ports（422 附欄位路徑），再寫庫——不部分生效。
        from app.services import port_validation

        old_ro = dict(app.run_options or {})
        old_ports = old_ro.get("ports") or []
        try:
            port_validation.validate_ports(
                body.run_options.ports,
                primary_port=body.run_options.primary_port,
                plan_id=old_ro.get("plan"),
                tenant_plan_id=tenant.plan_id,
            )
        except port_validation.PortValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail={"message": "埠設定无效", "errors": exc.errors},
            ) from exc
        new_ro = body.run_options.model_dump()
        app.run_options = new_ro
        changed_fields.append("run_options")
        if port_validation.ports_differ(old_ports, new_ro.get("ports")):
            changed_fields.append("ports")
            ports_diff = {"before": old_ports, "after": new_ro.get("ports")}
    if body.replicas is not None:
        app.replicas = body.replicas
        changed_fields.append("replicas")
    if body.cpu_millicores is not None:
        app.cpu_millicores = body.cpu_millicores
        changed_fields.append("cpu_millicores")
    if body.memory_mb is not None:
        app.memory_mb = body.memory_mb
        changed_fields.append("memory_mb")
    if body.autoscaling is not None:
        # 1.53: HPA settings live in run_options["autoscaling"]（與
        # preview／reconciler 讀取的shape一致）。
        # 工作包 ML：改為 merge 語義——只覆蓋 client 實際送出的欄位，
        # 避免前端未帶 target_utilization 的 PATCH 把既有值洗掉；
        # enabled=True 且仍無 target_utilization 時補預設值 70。
        run_options = dict(app.run_options or {})
        existing_auto = run_options.get("autoscaling")
        existing_auto = dict(existing_auto) if isinstance(existing_auto, dict) else {}
        incoming = body.autoscaling.model_dump(exclude_none=True)
        merged = {**existing_auto, **incoming}
        if merged.get("enabled") and merged.get("target_utilization") is None:
            merged["target_utilization"] = DEFAULT_TARGET_UTILIZATION
        run_options["autoscaling"] = merged
        app.run_options = run_options
        changed_fields.append("autoscaling")
    if body.rebalance:
        changed_fields.append("rebalance")

    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="app.update",
            target=app.id,
            detail={
                "fields": changed_fields,
                "rebalance": bool(body.rebalance),
                # WORKPKG-PA1: ports 有變動時記錄新舊差異（同一筆 AuditLog，不新增筆數）
                **({"ports": ports_diff} if ports_diff else {}),
            },
        )
    )
    db.commit()
    db.refresh(app)
    bus.publish(
        Event(
            type="app.updated",
            tenant_id=tenant.id,
            payload={"app_id": app.id, "name": app.name},
        )
    )
    # 1.38／PL1: sync to Argo CD (best-effort; failure only logged, CRUD stands).
    # PL1: 與 create 同闸門——未 mirror 就不送 update（AppUpdate 無 image 欄位，
    # image 只能由 job mirror 後寫回；送出去只会被 VAP 拒）。
    if _sync_to_argo_allowed(app):
        app_reconciler.sync_app(db, app, "update")
    return app


@router.delete("/{app_id}", status_code=204)
def delete_app(app_id: str, principal: CurrentPrincipal, db: Session = Depends(get_db)):
    tenant = _get_tenant_for(principal, db)
    app = db.query(App).filter(App.id == app_id, App.tenant_id == tenant.id).one_or_none()
    if app is None or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail="應用不存在")
    if (app.run_options or {}).get("stack_id"):
        raise HTTPException(
            status_code=409,
            detail="此應用屬於堆疊「"+str((app.run_options or {}).get("stack_name",""))+"」，請到「我的應用 → 堆疊服務」編輯或刪除",
        )

    from datetime import datetime, timezone

    app.deleted_at = datetime.now(timezone.utc)
    sub = (
        db.query(sub_svc.Subdomain)
        .filter(sub_svc.Subdomain.app_id == app.id)
        .one_or_none()
    )
    if sub is not None:
        sub_svc.release_subdomain(db, sub)

    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="app.delete",
            target=app.id,
        )
    )
    db.commit()
    # 1.38: sync to Argo CD (best-effort; failure only logged, CRUD stands)
    app_reconciler.sync_app(db, app, "delete")

    # PO1: 用户删 app → 强制清除该应用的全部 pod（含卡 Terminating 的残留）。
    # best-effort：sync_app 已保证 Argo Application 删除；此处补一刀
    # ``kubectl delete pod --force --grace-period=0``，确保 pod 不留残留。
    # 失败不中断删除回应（204 已定），改写 audit 记录原因。
    ops = k8s_app_ops.get_app_ops()
    try:
        from app.services.k8s_exec_real import resolve_namespace

        namespace = resolve_namespace(app)
        result = ops.force_delete_app_pods(app, namespace)
        pods = result.get("deleted") or []
        db.add(
            AuditLog(
                tenant_id=tenant.id,
                actor=principal.sub,
                action="app.pods_force_cleaned",
                target=app.id,
                detail={"namespace": namespace, "count": len(pods), "pods": pods},
            )
        )
    except Exception as exc:  # noqa: BLE001 — best-effort，任何失敗都只記 audit
        db.add(
            AuditLog(
                tenant_id=tenant.id,
                actor=principal.sub,
                action="app.pods_force_clean_failed",
                target=app.id,
                detail={"error": str(exc)[:500]},
            )
        )
    db.commit()