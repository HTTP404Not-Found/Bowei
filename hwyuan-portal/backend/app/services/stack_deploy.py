"""WORKPKG-BZ7：compose／stacks 真叢集部署（非同步 202）。

根因背景（見 docs/WORKPKG-BZ7.md）：舊 ``POST /v1/stacks`` 只寫一筆 Stack
記錄進 DB（status="active"），沒有任何叢集端部署；``direct`` 模式則在 API
請求裡同步等 rollout 最久 90 秒。

本服務把 stacks 接到與商店 app 同一條部署路（``app_reconciler.
get_argocd_client()``：memory／kubectl／direct，依 ``ARGOCD_BACKEND``）：

1. ``POST /v1/stacks``（或 ``:deploy``）→ 寫 ``Stack(status=pending)``＋
   ``StackDeployment(status=pending)`` → 回 202＋``deployment_id``（task id）。
2. ``enqueue_deployment`` 在背景執行緒跑 ``deploy_stack``：每個服務走
   ``image_mirror.ensure_ecr_image_for``（ECR digest 准入合規）→ 組
   ``AppSpec``（命名慣例同商店：``<tenant>--<stack>-<service>``）→
   ``client.apply`` → 輪詢 health → ``Stack.status=running``／``error``、
   ``StackDeployment.status=succeeded``／``failed``。
3. ``GET /v1/stacks/{id}/deployments`` 供前端輪詢任務明細。

Application 命名沿用商店慣例 ``<tenant_username>--<stack>-<service>``
（``KubectlArgoCDClient.destination_namespace`` 由 ``--`` 前段解析出
``t-<username>``，與租戶 ns 一致）。啟動時 ``recover_pending_deployments``
把非終態任務重新入列（apply 冪等，重跑收斂到相同狀態）。

已知限制（chart 現狀，非本包缺陷）：``_helm_parameters`` 只映射
ports／resources／mode／os／replicas 等。WORKPKG-QE3（2026-12-18）：
``build_spec`` 已把 definition 服务的 ``env``（dict）与 ``command``
（list／string→argv）放进 ``run_options``——``_helm_parameters`` 的
``env[i].name/value``／``command[i]`` 映射＋chart schema／模板本就支援，
此前是 build_spec 不传导致 db 服务 env 全丢（MARIADB_ROOT_PASSWORD
缺失→CrashLoopBackOff）。

WORKPKG-PR5（2026-12-18，USER-JOURNEY-4 P1-2）：compose 服務層 ``volumes``
挂载已接通——``chart_volumes`` 把 definition 的 mounts 轉為 chart
``volumes[]``（named volume→``persistent``：StatefulSet＋PVC
volumeClaimTemplates；host path／anonymous→``emptyDir``），
``_helm_parameters`` 以 ``volumes[i].*`` 陣列語法送進 chart；不支援類型
（tmpfs 等）在轉換層（``compose_convert.parse_service_volumes``）已明確
標注＋丢棄，不再靜默。
"""
from __future__ import annotations

import logging
import os
import re
import shlex
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import App, AppStatus, AuditLog, Stack, StackDeployment, Tenant
from app.services import image_mirror
from app.services.app_reconciler import AppSpec, get_argocd_client
from app.services.image_mirror import SCHEDULER_OPERATOR

logger = logging.getLogger(__name__)

# 背景部署執行緒池：stack 部署含映像鏡像（buildkit，最久 10 分／映像）＋
# health 輪詢，用小執行緒池Serialization，避免一次 compose 打爆記憶體／buildkit。
_workers = int(os.environ.get("STACK_DEPLOY_WORKERS", "2"))
_ready_timeout_s = float(os.environ.get("STACK_DEPLOY_READY_TIMEOUT_S", "240"))
_poll_interval_s = float(os.environ.get("STACK_DEPLOY_POLL_INTERVAL_S", "5"))

_executor: ThreadPoolExecutor | None = None


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(
            max_workers=_workers, thread_name_prefix="stack-deploy"
        )
    return _executor


def _session_factory() -> Session:
    from app.db import SessionLocal

    return SessionLocal()


def sanitize_dns_label(value: str) -> str:
    """compose 服務／stack 名 → DNS label 片段（小寫、``[^a-z0-9-]``→``-``）。"""
    return re.sub(r"[^a-z0-9-]+", "-", (value or "").lower()).strip("-")


