"""WORKPKG-PR6：自訂網域路由同步＋孤兒清理排程器。

兩個工作（皆受 ``DOMAIN_SYNC_ENABLED`` 開關控制，預設關——維持離線骨架
行為，測試不打 kubectl）：

1. **路由同步**（P1-4）：``CustomDomain`` 為 ``active`` 後，在租戶 ns apply
   ``cert-manager Certificate``＋Traefik ``IngressRoute``（Host(domain) →
   ``<username>--<app>`` Service），見 ``app.services.domain_routing``。
2. **孤兒清理**（P1-5）：app 已刪除／不存在的綁定列直接移除（釋放配額、
   解除網域封鎖），並 best-effort 清掉集群路由。

排程器範式與 ``app.jobs.app_deploy_sync`` 相同（``--once``／``--loop``、
``DOMAIN_SYNC_INTERVAL_SECONDS``、errors 摘要上限 20 筆）。applier／deleter
皆可注入（``set_route_applier``／``set_route_deleter``），測試不打網路。
"""
from __future__ import annotations

import argparse
import logging
import os
import threading
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import App, AuditLog, CustomDomain, DomainStatus, Tenant
from app.services import domain_routing

logger = logging.getLogger(__name__)

SCHEDULER_OPERATOR = "system"
DEFAULT_INTERVAL_SECONDS = 30
MAX_ERRORS_KEPT = 20

# 可注入執行器：applier(manifests)、deleter(domain, namespace)
_route_applier: Optional[Callable[[list], None]] = None
_route_deleter: Optional[Callable[[str, str], None]] = None


def set_route_applier(fn: Optional[Callable[[list], None]]) -> None:
    """注入路由套用器（測試用假物件；None 還原 kubectl 預設）。"""
    global _route_applier
    _route_applier = fn


def set_route_deleter(fn: Optional[Callable[[str, str], None]]) -> None:
    """注入路由清理器（測試用假物件；None 還原 kubectl 預設）。"""
    global _route_deleter
    _route_deleter = fn


def routes_enabled() -> bool:
    """DOMAIN_SYNC_ENABLED 開關（值 1/true/yes/on；預設關）。"""
    flag = os.environ.get("DOMAIN_SYNC_ENABLED", "").strip().lower()
    return flag in ("1", "true", "yes", "on")


def _applier() -> Callable[[list], None]:
    return _route_applier or domain_routing.apply_manifests


def _deleter() -> Callable[[str, str], None]:
    if _route_deleter:
        return _route_deleter

    def _default(domain: str, namespace: str) -> None:
        domain_routing.delete_manifests(domain_routing.build_delete_manifests(domain, namespace))

    return _default


def _service_name(tenant: Tenant, app: App) -> str:
    """Service 命名與 ArgoCD chart／direct_deploy 一致：``<username>--<app>``。"""
    return f"{tenant.username}--{app.name}"


def _note(summary: dict, msg: str) -> None:
    errors = summary.setdefault("errors", [])
    errors.append(msg)
    if len(errors) > MAX_ERRORS_KEPT:
        del errors[: len(errors) - MAX_ERRORS_KEPT]


def ensure_domain_route(db: Session, row: CustomDomain) -> bool:
    """同步單一 active 網域的集群路由（verify 成功後立即呼叫）。

    回傳是否已套用；失敗只記錄（背景任務下輪會再收斂）。
    """
    if row.status != DomainStatus.ACTIVE:
        return False
    app = db.get(App, row.app_id)
    tenant = db.get(Tenant, row.tenant_id)
    if app is None or app.deleted_at is not None or tenant is None:
        return False
    service = _service_name(tenant, app)
    try:
        _applier()(domain_routing.build_manifests(row.domain, tenant.namespace, service))
        logger.info("PR6: 自訂網域路由已同步 %s → %s/%s", row.domain, tenant.namespace, service)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("PR6: 自訂網域路由同步失敗 %s：%s", row.domain, exc)
        return False


def purge_domain_routes(domain: str, namespace: str | None) -> None:
    """best-effort 清理某網域的集群路由（delete／孤兒清理時呼叫）。"""
    if not namespace:
        return
    try:
        _deleter()(domain, namespace)
    except Exception as exc:  # noqa: BLE001
        logger.warning("PR6: 自訂網域路由清理失敗 %s：%s", domain, exc)


def run_once(db: Optional[Session] = None) -> dict:
    """一輪收斂：active → 套路由；孤兒 → 清路由並移除列。回傳摘要 dict。"""
    own_session = db is None
    if own_session:
        db = SessionLocal()
    summary: dict = {"checked": 0, "routed": 0, "orphan_purged": 0, "errors": []}
    try:
        for row in db.query(CustomDomain).all():
            summary["checked"] += 1
            domain_id = row.id
            domain = row.domain
            tenant_id = row.tenant_id
            app_id = row.app_id
            app = db.get(App, app_id)
            tenant = db.get(Tenant, tenant_id)
            if app is None or app.deleted_at is not None or tenant is None:
                # P1-5 孤兒：app 已刪除／不存在 → 清集群路由、移除綁定列。
                purge_domain_routes(domain, tenant.namespace if tenant else None)
                db.delete(row)
                db.add(
                    AuditLog(
                        tenant_id=tenant_id,
                        actor=SCHEDULER_OPERATOR,
                        action="domain.orphan_cleanup",
                        target=domain,
                        detail={"reason": "app deleted or missing", "app_id": app_id},
                    )
                )
                summary["orphan_purged"] += 1
                continue
            if row.status != DomainStatus.ACTIVE:
                continue
            if ensure_domain_route(db, row):
                summary["routed"] += 1
            else:
                _note(summary, f"{domain}: route apply failed")
        db.commit()
        return summary
    except Exception:  # noqa: BLE001
        db.rollback()
        raise
    finally:
        if own_session:
            db.close()


def _interval_seconds() -> int:
    try:
        value = int(os.environ.get("DOMAIN_SYNC_INTERVAL_SECONDS", ""))
    except ValueError:
        value = 0
    return value if value >= 5 else DEFAULT_INTERVAL_SECONDS


def _loop(stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        try:
            run_once()
        except Exception:  # noqa: BLE001
            logger.exception("PR6 domain sync 本輪失敗，繼續下一輪")
        stop_event.wait(_interval_seconds())


def start_background_scheduler() -> Optional[threading.Event]:
    """WORKPKG-PR6：啟動背景排程執行緒（回傳停止事件；未啟用時 None）。"""
    if not routes_enabled():
        return None
    stop_event = threading.Event()

    def _run() -> None:
        logger.info("PR6 domain sync scheduler started (interval=%ss)", _interval_seconds())
        _loop(stop_event)

    threading.Thread(target=_run, name="pr6-domain-sync", daemon=True).start()
    return stop_event


def main() -> int:
    parser = argparse.ArgumentParser(description="PR6 自訂網域路由同步／孤兒清理")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--once", action="store_true", help="跑一輪收斂後結束（預設）")
    group.add_argument("--loop", action="store_true", help="常駐迴圈")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.loop:
        stop = threading.Event()
        try:
            _loop(stop)
        except KeyboardInterrupt:
            pass
        return 0
    summary = run_once()
    print(f"PR6 domain sync: {summary}")
    return 0 if not summary["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())