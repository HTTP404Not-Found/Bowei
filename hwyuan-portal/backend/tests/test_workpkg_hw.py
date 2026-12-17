"""A9 regression tests (WORKPKG-HW): XFF-spoofing must not bypass per-IP
rate limiting; 429 behaviour is pinned.

背景：pentest A9 — `middleware.py` 直接取 X-Forwarded-For 第一值作为
per-IP 鍵（客戶端完全可控），limit=3 時带 7 個不同偽造 XFF 值全部 200。
修正後 per-IP 鍵只來自可信來源：

- 預設（`rate_limit_trusted_proxy_count=0`）：`request.client.host`
  （TCP peer，不可偽造），完全忽略 XFF。
- `N>0`：取 XFF **右起第 N 值**（最後一個可信 proxy 寫入的值）。
"""
from __future__ import annotations

import dataclasses

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app import middleware as mw
from app.config import settings
from app.middleware import RateLimitMiddleware


def _build_client(monkeypatch, client_host: str, *, ip_limit: int, trusted_proxies: int):
    """Minimal app with the real middleware + a controllable TCP peer.

    Uses the same monkeypatch mechanism as conftest: swaps the settings
    reference inside ``app.middleware`` for the duration of the test.
    """
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)

    @app.get("/ping")
    def ping():
        return {"ok": True}

    small = dataclasses.replace(
        settings,
        rate_limit_per_ip_per_minute=ip_limit,
        rate_limit_per_tenant_per_minute=1000000,
        rate_limit_trusted_proxy_count=trusted_proxies,
    )
    monkeypatch.setattr(mw, "settings", small)
    return TestClient(app, client=(client_host, 55555))


class TestXffSpoofDoesNotBypass:
    """A9 原始挑釁：同一 TCP client 带不同偽造 XFF 值不得繞過限流。"""

    def test_seven_forged_xff_values_all_hit_same_bucket(self, monkeypatch):
        # pentest 重現：limit=3、7 個不同偽造 XFF；修正前全部 200。
        client = _build_client(monkeypatch, "203.0.113.66", ip_limit=3, trusted_proxies=0)
        statuses = []
        for i in range(7):
            resp = client.get("/ping", headers={"x-forwarded-for": f"10.0.0.{i}"})
            statuses.append(resp.status_code)
        assert statuses == [200, 200, 200, 429, 429, 429, 429], statuses

    def test_xff_ignored_entirely_even_with_multi_value_header(self, monkeypatch):
        client = _build_client(monkeypatch, "198.51.100.7", ip_limit=2, trusted_proxies=0)
        hdr = {"x-forwarded-for": "1.1.1.1, 2.2.2.2, 3.3.3.3"}
        assert client.get("/ping", headers=hdr).status_code == 200
        assert client.get("/ping", headers=hdr).status_code == 200
        # 换一組完全不同的偽造值，仍是同一 TCP peer → 429。
        hdr2 = {"x-forwarded-for": "9.9.9.9, 8.8.8.8"}
        assert client.get("/ping", headers=hdr2).status_code == 429

    def test_different_tcp_peers_get_separate_buckets(self, monkeypatch):
        # 不同 client host 互不影響（限流不是全域封鎖）。
        c1 = _build_client(monkeypatch, "203.0.113.1", ip_limit=1, trusted_proxies=0)
        c2 = _build_client(monkeypatch, "203.0.113.2", ip_limit=1, trusted_proxies=0)
        assert c1.get("/ping").status_code == 200
        assert c2.get("/ping").status_code == 200
        assert c1.get("/ping").status_code == 429


class TestTrustedProxyChain:
    """trusted_proxies=N>0：取 XFF 右起第 N 值（proxy 写入端）。"""

    def test_rightmost_value_is_the_key_not_leftmost(self, monkeypatch):
        # ALB 模式：client 自帶偽造左值，proxy 附加真实 client 在右側。
        client = _build_client(monkeypatch, "10.0.0.2", ip_limit=2, trusted_proxies=1)
        hdr_a = {"x-forwarded-for": "6.6.6.6, 198.51.100.9"}
        hdr_b = {"x-forwarded-for": "7.7.7.7, 198.51.100.9"}  # 同真实 client
        hdr_c = {"x-forwarded-for": "8.8.8.8, 198.51.100.10"}  # 不同 client
        assert client.get("/ping", headers=hdr_a).status_code == 200
        assert client.get("/ping", headers=hdr_b).status_code == 200  # 同桶
        assert client.get("/ping", headers=hdr_c).status_code == 200  # 新桶
        # 同真实 client 再来 → 超 limit=2 → 429（左值偽造無效）。
        assert client.get("/ping", headers=hdr_a).status_code == 429

    def test_short_or_missing_xff_falls_back_to_peer(self, monkeypatch):
        client = _build_client(monkeypatch, "192.0.2.50", ip_limit=2, trusted_proxies=2)
        # XFF 只有 1 值 < trusted=2 → fallback 到 peer。
        hdr = {"x-forwarded-for": "5.5.5.5"}
        assert client.get("/ping", headers=hdr).status_code == 200
        assert client.get("/ping", headers=hdr).status_code == 200
        assert client.get("/ping", headers=hdr).status_code == 429
        # 无 XFF → 一样吃 peer 桶（上面已用满，任何请求都 429）。
        assert client.get("/ping").status_code == 429


class TestRateLimit429Contract:
    """429 回應契约（回归锁定）。"""

    def test_429_body_and_retry_after_header(self, monkeypatch):
        client = _build_client(monkeypatch, "203.0.113.99", ip_limit=1, trusted_proxies=0)
        assert client.get("/ping").status_code == 200
        resp = client.get("/ping")
        assert resp.status_code == 429
        assert resp.headers.get("retry-after") == "60"
        assert resp.json() == {"detail": "IP 速率超過限制"}

    def test_limit_one_blocks_from_first_excess_request(self, monkeypatch):
        client = _build_client(monkeypatch, "203.0.113.100", ip_limit=1, trusted_proxies=0)
        codes = [client.get("/ping").status_code for _ in range(5)]
        assert codes == [200, 429, 429, 429, 429]