def service_app_name(tenant: Tenant, stack_name: str, service_name: str) -> str:
    """部署單元命名：``<tenant_username>--<stack>-<service>``（商店 ``application_name`` 同慣例）。"""
    stack = sanitize_dns_label(stack_name) or "stack"
    svc = sanitize_dns_label(service_name) or "svc"
    return f"{tenant.username}--{stack}-{svc}"


def service_app_row_name(stack_name: str, service_name: str) -> str:
    """堆疊服務對應的 App 列名（去掉 ``<username>--`` 前綴後的部署名，≤63）。"""
    stack = sanitize_dns_label(stack_name) or "stack"
    svc = sanitize_dns_label(service_name) or "svc"
    return f"{stack}-{svc}"[:63].strip("-")


def stack_owned_apps(db: Session, tenant_id: str, stack_id: str) -> list[App]:
    """屬於此堆疊的 App 列（run_options.stack_id 標記；未軟刪除）。"""
    rows = (
        db.query(App)
        .filter(App.tenant_id == tenant_id, App.deleted_at.is_(None))
        .all()
    )
    return [a for a in rows if (a.run_options or {}).get("stack_id") == stack_id]


def sync_service_apps(
    db: Session,
    tenant: Tenant,
    stack: Stack,
    status: AppStatus | None = None,
) -> dict[str, str]:
    """讓堆疊的每個服務在 ``apps`` 表有對應列（"堆疊服務也是應用"）。

    有了 App 列，應用詳情頁／終端／日誌／事件／指標等端點可直接沿用。
    列以 ``run_options.stack_id`` 標記；已不在 definition 的服務其列軟刪除。
    回傳 ``{服務名: app_id}``。
    """
    existing = {
        (a.run_options or {}).get("stack_service"): a
        for a in stack_owned_apps(db, tenant.id, stack.id)
    }
    wanted: dict[str, str] = {}
    now = datetime.now(timezone.utc)
    for svc in (stack.definition or {}).get("services", []):
        sname = str(svc.get("name") or "")
        if not sname:
            continue
        ports = [int(p) for p in (svc.get("container_ports") or []) if str(p).isdigit()]
        opts: dict = {
            "ports": ports,
            "stack_id": stack.id,
            "stack_name": stack.name,
            "stack_service": sname,
        }
        env = svc.get("env")
        if isinstance(env, dict) and env:
            opts["env"] = {str(k): "" if v is None else str(v) for k, v in env.items()}
        host = service_public_host(tenant, stack.name, svc)
        if host and public_port(svc) is not None:
            opts["primary_port"] = public_port(svc)
        else:
            host = ""
        vols = chart_volumes(svc)
        row = existing.pop(sname, None)
        fields = dict(
            image=str(svc.get("image") or "")[:512],
            run_options=opts,
            replicas=int(svc.get("replicas") or 1),
            cpu_millicores=int(svc.get("cpu_millicores") or 100),
            memory_mb=int(svc.get("memory_mb") or 256),
            persistent=any(v["type"] == "persistent" for v in vols),
            subdomain=host or None,
        )
        if row is None:
            row = App(
                tenant_id=tenant.id,
                name=service_app_row_name(stack.name, sname),
                status=status or AppStatus.CREATING,
                **fields,
            )
            db.add(row)
            db.flush()
        else:
            for k, v in fields.items():
                setattr(row, k, v)
            if status is not None:
                row.status = status
        wanted[sname] = row.id
    for stale in existing.values():
        stale.deleted_at = now
    db.commit()
    return wanted


def soft_delete_stack_apps(db: Session, tenant: Tenant, stack: Stack) -> int:
    """堆疊刪除時，連同它的服務應用列一起軟刪除。"""
    now = datetime.now(timezone.utc)
    rows = stack_owned_apps(db, tenant.id, stack.id)
    for row in rows:
        row.deleted_at = now
    db.commit()
    return len(rows)


def is_stack_owned(app: App) -> bool:
    return bool((app.run_options or {}).get("stack_id"))


#: 資料庫／快取／訊息佇列等常見內部埠：不對外開放公開網址。
PRIVATE_PORTS = frozenset(
    {22, 1433, 3306, 5432, 5672, 6379, 9042, 9200, 11211, 15672, 27017}
)


