"""Rate limiting middleware: per IP and per tenant (task 1.31)."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Simple in-memory sliding-window limiter.

    In production this is backed by ALB/WAF plus a shared store; this
    middleware provides the API-level guarantee and is testable.

    A9 fix (WORKPKG-HW): the per-IP key must never come from a
    client-controlled ``X-Forwarded-For`` leftmost value (trivially
    spoofable → unlimited bypass). Resolution order:

    1. ``settings.rate_limit_trusted_proxy_count == 0`` (default):
       use ``request.client.host`` — the TCP peer address, which the
       client cannot forge. XFF is ignored entirely.
    2. ``N > 0``: the app sits behind N trusted reverse proxies that
       append the real client IP to XFF; take the Nth value from the
       RIGHT (``parts[-N]``), which the last trusted proxy controls.
       Falls back to ``request.client.host`` when the header is
       missing or too short.
    """

    def __init__(self, app):
        super().__init__(app)
        self._ip_hits: dict[str, deque[float]] = defaultdict(deque)
        self._tenant_hits: dict[str, deque[float]] = defaultdict(deque)

    @staticmethod
    def _prune(window: deque[float], now: float, limit: int) -> None:
        cutoff = now - 60.0
        while window and window[0] < cutoff:
            window.popleft()

    def _client_ip(self, request: Request) -> str:
        """Resolve the unspoofable per-IP key for this request."""
        peer = request.client.host if request.client else "unknown"
        trusted = getattr(settings, "rate_limit_trusted_proxy_count", 0)
        if trusted <= 0:
            return peer
        xff = request.headers.get("x-forwarded-for", "")
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if len(parts) >= trusted:
            # Nth from the right = written by the last trusted proxy.
            return parts[-trusted]
        return peer

    async def dispatch(self, request: Request, call_next):
        now = time.monotonic()

        # Per-IP limit (trusted source only — see _client_ip / A9).
        ip = self._client_ip(request)
        ip_window = self._ip_hits[ip]
        self._prune(ip_window, now, settings.rate_limit_per_ip_per_minute)
        if len(ip_window) >= settings.rate_limit_per_ip_per_minute:
            return JSONResponse(
                status_code=429,
                content={"detail": "IP 速率超過限制"},
                headers={"Retry-After": "60"},
            )
        ip_window.append(now)

        # Per-tenant limit (keyed on X-Test-Sub or Authorization subject
        # when available; otherwise skipped).
        tenant_key = request.headers.get("X-Tenant-Id") or request.headers.get("X-Test-Sub")
        if tenant_key:
            tw = self._tenant_hits[tenant_key]
            self._prune(tw, now, settings.rate_limit_per_tenant_per_minute)
            if len(tw) >= settings.rate_limit_per_tenant_per_minute:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "租戶速率超過限制"},
                    headers={"Retry-After": "60"},
                )
            tw.append(now)

        response: Response = await call_next(request)
        return response


# ---------- JG-08（WORKPKG-MD）：安全標頭 ----------

# 後端（API 面）安全標頭。前端 next.config headers() 經本地實測**不会**套用到
# rewrite 代理路徑（/api/*），故 API 面標頭由後端自身發出；頁面面向由前端發出。
# 值採 setdefault 語義：已存在的同名標頭（例如上游 ALB 注入者）不會被覆寫。
SECURITY_HEADERS = {
    "strict-transport-security": "max-age=31536000; includeSubDomains",
    # API 只回 JSON／錯誤體，無需任何資源載入 → default-src 'none' 最嚴。
    "content-security-policy": (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
        "form-action 'none'; frame-src 'none'; object-src 'none'"
    ),
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "strict-origin-when-cross-origin",
}


class SecurityHeadersMiddleware:
    """Pure-ASGI middleware：對每個 HTTP 回應附加安全標頭（不覆寫既有標頭）。

    註冊為最外層（最後 add_middleware）→ 429／錯誤回應也帶標頭。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                existing = {k.decode("latin-1").lower() for k, _ in headers}
                for name, value in SECURITY_HEADERS.items():
                    if name not in existing:
                        headers.append((name.encode("latin-1"), value.encode("latin-1")))
            await send(message)

        await self.app(scope, receive, send_wrapper)
