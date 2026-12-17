"""In-memory SSE event bus (task 1.43d).

Design notes:
- One process-local bus is enough for the skeleton; production would back
  this with a shared store (e.g. Redis) so multiple portal-api replicas can
  fan out. The interface stays the same.
- Tenant subscribers only ever receive their own events; payloads are
  sanitized so node names / hostnames are never leaked to tenants.
- The admin stream receives everything, including node fields.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

# Keys that must never reach a tenant stream (1.43d DoD).
NODE_KEYS = frozenset(
    {"node", "node_name", "nodename", "hostname", "host", "instance_id", "node_ip"}
)

HISTORY_LIMIT = 200


def sanitize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Strip node-identifying keys from an event payload."""
    return {k: v for k, v in payload.items() if k.lower() not in NODE_KEYS}


@dataclass
class Event:
    type: str
    tenant_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "tenant_id": self.tenant_id,
            "payload": self.payload,
            "created_at": self.created_at.isoformat(),
        }


class EventBus:
    """Fan-out bus keyed by subscription channel.

    Channels: a tenant id (tenant stream) or ``"*"`` (admin stream).
    """

    def __init__(self) -> None:
        self._subs: dict[str, list[tuple[asyncio.Queue, asyncio.AbstractEventLoop]]] = {}
        self.history: list[Event] = []

    def subscribe(self, channel: str, replay: bool = False, replay_limit: int = 50) -> asyncio.Queue:
        """訂閱 channel。``replay=True`` 時先把既有 history（該 channel 最新
        ``replay_limit`` 筆）塞進佇列——CH1：前端一開事件區就看得見近期動作，
        不再永遠空白。回放同樣经过 event_stream 的 sanitize（租戶流不洩漏
        node 欄位）。"""
        queue: asyncio.Queue = asyncio.Queue()
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # pragma: no cover - defensive
            loop = None
        self._subs.setdefault(channel, []).append((queue, loop))
        if replay:
            past = [
                e for e in self.history
                if channel == "*" or e.tenant_id == channel
            ][-replay_limit:]
            for e in past:
                queue.put_nowait(e)
        return queue

    def unsubscribe(self, channel: str, queue: asyncio.Queue) -> None:
        entries = self._subs.get(channel, [])
        self._subs[channel] = [e for e in entries if e[0] is not queue]
        if not self._subs[channel]:
            self._subs.pop(channel, None)

    def publish(self, event: Event) -> None:
        self.history.append(event)
        if len(self.history) > HISTORY_LIMIT:
            self.history = self.history[-HISTORY_LIMIT:]
        channels = {event.tenant_id, "*"} - {None}
        for channel in channels:
            for queue, loop in list(self._subs.get(channel, [])):
                if loop is not None and loop.is_running():
                    try:
                        current = asyncio.get_running_loop()
                    except RuntimeError:
                        current = None
                    if current is loop:
                        queue.put_nowait(event)
                    else:
                        loop.call_soon_threadsafe(queue.put_nowait, event)
                else:  # pragma: no cover - loop gone; drop silently
                    pass

    def subscriber_count(self, channel: str) -> int:
        return len(self._subs.get(channel, []))


bus = EventBus()


async def event_stream(
    queue: asyncio.Queue,
    heartbeat_seconds: float,
    sanitize: bool,
):
    """Yield SSE frames: events as ``data:`` lines, heartbeats as comments."""
    while True:
        try:
            event = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
        except asyncio.TimeoutError:
            yield ": heartbeat\n\n"
            continue
        data = event.to_dict()
        if sanitize:
            data["payload"] = sanitize_payload(data.get("payload") or {})
        yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def sse_response_kwargs() -> dict[str, str]:
    return {
        "media_type": "text/event-stream",
        "headers": {
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    }