def _int_ports(svc: dict) -> list[int]:
    out: list[int] = []
    for p in svc.get("container_ports") or []:
        try:
            out.append(int(p))
        except (TypeError, ValueError):
            continue
    return out


def public_port(svc: dict) -> int | None:
    """服務的對外 HTTP 埠：第一個不是資料庫／SSH 類內部埠的容器埠；沒有則 None。"""
    for p in _int_ports(svc):
        if p not in PRIVATE_PORTS:
            return p
    return None


def service_public_host(tenant: Tenant, stack_name: str, svc: dict) -> str:
    """服務的公開網址主機名：``<服務>-<堆疊>-<帳號>.<平台網域>``；內部服務回空字串。"""
    if public_port(svc) is None:
        return ""
    from app.config import settings

    label = "-".join(
        part
        for part in (
            sanitize_dns_label(str(svc.get("name") or "")),
            sanitize_dns_label(stack_name),
            sanitize_dns_label(tenant.username),
        )
        if part
    )[:63].strip("-")
    return f"{label}.{settings.subdomain_base_domain}" if label else ""


def _chart_size(size_mb: object) -> str:
    """size_mb → chart ``volumes[].size`` 字串（1024→``1Gi``，其余 ``<n>Mi``）。"""
    try:
        size_mb = int(size_mb)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        size_mb = 1024
    if size_mb >= 1024 and size_mb % 1024 == 0:
        return f"{size_mb // 1024}Gi"
    return f"{max(size_mb, 1)}Mi"


def chart_volumes(svc: dict) -> list[dict]:
    """WORKPKG-PR5：definition 服務 volumes → chart ``volumes[]`` 條目。

    chart（generic-app）schema：``{path, type(emptyDir|persistent), name?,
    size?, storageClass?, readOnly?}``（``additionalProperties: false``）。
    ``persistent`` → StatefulSet＋volumeClaimTemplates（PVC）；``emptyDir``
    → 暫時性空目錄挂载。卷名經 DNS label 消毒並去重（chart 直接以 ``name``
    作為 PVC／volume 名，必須合法）。
    """
    out: list[dict] = []
    used: set[str] = set()
    for v in svc.get("volumes") or []:
        if not isinstance(v, dict):
            continue
        path = str(v.get("path") or "")
        if not path.startswith("/"):
            continue  # schemas 已挡无效路径；防御性跳過
        vtype = "persistent" if v.get("type") == "persistent" else "emptyDir"
        entry: dict = {"path": path, "type": vtype}
        vname = sanitize_dns_label(str(v.get("name") or ""))
        if vname:
            base, n = vname, 2
            while vname in used:
                vname = f"{base}-{n}"
                n += 1
            used.add(vname)
            entry["name"] = vname
        if vtype == "persistent":
            entry["size"] = _chart_size(v.get("size_mb"))
        if v.get("read_only"):
            entry["readOnly"] = True
        out.append(entry)
    return out


def build_spec(tenant: Tenant, stack: Stack, svc: dict, image: str) -> AppSpec:
    """stack service 定義 → AppSpec（values 結構與 ``app_reconciler.spec_for`` 一致）。"""
    ports: list[int] = []
    for p in svc.get("container_ports") or []:
        try:
            ports.append(int(p))
        except (TypeError, ValueError):
            continue
    name = service_app_name(tenant, stack.name, str(svc.get("name") or ""))
    # WORKPKG-PR5：compose volumes 挂载進 values（chart 渲染 PVC／emptyDir）。
    vols = chart_volumes(svc)
    # WORKPKG-QE3：service ``env``（dict）與 ``command`` 進 ``run_options``——
    # ``_helm_parameters`` 已支援 ``run_options.env``（dict→``env[i].name/value``）
    # 與 ``run_options.command``（list→``command[i]``），chart schema 亦有 env／
    # command 欄位；舊 build_spec 不傳 → db 等服務 env 全丢（MARIADB_ROOT_PASSWORD
    # 缺失 → CrashLoopBackOff）。env 值一律轉字串（chart schema 收 string）。
    run_options: dict = {"ports": ports}
    # 有對外 HTTP 埠的服務拿公開網址；資料庫等內部服務維持僅叢集內可連。
    host = service_public_host(tenant, stack.name, svc)
    web_port = public_port(svc)
    if host and web_port is not None:
        run_options["primary_port"] = web_port
    env = svc.get("env")
    if isinstance(env, dict) and env:
        run_options["env"] = {str(k): "" if v is None else str(v) for k, v in env.items()}
    command = svc.get("command")
    if isinstance(command, list) and command:
        run_options["command"] = [str(c) for c in command]
    elif isinstance(command, str) and command.strip():
        # compose command 可以是字串（shell 形式）——拆成 argv list 送 chart
        # （chart schema ``command`` 為字串 array）。
        argv = shlex.split(command)
        if argv:
            run_options["command"] = argv
    return AppSpec(
        name=name,
        image=image,
        replicas=int(svc.get("replicas") or 1),
        values={
            "os": "linux",
            "mode": "service",
            "run_options": run_options,
            # WORKPKG-QD1：stack 服務預設預留 250m→100m（definition 未填時）。
            "cpu_millicores": int(svc.get("cpu_millicores") or 100),
            "memory_mb": int(svc.get("memory_mb") or 256),
            "volumes": vols,
            "persistent": any(v["type"] == "persistent" for v in vols),
            "namespace": tenant.namespace,
            "app_id": f"stack:{stack.id}:{svc.get('name')}",
            "subdomain": host or None,
        },
    )


