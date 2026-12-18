"""Cognito admin client（工作包 RP：限定 email 註冊）。

背景（2026-12-17 需求更新）：自助註冊仍开放，但已由 Cognito PreSignUp Lambda
（lambda/presignup-domain-allowlist，池 LambdaConfig.PreSignUp）限定邮箱域名
@asia.edu.tw／@live.asia.edu.tw；池维持 AllowAdminCreateUserOnly=false。
本模組提供營運者「預建帳號／邀请」补充管道（cognito-idp AdminCreateUser），
搭配 audit log（admin.invite_user）。

沿用 repo 可插拔後端模式（``services/route53.py``／``services/sns_boto.py``）：

- :class:`CognitoAdminClient` — Protocol（``invite_user``）。
- :class:`InMemoryCognitoAdminClient` — 預設（測試／離線骨架），不发任何 AWS 呼叫。
- :class:`BotoCognitoAdminClient` — 真 ``cognito-idp`` client（boto3 default
  credential chain：IAM role／``AWS_PROFILE``；**不寫入任何金鑰**）。
- :func:`apply_cognito_admin_backend` — 依 ``COGNITO_ADMIN_BACKEND`` 環境變數
  決定注入 boto3 client 或維持 in-memory（``main.py`` lifespan 呼叫）。

環境變數：
- ``COGNITO_ADMIN_BACKEND``：``boto3`` 時注入真 client；預設（未設定）in-memory。
- ``COGNITO_USER_POOL_ID``：boto3 後端必填（例 ``us-west-2_XAPWZNwj1``）。
- ``COGNITO_ADMIN_AWS_REGION``／``COGNITO_ADMIN_AWS_PROFILE``：boto3 session 參數
  （預設跟 ``COGNITO_REGION``／default chain）。

丛集现況（2026-12-17 更新，工作包 V5 实測）：lab 集群为 RKE2（非 EKS，無 IRSA）。
UE 包已把 4 台 worker 的 IMDS ``HttpPutResponseHopLimit`` 改回 2 → **非租戶 ns 的
pod 可经 IMDS 取 LabRole 憑証**（hwyuan-portal ns 不在租戶 GNP IMDS deny 範圍）。
``COGNITO_ADMIN_BACKEND=boto3`` 已在 gitops deployment（``platform/portal/backend.yaml``，
commit ``537b4d7``）启用并 live 验証：``POST /v1/admin/invites`` 真的在租户池
``us-west-2_XAPWZNwj1`` 建出 ``FORCE_CHANGE_PASSWORD`` 使用者（含重复邀请 400、
PreSignUp 域名白名單对 admin_create_user 同样生效之行为），验証后以
``admin-delete-user`` 清理（見 docs/WORKPKG-V5.md）。注意：租戶 ns 的 pod 仍被
GNP 挡 IMDS（安全底線 RC1，维持）；正式上線仍建議 IRSA 或受管金鑰 Secret。
"""
from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional, Protocol

# 基本 email 格式檢查（不要求 RFC 完整；攪掉明顯无效值）。
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class CognitoAdminError(Exception):
    """邀请／账号操作失败（含无效 email、后端未初始化等）。"""


@dataclass(frozen=True)
class InvitedUser:
    """``invite_user`` 結果（不含金鑰／臨時密碼明文以外的敏感欄位）。"""

    email: str
    username: str
    sub: str
    status: str  # FORCE_CHANGE_PASSWORD | NEW | ... （Cognito UserStatus）
    created_at: str
    backend: str  # in-memory | boto3


class CognitoAdminClient(Protocol):
    def invite_user(self, email: str) -> InvitedUser: ...

    def delete_user(self, username_or_sub: str) -> bool: ...


def _validate_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not _EMAIL_RE.match(email):
        raise CognitoAdminError("email 格式无效")
    return email


class InMemoryCognitoAdminClient:
    """离线骨架：邀请记录驻留在程序内存。测试与未注入 boto3 时使用。"""

    backend_name = "in-memory"

    def __init__(self) -> None:
        self._invited: dict[str, InvitedUser] = {}

    def invite_user(self, email: str) -> InvitedUser:
        email = _validate_email(email)
        if email in self._invited:
            raise CognitoAdminError(f"此 email 已邀請過：{email}")
        user = InvitedUser(
            email=email,
            username=email,  # 池的 username attribute 为 email
            sub=str(uuid.uuid4()),
            status="FORCE_CHANGE_PASSWORD",
            created_at=datetime.now(timezone.utc).isoformat(),
            backend=self.backend_name,
        )
        self._invited[email] = user
        return user

    def delete_user(self, username_or_sub: str) -> bool:
        """離線骨架：移除對應邀請紀錄；找不到回 False（冪等）。"""
        for email, user in list(self._invited.items()):
            if username_or_sub in (email, user.sub):
                del self._invited[email]
                return True
        return False


