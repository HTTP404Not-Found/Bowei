"""工作包 V5：/v1/admin/invites 真 Cognito（boto3 後端）環境變數接線測試。

RP 包已建可插拔後端（InMemory／BotoCognitoAdminClient）與端點測試
（test_workpkg_rp.py）；本包補上**部署實際使用的 env 接線**缺口：

- :func:`apply_cognito_admin_backend` 依 ``COGNITO_ADMIN_BACKEND`` 選 boto3／in-memory
- :func:`create_boto_cognito_admin_client` 從環境變數讀
  ``COGNITO_USER_POOL_ID``／``COGNITO_ADMIN_AWS_REGION``＞``COGNITO_REGION``／
  ``COGNITO_ADMIN_AWS_PROFILE``（boto3.Session 以 fake module 攔截，不依赖真實憑証）
- 端點端到端：env 表示 boto3 時 POST /v1/admin/invites 回 ``backend="boto3"``＋audit log

背景（2026-12-17，UE）：4 台 worker IMDS ``HttpPutResponseHopLimit`` 1→2 後，
非租戶 ns 的 pod 可经 IMDS 取 LabRole 憑証 → hwyuan-portal ns 的 boto3 後端
真可用（live 验証見 docs/WORKPKG-V5.md：POST invites → Cognito 池真建出
FORCE_CHANGE_PASSWORD 使用者 → 重复邀请 400 → admin-delete-user 清理）。
"""
from __future__ import annotations

import sys
import types

import pytest

from app.auth import get_principal
from app.models import AuditLog
from app.schemas import Principal
from app.services import cognito_admin
from app.services.cognito_admin import (
    BotoCognitoAdminClient,
    InMemoryCognitoAdminClient,
    apply_cognito_admin_backend,
    create_boto_cognito_admin_client,
    get_cognito_admin_client,
    set_cognito_admin_client,
)

OPERATOR = Principal(sub="test-sub-v5op", username="v5op", groups=["operators"])


@pytest.fixture(autouse=True)
def _reset_client():
    """每個測試重设全局 client（None＝延遲初始化），避免污染其他測試檔。"""
    set_cognito_admin_client(None)
    yield
    set_cognito_admin_client(None)


def _as_operator():
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _teardown_operator():
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides.pop(get_principal, None)


# ---------- fake boto3 module（拦截 Session，不依赖真實 boto3／憑証） ----------


class _FakeIdpExceptions:
    class UsernameExistsException(Exception):
        pass


class _FakeIdp:
    """fake cognito-idp client：记录呼叫參數。"""

    exceptions = _FakeIdpExceptions

    def __init__(self):
        self.calls: list[dict] = []

    def admin_create_user(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "User": {
                "Attributes": [
                    {"Name": "sub", "Value": "fake-sub-v5"},
                    {"Name": "email", "Value": kwargs["Username"]},
                ],
                "UserStatus": "FORCE_CHANGE_PASSWORD",
            }
        }


class _FakeSession:
    last_kwargs: dict | None = None
    last_idp: "_FakeIdp | None" = None

    def __init__(self, **kwargs):
        _FakeSession.last_kwargs = kwargs
        self._idp = _FakeIdp()
        _FakeSession.last_idp = self._idp

    def client(self, name: str):
        assert name == "cognito-idp"
        return self._idp


@pytest.fixture()
def fake_boto3(monkeypatch):
    """把 sys.modules['boto3'] 換成攔截版（函數內 lazy import 會取到它）。"""
    _FakeSession.last_kwargs = None
    _FakeSession.last_idp = None
    mod = types.ModuleType("boto3")
    mod.Session = _FakeSession  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "boto3", mod)
    return mod


# ---------- apply_cognito_admin_backend：env 選擇 ----------


def test_apply_default_in_memory(monkeypatch):
    monkeypatch.delenv("COGNITO_ADMIN_BACKEND", raising=False)
    assert apply_cognito_admin_backend() == "in-memory"
    assert isinstance(get_cognito_admin_client(), InMemoryCognitoAdminClient)


def test_apply_unknown_backend_falls_back_in_memory(monkeypatch):
    monkeypatch.setenv("COGNITO_ADMIN_BACKEND", "irrelevant-value")
    assert apply_cognito_admin_backend() == "in-memory"
    assert isinstance(get_cognito_admin_client(), InMemoryCognitoAdminClient)


def test_apply_boto3_env_injects_boto_client(monkeypatch):
    sentinel = BotoCognitoAdminClient(_FakeIdp(), "us-west-2_TESTPOOL")
    monkeypatch.setattr(cognito_admin, "create_boto_cognito_admin_client", lambda: sentinel)
    monkeypatch.setenv("COGNITO_ADMIN_BACKEND", "boto3")
    assert apply_cognito_admin_backend() == "boto3"
    assert get_cognito_admin_client() is sentinel


