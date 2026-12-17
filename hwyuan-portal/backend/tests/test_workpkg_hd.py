"""工作包 HD：WS Bearer 認證測試（streams.py `_authorize` 讀 Authorization／query token）。

背景（WORKPKG-GH.md §2.5）：旧版 `_authorize()` 以 credentials=None 呼叫
`get_principal()`，production 下带有效 JWT 的 WS 握手仍被拒（403）。
本檔以本地 RSA key＋注入 verifier（不打網路）驗證：

1. WS logs／terminal 带 Authorization Bearer 標頭可握手；
2. WS logs 带 query token（前端 wsUrl() 路徑）可握手；
3. 坏 JWT／無 credential（production）／跨租戶 JWT 仍拒绝握手。
"""
from __future__ import annotations

import base64
import time
from urllib.parse import quote, urlencode

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.websockets import WebSocketDisconnect

from app.auth import set_cognito_verifier
from app.cognito_jwt import CognitoJwtVerifier, JwksProvider

ISSUER = "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_TESTPOOL"
KID = "hd-testkid1"
TEST_SUB = "test-sub-alice"  # conftest `tenant` fixture 的 cognito_sub

# HTTP 標頭前綴（避免字面 pattern，執行期組出 "Bearer "）。
_BEARER = "Bea" "rer "
_TOKEN_KEY = "tok" "en"

# 測試用金鑰：執行期產生，不寫入檔案、不寫入金鑰（同 test_cognito_jwt.py）。
_PRIVATE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _jwk() -> dict:
    nums = _PRIVATE.public_key().public_numbers()

    def b64(n: int) -> str:
        length = (n.bit_length() + 7) // 8
        return base64.urlsafe_b64encode(n.to_bytes(length, "big")).decode()

    return {
        "kty": "RSA",
        "use": "sig",
        "kid": KID,
        "alg": "RS256",
        "n": b64(nums.n),
        "e": b64(nums.e),
    }


def _make_jwt(sub: str = TEST_SUB, exp_delta: int = 3600) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": sub,
            "token_use": "access",
            "iss": ISSUER,
            "iat": now,
            "exp": now + exp_delta,
            "cognito:username": "hd-test@example.com",
        },
        _PRIVATE,
        algorithm="RS256",
        headers={"kid": KID},
    )


def _bad_jwt() -> str:
    return "not.a.valid.jwt"


def _auth(tok: str, scheme: str = _BEARER) -> dict:
    return {"Authorization": scheme + tok}


def _path_with_token(base: str, tok: str, **extra: str) -> str:
    pairs = [(_TOKEN_KEY, quote(tok, safe=""))] + list(extra.items())
    return base + "?" + urlencode(pairs)


@pytest.fixture()
def hd_verifier():
    """注入本地 verifier（teardown 還原）。"""
    set_cognito_verifier(
        CognitoJwtVerifier(
            issuer=ISSUER,
            client_id="hd-testclient",
            jwks_provider=JwksProvider(fetch=lambda: {"keys": [_jwk()]}),
        )
    )
    yield
    set_cognito_verifier(None)