class BotoCognitoAdminClient:
    """真 ``cognito-idp`` 实作（boto3 default credential chain）。"""

    backend_name = "boto3"

    def __init__(self, idp_client: Any, user_pool_id: str):
        if not user_pool_id:
            raise CognitoAdminError("COGNITO_USER_POOL_ID 未設定（boto3 後端必填）")
        self._idp = idp_client
        self._pool = user_pool_id

    def invite_user(self, email: str) -> InvitedUser:
        email = _validate_email(email)
        try:
            resp = self._idp.admin_create_user(
                UserPoolId=self._pool,
                Username=email,  # UsernameAttributes=[email]
                MessageAction="SUPPRESS",  # 不自動發邀請信；臨時密碼經安全管道交付
                UserAttributes=[{"Name": "email", "Value": email}],
            )
        except self._idp.exceptions.UsernameExistsException as exc:
            raise CognitoAdminError(f"此 email 已存在：{email}") from exc
        except Exception as exc:  # ClientError 等
            raise CognitoAdminError(f"admin_create_user 失敗：{type(exc).__name__}: {exc}") from exc
        attrs = {a["Name"]: a["Value"] for a in resp["User"]["Attributes"]}
        return InvitedUser(
            email=email,
            username=attrs.get("email", email),
            sub=attrs.get("sub", ""),
            status=resp["User"].get("UserStatus", "UNKNOWN"),
            created_at=datetime.now(timezone.utc).isoformat(),
            backend=self.backend_name,
        )

    def delete_user(self, username_or_sub: str) -> bool:
        """``admin_delete_user``（Username 可用 sub）；用戶已不存在回 False。"""
        try:
            self._idp.admin_delete_user(UserPoolId=self._pool, Username=username_or_sub)
        except self._idp.exceptions.UserNotFoundException:
            return False
        except Exception as exc:  # ClientError 等（如 IAM 無 AdminDeleteUser 權限）
            raise CognitoAdminError(f"admin_delete_user 失敗：{type(exc).__name__}: {exc}") from exc
        return True


_client: CognitoAdminClient | None = None


def set_cognito_admin_client(client: CognitoAdminClient | None) -> None:
    """注入自订 client（测试用）；``None`` 重设为依环境变量延迟初始化。"""
    global _client
    _client = client


def get_cognito_admin_client() -> CognitoAdminClient:
    global _client
    if _client is None:
        _client = InMemoryCognitoAdminClient()
    return _client


def create_boto_cognito_admin_client(
    user_pool_id: Optional[str] = None,
    region: Optional[str] = None,
    profile: Optional[str] = None,
    idp_client: Any = None,
) -> BotoCognitoAdminClient:
    """建立真 Cognito admin client。

    ``idp_client`` 可注入（测试用 fake）；否则用 boto3 default chain。
    """
    user_pool_id = user_pool_id or os.environ.get("COGNITO_USER_POOL_ID", "")
    if idp_client is None:
        import boto3  # lazy import：in-memory 模式不需要 boto3

        session = boto3.Session(
            profile_name=profile or os.environ.get("COGNITO_ADMIN_AWS_PROFILE") or None,
            region_name=region
            or os.environ.get("COGNITO_ADMIN_AWS_REGION")
            or os.environ.get("COGNITO_REGION")
            or None,
        )
        idp_client = session.client("cognito-idp")
    return BotoCognitoAdminClient(idp_client, user_pool_id)


def apply_cognito_admin_backend(backend: Optional[str] = None) -> str:
    """依后端设定注入 Cognito admin client，回传实际使用后端名称。

    - ``COGNITO_ADMIN_BACKEND=boto3`` → 真 ``cognito-idp`` client。
    - 其他（未设定）→ in-memory 骨架（测试／离线）。
    """
    backend = (backend or os.environ.get("COGNITO_ADMIN_BACKEND", "")).strip().lower()
    if backend == "boto3":
        set_cognito_admin_client(create_boto_cognito_admin_client())
    else:
        set_cognito_admin_client(InMemoryCognitoAdminClient())
    return getattr(get_cognito_admin_client(), "backend_name", "in-memory")