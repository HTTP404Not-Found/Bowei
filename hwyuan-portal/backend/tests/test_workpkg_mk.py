"""工作包 MK 測試：真實 k8s exec client＋attach 接線（task 1.40／IL-2）。

全部離線（注入 seam＋fake WebSocket），不需要 kubernetes 套件與真叢集；
live 驗證見 ``scripts/verify_k8s_exec_live.py``（手動執行、資源必清理）。

涵蓋：
- 純函數：``resolve_kubeconfig``／``resolve_namespace``／``select_pod``／
  ``parse_exit_status``
- ``KubernetesExecSession``：通道框架（stdin/stdout/stderr/error/resize）、
  ``wait_complete``（結束碼／逾時）、close 冪等、輸出截斷
- ``KubernetesExecClient``（seam 注入）：exec／attach 模式、pod 解析、
  PodNotFound 路徑、seam 成對驗證
- ``get_exec_client`` factory：mock 預設／kubernetes singleton／aclose
- attach 端點：501（mock 預設）、200（指令模式含輸出與結束碼）、
  200（attach 探測）、404／502／503 錯誤映射、audit ``implemented`` 欄位
"""
from __future__ import annotations

import asyncio
import json
import os
from types import SimpleNamespace

import pytest

from app.models import App, AuditLog
from app.services import k8s_exec
from app.services.k8s_exec_real import (
    ExecClientConfigError,
    ExecError,
    KubernetesExecClient,
    KubernetesExecSession,
    PodInfo,
    PodNotFoundError,
    parse_exit_status,
    resolve_kubeconfig,
    resolve_namespace,
    select_pod,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}


def run(coro):
    return asyncio.run(coro)


def _create_app(client, name="mk-shell", mode="interactive"):
    resp = client.post(
        "/v1/apps",
        json={
            "name": name,
            "image": "busybox:1.36",
            "replicas": 1,
            "cpu_millicores": 250,
            "memory_mb": 256,
            "mode": mode,
        },
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakeWebSocket:
    """aiohttp ``ClientWebSocketResponse`` 樁：隊列幀＋記錄 ``send_bytes``。

    frames 元素：``bytes``（BINARY 幀）、``(type, data)`` tuple、
    或 Exception 實例（receive 時拋出）。隊列耗盡後 receive 永阻塞
    （模擬無輸出的長連線）。
    """

    def __init__(self, frames=()):
        self._frames = list(frames)
        self.sent: list[bytes] = []
        self.closed = False

    async def send_bytes(self, data):
        self.sent.append(bytes(data))

    async def receive(self):
        if not self._frames:
            await asyncio.sleep(3600)
        item = self._frames.pop(0)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, tuple):
            return SimpleNamespace(type=item[0], data=item[1])
        return SimpleNamespace(type="BINARY", data=item)

    async def close(self):
        self.closed = True


def _frame(channel: int, payload: bytes = b"") -> bytes:
    return bytes([channel]) + payload


SUCCESS_STATUS = _frame(3, b'{"status":"Success"}')
EXIT7_STATUS = _frame(
    3,
    json.dumps({"status": "Failure", "details": {"causes": [{"message": "7"}]}}).encode(),
)


def _app(tenant_ns=None, app_id="app-1", name="app-1", raise_tenant=False):
    """App 樣板：只帶 resolve_namespace／select_pod 用到的欄位。"""

    class _A:
        pass

    a = _A()
    a.id = app_id
    a.tenant_id = "tid-1"
    a.name = name
    if raise_tenant:

        @property
        def tenant(self):
            raise RuntimeError("detached instance")

        type(a).tenant = tenant
    elif tenant_ns is not None:
        a.tenant = SimpleNamespace(namespace=tenant_ns)
    return a


def _pod(name, labels=None, phase="Running"):
    return PodInfo(name=name, labels=dict(labels or {}), phase=phase)