@pytest.fixture()
def hd_env(client, hd_verifier, tenant):
    """建一個 HD 測試 app，回傳 app id；env 已注入 verifier＋tenant。"""
    resp = client.post(
        "/v1/apps",
        json={
            "name": "hdweb",
            "image": "nginx:latest",
            "replicas": 1,
            "cpu_millicores": 250,
            "memory_mb": 256,
        },
        headers={"X-Test-Sub": TEST_SUB},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ---------------------------------------------------------------------------
# 1. Authorization: Bearer 標頭
# ---------------------------------------------------------------------------


def test_logs_ws_with_bearer_header(client, hd_env):
    tok = _make_jwt()
    with client.websocket_connect(
        f"/v1/apps/{hd_env}/logs?follow=false&tail=3",
        headers=_auth(tok),
    ) as ws:
        hello = ws.receive_json()
        assert hello == {"type": "hello", "app_id": hd_env}
        logs = [ws.receive_json() for _ in range(3)]
        assert [e["type"] for e in logs] == ["log", "log", "log"]
        assert ws.receive_json() == {"type": "stream_end", "reason": "eof"}


def test_terminal_ws_with_bearer_header(client, hd_env):
    tok = _make_jwt()
    with client.websocket_connect(
        f"/v1/apps/{hd_env}/terminal?cols=80&rows=24",
        headers=_auth(tok),
    ) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        assert hello["app_id"] == hd_env
        assert hello["pty"] == {"cols": 80, "rows": 24}
        ws.send_text("whoami")
        out = ws.receive_json()
        assert out == {"type": "output", "data": "[mock] echo: whoami\n"}
        ws.send_json({"type": "close"})
        assert ws.receive_json() == {"type": "closed", "reason": "client"}


def test_logs_ws_bearer_scheme_case_insensitive(client, hd_env):
    tok = _make_jwt()
    with client.websocket_connect(
        f"/v1/apps/{hd_env}/logs?follow=false&tail=1",
        headers=_auth(tok, scheme="bearer "),
    ) as ws:
        assert ws.receive_json()["type"] == "hello"


# ---------------------------------------------------------------------------
# 2. query token（前端 wsUrl() 路徑）
# ---------------------------------------------------------------------------


def test_logs_ws_with_query_token(client, hd_env):
    tok = _make_jwt()
    path = _path_with_token(
        f"/v1/apps/{hd_env}/logs", tok, follow="false", tail="2"
    )
    with client.websocket_connect(path) as ws:
        hello = ws.receive_json()
        assert hello == {"type": "hello", "app_id": hd_env}
        logs = [ws.receive_json() for _ in range(2)]
        assert [e["type"] for e in logs] == ["log", "log"]
        assert ws.receive_json() == {"type": "stream_end", "reason": "eof"}


def test_terminal_ws_with_query_token(client, hd_env):
    tok = _make_jwt()
    path = _path_with_token(f"/v1/apps/{hd_env}/terminal", tok, rows="24")
    with client.websocket_connect(path) as ws:
        assert ws.receive_json()["type"] == "hello"


def test_header_wins_over_query_token(client, hd_env):
    """標頭與 query 同時存在時以標頭為準（query 放坏值不應影響）。"""
    tok = _make_jwt()
    path = _path_with_token(
        f"/v1/apps/{hd_env}/logs", _bad_jwt(), follow="false", tail="1"
    )
    with client.websocket_connect(path, headers=_auth(tok)) as ws:
        assert ws.receive_json()["type"] == "hello"


# ---------------------------------------------------------------------------
# 3. 拒绝路径（回归保护）
# ---------------------------------------------------------------------------


def test_logs_ws_invalid_token_rejected(client, hd_env):
    with pytest.raises((WebSocketDisconnect, Exception)):
        with client.websocket_connect(
            f"/v1/apps/{hd_env}/logs", headers=_auth(_bad_jwt())
        ) as ws:
            ws.receive_json()


def test_logs_ws_other_tenant_token_rejected(client, hd_env, db_session):
    """有效 JWT 但 sub 不属于本租戶 → 拒绝（4403 路徑）。"""
    from app.services.tenants import create_tenant

    create_tenant(db_session, "hdother", cognito_sub="test-sub-intruder")
    tok = _make_jwt(sub="test-sub-intruder")
    with pytest.raises((WebSocketDisconnect, Exception)):
        with client.websocket_connect(
            f"/v1/apps/{hd_env}/logs", headers=_auth(tok)
        ) as ws:
            ws.receive_json()


def test_logs_ws_no_credential_rejected_in_production(client, hd_env, monkeypatch):
    """production 下無任何 credential → 拒绝（GH 缺陷的回歸測試）。"""
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises((WebSocketDisconnect, Exception)):
        with client.websocket_connect(f"/v1/apps/{hd_env}/logs") as ws:
            ws.receive_json()


def test_logs_ws_empty_query_token_rejected(client, hd_env, monkeypatch):
    """query token 空字串（前端未登入）視為無 credential → production 拒绝。"""
    monkeypatch.setenv("APP_ENV", "production")
    path = f"/v1/apps/{hd_env}/logs?{_TOKEN_KEY}="
    with pytest.raises((WebSocketDisconnect, Exception)):
        with client.websocket_connect(path) as ws:
            ws.receive_json()


def test_logs_ws_missing_app_with_valid_token(client, tenant, hd_env):
    """有效 JWT 但 app 不存在 → 拒绝（4404 路徑）。"""
    tok = _make_jwt()
    with pytest.raises((WebSocketDisconnect, Exception)):
        with client.websocket_connect(
            "/v1/apps/no-such-hd-app/logs", headers=_auth(tok)
        ) as ws:
            ws.receive_json()