def wait_for_applications(
    client,
    names: list[str],
    *,
    timeout_s: float | None = None,
    interval_s: float | None = None,
    sleep=time.sleep,
    monotonic=time.monotonic,
) -> tuple[bool, str]:
    """輪詢直到全部 Application ``Healthy``（Degraded 或逾時 → fail-loud）。

    ``sleep``／``monotonic`` 可注入（離線測試）。回 ``(ok, error_message)``。
    """
    timeout = float(timeout_s if timeout_s is not None else _ready_timeout_s)
    interval = float(interval_s if interval_s is not None else _poll_interval_s)
    if not names:
        return True, ""
    deadline = monotonic() + timeout
    while True:
        by_name = {a.name: a for a in client.list_applications()}
        missing = [n for n in names if n not in by_name]
        degraded = [
            by_name[n]
            for n in names
            if n in by_name and by_name[n].health_status == "Degraded"
        ]
        if degraded:
            return False, "; ".join(
                f"{a.name}: {a.error or 'Degraded'}" for a in degraded
            )[:500]
        if not missing and all(by_name[n].health_status == "Healthy" for n in names):
            return True, ""
        if monotonic() >= deadline:
            detail = (
                f"missing={missing}"
                if missing
                else "health 未達 Healthy："
                + ", ".join(f"{n}={by_name[n].health_status}" for n in names)
            )
            return False, f"部署健康等待逾時（{timeout:g}s）：{detail}"[:500]
        sleep(interval)


_ENV_REF = re.compile(r"\$\{[^}]*\}")


def unresolved_env_refs(services: list[dict]) -> list[str]:
    """回傳 env 值中殘留的 ``${VAR}`` 參照（``服務.KEY=值``）。

    compose 的 ``${VAR}`` 不會在部署端展開；值原樣送進 ArgoCD helm 參數時，
    ArgoCD 會把未定義的 ``${VAR}`` 展成空字串（實測：my-stack-db 的
    ``MARIADB_ROOT_PASSWORD=${DB_PASSWORD}`` 變成 ``""`` → MariaDB 拒絕啟動、
    CrashLoopBackOff 且部署逾時）。因此部署前先 fail-loud。
    """
    found: list[str] = []
    for svc in services:
        env = svc.get("env")
        if not isinstance(env, dict):
            continue
        for key, val in env.items():
            if isinstance(val, str) and _ENV_REF.search(val):
                found.append(f"{svc.get('name')}.{key}={val}")
    return found


def _set_definition_image(stack: Stack, service_name: str, image: str) -> None:
    """把鏡像後的映像引用寫回 stack.definition（export／:diff 可見；需重新赋值）。"""
    definition = dict(stack.definition or {})
    services = [dict(s) for s in definition.get("services", [])]
    for s in services:
        if s.get("name") == service_name:
            s["image"] = image
    definition["services"] = services
    stack.definition = definition


