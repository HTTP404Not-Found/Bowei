"""Tests for the WebSocket logs/terminal router skeleton (task 1.40).

涵蓋：路由註冊、session 檢查（401/403/4404）、mock 日誌串流協定、
終端 echo/resize/close 協定與 audit log。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app as fastapi_app
from app.models import AuditLog

HDRS = {"X-Test-Sub": "test-sub-alice"}
OTHER_SUB = {"X-Test-Sub": "test-sub-nobody"}


def _collect_routes(routes, seen=None):
    """Recursively collect routes (FastAPI >=0.168 wraps routers lazily)."""
    seen = seen if seen is not None else []
    for r in routes:
        orig = getattr(r, "original_router", None)
        if orig is not None:
            _collect_routes(orig.routes, seen)
        else:
            seen.append(r)
    return seen


def _create_app(client, name="web", image="nginx:latest"):
    resp = client.post(
        "/v1/apps",
        json={
            "name": name,
            "image": image,
            "replicas": 1,
            "cpu_millicores": 250,
            "memory_mb": 256,
        },
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ---------------------------------------------------------------------------
# route registration
# ---------------------------------------------------------------------------


def test_stream_routes_registered():
    paths = [getattr(r, "path", None) for r in _collect_routes(fastapi_app.routes)]
    assert "/v1/apps/{app_id}/logs" in paths
    assert "/v1/apps/{app_id}/terminal" in paths


# ---------------------------------------------------------------------------
# session checks
# ---------------------------------------------------------------------------


def test_logs_rejected_without_auth(client: TestClient, tenant):
    app_id = _create_app(client)
    # No X-Test-Sub / bearer → handshake rejected before accept.
    with pytest.raises((WebSocketDisconnect, Exception)):
        with client.websocket_connect(f"/v1/apps/{app_id}/logs") as ws:
            ws.receive_json()


def test_logs_rejected_for_unknown_tenant(client: TestClient, tenant):
    app_id = _create_app(client)
    with pytest.raises((WebSocketDisconnect, Exception)):
        with client.websocket_connect(
            f"/v1/apps/{app_id}/logs", headers=OTHER_SUB
        ) as ws:
            ws.receive_json()


def test_logs_rejected_for_missing_app(client: TestClient, tenant):
    # Tenant exists but app does not → rejected (4404 path).
    with pytest.raises((WebSocketDisconnect, Exception)):
        with client.websocket_connect("/v1/apps/no-such-app/logs", headers=HDRS) as ws:
            ws.receive_json()


# ---------------------------------------------------------------------------
# logs streaming protocol
# ---------------------------------------------------------------------------


def test_logs_streams_mock_frames(client: TestClient, tenant):
    app_id = _create_app(client)
    with client.websocket_connect(
        f"/v1/apps/{app_id}/logs?follow=false&tail=3", headers=HDRS
    ) as ws:
        hello = ws.receive_json()
        assert hello == {"type": "hello", "app_id": app_id}

        logs = [ws.receive_json() for _ in range(3)]
        assert [entry["type"] for entry in logs] == ["log", "log", "log"]
        assert all("line" in entry and "timestamp" in entry for entry in logs)
        assert logs[0]["line"].endswith("第 1/3 行日誌")

        end = ws.receive_json()
        assert end == {"type": "stream_end", "reason": "eof"}


def test_logs_follow_waits_for_client_close(client: TestClient, tenant):
    app_id = _create_app(client)
    with client.websocket_connect(f"/v1/apps/{app_id}/logs", headers=HDRS) as ws:
        assert ws.receive_json()["type"] == "hello"
        # tail defaults to 100; mock emits 5 lines then blocks waiting for client.
        for i in range(5):
            entry = ws.receive_json()
            assert entry["type"] == "log"
            assert entry["line"].endswith(f"第 {i + 1}/5 行日誌")
        ws.send_text("stop")
        end = ws.receive_json()
        assert end == {"type": "stream_end", "reason": "closed"}


# ---------------------------------------------------------------------------
# terminal protocol + audit
# ---------------------------------------------------------------------------


def test_terminal_echo_resize_close(client: TestClient, tenant, db_session):
    app_id = _create_app(client)
    with client.websocket_connect(
        f"/v1/apps/{app_id}/terminal?cols=120&rows=40", headers=HDRS
    ) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        assert hello["app_id"] == app_id
        assert hello["pty"] == {"cols": 120, "rows": 40}

        ws.send_json({"type": "stdin", "data": "whoami"})
        out = ws.receive_json()
        assert out["type"] == "output"
        assert "whoami" in out["data"]

        ws.send_json({"type": "resize", "cols": 100, "rows": 30})
        resized = ws.receive_json()
        assert resized == {"type": "resized", "cols": 100, "rows": 30}

        ws.send_json({"type": "close"})
        closed = ws.receive_json()
        assert closed == {"type": "closed", "reason": "client"}

    logs = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.terminal.attach", AuditLog.target == app_id)
        .all()
    )
    assert len(logs) == 1
    assert logs[0].actor == "test-sub-alice"
    assert logs[0].detail["mock"] is True


def test_terminal_unknown_control_frame(client: TestClient, tenant):
    app_id = _create_app(client)
    with client.websocket_connect(f"/v1/apps/{app_id}/terminal", headers=HDRS) as ws:
        ws.receive_json()  # hello
        ws.send_json({"type": "bogus"})
        err = ws.receive_json()
        assert err["type"] == "error"
        assert "bogus" in err["detail"]
        # Connection stays usable: plain text is treated as stdin.
        ws.send_text("ls")
        out = ws.receive_json()
        assert out["type"] == "output"
        assert "ls" in out["data"]


def test_terminal_rejected_for_other_tenant(client: TestClient, tenant):
    app_id = _create_app(client)
    with pytest.raises((WebSocketDisconnect, Exception)):
        with client.websocket_connect(
            f"/v1/apps/{app_id}/terminal", headers=OTHER_SUB
        ) as ws:
            ws.receive_json()
