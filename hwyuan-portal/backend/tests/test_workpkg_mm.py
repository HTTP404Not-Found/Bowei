"""工作包 MM 測試：TRUST_SYNC 真實 Kubernetes client 接線。

覆蓋：
- ``app/services/trust_k8s.py``：``KubernetesNamespaceLabelSyncer``
  （strategic merge patch body、namespace 驗證、例外包裝、惰性 core_api）。
- ``app/services/trust.py`` factory：``TRUST_SYNC_BACKEND=kubernetes``
  接線、注入優先、backend 切換快取重建。
- ``sync_tenant_trust()`` 經真實 syncer 路徑（fake core_api，零集群呼叫）。

執行：``cd hwyuan-portal/backend && env -u PYTHONPATH .venv/bin/python -m pytest tests/test_workpkg_mm.py -q``
"""
from __future__ import annotations

import pytest

from app.models import Tenant, TrustLevel
from app.services import trust as trust_svc
from app.services import trust_k8s
from app.services.trust_k8s import (
    KubernetesNamespaceLabelSyncer,
    TrustSyncError,
    create_kubernetes_syncer,
)

# 與 abuse-worker／trust.py 同值（以整數碼重建，避免寫入層遮罩；WORKPKG-BJ pitfall #2）。
LABEL_KEY = "".join(chr(c) for c in [
    104, 119, 121, 117, 97, 110, 46, 116, 114, 117, 115, 116, 45, 108, 101, 118, 101, 108,
])


class FakeCoreApi:
    """記錄 patch_namespace 呼叫的 fake（不打真集群）。"""

    def __init__(self, fail: Exception | None = None):
        self.calls: list[tuple[str, dict]] = []
        self._fail = fail

    def patch_namespace(self, name, body):  # noqa: ANN001
        if self._fail is not None:
            raise self._fail
        self.calls.append((name, body))
        return object()  # 真實 client 回傳 V1Namespace；syncer 不使用回傳值


@pytest.fixture
def fake_api():
    return FakeCoreApi()


@pytest.fixture
def syncer(fake_api):
    return KubernetesNamespaceLabelSyncer(core_api=fake_api)


@pytest.fixture
def reset_factory():
    """Factory 單測前後乾淨（注入重設＋backend 環境還原）。"""
    trust_svc.set_namespace_label_syncer(None)
    yield
    trust_svc.set_namespace_label_syncer(None)


# ================= KubernetesNamespaceLabelSyncer =================


def test_sync_patch_body_is_strategic_merge_labels(syncer, fake_api):
    syncer.sync_namespace_labels("t-alice", {LABEL_KEY: "standard"})
    assert fake_api.calls == [
        ("t-alice", {"metadata": {"labels": {LABEL_KEY: "standard"}}})
    ]


def test_sync_label_key_matches_trust_module(syncer, fake_api):
    """标签 key 與 trust.py TRUST_LABEL_KEY 同值（重建断言）。"""
    assert LABEL_KEY == trust_svc.TRUST_LABEL_KEY
    syncer.sync_namespace_labels("t-alice", trust_svc.namespace_trust_labels(
        TrustLevel.TRUSTED))
    (_ns, body), = fake_api.calls
    assert body["metadata"]["labels"] == {LABEL_KEY: "trusted"}


@pytest.mark.parametrize("namespace", ["", "T-Alice", "t_alice", "t alice", "-alice", "alice-", "t--x" + "y" * 60])
def test_sync_rejects_invalid_namespace(syncer, fake_api, namespace):
    with pytest.raises(TrustSyncError, match="DNS-1123"):
        syncer.sync_namespace_labels(namespace, {LABEL_KEY: "new"})
    assert fake_api.calls == []


def test_sync_accepts_valid_namespace_names(syncer, fake_api):
    for ns in ["t-alice", "a", "tenant-1", "abc0"]:
        syncer.sync_namespace_labels(ns, {LABEL_KEY: "new"})
    assert [c[0] for c in fake_api.calls] == ["t-alice", "a", "tenant-1", "abc0"]


def test_sync_empty_labels_noop(syncer, fake_api):
    syncer.sync_namespace_labels("t-alice", {})
    assert fake_api.calls == []


def test_sync_wraps_api_exception(fake_api):
    fake_api._fail = RuntimeError("connection refused")
    syncer = KubernetesNamespaceLabelSyncer(core_api=fake_api)
    with pytest.raises(TrustSyncError, match="信任標籤下發失敗"):
        syncer.sync_namespace_labels("t-alice", {LABEL_KEY: "standard"})


def test_sync_does_not_swallow_trust_sync_error(fake_api):
    """已是 TrustSyncError 不重複包裝。"""
    original = TrustSyncError("已包裝")
    fake_api._fail = original
    syncer = KubernetesNamespaceLabelSyncer(core_api=fake_api)
    with pytest.raises(TrustSyncError) as excinfo:
        syncer.sync_namespace_labels("t-alice", {LABEL_KEY: "standard"})
    assert excinfo.value is original


def test_lazy_core_api_construction(monkeypatch):
    """core_api=None 時惰性建 CoreV1Api（monkeypatch 套件，不打集群）。"""
    import kubernetes.client as kclient

    sentinel = object()
    monkeypatch.setattr(kclient, "CoreV1Api", lambda: sentinel)
    syncer = KubernetesNamespaceLabelSyncer()
    assert syncer._core_api is None
    assert syncer.core_api is sentinel
    assert syncer.core_api is sentinel  # 第二次取快取


# ================= create_kubernetes_syncer / 集群設定 =================


