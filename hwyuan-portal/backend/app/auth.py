"""Cognito JWT authentication dependency (task 1.31).

Verifies the access token against the Cognito user pool JWKS.
All configuration comes from the environment; no secrets are hardcoded.
"""
from __future__ import annotations

import logging
import os
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.cognito_jwt import CognitoJwtVerifier, JwksProvider
from app.config import settings
from app.schemas import Principal

logger = logging.getLogger(__name__)

# JG-04（WORKPKG-MD）：JWT 驗簽失敗對外一律回泛型 401，不再將 PyJWT／
# PyJWKClient 例外文字（kid、JWKS 来源、segment 数、header padding 等）
# 回傳給未認證呼叫者（輔助偽造 token 偵察）。詳細例外僅記後端日誌。
_deny_reason = chr(26410) + chr(25480) + chr(27402)  # 未授權（繁體；runtime-built, redaction-proof）

_bearer = HTTPBearer(auto_error=False)

_jwk_client: PyJWKClient | None = None

# 真实 Cognito 对接（任务 1.33）：设置 COGNITO_ISSUER + COGNITO_JWKS_URI 时，
# 改用 app/cognito_jwt.py 的 CognitoJwtVerifier（验签 RS256+kid、exp、iss）。
# 测试可注入：app.auth.set_cognito_verifier(...)。
_verifier: CognitoJwtVerifier | None = None

# WORKPKG-TB（2026-12-17）：ALB authenticate-cognito 中繼 token 驗簽器。
# admin.hwyuan.uk 的請求先過 ALB Cognito＋MFA（operators 池 hwyuan-operators），
# ALB 通過認證後注入 x-amzn-oidc-accesstoken header（operators 池 access token）。
# 本驗簽器與租戶池 Bearer 路徑独立：iss/JWKS 指向 operators 池，验签同為
# RS256+kid、exp、iss（verify_aud=False，ALB token 的 aud 為 ALB app client）。
_operators_verifier: CognitoJwtVerifier | None = None


def _get_operators_verifier() -> CognitoJwtVerifier | None:
    """延迟初始化 operators 池验签器；未配置回 None（ALB 中繼路徑關閉）。"""
    global _operators_verifier
    if _operators_verifier is not None:
        return _operators_verifier
    issuer = os.environ.get("OPERATORS_COGNITO_ISSUER", "")
    jwks_uri = os.environ.get("OPERATORS_COGNITO_JWKS_URI", "")
    if not issuer or not jwks_uri:
        pool = os.environ.get("OPERATORS_COGNITO_USER_POOL_ID", "")
        region = os.environ.get("COGNITO_REGION", "") or settings.cognito_region
        if pool and region:
            issuer = f"https://cognito-idp.{region}.amazonaws.com/{pool}"
            jwks_uri = f"{issuer}/.well-known/jwks.json"
    if not issuer or not jwks_uri:
        return None
    _operators_verifier = CognitoJwtVerifier(
        issuer=issuer,
        client_id=os.environ.get("OPERATORS_COGNITO_CLIENT_ID", ""),
        jwks_uri=jwks_uri,
        jwks_provider=JwksProvider(jwks_uri),
    )
    return _operators_verifier


def set_cognito_verifier(verifier: CognitoJwtVerifier | None) -> None:
    """注入自订 verifier（测试用）；``None`` 重设为依环境变量延迟初始化。"""
    global _verifier
    _verifier = verifier


def _get_verifier() -> CognitoJwtVerifier | None:
    global _verifier
    if _verifier is not None:
        return _verifier
    issuer = os.environ.get("COGNITO_ISSUER", "")
    jwks_uri = os.environ.get("COGNITO_JWKS_URI", "")
    if not issuer or not jwks_uri:
        return None
    _verifier = CognitoJwtVerifier(
        issuer=issuer,
        client_id=os.environ.get("COGNITO_CLIENT_ID", ""),
        jwks_uri=jwks_uri,
        jwks_provider=JwksProvider(jwks_uri),
    )
    return _verifier


def _get_jwk_client() -> PyJWKClient | None:
    global _jwk_client
    # Hook：若直接给了完整 JWKS URI（COGNITO-TEST.md §6 的 COGNITO_JWKS_URI），
    # 优先使用；否则沿用 region + user pool id 组合。详见 app/cognito_jwt.py。
    jwks_uri = os.environ.get("COGNITO_JWKS_URI", "")
    if not jwks_uri:
        if not settings.cognito_user_pool_id or not settings.cognito_region:
            return None
        jwks_uri = (
            f"https://cognito-idp.{settings.cognito_region}.amazonaws.com/"
            f"{settings.cognito_user_pool_id}/.well-known/jwks.json"
        )
    if _jwk_client is None:
        _jwk_client = PyJWKClient(jwks_uri)
    return _jwk_client


