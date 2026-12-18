"""Stack API (task 1.62).

A stack is a named multi-service definition owned by a tenant:
{"services": [...], "volumes": [...]}. This API manages the record and
conversion; cluster-side deployment is the reconciler's job (1.22/1.57).

Endpoints:
- POST  /v1/stacks:convert            docker-compose JSON -> stack definition
- POST  /v1/stacks                    create
- GET   /v1/stacks                    list
- GET   /v1/stacks/{id}               read
- PATCH /v1/stacks/{id}:update        update (audit-logged)
- POST  /v1/stacks/{id}:diff          diff vs a candidate definition
- GET   /v1/stacks/{id}/compose.yaml  export as docker-compose YAML
- DELETE /v1/stacks/{id}              soft delete; requires
                                      confirm_persistent_volumes=true when
                                      the stack has persistent volumes
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session, object_session

import yaml

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import AppStatus, AuditLog, Stack, StackDeployment, Tenant
from app.schemas import (
    StackCreate,
    StackCreateAccepted,
    StackDeleteOut,
    StackDeploymentOut,
    StackDiffOut,
    StackOut,
    StackUpdate,
)
from app.services import stack_deploy
from app.services.compose_convert import (
    convert_compose_advanced,
    parse_service_volumes,
)

router = APIRouter(prefix="/v1/stacks", tags=["stacks"])
# Separate router so the path is exactly /v1/stacks:convert (the prefixed
# router would produce /v1/stacks/convert).
convert_router = APIRouter(tags=["stacks"])


def _get_tenant_for(principal, db: Session) -> Tenant:
    tenant = (
        db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    )
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


def _get_stack(db: Session, tenant: Tenant, stack_id: str) -> Stack:
    stack = (
        db.query(Stack)
        .filter(
            Stack.id == stack_id,
            Stack.tenant_id == tenant.id,
            Stack.deleted_at.is_(None),
        )
        .one_or_none()
    )
    if stack is None:
        raise HTTPException(status_code=404, detail="堆疊不存在")
    return stack


def _stack_out(stack: Stack, tenant: Tenant) -> StackOut:
    """StackOut＋各服務的公開網址（內部服務不含）。"""
    out = StackOut.model_validate(stack)
    urls: dict[str, str] = {}
    for svc in (stack.definition or {}).get("services", []):
        host = stack_deploy.service_public_host(tenant, stack.name, svc)
        if host and svc.get("name"):
            urls[str(svc["name"])] = host
    out.service_urls = urls
    session = object_session(stack)
    if session is not None and stack.deleted_at is None:
        rows = stack_deploy.stack_owned_apps(session, tenant.id, stack.id)
        if not rows and stack.status in ("running", "error"):
            # 舊堆疊（應用列功能上線前部署）：第一次讀取時補建應用列。
            try:
                stack_deploy.sync_service_apps(
                    session,
                    tenant,
                    stack,
                    AppStatus.RUNNING if stack.status == "running" else AppStatus.ERROR,
                )
                rows = stack_deploy.stack_owned_apps(session, tenant.id, stack.id)
            except Exception:  # noqa: BLE001 - 補建失敗不影響堆疊讀取
                session.rollback()
                rows = []
        out.service_app_ids = {
            str((r.run_options or {}).get("stack_service")): r.id for r in rows
        }
    return out


def _validate_services(services: list) -> None:
    names = [s["name"] for s in services]
    if len(names) != len(set(names)):
        raise HTTPException(status_code=400, detail="服務名稱不可重複")
    for svc in services:
        for dep in svc.get("depends_on", []) or []:
            if dep not in names:
                raise HTTPException(
                    status_code=400,
                    detail=f"depends_on 指向不存在的服務：{dep}",
                )


# ---------- convert (1.62) ----------
@convert_router.post("/v1/stacks:convert")
def convert_compose(
    body: dict,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """Convert a docker-compose style JSON body into a stack definition.

    Input: {"services": {"web": {"image": ..., "environment": {...}, ...}},
            "volumes": {"data": {...}}}
    Output: {"services": [...], "volumes": [...]}
    """
    _get_tenant_for(principal, db)
    compose_services = body.get("services") or {}
    if not isinstance(compose_services, dict) or not compose_services:
        raise HTTPException(status_code=400, detail="compose 缺少 services")

    services = []
    for name, spec in compose_services.items():
        spec = spec or {}
        env = spec.get("environment") or {}
        if isinstance(env, list):
            env = dict(item.split("=", 1) for item in env if "=" in item)
        services.append(
            {
                "name": name,
                "image": spec.get("image", ""),
                "replicas": int(spec.get("deploy", {}).get("replicas", 1) or 1)
                if isinstance(spec.get("deploy"), dict)
                else int(spec.get("scale", 1) or 1),
                # WORKPKG-QD1：預設預留 250m→100m（與 convert-advanced 一致）。
                "cpu_millicores": 100,
                "memory_mb": 256,
                "command": spec.get("command") or None,
                "env": {str(k): str(v) for k, v in env.items()},
                "depends_on": spec.get("depends_on") or [],
                # WORKPKG-PR5：服务层 volumes 挂载（named→persistent／host
                # path、anonymous→emptyDir），与 convert-advanced 一致。
                "volumes": parse_service_volumes(name, spec, body.get("volumes"))[0],
            }
        )
    volumes = []
    for vname in (body.get("volumes") or {}):
        volumes.append({"name": vname, "size_mb": 1024, "persistent": True})

    definition = {"services": services, "volumes": volumes}
    _validate_services(services)
    return definition


# ---------- CRUD ----------
@router.post("", response_model=StackCreateAccepted, status_code=202)
def create_stack(
    body: StackCreate,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """建立堆疊並啟動真部署（WORKPKG-BZ7：202 非同步）。

    兩種輸入：``services``（商店式）或 ``compose``（docker-compose JSON，
    走 ``compose_convert.convert_compose_advanced`` 轉換；build: 等受阻
    欄位→400）。寫 ``Stack(status=pending)``＋``StackDeployment(status=pending)``
    後回 202＋``deployment_id``；背景 worker 走與商店 app 同一條部署路
    （``stack_deploy.enqueue_deployment``），狀態推進到 running／error。
    """
    tenant = _get_tenant_for(principal, db)
    if body.compose is not None:
        try:
            converted = convert_compose_advanced(body.compose)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        services = converted["definition"]["services"]
        volumes = converted["definition"]["volumes"]
        source = "compose"
    else:
        services = [s.model_dump() for s in body.services]
        volumes = [v.model_dump() for v in body.volumes]
        source = "services"
    if not services:
        raise HTTPException(
            status_code=400,
            detail="至少需要一個服務（services 或 compose）",
        )
    _validate_services(services)

    stack = Stack(
        tenant_id=tenant.id,
        name=body.name,
        definition={"services": services, "volumes": volumes},
        status="pending",
    )
    db.add(stack)
    db.flush()  # 取 stack.id 給 StackDeployment
    deployment = StackDeployment(
        tenant_id=tenant.id, stack_id=stack.id, status="pending"
    )
    db.add(deployment)
    db.flush()  # 取 deployment.id（audit 用）
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="stack.create",
            target=stack.name,
            detail={
                "services": len(services),
                "source": source,
                "deployment_id": deployment.id,
            },
        )
    )
    db.commit()
    db.refresh(stack)
    stack_deploy.enqueue_deployment(deployment.id)
    return {
        **StackOut.model_validate(stack).model_dump(mode="json"),
        "deployment_id": deployment.id,
    }


@router.get("", response_model=list[StackOut])
def list_stacks(
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    stacks = (
        db.query(Stack)
        .filter(Stack.tenant_id == tenant.id, Stack.deleted_at.is_(None))
        .order_by(Stack.created_at)
        .all()
    )
    return [_stack_out(s, tenant) for s in stacks]


@router.get("/{stack_id}", response_model=StackOut)
def get_stack(
    stack_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    return _stack_out(_get_stack(db, tenant, stack_id), tenant)


# ---------- deploy（WORKPKG-BZ7：202 非同步重部署） ----------
@router.post("/{stack_id}:deploy", response_model=StackCreateAccepted, status_code=202)
def deploy_stack_endpoint(
    stack_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """重新部署既有堆疊（與建立相同的 202＋task id 非同步契約）。"""
    tenant = _get_tenant_for(principal, db)
    stack = _get_stack(db, tenant, stack_id)
    stack.status = "pending"
    deployment = StackDeployment(
        tenant_id=tenant.id, stack_id=stack.id, status="pending"
    )
    db.add(deployment)
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="stack.deploy",
            target=stack.id,
            detail={},
        )
    )
    db.commit()
    db.refresh(stack)
    db.refresh(deployment)
    stack_deploy.enqueue_deployment(deployment.id)
    return {
        **StackOut.model_validate(stack).model_dump(mode="json"),
        "deployment_id": deployment.id,
    }


@router.get("/{stack_id}/deployments", response_model=list[StackDeploymentOut])
def list_stack_deployments(
    stack_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """部署任務歷史（新到舊）：前端輪詢的任務實體。"""
    tenant = _get_tenant_for(principal, db)
    stack = _get_stack(db, tenant, stack_id)
    return (
        db.query(StackDeployment)
        .filter(StackDeployment.stack_id == stack.id)
        .order_by(StackDeployment.created_at.desc())
        .all()
    )


# ---------- update ----------
@router.patch("/{stack_id}:update", response_model=StackOut)
def update_stack(
    stack_id: str,
    body: StackUpdate,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    stack = _get_stack(db, tenant, stack_id)

    current = stack.definition or {}
    cur_services = {s["name"]: s for s in current.get("services", [])}
    cur_volumes = {v["name"]: v for v in current.get("volumes", [])}

    added: list[str] = []
    removed: list[str] = []
    changed: list[str] = []
    unchanged: list[str] = []
    if body.services is not None:
        services = [s.model_dump() for s in body.services]
        _validate_services(services)
        new_services = {s["name"]: s for s in services}
        # 1.62: only services whose definition actually changed are
        # re-synced; unchanged entries keep their existing record.
        added = sorted(set(new_services) - set(cur_services))
        removed = sorted(set(cur_services) - set(new_services))
        for name in sorted(set(cur_services) & set(new_services)):
            (changed if cur_services[name] != new_services[name] else unchanged).append(name)
        stack.definition = {**stack.definition, "services": services}

    # 被拿掉的服務：移除叢集端 Application，否則它會繼續在叢集裡跑。
    apps_deleted, app_delete_error = stack_deploy.delete_service_applications(
        tenant, stack.name, removed
    )

    retained_volumes: list[str] = []
    if body.volumes is not None:
        volumes = [v.model_dump() for v in body.volumes]
        new_volume_names = {v["name"] for v in volumes}
        # 1.62: named volume data is retained — persistent volumes dropped
        # from the definition are recorded here, never purged by an update.
        retained_volumes = sorted(
            n for n in set(cur_volumes) - new_volume_names if cur_volumes[n].get("persistent")
        )
        stack.definition = {
            **stack.definition,
            "volumes": volumes,
            "retained_volumes": sorted(
                set(stack.definition.get("retained_volumes", [])) | set(retained_volumes)
            ),
        }

    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="stack.update",
            target=stack.id,
            detail={
                "added": added,
                "removed": removed,
                "changed": changed,
                "unchanged": unchanged,
                "retained_volumes": retained_volumes,
                "applications_deleted": apps_deleted,
                "application_delete_error": app_delete_error,
            },
        )
    )
    db.commit()
    db.refresh(stack)
    if body.services is not None and stack_deploy.stack_owned_apps(
        db, tenant.id, stack.id
    ):
        stack_deploy.sync_service_apps(db, tenant, stack)
    return _stack_out(stack, tenant)


# ---------- diff ----------
@router.post("/{stack_id}:diff", response_model=StackDiffOut)
def diff_stack(
    stack_id: str,
    body: StackUpdate,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    stack = _get_stack(db, tenant, stack_id)

    current = stack.definition or {}
    cur_services = {s["name"]: s for s in current.get("services", [])}
    new_services = (
        {s.name: s.model_dump() for s in body.services}
        if body.services is not None
        else cur_services
    )
    cur_volumes = {v["name"] for v in current.get("volumes", [])}
    new_volumes = (
        {v.name for v in body.volumes} if body.volumes is not None else cur_volumes
    )

    added = sorted(set(new_services) - set(cur_services))
    removed = sorted(set(cur_services) - set(new_services))
    changed = []
    for name in sorted(set(cur_services) & set(new_services)):
        if cur_services[name] != new_services[name]:
            changed.append(
                {
                    "name": name,
                    "before": cur_services[name],
                    "after": new_services[name],
                }
            )
    diff = StackDiffOut(
        stack_id=stack.id,
        added=added,
        removed=removed,
        changed=changed,
        volume_added=sorted(new_volumes - cur_volumes),
        volume_removed=sorted(cur_volumes - new_volumes),
    )
    # 工作包 NZ（1.62 DoD「所有操作寫入 audit_logs」）：diff 也是操作之一。
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="stack.diff",
            target=stack.id,
            detail={
                "added": added,
                "removed": removed,
                "changed_names": [c["name"] for c in changed],
            },
        )
    )
    db.commit()
    return diff


# ---------- compose export ----------
@router.get("/{stack_id}/compose.yaml", response_class=PlainTextResponse)
def export_compose(
    stack_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    stack = _get_stack(db, tenant, stack_id)

    services = {}
    for svc in (stack.definition or {}).get("services", []):
        entry: dict = {"image": svc.get("image", "")}
        if svc.get("command"):
            entry["command"] = svc["command"]
        if svc.get("env"):
            entry["environment"] = svc["env"]
        if svc.get("depends_on"):
            entry["depends_on"] = svc["depends_on"]
        # WORKPKG-PR5：导出 volumes 挂载（source:path[:ro]；anonymous→path），
        # compose.yaml round-trip 不丢挂载。
        if svc.get("volumes"):
            mounts: list[str] = []
            for v in svc["volumes"]:
                if not isinstance(v, dict):
                    continue
                src = str(v.get("source") or "")
                mount = f"{src}:{v.get('path')}" if src else str(v.get("path") or "")
                if v.get("read_only"):
                    mount += ":ro"
                mounts.append(mount)
            if mounts:
                entry["volumes"] = mounts
        if svc.get("replicas", 1) > 1:
            entry["deploy"] = {"replicas": svc["replicas"]}
        services[svc["name"]] = entry

    volumes = {
        v["name"]: None for v in (stack.definition or {}).get("volumes", [])
    }
    doc = {"services": services}
    if volumes:
        doc["volumes"] = volumes
    # 工作包 NZ（1.62 DoD「所有操作寫入 audit_logs」）：匯出 compose 也是操作之一。
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="stack.export",
            target=stack.id,
            detail={"services": sorted(services), "volumes": sorted(volumes)},
        )
    )
    db.commit()
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


# ---------- delete ----------
@router.delete("/{stack_id}", response_model=StackDeleteOut)
def delete_stack(
    stack_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
    confirm_persistent_volumes: bool = Query(default=False),
):
    tenant = _get_tenant_for(principal, db)
    stack = _get_stack(db, tenant, stack_id)

    persistent = [
        v["name"]
        for v in (stack.definition or {}).get("volumes", [])
        if v.get("persistent")
    ]
    if persistent and not confirm_persistent_volumes:
        raise HTTPException(
            status_code=409,
            detail="此堆疊含持久卷，必須以 confirm_persistent_volumes=true 確認刪除",
        )

    from datetime import datetime, timezone

    # WORKPKG-BZ7：best-effort 移除叢集端 Application（與部署同名慣例）；
    # 失敗不阻斷軟刪除，錯誤記錄在 audit。
    apps_deleted, app_delete_error = stack_deploy.delete_stack_applications(tenant, stack)
    # 取消非終態部署任務（worker 不會再pickup：status 已非 pending）。
    cancelled = (
        db.query(StackDeployment)
        .filter(
            StackDeployment.stack_id == stack.id,
            StackDeployment.status.in_(("pending", "deploying")),
        )
        .all()
    )
    for row in cancelled:
        row.status = "failed"
        row.error = "Stack 已刪除"
        row.finished_at = datetime.now(timezone.utc)

    stack.deleted_at = datetime.now(timezone.utc)
    stack.status = "deleted"
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="stack.delete",
            target=stack.id,
            detail={
                "persistent_volumes": persistent,
                "apps_deleted": apps_deleted,
                "app_delete_error": app_delete_error,
                "deployments_cancelled": len(cancelled),
            },
        )
    )
    db.commit()
    stack_deploy.soft_delete_stack_apps(db, tenant, stack)
    return StackDeleteOut(
        stack_id=stack.id, deleted=True, persistent_volumes=persistent
    )