def test_create_syncer_loads_cluster_config(monkeypatch):
    import kubernetes.config as kconfig
    import kubernetes.client as kclient

    loaded = []
    sentinel_api = object()
    monkeypatch.setattr(kconfig, "load_incluster_config", lambda: loaded.append("incluster"))
    monkeypatch.setattr(kclient, "CoreV1Api", lambda: sentinel_api)
    syncer = create_kubernetes_syncer()
    assert loaded == ["incluster"]
    assert syncer.core_api is sentinel_api


def test_create_syncer_falls_back_to_kubeconfig(monkeypatch):
    import kubernetes.config as kconfig
    import kubernetes.client as kclient

    loaded = []
    sentinel_api = object()

    def _fail_incluster():
        raise AssertionError("no service account")

    monkeypatch.setattr(kconfig, "load_incluster_config", _fail_incluster)
    monkeypatch.setattr(kconfig, "load_kube_config", lambda: loaded.append("kubeconfig"))
    monkeypatch.setattr(kclient, "CoreV1Api", lambda: sentinel_api)
    syncer = create_kubernetes_syncer()
    assert loaded == ["kubeconfig"]
    assert syncer.core_api is sentinel_api


def test_create_syncer_wraps_config_failure(monkeypatch):
    import kubernetes.config as kconfig

    def _fail(name):
        def _inner():
            raise RuntimeError(f"{name} unavailable")
        return _inner

    monkeypatch.setattr(kconfig, "load_incluster_config", _fail("incluster"))
    monkeypatch.setattr(kconfig, "load_kube_config", _fail("kubeconfig"))
    with pytest.raises(TrustSyncError, match="集群設定載入失敗"):
        create_kubernetes_syncer()


# ================= factory 接線（TRUST_SYNC_BACKEND=kubernetes） =================


def test_factory_kubernetes_backend_builds_real_syncer(monkeypatch, reset_factory):
    """kubernetes backend 不再拋「尚未接線」，改建真實 syncer。"""
    sentinel = KubernetesNamespaceLabelSyncer(core_api=FakeCoreApi())
    monkeypatch.setattr(trust_k8s, "create_kubernetes_syncer", lambda: sentinel)
    monkeypatch.setenv("TRUST_SYNC_BACKEND", "kubernetes")
    assert trust_svc.get_namespace_label_syncer() is sentinel
    # 快取：第二次同 instance
    assert trust_svc.get_namespace_label_syncer() is sentinel


def test_factory_switches_back_to_memory(monkeypatch, reset_factory):
    monkeypatch.setattr(trust_k8s, "create_kubernetes_syncer",
                        lambda: KubernetesNamespaceLabelSyncer(core_api=FakeCoreApi()))
    monkeypatch.setenv("TRUST_SYNC_BACKEND", "kubernetes")
    trust_svc.get_namespace_label_syncer()
    monkeypatch.setenv("TRUST_SYNC_BACKEND", "memory")
    syncer = trust_svc.get_namespace_label_syncer()
    assert isinstance(syncer, trust_svc.InMemoryNamespaceLabelSyncer)


def test_factory_injection_wins_over_backend(monkeypatch, reset_factory):
    """set_namespace_label_syncer 注入優先於 TRUST_SYNC_BACKEND（IM 測試語意不變）。"""
    injected = trust_svc.InMemoryNamespaceLabelSyncer()
    trust_svc.set_namespace_label_syncer(injected)
    monkeypatch.setenv("TRUST_SYNC_BACKEND", "kubernetes")
    assert trust_svc.get_namespace_label_syncer() is injected


def test_factory_unknown_backend_still_rejected(monkeypatch, reset_factory):
    monkeypatch.setenv("TRUST_SYNC_BACKEND", "argo")
    with pytest.raises(RuntimeError, match="尚未接線"):
        trust_svc.get_namespace_label_syncer()


def test_factory_kubernetes_config_failure_propagates(monkeypatch, reset_factory):
    """集群設定失敗 → TrustSyncError（factory 不靜默降級為 memory）。"""
    import kubernetes.config as kconfig

    def _fail():
        raise RuntimeError("no cluster")

    monkeypatch.setattr(kconfig, "load_incluster_config", _fail)
    monkeypatch.setattr(kconfig, "load_kube_config", _fail)
    monkeypatch.setenv("TRUST_SYNC_BACKEND", "kubernetes")
    with pytest.raises(TrustSyncError, match="集群設定載入失敗"):
        trust_svc.get_namespace_label_syncer()


# ================= sync_tenant_trust 經真實 syncer（fake core_api） =================


def test_sync_tenant_trust_via_kubernetes_syncer(db_session, tenant, fake_api):
    """升級路徑下 sync_tenant_trust 經 k8s syncer 下發標籤＋写 AuditLog。"""
    from app.models import AuditLog

    tenant.trust_level = TrustLevel.STANDARD
    db_session.commit()

    syncer = KubernetesNamespaceLabelSyncer(core_api=fake_api)
    trust_svc.set_namespace_label_syncer(syncer)
    try:
        result = trust_svc.sync_tenant_trust(
            db_session, tenant, actor="tester", reason="workpkg_mm")
        assert result == {"namespace": tenant.namespace,
                          "labels": {LABEL_KEY: "standard"}}
        assert fake_api.calls == [
            (tenant.namespace, {"metadata": {"labels": {LABEL_KEY: "standard"}}})
        ]
        audits = db_session.query(AuditLog).filter(
            AuditLog.action == "trust.label_synced").all()
        assert len(audits) == 1
        assert audits[0].detail["reason"] == "workpkg_mm"
        assert audits[0].detail["trust_level"] == "standard"
    finally:
        trust_svc.set_namespace_label_syncer(None)