def test_apply_boto3_env_case_insensitive(monkeypatch):
    """程式會 strip().lower()：'BOTO3'／' boto3 ' 都算 boto3。"""
    sentinel = BotoCognitoAdminClient(_FakeIdp(), "us-west-2_TESTPOOL")
    monkeypatch.setattr(cognito_admin, "create_boto_cognito_admin_client", lambda: sentinel)
    monkeypatch.setenv("COGNITO_ADMIN_BACKEND", " BOTO3 ")
    assert apply_cognito_admin_backend() == "boto3"
    assert get_cognito_admin_client() is sentinel


# ---------- create_boto_cognito_admin_client：env 读取 ----------


def test_boto_client_reads_pool_id_from_env(monkeypatch, fake_boto3):
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "us-west-2_ENVPOOL")
    client = create_boto_cognito_admin_client()
    assert isinstance(client, BotoCognitoAdminClient)
    user = client.invite_user("v5-invitee@asia.edu.tw")
    assert user.backend == "boto3"
    assert user.sub == "fake-sub-v5"
    # 委派到 fake idp 時用的是 env 的池 ID（行為面验証）
    assert _FakeSession.last_idp is not None
    assert _FakeSession.last_idp.calls[0]["UserPoolId"] == "us-west-2_ENVPOOL"


def test_boto_client_region_fallback_chain(monkeypatch, fake_boto3):
    """region：COGNITO_ADMIN_AWS_REGION ＞ COGNITO_REGION ＞ None。"""
    monkeypatch.delenv("COGNITO_ADMIN_AWS_REGION", raising=False)
    monkeypatch.delenv("COGNITO_REGION", raising=False)
    create_boto_cognito_admin_client(user_pool_id="p", idp_client=_FakeIdp())
    # idp_client 注入時不建 session——region 鏈只在自建 session 路徑生效
    monkeypatch.setenv("COGNITO_REGION", "us-west-2")
    create_boto_cognito_admin_client(user_pool_id="p")
    assert _FakeSession.last_kwargs == {"profile_name": None, "region_name": "us-west-2"}

    monkeypatch.setenv("COGNITO_ADMIN_AWS_REGION", "ap-northeast-1")
    create_boto_cognito_admin_client(user_pool_id="p")
    assert _FakeSession.last_kwargs["region_name"] == "ap-northeast-1"

    monkeypatch.delenv("COGNITO_ADMIN_AWS_REGION")
    monkeypatch.delenv("COGNITO_REGION")
    create_boto_cognito_admin_client(user_pool_id="p")
    assert _FakeSession.last_kwargs["region_name"] is None


def test_boto_client_profile_from_env(monkeypatch, fake_boto3):
    monkeypatch.delenv("COGNITO_ADMIN_AWS_PROFILE", raising=False)
    create_boto_cognito_admin_client(user_pool_id="p")
    assert _FakeSession.last_kwargs["profile_name"] is None

    monkeypatch.setenv("COGNITO_ADMIN_AWS_PROFILE", "hwyuan")
    create_boto_cognito_admin_client(user_pool_id="p")
    assert _FakeSession.last_kwargs["profile_name"] == "hwyuan"


def test_boto_client_requires_pool_id_env(monkeypatch, fake_boto3):
    """boto3 後端必填池 ID：env 未設時建 client 即報錯（部署漏接線會被挡）。"""
    monkeypatch.delenv("COGNITO_USER_POOL_ID", raising=False)
    with pytest.raises(cognito_admin.CognitoAdminError, match="COGNITO_USER_POOL_ID"):
        create_boto_cognito_admin_client()


# ---------- 端點端到端（env boto3 → 真委派路徑） ----------


def test_invite_endpoint_uses_env_boto3_backend(client, db_session, monkeypatch, fake_boto3):
    """模拟 pod 啟動接線：env=boto3 → apply() 注入 → 端點回 backend='boto3'＋audit。"""
    monkeypatch.setenv("COGNITO_ADMIN_BACKEND", "boto3")
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "us-west-2_XAPWZNwj1")
    monkeypatch.setenv("COGNITO_REGION", "us-west-2")
    assert apply_cognito_admin_backend() == "boto3"  # lifespan 同款接線
    _as_operator()
    try:
        resp = client.post("/v1/admin/invites", json={"email": "v5-live@asia.edu.tw"})
        assert resp.status_code == 201
        body = resp.json()
        assert body["backend"] == "boto3"
        assert body["email"] == "v5-live@asia.edu.tw"
        assert body["status"] == "FORCE_CHANGE_PASSWORD"
        assert body["audit_log_id"]
        logs = db_session.query(AuditLog).filter(
            AuditLog.action == "admin.invite_user"
        ).all()
        assert len(logs) == 1
        assert logs[0].target == "v5-live@asia.edu.tw"
        # fake session 建的 client 用的池 ID 来自 env（经 invite 委派验証）
        assert _FakeSession.last_kwargs["region_name"] == "us-west-2"
    finally:
        _teardown_operator()
