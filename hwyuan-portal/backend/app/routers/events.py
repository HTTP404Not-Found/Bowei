"""SSE event streams (task 1.43d).

- GET /v1/events/stream        tenant stream: only the caller's own events,
                               payloads sanitized (no node names).
- GET /v1/admin/events/stream  operator stream: all events, node fields kept.

Heartbeat interval defaults to 20 seconds (DoD), configurable via
SSE_HEARTBEAT_SECONDS.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal, require_operator
from app.config import settings
from app.db import get_db
from app.models import Tenant
from app.services.events import bus, event_stream, sse_response_kwargs

router = APIRouter(tags=["events"])
admin_router = APIRouter(prefix="/v1/admin", tags=["events"])


def heartbeat_seconds() -> float:
    """Indirection point so tests can shorten the interval."""
    return float(settings.sse_heartbeat_seconds)


def _tenant_for(principal, db: Session) -> Tenant:
    tenant = (
        db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    )
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


def _stream_response(channel: str, sanitize: bool) -> StreamingResponse:
    queue = bus.subscribe(channel, replay=True)  # CH1：補播近期 history，事件區不再空白

    async def generator():
        try:
            async for frame in event_stream(queue, heartbeat_seconds(), sanitize):
                yield frame
        finally:
            bus.unsubscribe(channel, queue)

    return StreamingResponse(generator(), **sse_response_kwargs())


@router.get("/v1/events/stream")
async def stream_events(
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _tenant_for(principal, db)
    return _stream_response(tenant.id, sanitize=True)


@admin_router.get("/events/stream")
async def stream_admin_events(operator=Depends(require_operator)):
    return _stream_response("*", sanitize=False)