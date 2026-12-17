"""WORKPKG-BZ2（P0/P1 後端安全）回歸測試。

P0：``POST /v1/billing/topup`` 直接入帳 stub 已删除——任何持租戶 token
    的呼叫者可任意金額入帳（原 schema 仅限 ≥1、無上限）。删除後路由
    不存在，一律 404；正常 billing 路由（balance／checkout）不受影響。

P1：``X-Test-Sub`` dev/test fallback 改为**預設拒絕**——原逻辑只要
    ``APP_ENV != production``（預設 development）即接受任意 X-Test-Sub
    作为身分；现需明确 ``ALLOW_TEST_SUB=1`` 且非 production，production
    永不接受。conftest 的 autouse fixture 为測試套件开启 ALLOW_TEST_SUB=1；
    本檔验证拒絕行为时自行 delenv。
"""
from __future__ import annotations

HDRS = {"X-Test-Sub": "test-sub-alice"}


# ---------- P0：topup 路由删除 ----------


def test_topup_route_removed_with_tenant_token(client, tenant):
    """持有效租戶 token（X-Test-Sub fallback）打 topup → 404（路由不存在）。"""
    resp = client.post("/v1/billing/topup", json={"amount_cents": 99999999}, headers=HDRS)
    assert resp.status_code == 404, resp.text


def test_topup_route_removed_without_token(client):
    """無任何 token 打 topup → 404/401（路由不存在；不洩露端點存在性）。"""
    resp = client.post("/v1/billing/topup", json={"amount_cents": 1})
    assert resp.status_code in (401, 404)


def test_topup_not_in_openapi(client):
    """openapi 路徑表不再含 /v1/billing/topup。"""
    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    assert "/v1/billing/topup" not in spec.json()["paths"]


def test_other_billing_routes_unaffected(client, tenant):
    """正常 billing 路由不受 topup 删除影響：balance 200；checkout 可建單。"""
    bal = client.get("/v1/billing/balance", headers=HDRS)
    assert bal.status_code == 200
    assert bal.json()["balance_cents"] == 0

    co = client.post("/v1/billing/checkout", json={"amount_cents": 1000}, headers=HDRS)
    assert co.status_code == 200, co.text
    assert co.json()["checkout_url"]

    # 餘額未因刪除的路徑而变動
    bal2 = client.get("/v1/billing/balance", headers=HDRS)
    assert bal2.json()["balance_cents"] == 0


# ---------- P1：X-Test-Sub 預設拒絕 ----------


def test_test_sub_denied_by_default(client, monkeypatch):
    """預設（無 ALLOW_TEST_SUB、APP_ENV 未設）→ X-Test-Sub 不再被接受，401。"""
    monkeypatch.delenv("ALLOW_TEST_SUB", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    resp = client.get("/v1/billing/balance", headers=HDRS)
    assert resp.status_code == 401, resp.text


def test_test_sub_denied_without_header_and_switch(client, monkeypatch):
    """無 token 也無 X-Test-Sub → 401（既有行為不回退）。"""
    monkeypatch.delenv("ALLOW_TEST_SUB", raising=False)
    resp = client.get("/v1/billing/balance")
    assert resp.status_code == 401


def test_test_sub_allowed_with_explicit_switch(client, tenant, monkeypatch):
    """ALLOW_TEST_SUB=1 且非 production → X-Test-Sub 可用（dev/test 显式开启）。"""
    monkeypatch.setenv("ALLOW_TEST_SUB", "1")
    monkeypatch.delenv("APP_ENV", raising=False)
    resp = client.get("/v1/billing/balance", headers=HDRS)
    assert resp.status_code == 200


def test_test_sub_switch_value_must_be_exactly_1(client, monkeypatch):
    """開關只认「1」；其他值（true/yes/0/空）一律拒絕。"""
    monkeypatch.delenv("APP_ENV", raising=False)
    for val in ("true", "yes", "0", "", "TRUE"):
        monkeypatch.setenv("ALLOW_TEST_SUB", val)
        resp = client.get("/v1/billing/balance", headers=HDRS)
        assert resp.status_code == 401, f"ALLOW_TEST_SUB={val!r} 應拒絕"


def test_test_sub_never_in_production(client, monkeypatch):
    """production 永不接受 X-Test-Sub——即使 ALLOW_TEST_SUB=1。"""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_TEST_SUB", "1")
    resp = client.get("/v1/billing/balance", headers=HDRS)
    assert resp.status_code == 401, resp.text


def test_test_sub_denied_in_production_without_switch(client, monkeypatch):
    """production 無開關 → 401（既有 production 守衛不回退）。"""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ALLOW_TEST_SUB", raising=False)
    resp = client.get("/v1/billing/balance", headers=HDRS)
    assert resp.status_code == 401