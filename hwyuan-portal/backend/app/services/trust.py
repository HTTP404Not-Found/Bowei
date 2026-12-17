"""信任分級 namespace 標籤連動（任務 1.49，連動 1.19a；工作包 IM）。

TrustLevel 變更（new→standard 付款／手機驗證、standard→trusted 審查、
違規降級）後，租戶 namespace 必須帶上信任標籤供 Kyverno／排程器判讀。

與 ``hwyuan-operators/abuse-worker/abuse_worker/trust.py`` 的
``TRUST_LABEL_KEY``／``namespace_trust_labels()`` **相同語意**（跨 repo
import 違反部署邊界，故在 portal 端鏡像；協議見 docs/WORKPKG-IM.md）。

Namespace 標籤下發 client 採與 ``app_reconciler`` 相同的注入模式：

- ``memory``（預設）：in-memory syncer，記錄所有呼叫（無叢集環境用）。
- 真實 Kubernetes client 尚未接線（本機無叢集、不得對外動作）；接線後
  ``get_namespace_label_syncer()`` 回傳真實實作，呼叫端協定不變。

呼叫點：
- ``app/services/abuse.py`` ``verify_phone_code()``：new→standard 升級後
  同步標籤並寫 AuditLog（``trust.label_synced``）。
"""
from __future__ import annotations

import os
from typing import Protocol

from sqlalchemy.orm import Session

from app.models import AuditLog, Tenant, TrustLevel

# namespace 信任標籤 key（與 abuse-worker trust.py TRUST_LABEL_KEY 同值）
TRUST_LABEL_KEY = "hwyuan.trust-level"


def namespace_trust_labels(level: TrustLevel) -> dict[str, str]:
    """分級對應的 namespace 標籤（1.19a 聯動）：``{TRUST_LABEL_KEY: <level>}``。

    本函式只產生標籤內容、不碰集群；下發由 :func:`sync_tenant_trust` 執行。
    """
    return {TRUST_LABEL_KEY: level.value}


# ---------------------------------------------------------------------------
# Namespace label syncer（可注入；預設 in-memory）
# ---------------------------------------------------------------------------


class NamespaceLabelSyncer(Protocol):
    def sync_namespace_labels(
        self, namespace: str, labels: dict[str, str]
    ) -> None: ...


class InMemoryNamespaceLabelSyncer:
    """無集群環境的 in-memory syncer；記錄所有呼叫供測試斷言。"""

    def __init__(self) -> None:
        # namespace → 最近一次下發的標籤
        self.labels: dict[str, dict[str, str]] = {}
        # (namespace, key, value) 呼叫軌跡
        self.calls: list[tuple[str, str, str]] = []

    def sync_namespace_labels(
        self, namespace: str, labels: dict[str, str]
    ) -> None:
        self.labels[namespace] = dict(labels)
        for key, value in labels.items():
            self.calls.append((namespace, key, value))


_syncer: NamespaceLabelSyncer | None = None
_syncer_injected = False  # set_namespace_label_syncer() 注入優先於 factory 快取


def get_namespace_label_syncer() -> NamespaceLabelSyncer:
    """Factory：``TRUST_SYNC_BACKEND`` 切換。

    - ``memory``（預設）：in-memory syncer（記錄呼叫、零集群呼叫）。
    - ``kubernetes``：真實 client（``app/services/trust_k8s.py``，工作包 MM）；
      集群設定載入失敗拋 ``TrustSyncError``。
    - 其他值：``RuntimeError``（未實作的 backend）。

    ``set_namespace_label_syncer()`` 注入的實例優先於 factory 快取
    （測試注入語意不變）；未注入時快取會隨 backend 切換重建。
    """
    global _syncer, _syncer_injected
    backend = os.environ.get("TRUST_SYNC_BACKEND", "memory").lower()
    if backend not in ("memory", "kubernetes"):
        raise RuntimeError(
            f"TRUST_SYNC_BACKEND={backend!r} 尚未接線（可用：memory、kubernetes）"
        )
    if _syncer_injected and _syncer is not None:
        return _syncer
    if backend == "kubernetes":
        if _syncer is None or isinstance(_syncer, InMemoryNamespaceLabelSyncer):
            from app.services.trust_k8s import create_kubernetes_syncer

            _syncer = create_kubernetes_syncer()
        return _syncer
    if _syncer is None or not isinstance(_syncer, InMemoryNamespaceLabelSyncer):
        _syncer = InMemoryNamespaceLabelSyncer()
    return _syncer


def set_namespace_label_syncer(syncer: NamespaceLabelSyncer | None) -> None:
    """測試注入／重設單例（注入值優先於 ``TRUST_SYNC_BACKEND`` 快取）。"""
    global _syncer, _syncer_injected
    _syncer = syncer
    _syncer_injected = syncer is not None


# ---------------------------------------------------------------------------
# 同步入口
# ---------------------------------------------------------------------------


def sync_tenant_trust(
    db: Session,
    tenant: Tenant,
    *,
    actor: str = "system",
    reason: str = "trust_level_changed",
) -> dict[str, object]:
    """把租戶當前 TrustLevel 同步到 namespace 標籤，並寫 AuditLog。

    - 標籤內容：:func:`namespace_trust_labels`（``hwyuan.trust-level``）。
    - AuditLog：action ``trust.label_synced``，detail 含 level／labels／reason。
    - 只寫標籤與審計，不改 ``tenants.trust_level``（升級／降級由呼叫端決定）。

    回傳 ``{"namespace": ..., "labels": ...}`` 供 router／測試斷言。
    """
    labels = namespace_trust_labels(tenant.trust_level)
    get_namespace_label_syncer().sync_namespace_labels(tenant.namespace, labels)
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=actor,
            action="trust.label_synced",
            target=tenant.namespace,
            detail={
                "trust_level": tenant.trust_level.value,
                "labels": labels,
                "reason": reason,
            },
        )
    )
    db.commit()
    return {"namespace": tenant.namespace, "labels": labels}