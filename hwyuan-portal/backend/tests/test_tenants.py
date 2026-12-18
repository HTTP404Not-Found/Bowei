"""Tenant creation flow (task 1.33 DoD)."""
import pytest

from app.services.subdomains import validate_username
from app.services.tenants import TenantCreateError, create_tenant


# ---------- unit: username validation ----------
@pytest.mark.parametrize(
    "username,ok",
    [
        ("alice", True),
        ("abc", True),          # minimum length 3
        ("a" * 20, True),       # maximum length 20
        ("user123", True),
        ("ab", False),          # too short
        ("a" * 21, False),      # too long
        ("alice-smith", False), # contains '-'
        ("Alice", False),       # uppercase
        ("alice_1", False),     # underscore not allowed
        ("al ice", False),      # space
        ("", False),            # empty
        ("使用者", False),       # non-ascii
    ],
)
def test_validate_username(username, ok):
    assert validate_username(username).ok is ok


# ---------- API: create tenant ----------
def test_create_tenant_success(client):
    resp = client.post(
        "/v1/tenants",
        json={"username": "newbie"},
        headers={"X-Test-Sub": "sub-newbie"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["username"] == "newbie"
    assert body["namespace"] == "t-newbie"
    assert body["trust_level"] == "new"
    assert body["quota_apps"] == 5


@pytest.mark.parametrize(
    "username,expected_detail",
    [
        ("ab", "3–20"),            # too short
        ("has-dash", "'-'"),       # contains dash
        ("UPPER", "[a-z0-9]"),     # invalid charset
    ],
)
def test_create_tenant_invalid_username(client, username, expected_detail):
    resp = client.post(
        "/v1/tenants",
        json={"username": username},
        headers={"X-Test-Sub": "sub-x"},
    )
    assert resp.status_code == 400
    assert expected_detail in resp.json()["detail"]


def test_create_tenant_duplicate_username(client, tenant):
    resp = client.post(
        "/v1/tenants",
        json={"username": "alice"},
        headers={"X-Test-Sub": "sub-other"},
    )
    assert resp.status_code == 400
    assert "已被使用" in resp.json()["detail"]


def test_create_tenant_duplicate_cognito_sub(client, tenant):
    resp = client.post(
        "/v1/tenants",
        json={"username": "alice2"},
        headers={"X-Test-Sub": "test-sub-alice"},  # same sub as fixture tenant
    )
    assert resp.status_code == 400
    assert "已建立租戶" in resp.json()["detail"]


def test_namespace_and_quota_ready(db_session):
    """1.33 DoD: namespace 與配額就緒（wallet 一併建立）。"""
    tenant = create_tenant(db_session, "bob", cognito_sub="sub-bob")
    assert tenant.namespace == "t-bob"
    assert tenant.quota_apps == 5
    assert tenant.wallet is not None
    assert tenant.wallet.balance_cents == 2000


def test_get_my_tenant(client, tenant):
    resp = client.get("/v1/tenants/me", headers={"X-Test-Sub": "test-sub-alice"})
    assert resp.status_code == 200
    assert resp.json()["username"] == "alice"


# ---------- API: GET /v1/tenants/{username}（工作包 RG1 補測） ----------
def test_get_tenant_by_username(client, tenant):
    """既有租戶以 username 查詢 → 200＋公開資料（免驗證端點）。"""
    resp = client.get("/v1/tenants/alice")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["username"] == "alice"
    assert body["namespace"] == "t-alice"
    assert body["id"] == tenant.id


def test_get_tenant_by_username_not_found(client, tenant):
    """不存在的 username → 404「租戶不存在」。"""
    resp = client.get("/v1/tenants/nobody")
    assert resp.status_code == 404
    assert "租戶不存在" in resp.json()["detail"]


def test_unauthenticated_request_rejected(client):
    resp = client.get("/v1/tenants/me")
    assert resp.status_code == 401
