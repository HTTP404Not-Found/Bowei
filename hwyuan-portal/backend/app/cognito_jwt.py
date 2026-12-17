"""Cognito JWT 驗証模組（依 COGNITO-TEST.md §6 參數）。

環境變數：
- ``COGNITO_ISSUER``    iss，例：
  ``https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1``
- ``COGNITO_CLIENT_ID`` app client id（AccessToken 無 ``aud`` claim，
  因此 ``verify_aud=False``；此值僅作資訊性保留）
- ``COGNITO_JWKS_URI``  JWKS 端點，例：
  ``https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/.well-known/jwks.json``

验章規則：
- 演算法固定 RS256（不接受 ``none``／HMAC 降級）。
- 以 JWT header 的 ``kid`` 從 JWKS 挑 RSA key；找不到 kid 視為失敗
  （対応 key rotation：JWKS 快取可由測試注入失效）。
- 验 ``exp``（PyJWT 預設）與 ``iss``。
- AccessToken 無 ``aud`` → ``verify_aud=False``。
- JWKS 取得可注入（``JwksProvider(fetch=...)``），測試用本地 fixture，
  不打網路。

不寫入任何金鑰／token 值；全部來自環境變數或注入。
"""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Mapping

import jwt
from fastapi import HTTPException, Request, status
from jwt import PyJWK

from app.schemas import Principal

_ALGORITHMS = ["RS256"]


class JwksProvider:
    """JWKS 來源；``fetch`` 可注入（測試用本地 fixture，不打網路）。

    ``fetch`` 簽名：``() -> Mapping``，回傳完整 JWKS dict（含 ``keys``）。
    預設 fetch 以 ``urllib`` 打 ``jwks_uri``（公開 JWKS，無任何 secret）。
    """

    def __init__(
        self,
        jwks_uri: str = "",
        fetch: Callable[[], Mapping] | None = None,
        cache: bool = True,
    ) -> None:
        self.jwks_uri = jwks_uri
        if fetch is None:
            fetch = _http_fetch_factory(jwks_uri)
        self._fetch = fetch
        self._cache: Mapping | None = None
        self._cache_enabled = cache

    def get_jwks(self) -> Mapping:
        if self._cache_enabled and self._cache:
            return self._cache
        self._cache = self._fetch()
        return self._cache

    def get_signing_key(self, token: str):
        """依 token header 的 kid 挑 JWKS RSA key，回傳 PyJWT 可用公開金鑰。"""
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if not kid:
            raise jwt.InvalidTokenError("JWT header 缺少 kid")
        for key in self.get_jwks().get("keys", []):
            if key.get("kid") == kid and key.get("kty") == "RSA":
                return PyJWK(key).key
        raise jwt.InvalidTokenError(f"JWKS 中找不到 kid={kid} 的 RSA key")


def _http_fetch_factory(uri: str) -> Callable[[], Mapping]:
    def _fetch() -> Mapping:
        req = urllib.request.Request(uri, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.load(resp)

    return _fetch


@dataclass
class CognitoJwtVerifier:
    """验証 Cognito JWT：簽章（RS256 + kid）、``exp``、``iss``。"""

    issuer: str
    client_id: str = ""
    jwks_uri: str = ""
    jwks_provider: JwksProvider | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "CognitoJwtVerifier":
        env = env if env is not None else os.environ
        issuer = env.get("COGNITO_ISSUER", "")
        client_id = env.get("COGNITO_CLIENT_ID", "")
        jwks_uri = env.get("COGNITO_JWKS_URI", "")
        if not issuer or not jwks_uri:
            raise ValueError("缺少 COGNITO_ISSUER / COGNITO_JWKS_URI 環境變數")
        return cls(
            issuer=issuer,
            client_id=client_id,
            jwks_uri=jwks_uri,
            jwks_provider=JwksProvider(jwks_uri, fetch=_http_fetch_factory(jwks_uri)),
        )

    def _provider(self) -> JwksProvider:
        if self.jwks_provider is None:
            if not self.jwks_uri:
                raise ValueError("未提供 jwks_provider 或 jwks_uri")
            self.jwks_provider = JwksProvider(
                self.jwks_uri, fetch=_http_fetch_factory(self.jwks_uri)
            )
        return self.jwks_provider

    def verify_token(self, token: str) -> dict:
        """回傳已验証的 claims；失敗抛 ``jwt.PyJWTError`` 子类。"""
        key = self._provider().get_signing_key(token)
        return jwt.decode(
            token,
            key,
            algorithms=_ALGORITHMS,
            issuer=self.issuer,
            options={"verify_aud": False, "verify_exp": True, "verify_iss": True},
        )

    def claims_to_principal(self, claims: Mapping) -> Principal:
        groups = claims.get("cognito:groups", [])
        if isinstance(groups, str):
            groups = [groups]
        return Principal(
            sub=claims.get("sub", ""),
            username=claims.get("cognito:username"),
            email=claims.get("email"),
            groups=list(groups),
        )


# ---------- FastAPI dependency ----------

_verifier: CognitoJwtVerifier | None = None


def get_verifier() -> CognitoJwtVerifier:
    """延遲初始化 module-level verifier（来自環境變數）。"""
    global _verifier
    if _verifier is None:
        _verifier = CognitoJwtVerifier.from_env()
    return _verifier


def set_verifier(verifier: CognitoJwtVerifier | None) -> None:
    """注入自訂 verifier（測試用）；``None`` 重設為延遲初始化。"""
    global _verifier
    _verifier = verifier


def _extract_bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    return auth[7:].strip() or None


def get_current_user(request: Request) -> Principal:
    """FastAPI dependency：验証 Bearer JWT 并回傳 Principal；失敗一律 401。

    用法：``user: Principal = Depends(get_current_user)``。
    verifier 来自 ``get_verifier()``（環境變數），測試可用
    ``set_verifier()`` 或 ``app.dependency_overrides`` 注入。
    """
    token = _extract_bearer(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少 bearer token",
        )
    try:
        claims = get_verifier().verify_token(token)
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="token 已過期"
        ) from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"JWT 驗證失敗: {exc}",
        ) from exc
    except Exception as exc:  # JWKS 網路／解析等
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"JWT 驗證失敗: {exc}",
        ) from exc
    return get_verifier().claims_to_principal(claims)