def _seam_client(pods, ws=None, opener_error=None):
    calls: list[dict] = []

    async def pod_lister(namespace):
        return list(pods)

    async def ws_opener(pod_name, namespace, *, command, container, tty, mode):
        calls.append(
            {
                "pod": pod_name,
                "ns": namespace,
                "command": command,
                "container": container,
                "tty": tty,
                "mode": mode,
            }
        )
        if opener_error is not None:
            raise opener_error
        return ws if ws is not None else FakeWebSocket()

    return KubernetesExecClient(pod_lister=pod_lister, ws_opener=ws_opener), calls


def _session(ws, command=None, **kw):
    return KubernetesExecSession(
        ws,
        pod_name="p1",
        namespace="t-x",
        command=["sh"] if command is None else command,
        **kw,
    )


def _patch_client(monkeypatch, client):
    monkeypatch.setattr(k8s_exec, "get_exec_client", lambda: client)


# ---------------------------------------------------------------------------
# 純函數：resolve_kubeconfig
# ---------------------------------------------------------------------------


def test_resolve_kubeconfig_explicit_wins(tmp_path, monkeypatch):
    f = tmp_path / "kube.yaml"
    f.write_text("x")
    monkeypatch.setenv("K8S_EXEC_KUBECONFIG", "/nonexistent-a")
    monkeypatch.setenv("KUBECONFIG", "/nonexistent-b")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert resolve_kubeconfig(str(f)) == str(f)


def test_resolve_kubeconfig_env_order(tmp_path, monkeypatch):
    a = tmp_path / "a.yaml"
    a.write_text("x")
    monkeypatch.setenv("K8S_EXEC_KUBECONFIG", str(a))
    monkeypatch.setenv("KUBECONFIG", "/nonexistent")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert resolve_kubeconfig() == str(a)


def test_resolve_kubeconfig_multipath(tmp_path, monkeypatch):
    real = tmp_path / "real.yaml"
    real.write_text("x")
    monkeypatch.delenv("K8S_EXEC_KUBECONFIG", raising=False)
    monkeypatch.setenv("KUBECONFIG", f"/nonexistent{os.pathsep}{real}")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert resolve_kubeconfig() == str(real)