def _fail(
    db: Session,
    stack: Stack,
    deployment: StackDeployment,
    message: str,
    services: list[dict] | None = None,
) -> None:
    deployment.status = "failed"
    deployment.phase = ""
    deployment.error = str(message)[:500]
    deployment.finished_at = datetime.now(timezone.utc)
    if services is not None:
        deployment.services = services
    stack.status = "error"
    db.add(
        AuditLog(
            tenant_id=stack.tenant_id,
            actor=SCHEDULER_OPERATOR,
            action="stack.deploy_failed",
            target=stack.id,
            detail={"deployment_id": deployment.id, "error": str(message)[:500]},
        )
    )
    db.commit()


def deploy_stack(
    db: Session,
    stack: Stack,
    deployment: StackDeployment,
    *,
    client=None,
    runner=None,
    ready_timeout_s: float | None = None,
    poll_interval_s: float | None = None,
) -> None:
    """部署一個 stack 的全部服務（背景 worker 執行；呼叫端見 ``run_deployment``）。

    每個服務：映像合規（ECR 鏡像）→ AppSpec → ``client.apply``（與商店部署
    同一條路）→ 全部 apply 後輪詢 health。任一失敗 → ``Stack.status=error``
    ＋ ``StackDeployment.status=failed``＋audit；全部成功 → ``running``＋``succeeded``。
    """
    client = client or get_argocd_client()
    tenant = db.query(Tenant).filter(Tenant.id == stack.tenant_id).one_or_none()
    if tenant is None:
        _fail(db, stack, deployment, "租戶不存在")
        return
    services = [
        s for s in (stack.definition or {}).get("services", []) if s.get("name")
    ]
    if not services:
        _fail(db, stack, deployment, "stack definition 沒有服務")
        return

    bad_env = unresolved_env_refs(services)
    if bad_env:
        _fail(
            db,
            stack,
            deployment,
            "env 含未解析的 ${VAR}（請改填實際值，勿留 compose 變數）："
            + "; ".join(bad_env),
        )
        return

    deployment.status = "deploying"
    deployment.phase = "prepare"
    stack.status = "pending"
    db.add(
        AuditLog(
            tenant_id=stack.tenant_id,
            actor=SCHEDULER_OPERATOR,
            action="stack.deploy_started",
            target=stack.id,
            detail={
                "deployment_id": deployment.id,
                "services": [str(s.get("name")) for s in services],
            },
        )
    )
    db.commit()

    results: list[dict] = []
    try:
        for svc in services:
            svc_name = str(svc["name"])
            image = str(svc.get("image") or "").strip()
            if not image:
                raise ValueError(f"服務 {svc_name} 缺少 image")
            deployment.phase = f"mirror:{svc_name}"
            db.commit()
            new_image, exposed = image_mirror.ensure_ecr_image_for(
                db,
                stack.tenant_id,
                image,
                audit_target=deployment.id,
                audit_action="stack.image_mirrored",
                runner=runner,
            )
            _set_definition_image(stack, svc_name, new_image)
            ports = list(svc.get("container_ports") or [])
            if not ports:
                # container_ports 缺時用映像 EXPOSE 補（BO1 ports 回填同一規則）
                ports = sorted(
                    {
                        int(part)
                        for part in (str(k).split("/", 1)[0] for k in exposed)
                        if part.isdigit()
                    }
                )
            spec = build_spec(
                tenant, stack, {**svc, "container_ports": ports}, new_image
            )
            deployment.phase = f"apply:{svc_name}"
            db.commit()
            client.apply(spec)
            results.append(
                {
                    "name": svc_name,
                    "image": new_image,
                    "application": spec.name,
                    "ports": ports,
                    "status": "applied",
                    "error": "",
                }
            )
            deployment.services = list(results)
            db.commit()
    except Exception as exc:  # noqa: BLE001 - 任何失敗 → ERROR（fail-loud，不默默猜）
        logger.warning("stack %s deploy failed: %s", stack.id, exc)
        _fail(db, stack, deployment, f"{type(exc).__name__}: {exc}", results)
        return

    deployment.phase = "waiting-health"
    db.commit()
    ok, message = wait_for_applications(
        client,
        [r["application"] for r in results],
        timeout_s=ready_timeout_s,
        interval_s=poll_interval_s,
    )
    if not ok:
        _fail(db, stack, deployment, message, results)
        return

    now = datetime.now(timezone.utc)
    deployment.status = "succeeded"
    deployment.phase = ""
    deployment.error = ""
    deployment.finished_at = now
    deployment.services = list(results)
    stack.status = "running"
    try:
        sync_service_apps(db, tenant, stack, AppStatus.RUNNING)
    except Exception:  # noqa: BLE001 - 應用列同步失敗不影響部署結果
        logger.exception("stack %s sync service apps failed", stack.id)
        db.rollback()
        stack.status = "running"
    db.add(
        AuditLog(
            tenant_id=stack.tenant_id,
            actor=SCHEDULER_OPERATOR,
            action="stack.deploy_succeeded",
            target=stack.id,
            detail={
                "deployment_id": deployment.id,
                "applications": [r["application"] for r in results],
            },
        )
    )
    db.commit()
    logger.info(
        "stack %s deployed: %s", stack.id, [r["application"] for r in results]
    )


