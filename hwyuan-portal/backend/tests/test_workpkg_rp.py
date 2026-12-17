"""工作包 RP（限定 email 註冊）：POST /v1/admin/invites 測試。

背景（2026-12-17 需求更新）：自助註冊仍开放，但由 Cognito PreSignUp Lambda
限定 @asia.edu.tw／@live.asia.edu.tw 域名；池维持 AllowAdminCreateUserOnly=false。
本邀请端点为营运者「預建帳號」补充管道。本測試覆蓋：
- 非營運者 403
- 有效 email → 201＋audit log（admin.invite_user）
- 无效 email → 400
- 重复邀请 → 400（in-memory 后端）
- boto3 后端（fake idp client 注入）→ invite 委派 admin_create_user
（域名白名單逻辑见 test_workpkg_rp_lambda.py）
"""
from __future__ import annotations

import pytest

from app.auth import get_principal
from app.models import AuditLog
from app.schemas import Principal
from app.services import cognito_admin
from app.services.cognito_admin import (
    BotoCognitoAdminClient,
    CognitoAdminError,
    InMemoryCognitoAdminClient,
    create_boto_cognito_admin_client,
    set_cognito_admin_client,
)

OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])


@pytest.fixture(autouse=True)
def _reset_client():
    """每個測試重设 in-memory client，避免互相污染。"""
    set_cognito_admin_client(InMemoryCognitoAdminClient())
    yield
    set_cognito_admin_client(None)


def _as_operator():
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _teardown_operator():
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides.pop(get_principal, None)


# ---------- in-memory 后端单元 ----------


def test_in_memory_invite_ok():
    client = InMemoryCognitoAdminClient()
    user = client.invite_user("New.Tenant@Example.com ")
    assert user.email == "new.tenant@example.com"  # 正規化小写＋trim
    assert user.backend == "in-memory"
    assert user.status == "FORCE_CHANGE_PASSWORD"


def test_in_memory_invite_invalid_email():
    client = InMemoryCognitoAdminClient()
    with pytest.raises(CognitoAdminError):
        client.invite_user("not-an-email")
    with pytest.raises(CognitoAdminError):
        client.invite_user("")


def test_in_memory_invite_duplicate():
    client = InMemoryCognitoAdminClient()
    client.invite_user("dup@example.com")
    with pytest.raises(CognitoAdminError):
        client.invite_user("dup@example.com")


# ---------- boto3 后端（fake client 注入） ----------


class _FakeIdpExceptions:
    class UsernameExistsException(Exception):
        pass


class _FakeIdp:
    """fake cognito-idp client：记录 admin_create_user 呼叫。"""

    exceptions = _FakeIdpExceptions

    def __init__(self, exists: bool = False):
        self.calls: list[dict] = []
        self._exists = exists

    def admin_create_user(self, **kwargs):
        self.calls.append(kwargs)
        if self._exists:
            raise _FakeIdp.exceptions.UsernameExistsException("user already exists")
        return {
            "User": {
                "Attributes": [
                    {"Name": "sub", "Value": "fake-sub-123"},
                    {"Name": "email", "Value": kwargs["Username"]},
                ],
                "UserStatus": "FORCE_CHANGE_PASSWORD",
            }
        }


def test_boto_backend_delegates_admin_create_user():
    fake = _FakeIdp()
    client = create_boto_cognito_admin_client(
        user_pool_id="us-west-2_TESTPOOL", idp_client=fake
    )
    user = client.invite_user("invitee@example.com")
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["UserPoolId"] == "us-west-2_TESTPOOL"
    assert call["Username"] == "invitee@example.com"
    assert call["MessageAction"] == "SUPPRESS"
    assert {"Name": "email", "Value": "invitee@example.com"} in call["UserAttributes"]
    assert user.sub == "fake-sub-123"
    assert user.backend == "boto3"


def test_boto_backend_duplicate_email():
    fake = _FakeIdp(exists=True)
    client = create_boto_cognito_admin_client(
        user_pool_id="us-west-2_TESTPOOL", idp_client=fake
    )
    with pytest.raises(CognitoAdminError, match="已存在"):
        client.invite_user("taken@example.com")


def test_boto_backend_requires_pool_id(monkeypatch):
    monkeypatch.delenv("COGNITO_USER_POOL_ID", raising=False)
    with pytest.raises(CognitoAdminError):
        create_boto_cognito_admin_client(user_pool_id="", idp_client=_FakeIdp())


# ---------- API 端点 ----------


def test_invite_requires_operator(client):
    _teardown_operator()
    resp = client.post(
        "/v1/admin/invites",
        json={"email": "someone@example.com"},
        headers={"X-Test-Sub": "test-sub-alice"},
    )
    assert resp.status_code == 403


def test_invite_creates_user_and_audit_log(client, db_session):
    _as_operator()
    try:
        resp = client.post(
            "/v1/admin/invites", json={"email": "tenant-new@example.com"}
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["email"] == "tenant-new@example.com"
        assert body["status"] == "FORCE_CHANGE_PASSWORD"
        assert body["backend"] == "in-memory"
        assert body["audit_log_id"]
        logs = db_session.query(AuditLog).filter(
            AuditLog.action == "admin.invite_user"
        ).all()
        assert len(logs) == 1
        assert logs[0].target == "tenant-new@example.com"
        assert logs[0].actor == OPERATOR.sub
    finally:
        _teardown_operator()


def test_invite_invalid_email_400(client):
    _as_operator()
    try:
        resp = client.post("/v1/admin/invites", json={"email": "bad"})
        assert resp.status_code == 400
        assert "email" in resp.json()["detail"]
    finally:
        _teardown_operator()


def test_invite_duplicate_400(client):
    _as_operator()
    try:
        first = client.post("/v1/admin/invites", json={"email": "dup2@example.com"})
        assert first.status_code == 201
        second = client.post("/v1/admin/invites", json={"email": "dup2@example.com"})
        assert second.status_code == 400
    finally:
        _teardown_operator()


def test_invite_with_boto3_backend_injection(client):
    """注入 fake boto3 client 時，端點委派 admin_create_user 並記 audit。"""
    fake = _FakeIdp()
    set_cognito_admin_client(
        create_boto_cognito_admin_client(user_pool_id="us-west-2_TESTPOOL", idp_client=fake)
    )
    _as_operator()
    try:
        resp = client.post("/v1/admin/invites", json={"email": "boto-invitee@example.com"})
        assert resp.status_code == 201
        assert resp.json()["backend"] == "boto3"
        assert len(fake.calls) == 1
    finally:
        _teardown_operator()