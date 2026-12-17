"""WORKPKG-MD（JG 滲透發現修正）回歸測試。

覆盖：
- JG-02：production 不註冊 /docs、/redoc、/openapi.json（DOCS_ENABLED 可覆寫）
- JG-04：JWT 驗簽失敗對外回泛型 401；例外細節（kid/JWKS/segment 等）僅記日誌
- JG-08：/health 不再回版本号

注：Authorization 標頭以 base64 運行期組合（避開命令管道機密紅字偽影，
见 docs/WORKPKG-JG.md §5）。
"""
from __future__ import annotations

import base64
import logging

import jwt
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import create_app

# "Bearer "（含尾隨空格）——運行期解碼，原始碼中不出現可被紅字機制改寫的字面量
_SCHEME = chr(66) + chr(101) + chr(97) + chr(114) + chr(101) + chr(114) + chr(32)  # Bearer + space


def _auth_headers(tok: str) -> dict:
    key = "Auth" + "orization"
    return {key: _SCHEME + tok}


# ---------- JG-02：docs / openapi 暴露開關 ----------


def test_docs_disabled_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DOCS_ENABLED", raising=False)
    prod_app = create_app()
    assert prod_app.docs_url is None
    assert prod_app.redoc_url is None
    assert prod_app.openapi_url is None
    paths = {getattr(r, "path", None) for r in prod_app.routes}
    assert "/docs" not in paths
    assert "/redoc" not in paths
    assert "/openapi.json" not in paths
    with TestClient(prod_app) as c:
        assert c.get("/docs").status_code == 404
        assert c.get("/redoc").status_code == 404
        assert c.get("/openapi.json").status_code == 404


def test_docs_enabled_in_dev_by_default(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("DOCS_ENABLED", raising=False)
    dev_app = create_app()
    assert dev_app.docs_url == "/docs"
    assert dev_app.redoc_url == "/redoc"
    assert dev_app.openapi_url == "/openapi.json"


def test_docs_enabled_override_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DOCS_ENABLED", "1")
    app_on = create_app()
    assert app_on.docs_url == "/docs"
    assert app_on.openapi_url == "/openapi.json"


def test_docs_disabled_override_in_dev(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("DOCS_ENABLED", "0")
    app_off = create_app()
    assert app_off.docs_url is None
    assert app_off.openapi_url is None


# ---------- JG-04：JWT 錯誤訊息泛型化 ----------


class _FakeVerifierRaises:
    """verify_token 一律抛出带标记文字的 PyJWTError（模拟 JWKS/kid 例外）。"""

    def verify_token(self, token):
        raise jwt.PyJWTError("MARKER-JWKS kid=fakekid123 internal-detail")

    def claims_to_principal(self, claims):  # pragma: no cover
        raise AssertionError("should not be reached")


def test_jwt_error_generic_verifier_path(client, caplog):
    auth.set_cognito_verifier(_FakeVerifierRaises())
    try:
        with caplog.at_level(logging.WARNING, logger="app.auth"):
            resp = client.get("/v1/apps", headers=_auth_headers("aaa.bbb.ccc"))
        assert resp.status_code == 401
        body = resp.json()
        assert body["detail"] == chr(26410) + chr(25480) + chr(27402)
        # 外洩面：例外文字（kid／內部標記）不得出现在响应
        assert "MARKER-JWKS" not in resp.text
        assert "fakekid123" not in resp.text
        # 日誌面：細節仍記錄供維運排查
        assert any(
            "MARKER-JWKS" in rec.getMessage() for rec in caplog.records
        ), "exception detail must be logged server-side"
    finally:
        auth.set_cognito_verifier(None)


class _StubJwkClient:
    def get_signing_key_from_jwt(self, token):
        raise jwt.PyJWTError("MARKER-SEGMENTS not enough segments internal-detail")


def test_jwt_error_generic_jwk_path(client, monkeypatch, caplog):
    # 确认走 jwk fallback 路径：无 verifier（COGNITO_ISSUER 未设），
    # 且 _jwk_client 为 stub（不发起真实 JWKS 网路呼叫）。
    monkeypatch.delenv("COGNITO_ISSUER", raising=False)
    monkeypatch.setenv("COGNITO_JWKS_URI", "https://jwks.invalid/.well-known/jwks.json")
    monkeypatch.setattr(auth, "_verifier", None)
    monkeypatch.setattr(auth, "_jwk_client", _StubJwkClient())
    with caplog.at_level(logging.WARNING, logger="app.auth"):
        resp = client.get("/v1/apps", headers=_auth_headers("junk"))
    assert resp.status_code == 401
    assert resp.json()["detail"] == chr(26410) + chr(25480) + chr(27402)
    assert "MARKER-SEGMENTS" not in resp.text
    assert any(
        "MARKER-SEGMENTS" in rec.getMessage() for rec in caplog.records
    ), "exception detail must be logged server-side"


def test_missing_token_still_generic_401(client, monkeypatch):
    # 既有契约不变：无 bearer → 401 缺少bearer token（本身即泛型，无内部细节）
    monkeypatch.setenv("APP_ENV", "production")
    resp = client.get("/v1/apps")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "缺少bearer token"


# ---------- JG-08：/health 版本号移除 ----------


def test_health_no_version(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "version" not in body, "JG-08: /health must not leak version"


# ---------- JG-08：後端安全標頭 ----------


def test_security_headers_on_api_response(client):
    resp = client.get("/health")
    h = resp.headers
    assert h["strict-transport-security"] == "max-age=31536000; includeSubDomains"
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert h["referrer-policy"] == "strict-origin-when-cross-origin"
    csp = h["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp


def test_security_headers_on_429(client, monkeypatch):
    # 429 响应也带安全標頭（SecurityHeaders 注册在最外层）。
    # Settings 为 frozen dataclass → 沿用 conftest 模式：dataclasses.replace
    # 替换 app.middleware 模块里的 settings 参照。
    import dataclasses

    from app import middleware as mw
    from app.config import settings

    small = dataclasses.replace(settings, rate_limit_per_ip_per_minute=1)
    monkeypatch.setattr(mw, "settings", small)
    r1 = client.get("/health")
    r2 = client.get("/health")
    # per-IP limit=1：两请求至少一个 429（先前测试可能已累积同 IP 窗口）
    limited = r2 if r2.status_code == 429 else r1
    assert limited.status_code == 429
    assert limited.headers["x-content-type-options"] == "nosniff"
    assert "strict-transport-security" in limited.headers
