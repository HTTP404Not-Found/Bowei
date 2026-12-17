"""RealKubeClient 離線单元测试（WORKPKG-JQ）：fake CustomObjectsApi，不连网。

环境无 kubernetes 套件时自动 skip（pytest.importorskip），维持 CI 离线可跑。
"""

from __future__ import annotations

import pytest

kubernetes = pytest.importorskip("kubernetes")

from kubernetes.client.exceptions import ApiException  # noqa: E402

from tenant_backup_api.real_kube import (  # noqa: E402
    RealKubeClient,
    RealKubeError,
    _label_selector_str,
)


class FakeCustomObjectsApi:
    """记录呼叫参数并回放预设结果。"""

    def __init__(self, raise_on: dict[str, int] | None = None) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.raise_on = raise_on or {}

    def _maybe_raise(self, method: str, name: str | None = None):
        key = f"{method}:{name}" if name else method
        status = self.raise_on.get(key)
        if status:
            raise ApiException(status=status, reason="fake")

    def create_namespaced_custom_object(self, **kw):
        self.calls.append(("create", kw))
        self._maybe_raise("create")
        body = dict(kw["body"])
        body.setdefault("status", {"phase": "New"})
        return body

    def get_namespaced_custom_object(self, **kw):
        self.calls.append(("get", kw))
        self._maybe_raise("get", kw["name"])
        return {"kind": "Backup", "metadata": {"name": kw["name"]}}

    def list_namespaced_custom_object(self, **kw):
        self.calls.append(("list", kw))
        self._maybe_raise("list")
        return {"items": [{"metadata": {"name": "a"}}]}

    def delete_namespaced_custom_object(self, **kw):
        self.calls.append(("delete", kw))
        self._maybe_raise("delete", kw["name"])
        return {}


def _api(**raise_on):
    return FakeCustomObjectsApi(raise_on=raise_on)


def test_label_selector_str():
    assert _label_selector_str(None) is None
    assert _label_selector_str({}) is None
    assert _label_selector_str({"hwyuan.uk/tenant": "t1"}) == "hwyuan.uk/tenant=t1"
    assert _label_selector_str({"a": "1", "b": "2"}) == "a=1,b=2"


def test_create_maps_kind_to_plural_and_namespace():
    api = _api()
    c = RealKubeClient(api=api)
    body = {
        "apiVersion": "velero.io/v1",
        "kind": "Backup",
        "metadata": {"name": "tb-x-001", "namespace": "velero"},
        "spec": {},
    }
    out = c.create(body)
    method, kw = api.calls[0]
    assert method == "create"
    assert kw["group"] == "velero.io" and kw["version"] == "v1"
    assert kw["plural"] == "backups" and kw["namespace"] == "velero"
    assert kw["body"] is body
    assert out["status"]["phase"] == "New"


def test_get_returns_none_on_404():
    api = _api(**{"get:missing": 404})
    c = RealKubeClient(api=api)
    assert c.get("Backup", "velero", "missing") is None
    method, kw = api.calls[0]
    assert method == "get" and kw["plural"] == "backups" and kw["name"] == "missing"


def test_get_raises_real_kube_error_on_non_404():
    api = _api(**{"get:denied": 403})
    c = RealKubeClient(api=api)
    with pytest.raises(RealKubeError):
        c.get("Backup", "velero", "denied")


def test_list_passes_label_selector_string():
    api = _api()
    c = RealKubeClient(api=api)
    items = c.list("Restore", "velero", {"hwyuan.uk/tenant": "t1"})
    assert items == [{"metadata": {"name": "a"}}]
    _, kw = api.calls[0]
    assert kw["plural"] == "restores"
    assert kw["label_selector"] == "hwyuan.uk/tenant=t1"


def test_list_without_selector_passes_none():
    api = _api()
    c = RealKubeClient(api=api)
    c.list("Backup", "velero")
    _, kw = api.calls[0]
    assert kw["label_selector"] is None


def test_delete_idempotent_on_404():
    api = _api(**{"delete:gone": 404})
    c = RealKubeClient(api=api)
    c.delete("Backup", "velero", "gone")  # 不抛错
    _, kw = api.calls[0]
    assert kw["plural"] == "backups" and kw["name"] == "gone"


def test_delete_raises_on_non_404():
    api = _api(**{"delete:locked": 500})
    c = RealKubeClient(api=api)
    with pytest.raises(RealKubeError):
        c.delete("Backup", "velero", "locked")


def test_real_client_satisfies_protocol():
    """RealKubeClient 与 BackupService 的 KubeClient Protocol 结构相容。"""
    from tenant_backup_api.service import KubeClient, BackupService

    c = RealKubeClient(api=_api())
    svc = BackupService(client=c)
    assert isinstance(svc.client, RealKubeClient)
    # Protocol 成员齐备
    for m in ("create", "get", "list", "delete"):
        assert hasattr(KubeClient, m) and hasattr(c, m)