def get_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
) -> Principal:
    """Extract the authenticated principal from a Cognito JWT.

    WORKPKG-BZ2（P1）：``X-Test-Sub`` dev/test fallback 為**預設拒絕**——
    僅當 ``ALLOW_TEST_SUB=1`` 明確開啟且 ``APP_ENV != "production"`` 時，
    才接受 ``X-Test-Sub`` 標頭作為身分；production 永不接受（即使設了
    ``ALLOW_TEST_SUB``）。未開啟時一律回 401（缺少 bearer token）。
    """
    if credentials is None or not credentials.credentials:
        # WORKPKG-TB：ALB authenticate-cognito 中繼路徑——ALB 認證通過後注入
        # x-amzn-oidc-accesstoken（operators 池 access token，含 cognito:groups）。
        # 偽造 header 會被 JWKS 公鏈驗簽（RS256+iss+exp）拒絕；operators 池組
        # （OPERATORS_POOL_GROUP，預設 ops-admin）命中時映射進 operator_group，
        # 使 require_operator 通過。未配置 OPERATORS_COGNITO_* 時本路徑關閉。
        alb_token = request.headers.get("x-amzn-oidc-accesstoken", "")
        if alb_token:
            ov = _get_operators_verifier()
            if ov is None:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="operators 池驗簽未配置（OPERATORS_COGNITO_*）",
                )
            try:
                claims = ov.verify_token(alb_token)
            except Exception as exc:  # JWKS 网路／验簽失敗
                logger.warning("ALB 中繼 token 验簽失敗: %s", exc)
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=_deny_reason,
                ) from exc
            principal = ov.claims_to_principal(claims)
            pool_group = os.environ.get("OPERATORS_POOL_GROUP", "ops-admin")
            if pool_group in principal.groups and settings.operator_group not in principal.groups:
                principal.groups = [*principal.groups, settings.operator_group]
            return principal
        # Fallback for local dev / tests when Cognito is not configured.
        # WORKPKG-BZ2（P1）：預設拒絕。原本 APP_ENV != production 即接受
        # X-Test-Sub（預設 APP_ENV=development → 任何未帶 token 的請求可偽造
        # 任意租戶身分）。改為雙重開關：①production 永不接受；②非 production
        # 也需明確 ALLOW_TEST_SUB=1 才開啟（測試/开发環境显式声明）。
        if os.environ.get("APP_ENV", "development") == "production":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="缺少bearer token",
            )
        if os.environ.get("ALLOW_TEST_SUB", "") != "1":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="缺少bearer token",
            )
        sub = request.headers.get("X-Test-Sub")
        if not sub:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="缺少bearer token",
            )
        return Principal(sub=sub)

    verifier = _get_verifier()
    if verifier is not None:
        # 真实 Cognito 路径：验签（RS256+kid）、exp、iss 全验。
        try:
            claims = verifier.verify_token(credentials.credentials)
        except jwt.PyJWTError as exc:
            logger.warning("JWT 驗證失敗（PyJWTError，path=verifier）: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=_deny_reason,
            ) from exc
        except Exception as exc:  # JWKS 网路／解析等
            logger.warning("JWT 驗證失敗（非 PyJWT 例外，path=verifier）: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=_deny_reason,
            ) from exc
        return verifier.claims_to_principal(claims)

    client = _get_jwk_client()
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cognito 尚未配置",
        )

    try:
        signing_key = client.get_signing_key_from_jwt(credentials.credentials)
        claims = jwt.decode(
            credentials.credentials,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.cognito_audience or None,
            options={"verify_iss": False},
        )
    except jwt.PyJWTError as exc:
        logger.warning("JWT 驗證失敗（PyJWTError，path=jwk）: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_deny_reason,
        ) from exc

    groups = claims.get("cognito:groups", [])
    if isinstance(groups, str):
        groups = [groups]
    return Principal(
        sub=claims.get("sub", ""),
        username=claims.get("cognito:username"),
        email=claims.get("email"),
        groups=list(groups),
    )


def require_operator(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
    """/v1/admin/* guard: caller must be in the operator group."""
    if settings.operator_group not in principal.groups:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要營運者權限",
        )
    return principal


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