def delete_service_applications(
    tenant: Tenant, stack_name: str, service_names: list[str]
) -> tuple[list[str], str]:
    """best-effort 移除已從 stack 拿掉的服務對應的叢集端 Application
    （:update 刪除服務時呼叫；失敗不阻斷更新，錯誤回傳給 audit）。"""
    if not service_names:
        return [], ""
    client = get_argocd_client()
    deleted: list[str] = []
    error = ""
    for svc in service_names:
        name = service_app_name(tenant, stack_name, svc)
        try:
            client.delete(name)
            deleted.append(name)
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"[:300]
    return deleted, error


def delete_stack_applications(tenant: Tenant, stack: Stack) -> tuple[list[str], str]:
    """best-effort 移除叢集端 Application（與部署同名慣例；失敗不阻斷軟刪除）。"""
    client = get_argocd_client()
    deleted: list[str] = []
    error = ""
    try:
        for svc in (stack.definition or {}).get("services", []):
            name = service_app_name(tenant, stack.name, str(svc.get("name") or ""))
            client.delete(name)
            deleted.append(name)
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"[:300]
    return deleted, error


def run_deployment(deployment_id: str) -> None:
    """背景 worker 入口：處理一筆 pending StackDeployment（獨立 Session）。"""
    db = _session_factory()
    try:
        deployment = (
            db.query(StackDeployment)
            .filter(StackDeployment.id == deployment_id)
            .one_or_none()
        )
        if deployment is None or deployment.status != "pending":
            return  # 已處理過／不存在：冪等跳過
        stack = db.query(Stack).filter(Stack.id == deployment.stack_id).one_or_none()
        if stack is None:
            deployment.status = "failed"
            deployment.error = "stack 不存在"
            deployment.finished_at = datetime.now(timezone.utc)
            db.commit()
            return
        deploy_stack(db, stack, deployment)
    except Exception:  # noqa: BLE001 - worker 最後防線：不讓執行緒默默死掉
        logger.exception("stack deployment %s worker error", deployment_id)
        try:
            db.rollback()
            deployment = (
                db.query(StackDeployment)
                .filter(StackDeployment.id == deployment_id)
                .one_or_none()
            )
            if deployment is not None and deployment.status in ("pending", "deploying"):
                stack = (
                    db.query(Stack)
                    .filter(Stack.id == deployment.stack_id)
                    .one_or_none()
                )
                deployment.status = "failed"
                deployment.error = "worker 內部錯誤"
                deployment.finished_at = datetime.now(timezone.utc)
                if stack is not None:
                    stack.status = "error"
                db.commit()
        except Exception:  # noqa: BLE001
            logger.exception("stack deployment %s failure-marking error", deployment_id)
    finally:
        db.close()


def enqueue_deployment(deployment_id: str) -> Future | None:
    """背景執行 ``run_deployment``（202 非同步入口）；回 Future（測試可 join）。"""
    return _get_executor().submit(run_deployment, deployment_id)


def recover_pending_deployments() -> int:
    """啟動時 crash recovery：非終態部署任務重新入列（``deploying`` 先重置 ``pending``）。

    ``client.apply`` 為冪等 upsert，重跑收斂到相同狀態。回重新入列筆數。
    """
    db = _session_factory()
    try:
        rows = (
            db.query(StackDeployment)
            .filter(StackDeployment.status.in_(("pending", "deploying")))
            .all()
        )
        ids: list[str] = []
        for row in rows:
            if row.status == "deploying":
                row.status = "pending"
            ids.append(row.id)
        db.commit()
        for deployment_id in ids:
            enqueue_deployment(deployment_id)
        return len(ids)
    finally:
        db.close()
