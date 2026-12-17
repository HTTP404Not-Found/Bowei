"""app/cognito_jwt.py 測試：本地 RSA key + 本地 JWKS fixture，不打網路。

覆蓋：合法 token、過期、錯 iss、錯簽章、未知 kid、缺 header、
dependency 整合（200/401）、JWKS 注入（fetch 可注入）、from_env 缺變數。
"""
from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.cognito_jwt import (
    CognitoJwtVerifier,
    JwksProvider,
    get_current_user,
    set_verifier,
)
from app.schemas import Principal

ISSUER = "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_TESTPOOL"
CLIENT_ID = "testclientid000000000000000"
KID = "testkid1"

# 測試用金鑰：執行期產生，不寫入檔案、不寫入金鑰。
_PRIVATE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIVATE2 = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _jwk_from_private(key, kid: str = KID) -> dict:
    import base64

    nums = key.public_key().public_numbers()

    def b64(n: int) -> str:
        length = (n.bit_length() + 7) // 8
        return base64.urlsafe_b64encode(n.to_bytes(length, "big")).decode()

    return {
        "kty": "RSA",
        "use": "sig",
        "kid": kid,
        "alg": "RS256",
        "n": b64(nums.n),
        "e": b64(nums.e),
    }


@pytest.fixture()
def jwks_fixture() -> dict:
    return {"keys": [_jwk_from_private(_PRIVATE)]}


def make_verifier(jwks: dict, issuer: str = ISSUER) -> CognitoJwtVerifier:
    return CognitoJwtVerifier(
        issuer=issuer,
        client_id=CLIENT_ID,
        jwks_provider=JwksProvider(fetch=lambda: jwks),
    )


def make_token(
    private_key=_PRIVATE,
    kid: str = KID,
    issuer: str = ISSUER,
    exp_delta: int = 3600,
    **claims,
) -> str:
    now = int(time.time())
    base = {
        "sub": "28e123b0-test-sub",
        "token_use": "access",  # AccessToken 無 aud claim
        "iss": issuer,
        "iat": now,
        "exp": now + exp_delta,
        "cognito:username": "test@example.com",
        "email": "test@example.com",
    }
    base.update(claims)
    return jwt.encode(base, private_key, algorithm="RS256", headers={"kid": kid})


@pytest.fixture()
def app_client(jwks_fixture):
    """小型 FastAPI app，路由用 get_current_user dependency。"""
    app = FastAPI()

    @app.get("/me")
    def me(user: Principal = Depends(get_current_user)):
        return {"sub": user.sub, "email": user.email}

    set_verifier(make_verifier(jwks_fixture))
    client = TestClient(app)
    yield client
    set_verifier(None)


# ---------- 1. 合法 token ----------

def test_valid_access_token_no_aud(jwks_fixture):
    v = make_verifier(jwks_fixture)
    token = make_token()
    claims = v.verify_token(token)
    assert claims["sub"] == "28e123b0-test-sub"
    assert claims["token_use"] == "access"
    assert "aud" not in claims  # AccessToken 無 aud，verify_aud 关闭仍可验


def test_valid_token_via_dependency(app_client):
    token = make_token()
    resp = app_client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"sub": "28e123b0-test-sub", "email": "test@example.com"}


# ---------- 2. 過期 ----------

def test_expired_token_rejected(jwks_fixture):
    v = make_verifier(jwks_fixture)
    token = make_token(exp_delta=-60)
    with pytest.raises(jwt.ExpiredSignatureError):
        v.verify_token(token)


def test_expired_token_dependency_401(app_client):
    token = make_token(exp_delta=-60)
    resp = app_client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


# ---------- 3. 錯 iss ----------

def test_wrong_issuer_rejected(jwks_fixture):
    v = make_verifier(jwks_fixture)
    token = make_token(issuer="https://cognito-idp.us-west-2.amazonaws.com/us-west-2_OTHER")
    with pytest.raises(jwt.InvalidIssuerError):
        v.verify_token(token)


def test_wrong_issuer_dependency_401(app_client):
    token = make_token(issuer="https://example.com/wrong")
    resp = app_client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


# ---------- 4. 錯簽章 ----------

def test_wrong_signature_rejected(jwks_fixture):
    v = make_verifier(jwks_fixture)
    token = make_token(private_key=_PRIVATE2)  # 用另一把 key 簽
    with pytest.raises(jwt.InvalidSignatureError):
        v.verify_token(token)


def test_alg_none_rejected(jwks_fixture):
    v = make_verifier(jwks_fixture)
    # 手工构造 unsigned token（header alg=none）
    import base64
    import json

    def enc(part):
        return base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=")

    token = f'{enc({"alg": "none", "kid": KID, "typ": "JWT"})}.{enc({"sub": "x"})}.'
    with pytest.raises(jwt.PyJWTError):
        v.verify_token(token)


# ---------- 5. 未知 kid / 缺 header ----------

def test_unknown_kid_rejected(jwks_fixture):
    v = make_verifier(jwks_fixture)
    token = make_token(kid="unknownkid")
    with pytest.raises(jwt.InvalidTokenError):
        v.verify_token(token)


def test_missing_bearer_header_401(app_client):
    resp = app_client.get("/me")
    assert resp.status_code == 401


# ---------- 6. JWKS 注入（不打網路） ----------

def test_jwks_fetch_is_injected(jwks_fixture):
    calls = []

    def fetch():
        calls.append(1)
        return jwks_fixture

    v = CognitoJwtVerifier(
        issuer=ISSUER, client_id=CLIENT_ID, jwks_provider=JwksProvider(fetch=fetch)
    )
    v.verify_token(make_token())
    assert calls == [1]  # 快取生效：第二次不再 fetch
    v.verify_token(make_token())
    assert calls == [1]


def test_key_rotation_second_kid_accepted(jwks_fixture):
    jwks_fixture["keys"].append(_jwk_from_private(_PRIVATE2, kid="kid2"))
    v = make_verifier(jwks_fixture)
    token = make_token(private_key=_PRIVATE2, kid="kid2")
    claims = v.verify_token(token)
    assert claims["sub"] == "28e123b0-test-sub"


# ---------- 7. from_env ----------

def test_from_env_missing_vars_raises(monkeypatch):
    monkeypatch.delenv("COGNITO_ISSUER", raising=False)
    monkeypatch.delenv("COGNITO_JWKS_URI", raising=False)
    with pytest.raises(ValueError):
        CognitoJwtVerifier.from_env(env={})


def test_from_env_reads_env(monkeypatch):
    monkeypatch.setenv("COGNITO_ISSUER", ISSUER)
    monkeypatch.setenv("COGNITO_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("COGNITO_JWKS_URI", "https://example.invalid/jwks.json")
    v = CognitoJwtVerifier.from_env()
    assert v.issuer == ISSUER
    assert v.client_id == CLIENT_ID
    assert v.jwks_uri.endswith("jwks.json")


# ---------- 8. claims → Principal ----------

def test_claims_to_principal_groups():
    v = make_verifier({"keys": []})
    p = v.claims_to_principal(
        {"sub": "s1", "cognito:username": "u", "email": "e", "cognito:groups": "operators"}
    )
    assert p.sub == "s1"
    assert p.groups == ["operators"]