def test_resolve_kubeconfig_none_when_absent(tmp_path, monkeypatch):
    monkeypatch.delenv("K8S_EXEC_KUBECONFIG", raising=False)
    monkeypatch.delenv("KUBECONFIG", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert resolve_kubeconfig() is None


# ---------------------------------------------------------------------------
# 純函數：resolve_namespace／select_pod／parse_exit_status
# ---------------------------------------------------------------------------


def test_resolve_namespace_tenant_wins():
    assert resolve_namespace(_app(tenant_ns="t-alice")) == "t-alice"


def test_resolve_namespace_fallback_selector():
    assert resolve_namespace(_app()) == "tenant-tid-1"


def test_resolve_namespace_tenant_load_error_falls_back():
    assert resolve_namespace(_app(raise_tenant=True)) == "tenant-tid-1"


def test_select_pod_argocd_instance_label_fallback():
    """BR1：ArgoCD／Helm 部署（無 app-id label、名稱不符）→ instance label fallback。"""
    app = _app(app_id="app-1", name="nextcloud")
    app.tenant = SimpleNamespace(namespace="t-demo", username="demo")
    pods = [
        _pod(
            "demo--nextcloud-7d9f8b6c5-x1y2z",
            {"app.kubernetes.io/instance": "demo--nextcloud"},
        ),
        _pod("other", {"app.kubernetes.io/instance": "demo--nginx"}),
    ]
    selected = select_pod(pods, app)
    assert selected is not None
    assert selected.name == "demo--nextcloud-7d9f8b6c5-x1y2z"
    # instance 不符 → None（不誤選他应用的 pod）
    ghost = _app(app_id="app-2", name="ghost")
    ghost.tenant = SimpleNamespace(namespace="t-demo", username="demo")
    assert select_pod(pods, ghost) is None


def test_resolve_app_pod_uses_select_pod_rules():
    """BR1：resolve_app_pod 回傳 select_pod 選出的 pod 名稱（日誌以名稱定位用）。"""
    app = _app(app_id="app-1", name="nextcloud", tenant_ns="t-demo")
    app.tenant = SimpleNamespace(namespace="t-demo", username="demo")
    pods = [
        _pod(
            "demo--nextcloud-abc",
            {"app.kubernetes.io/instance": "demo--nextcloud"},
        ),
    ]
    client, _calls = _seam_client(pods)
    assert asyncio.run(client.resolve_app_pod(app)) == "demo--nextcloud-abc"


def test_select_pod_label_beats_name():
    pods = [
        _pod("zzz", {"hwyuan.uk/app-id": "app-1"}),
        _pod("aaa"),
    ]
    picked = select_pod(pods, _app(app_id="app-1", name="aaa"))
    assert picked is not None and picked.name == "zzz"


def test_select_pod_name_fallback():
    pods = [_pod("aaa"), _pod("bbb", {"other": "x"})]
    picked = select_pod(pods, _app(app_id="app-1", name="aaa"))
    assert picked is not None and picked.name == "aaa"


def test_select_pod_running_only_and_deterministic():
    pods = [
        _pod("b", {"hwyuan.uk/app-id": "app-1"}),
        _pod("a", {"hwyuan.uk/app-id": "app-1"}),
        _pod("c", phase="Pending"),
    ]
    picked = select_pod(pods, _app(app_id="app-1"))
    assert picked is not None and picked.name == "a"


def test_select_pod_none():
    assert select_pod([_pod("x", phase="Pending")], _app()) is None
    assert select_pod([], _app()) is None


def test_parse_exit_status():
    assert parse_exit_status(b'{"status":"Success"}') == 0
    assert (
        parse_exit_status(
            b'{"status":"Failure","details":{"causes":[{"message":"7"}]}}'
        )
        == 7
    )
    assert parse_exit_status(b"not-json") is None
    assert parse_exit_status(b'{"status":"Failure"}') is None
    assert parse_exit_status(b"[1,2]") is None


# ---------------------------------------------------------------------------
# KubernetesExecSession：通道框架
# ---------------------------------------------------------------------------


def test_send_input_stdin_channel():
    ws = FakeWebSocket()
    s = _session(ws)
    run(s.send_input("ls\n"))
    assert ws.sent == [b"\x00ls\n"]


def test_resize_channel4_json():
    ws = FakeWebSocket()
    s = _session(ws)
    run(s.resize(120, 40))
    assert ws.sent[0][0] == 4
    assert json.loads(ws.sent[0][1:]) == {"Width": 120, "Height": 40}


def test_receive_output_streams():
    ws = FakeWebSocket([_frame(1, b"hello"), _frame(2, b"warn"), _frame(1, b"")])
    s = _session(ws)
    assert run(s.receive_output()) == "hello"
    assert run(s.receive_output()) == "warn"
    assert run(s.receive_output()) == ""  # 空幀不視為結束
    assert s.stdout_text() == "hello"
    assert s.stderr_text() == "warn"


def test_receive_output_error_channel_success():
    ws = FakeWebSocket([SUCCESS_STATUS])
    s = _session(ws)
    assert run(s.receive_output()) is None
    assert s.exit_code == 0
    assert run(s.receive_output()) is None  # 已結束：不再讀 ws


def test_receive_output_error_channel_exit_code():
    ws = FakeWebSocket([EXIT7_STATUS])
    s = _session(ws)
    run(s.receive_output())
    assert s.exit_code == 7


def test_receive_output_close_frame_ends():
    ws = FakeWebSocket([("CLOSE", b"")])
    s = _session(ws)
    assert run(s.receive_output()) is None
    assert s.exit_code is None


def test_wait_complete_exit_code():
    ws = FakeWebSocket([_frame(1, b"out"), EXIT7_STATUS])
    s = _session(ws)
    assert run(s.wait_complete(5)) == 7
    assert s.timed_out is False


def test_wait_complete_timeout():
    ws = FakeWebSocket()  # receive 永阻塞
    s = _session(ws)
    assert run(s.wait_complete(0.05)) is None
    assert s.timed_out is True


def test_close_idempotent_and_raises_after():
    ws = FakeWebSocket()
    s = _session(ws)
    run(s.close())
    run(s.close())  # 冪等
    assert ws.closed
    with pytest.raises(ExecError):
        run(s.send_input("x"))


def test_output_truncation():
    ws = FakeWebSocket([_frame(1, b"x" * 100)])
    s = _session(ws)
    run(s.receive_output())
    text = s.stdout_text(limit=10)
    assert text.startswith("x" * 10)
    assert text.endswith("...[truncated]")


# ---------------------------------------------------------------------------
# KubernetesExecClient：seam 注入
# ---------------------------------------------------------------------------


def test_open_session_exec_mode():
    ws = FakeWebSocket()
    client, calls = _seam_client(
        [_pod("p1", {"hwyuan.uk/app-id": "app-1"})], ws=ws
    )
    s = run(
        client.open_session(
            _app(app_id="app-1", name="p1", tenant_ns="t-x"),
            command=["sh"],
            container="c1",
        )
    )
    assert s.mode == "exec"
    assert s.pod_name == "p1"
    assert s.namespace == "t-x"
    assert calls == [
        {
            "pod": "p1",
            "ns": "t-x",
            "command": ["sh"],
            "container": "c1",
            "tty": True,
            "mode": "exec",
        }
    ]


def test_open_session_attach_mode():
    client, calls = _seam_client(
        [_pod("p1", {"hwyuan.uk/app-id": "app-1"})]
    )
    s = run(client.open_session(_app(app_id="app-1", tenant_ns="t-x"), command=[]))
    assert s.mode == "attach"
    assert s.command == []
    assert calls[0]["mode"] == "attach"


def test_open_session_pod_not_found():
    client, _ = _seam_client([_pod("p1", phase="Pending")])
    with pytest.raises(PodNotFoundError):
        run(client.open_session(_app(app_id="app-1", tenant_ns="t-x"), command=["sh"]))


def test_client_seams_must_pair():
    with pytest.raises(ValueError):
        KubernetesExecClient(pod_lister=lambda ns: None)  # type: ignore[arg-type]


def test_client_close_noop_with_seams():
    client, _ = _seam_client([])
    run(client.close())  # 不拋、不碰 kubernetes


# ---------------------------------------------------------------------------
# get_exec_client factory
# ---------------------------------------------------------------------------


def test_get_exec_client_default_mock(monkeypatch):
    monkeypatch.delenv("K8S_EXEC_BACKEND", raising=False)
    monkeypatch.setattr(k8s_exec, "_EXEC_CLIENT", None)
    c = k8s_exec.get_exec_client()
    assert isinstance(c, k8s_exec.NotImplementedExecClient)
    assert c.implements_real_exec is False


def test_get_exec_client_kubernetes_singleton(monkeypatch):
    monkeypatch.setenv("K8S_EXEC_BACKEND", "kubernetes")
    monkeypatch.setattr(k8s_exec, "_EXEC_CLIENT", None)
    try:
        c1 = k8s_exec.get_exec_client()
        c2 = k8s_exec.get_exec_client()
        assert isinstance(c1, KubernetesExecClient)
        assert c1 is c2  # singleton
        assert c1.implements_real_exec is True
    finally:
        run(k8s_exec.aclose_exec_client())
    assert k8s_exec._EXEC_CLIENT is None


def test_aclose_exec_client_noop_when_unset(monkeypatch):
    monkeypatch.setattr(k8s_exec, "_EXEC_CLIENT", None)
    run(k8s_exec.aclose_exec_client())  # 不拋
    assert k8s_exec._EXEC_CLIENT is None


def test_not_implemented_open_session_async(monkeypatch):
    c = k8s_exec.NotImplementedExecClient()
    with pytest.raises(NotImplementedError):
        run(c.open_session(_app(), command=[]))


# ---------------------------------------------------------------------------
# attach 端點（TestClient）
# ---------------------------------------------------------------------------


def test_attach_mock_backend_501(client, tenant, db_session, monkeypatch):
    monkeypatch.delenv("K8S_EXEC_BACKEND", raising=False)
    app_id = _create_app(client)
    resp = client.post(
        f"/v1/apps/{app_id}/attach", params={"command": "echo"}, headers=HDRS
    )
    assert resp.status_code == 501
    assert "尚未接線" in resp.json()["detail"]
    logs = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.attach", AuditLog.target == app_id)
        .all()
    )
    assert len(logs) == 1
    assert logs[0].detail["implemented"] is False


