"""Portal 端 app-reconciler 接線（task 1.38）。

DB 是租戶期望狀態（desired state）的 source of truth；本服務把 App 記錄
轉換成 Argo CD Application 規格，並提供與 ``hwyuan-operators/app-reconciler``
**相同語意**的 diff/修正邏輯（鏡像其 models/reconciler 的 contract：
missing→CREATE、orphan→DELETE、drift→UPDATE，追蹤欄位 image/replicas/values）。

為什麼在 portal 端鏡像而不是 import：``app_reconciler`` 套件部署在
operator 侧（未安裝進 portal venv，且跨 repo import 違反部署邊界）；
兩邊共用同一份協定文件 ``docs/design-app-reconciler.md`` 與相同欄位語意，
測試確保行為一致。

Argo CD client 後端由 ``ARGOCD_BACKEND`` 環境變數切換：
- ``memory``（預設）：in-memory client，記錄所有呼叫（無叢集環境用）
- 真實 Argo CD API client 尚未接線（本機無叢集、不得对外動作）；
  接線後 ``get_argocd_client()`` 回傳真實實作，router/service 協定不變。

呼叫點：
- ``app/routers/apps.py`` create/update/delete commit 後呼叫 :func:`sync_app`
- :func:`reconcile_all` 供定期任務／管理端點做全量漂移修正
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.models import App, AppStatus, AuditLog, Tenant

# ---------------------------------------------------------------------------
# 規格模型（鏡像 app_reconciler.models）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AppSpec:
    """期望狀態（來自 portal DB 的 App 記錄）。"""

    name: str
    image: str
    replicas: int = 1
    values: dict[str, Any] = field(default_factory=dict)

    def normalized(self) -> tuple:
        return (
            self.name,
            self.image,
            int(self.replicas),
            tuple(sorted((str(k), v) for k, v in self.values.items())),
        )


@dataclass(frozen=True)
class ActualApplication:
    """集群觀測狀態（Argo CD Application）。"""

    name: str
    image: str
    replicas: int = 1
    values: dict[str, Any] = field(default_factory=dict)
    sync_status: str = "OutOfSync"
    health_status: str = "Unknown"
    # WORKPKG-BO1：status.conditions／health 的訊息摘要（如 InvalidSpecError）；
    # 空字串代表無錯誤 condition。app_deploy_sync 據此回寫 app.status。
    error: str = ""


@dataclass(frozen=True)
class DriftItem:
    kind: str  # "missing" | "orphan" | "drift"
    name: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Action:
    kind: str  # "create" | "update" | "delete"
    name: str
    spec: AppSpec | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"kind": self.kind, "name": self.name}
        if self.spec is not None:
            payload["spec"] = {
                "name": self.spec.name,
                "image": self.spec.image,
                "replicas": self.spec.replicas,
                "values": dict(self.spec.values),
            }
        return payload


@dataclass(frozen=True)
class DiffReport:
    missing: tuple[DriftItem, ...] = ()
    orphan: tuple[DriftItem, ...] = ()
    drift: tuple[DriftItem, ...] = ()
    actions: tuple[Action, ...] = ()

    @property
    def clean(self) -> bool:
        return not (self.missing or self.orphan or self.drift)

    def summary(self) -> dict[str, int]:
        return {
            "missing": len(self.missing),
            "orphan": len(self.orphan),
            "drift": len(self.drift),
            "actions": len(self.actions),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "missing": [dict(d.details, name=d.name, kind=d.kind) for d in self.missing],
            "orphan": [dict(d.details, name=d.name, kind=d.kind) for d in self.orphan],
            "drift": [dict(d.details, name=d.name, kind=d.kind) for d in self.drift],
            "actions": [a.to_dict() for a in self.actions],
        }


# ---------------------------------------------------------------------------
# diff 邏輯（與 app_reconciler.reconciler 相同語意）
# ---------------------------------------------------------------------------

_TRACKED_FIELDS = ("image", "replicas", "values")


def _field_diffs(desired: AppSpec, actual: ActualApplication) -> dict[str, dict]:
    diffs: dict[str, dict] = {}
    for field_name in _TRACKED_FIELDS:
        d = getattr(desired, field_name)
        a = getattr(actual, field_name)
        if field_name == "values":
            if dict(d) != dict(a):
                diffs[field_name] = {"desired": dict(d), "actual": dict(a)}
        elif d != a:
            diffs[field_name] = {"desired": d, "actual": a}
    return diffs


def diff_desired_vs_actual(
    desired: list[AppSpec], actual: list[ActualApplication]
) -> DiffReport:
    """比較兩份清單，回傳漂移報告＋修正動作。

    - missing：DB 有、Argo CD 沒有 → CREATE
    - orphan：Argo CD 有、DB 沒有 → DELETE
    - drift：兩邊都有但 image/replicas/values 不同 → UPDATE
    """
    desired_by_name = {spec.name: spec for spec in desired}
    actual_by_name = {app.name: app for app in actual}

    missing: list[DriftItem] = []
    orphan: list[DriftItem] = []
    drift: list[DriftItem] = []
    actions: list[Action] = []

    for name, spec in desired_by_name.items():
        actual_app = actual_by_name.get(name)
        if actual_app is None:
            missing.append(DriftItem(kind="missing", name=name, details={"image": spec.image}))
            actions.append(Action(kind="create", name=name, spec=spec))
            continue
        diffs = _field_diffs(spec, actual_app)
        if diffs:
            drift.append(DriftItem(kind="drift", name=name, details=diffs))
            actions.append(Action(kind="update", name=name, spec=spec))

    for name, actual_app in actual_by_name.items():
        if name not in desired_by_name:
            orphan.append(DriftItem(kind="orphan", name=name, details={"image": actual_app.image}))
            actions.append(Action(kind="delete", name=name))

    return DiffReport(
        missing=tuple(missing), orphan=tuple(orphan), drift=tuple(drift), actions=tuple(actions)
    )


# ---------------------------------------------------------------------------
# Argo CD client（可注入；預設 in-memory）
# ---------------------------------------------------------------------------


class ArgoCDClient(Protocol):
    def list_applications(self) -> list[ActualApplication]: ...

    def apply(self, spec: AppSpec) -> None: ...

    def delete(self, name: str) -> None: ...


class InMemoryArgoCDClient:
    """無叢集環境的 in-memory client；記錄所有呼叫供測試斷言。"""

    def __init__(self) -> None:
        self.applications: dict[str, ActualApplication] = {}
        self.calls: list[tuple[str, str]] = []  # (op, name)

    def list_applications(self) -> list[ActualApplication]:
        return list(self.applications.values())

    def apply(self, spec: AppSpec) -> None:
        self.calls.append(("apply", spec.name))
        self.applications[spec.name] = ActualApplication(
            name=spec.name,
            image=spec.image,
            replicas=spec.replicas,
            values=dict(spec.values),
            sync_status="Synced",
            health_status="Healthy",
        )

    def delete(self, name: str) -> None:
        self.calls.append(("delete", name))
        self.applications.pop(name, None)


_argocd_client: ArgoCDClient | None = None


def get_argocd_client() -> ArgoCDClient:
    """Factory：`ARGOCD_BACKEND` 切換（工作包 NZ 1.38：memory／kubectl；V1：direct）。

    - `memory`（預設）：`InMemoryArgoCDClient`（離線／Lab 環境）。
    - `kubectl`／`kubernetes`：`KubectlArgoCDClient`（kubectl 子程序打真 Argo CD；
      需要 `ARGOCD_REPO_URL`，其餘設定見 `from_env()`；不寫任何 kubeconfig／憑據）。
    - `direct`（工作包 V1）：`DirectDeployClient`（kubectl 直建 Deployment／
      Service／IngressRoute，apply 同步等 rollout；見 `app/services/direct_deploy.py`）。
    - 其他值：fail-loud（不猜測後端）。
    """
    global _argocd_client
    backend = os.environ.get("ARGOCD_BACKEND", "memory").lower()
    if backend == "direct":
        if _argocd_client is None:
            from app.services.direct_deploy import DirectDeployClient

            _argocd_client = DirectDeployClient.from_env()
        return _argocd_client
    if backend in ("kubectl", "kubernetes"):
        if _argocd_client is None:
            from app.services.argocd_kubectl import KubectlArgoCDClient

            _argocd_client = KubectlArgoCDClient.from_env()
        return _argocd_client
    if backend != "memory":
        raise RuntimeError(
            f"ARGOCD_BACKEND={backend!r} 尚未接線（已知後端：memory／kubectl／kubernetes／direct）"
        )
    if _argocd_client is None:
        _argocd_client = InMemoryArgoCDClient()
    return _argocd_client


def set_argocd_client(client: ArgoCDClient | None) -> None:
    """測試注入／重設單例。"""
    global _argocd_client
    _argocd_client = client


# ---------------------------------------------------------------------------
# DB → AppSpec 轉換 + 同步入口
# ---------------------------------------------------------------------------


def application_name(tenant: Tenant, app: App) -> str:
    """Argo CD Application 命名約定：``<tenant_username>--<app_name>``。

    tenant username 為 ``[a-z0-9]{3,20}``、app name 已驗證，組合後全域唯一
    且 DNS 安全（Argo CD Application 名要求）。
    """
    return f"{tenant.username}--{app.name}"


def spec_for(db: Session, app: App) -> AppSpec | None:
    """把一筆 App 記錄轉成 AppSpec；租戶不存在時回 None。

    堆疊服務對應的 App 列（run_options.stack_id）只是「檢視用」的鏡像：
    實際規格由 stack_deploy 管理，這裡回 None，避免對帳／重啟時用不完整的
    列覆蓋堆疊的設定（volumes 等）。
    """
    if (app.run_options or {}).get("stack_id"):
        return None
    tenant = (
        db.query(Tenant).filter(Tenant.id == app.tenant_id).one_or_none()
    )
    if tenant is None:
        return None
    run_options = dict(app.run_options or {})
    return AppSpec(
        name=application_name(tenant, app),
        image=app.image,
        replicas=app.replicas,
        values={
            "os": app.os.value if hasattr(app.os, "value") else str(app.os),
            "mode": app.mode.value if hasattr(app.mode, "value") else str(app.mode),
            "run_options": run_options,
            "cpu_millicores": app.cpu_millicores,
            "memory_mb": app.memory_mb,
            "persistent": bool(app.persistent),
            # 工作包 V1：direct backend 部署所需（租戶 ns／app 識別／对外 host）
            "namespace": tenant.namespace,
            "app_id": app.id,
            "subdomain": app.subdomain,
        },
    )


def desired_specs(db: Session) -> list[AppSpec]:
    """所有未刪除 App 的期望規格（全租戶）。"""
    apps = db.query(App).filter(App.deleted_at.is_(None)).all()
    specs = []
    for app in apps:
        spec = spec_for(db, app)
        if spec is not None:
            specs.append(spec)
    return specs


def sync_app(db: Session, app: App, operation: str, client: ArgoCDClient | None = None) -> dict:
    """apps CRUD 後的同步鉤子（best-effort）。

    ``operation``：``create`` / ``update`` → apply spec；``delete`` → 移除
    Application。失敗不中斷 CRUD 回應，改寫 audit log（``app.reconcile_failed``）。
    """
    client = client or get_argocd_client()
    spec = spec_for(db, app)
    if spec is None:
        if (app.run_options or {}).get("stack_id"):
            return {"synced": False, "reason": "stack_managed"}
        return {"synced": False, "reason": "tenant_missing"}
    tracks_readiness = bool(getattr(client, "waits_for_readiness", False))
    try:
        if operation == "delete":
            client.delete(spec.name)
        else:
            client.apply(spec)
            if tracks_readiness:
                # 工作包 V1：direct backend 的 apply 已同步等待 rollout 完成，
                # 成功即標記 running（CRUD 回應立即反映真实部署狀態）。
                app.status = AppStatus.RUNNING
                db.commit()
        return {"synced": True, "name": spec.name, "operation": operation}
    except Exception as exc:  # best-effort：CRUD 已成功，同步失敗只記錄
        if tracks_readiness and operation != "delete":
            app.status = AppStatus.ERROR
        db.add(
            AuditLog(
                tenant_id=app.tenant_id,
                actor="system",
                action="app.reconcile_failed",
                target=app.id,
                detail={"operation": operation, "error": str(exc)[:500]},
            )
        )
        db.commit()
        return {"synced": False, "reason": str(exc)[:500]}


def reconcile_all(db: Session, client: ArgoCDClient | None = None) -> dict:
    """全量漂移修正：DB desired vs Argo CD actual，套用所有 action。

    回傳 DiffReport 的 ``to_dict()``（含 actions 明細），供管理端點／測試斷言。
    """
    client = client or get_argocd_client()
    report = diff_desired_vs_actual(desired_specs(db), client.list_applications())
    for action in report.actions:
        if action.kind == "delete":
            client.delete(action.name)
        else:
            assert action.spec is not None
            client.apply(action.spec)
    return report.to_dict()