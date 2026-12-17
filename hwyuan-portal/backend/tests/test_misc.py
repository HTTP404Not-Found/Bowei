"""Registry credential CRUD (task 1.36b skeleton) + abuse intake."""
HDRS = {"X-Test-Sub": "test-sub-alice"}


def test_registry_crud(client, tenant):
    resp = client.post(
        "/v1/registries",
        json={
            "name": "ghcr",
            "registry_host": "ghcr.io",
            "secret_ref": "tenants/x/registry/ghcr",  # reference only, no plaintext
        },
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    reg_id = resp.json()["id"]

    listing = client.get("/v1/registries", headers=HDRS)
    assert len(listing.json()) == 1

    dele = client.delete(f"/v1/registries/{reg_id}", headers=HDRS)
    assert dele.status_code == 204
    assert client.get("/v1/registries", headers=HDRS).json() == []


def test_abuse_report_public(client):
    resp = client.post(
        "/v1/abuse/reports",
        json={"reason": "spam", "target_app_id": None},
    )
    assert resp.status_code == 201
    assert resp.json()["status"] == "open"


def test_billing_balance(client, tenant):
    resp = client.get("/v1/billing/balance", headers=HDRS)
    assert resp.status_code == 200
    assert resp.json()["balance_cents"] == 0

    # WORKPKG-BZ2（P0）：topup 路由已删除（任意金額入帳 stub）→ 404。
    # 入帳路徑為 checkout＋webhook；此處僅驗證路由不存在。
    top = client.post("/v1/billing/topup", json={"amount_cents": 500}, headers=HDRS)
    assert top.status_code == 404


def test_admin_requires_operator_group(client, tenant):
    # X-Test-Sub fallback principal has no groups -> 403
    resp = client.get("/v1/admin/audit-logs", headers=HDRS)
    assert resp.status_code == 403