def test_attach_real_exec_command_mode(client, tenant, db_session, monkeypatch):
    app_id = _create_app(client, name="mk-cmd")
    app_row = db_session.query(App).filter(App.id == app_id).one()
    ws = FakeWebSocket([_frame(1, b"hi\n"), SUCCESS_STATUS])
    exec_client, calls = _seam_client(
        [_pod("p1", {"hwyuan.uk/app-id": app_row.id})], ws=ws
    )
    _patch_client(monkeypatch, exec_client)

    resp = client.post(
        f"/v1/apps/{app_id}/attach",
        params={"command": "echo hi", "timeout": 5},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["attached"] is True
    assert body["mode"] == "exec"
    assert body["pod"] == "p1"
    assert body["exit_code"] == 0
    assert body["stdout"] == "hi\n"
    assert body["timed_out"] is False
    assert calls[0]["command"] == ["echo", "hi"]
    logs = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.attach", AuditLog.target == app_id)
        .all()
    )
    assert len(logs) == 1
    assert logs[0].detail["implemented"] is True
    assert logs[0].detail["pod"] == "p1"


def test_attach_real_exec_probe_mode(client, tenant, db_session, monkeypatch):
    app_id = _create_app(client, name="mk-probe")
    app_row = db_session.query(App).filter(App.id == app_id).one()
    ws = FakeWebSocket()
    exec_client, calls = _seam_client(
        [_pod("p1", {"hwyuan.uk/app-id": app_row.id})], ws=ws
    )
    _patch_client(monkeypatch, exec_client)

    resp = client.post(f"/v1/apps/{app_id}/attach", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["attached"] is True
    assert body["mode"] == "attach"
    assert body["pod"] == "p1"
    assert calls[0]["command"] == []
    assert ws.closed is True  # finally 關閉 session


def test_attach_pod_not_found_404(client, tenant, monkeypatch):
    app_id = _create_app(client, name="mk-404")
    exec_client, _ = _seam_client([])
    _patch_client(monkeypatch, exec_client)
    resp = client.post(
        f"/v1/apps/{app_id}/attach", params={"command": "x"}, headers=HDRS
    )
    assert resp.status_code == 404
    assert "Running Pod" in resp.json()["detail"]


def test_attach_ws_error_502(client, tenant, db_session, monkeypatch):
    app_id = _create_app(client, name="mk-502")
    app_row = db_session.query(App).filter(App.id == app_id).one()
    exec_client, _ = _seam_client(
        [_pod("p1", {"hwyuan.uk/app-id": app_row.id})],
        opener_error=ConnectionError("boom"),
    )
    _patch_client(monkeypatch, exec_client)
    resp = client.post(
        f"/v1/apps/{app_id}/attach", params={"command": "x"}, headers=HDRS
    )
    assert resp.status_code == 502
    assert "ConnectionError" in resp.json()["detail"]


class _ConfigErrorClient:
    implements_real_exec = True

    async def open_session(self, app, *, command, container=None, tty=True):
        raise ExecClientConfigError("kubeconfig 缺失")


def test_attach_config_error_503(client, tenant, monkeypatch):
    app_id = _create_app(client, name="mk-503")
    _patch_client(monkeypatch, _ConfigErrorClient())
    resp = client.post(
        f"/v1/apps/{app_id}/attach", params={"command": "x"}, headers=HDRS
    )
    assert resp.status_code == 503
    assert "kubeconfig" in resp.json()["detail"]


def test_attach_timeout_validation(client, tenant, monkeypatch):
    app_id = _create_app(client, name="mk-timeout")
    exec_client, _ = _seam_client([])
    _patch_client(monkeypatch, exec_client)
    resp = client.post(
        f"/v1/apps/{app_id}/attach", params={"command": "x", "timeout": 0}, headers=HDRS
    )
    assert resp.status_code == 422