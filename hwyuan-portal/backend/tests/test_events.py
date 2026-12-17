"""SSE event stream tests (task 1.43d)."""
from __future__ import annotations

import asyncio
import json
import threading
import time

import pytest

from app.routers import events as events_router
from app.services.events import (
    Event,
    EventBus,
    bus,
    event_stream,
    sanitize_payload,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}


# ---------- unit tests (no HTTP) ----------
def test_sanitize_payload_strips_node_keys():
    payload = {
        "app_id": "x",
        "node": "node-1",
        "hostname": "ip-10-0-0-1",
        "instance_id": "i-abc",
        "node_ip": "10.0.0.1",
        "safe": 1,
    }
    clean = sanitize_payload(payload)
    assert clean == {"app_id": "x", "safe": 1}


def test_event_stream_yields_data_and_heartbeat():
    async def run():
        q = asyncio.Queue()
        frames = []
        gen = event_stream(q, heartbeat_seconds=0.05, sanitize=True)
        q.put_nowait(Event(type="t", payload={"node": "n1", "k": "v"}))
        async for frame in gen:
            frames.append(frame)
            if len(frames) >= 3:  # 1 data + 1 heartbeat + 1 more
                break
        assert frames[0].startswith("data: ")
        data = json.loads(frames[0][len("data: "):])
        assert data["payload"] == {"k": "v"}  # node stripped for tenants
        assert any(f == ": heartbeat\n\n" for f in frames[1:])

    asyncio.run(run())


def test_event_bus_fanout_and_unsubscribe():
    async def run():
        b = EventBus()
        q1 = b.subscribe("tenant-1")
        q2 = b.subscribe("*")
        assert b.subscriber_count("tenant-1") == 1
        b.publish(Event(type="x", tenant_id="tenant-1"))
        assert not q1.empty()
        assert not q2.empty()
        b.unsubscribe("tenant-1", q1)
        assert b.subscriber_count("tenant-1") == 0
        b.publish(Event(type="y", tenant_id="tenant-1"))
        assert q1.qsize() == 1  # unchanged after unsubscribe
        assert q2.qsize() == 2  # admin sees everything

    asyncio.run(run())


# ---------- HTTP tests ----------
def test_tenant_stream_requires_auth(client):
    resp = client.get("/v1/events/stream")
    assert resp.status_code == 401


def test_tenant_stream_requires_existing_tenant(client):
    resp = client.get("/v1/events/stream", headers={"X-Test-Sub": "nobody"})
    assert resp.status_code == 404


def test_admin_stream_requires_operator(client):
    resp = client.get("/v1/admin/events/stream", headers=HDRS)
    assert resp.status_code == 403


def _fast_heartbeat(monkeypatch):
    monkeypatch.setattr(events_router, "heartbeat_seconds", lambda: 0.05)


def test_tenant_stream_delivers_sanitized_events(client, tenant, monkeypatch):
    _fast_heartbeat(monkeypatch)

    def _publish():
        time.sleep(0.3)
        bus.publish(
            Event(
                type="app.created",
                tenant_id=tenant.id,
                payload={"app_id": "a1", "node": "node-1", "name": "web"},
            )
        )

    t = threading.Thread(target=_publish, daemon=True)
    t.start()
    got = False
    with client.stream("GET", "/v1/events/stream", headers=HDRS) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("data: "):
                data = json.loads(line[len("data: "):])
                assert data["type"] == "app.created"
                assert "node" not in data["payload"]
                assert data["payload"]["app_id"] == "a1"
                got = True
                break
    t.join(timeout=5)
    assert got


def test_tenant_stream_ignores_other_tenants_events(client, tenant, monkeypatch):
    _fast_heartbeat(monkeypatch)

    def _publish():
        time.sleep(0.3)
        bus.publish(Event(type="secret", tenant_id="other-tenant", payload={"x": 1}))

    t = threading.Thread(target=_publish, daemon=True)
    t.start()
    saw_other = False
    frames_seen = 0
    with client.stream("GET", "/v1/events/stream", headers=HDRS) as r:
        for line in r.iter_lines():
            if line.startswith("data: "):
                data = json.loads(line[len("data: "):])
                if data.get("tenant_id") == "other-tenant":
                    saw_other = True
                    break
            frames_seen += 1
            if frames_seen > 40:  # heartbeats only; stop to avoid hanging
                break
    t.join(timeout=5)
    assert not saw_other