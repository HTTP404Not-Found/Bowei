"""工作包 UC（2026-12-17）：GET /v1/plans 方案清單 + POST /v1/apps 带 plan 驗証。

數據源一律 data/plans.yaml（经 services.plans_data 驗證載入）——本測試同时是
「前端不得硬編碼方案／價格」的契约測試：
- 清單字段（id/name/tier/requires_verification/price_cents/資源上限）真實存在
- price_cents 現况全部 null（任務 3.10 待 owner 確认）→ 如實回 null，不造假數字
- 部署带 plan：方案不存在 422、未驗證租戶用需驗證方案 403、
  每副本資源超方案上限 422、成功时 run_options["plan"] 落库
"""
from app.models import TrustLevel

HDRS = {"X-Test-Sub": "test-sub-alice"}

PLAN_IDS = {
    "shared-mini", "shared-std", "shared-pro",
    "dedicated-linux", "dedicated-gpu", "dedicated-win2022",
}


def _create_app(client, name="web", **extra):
    payload = {
        "name": name,
        "image": "nginx:latest",
        "run_options": {"ports": [80], "env": {"K": "V"}},
        "replicas": 1,
        "cpu_millicores": 250,
        "memory_mb": 256,
    }
    payload.update(extra)
    return client.post("/v1/apps", json=payload, headers=HDRS)


# ---------- GET /v1/plans（公开，無需 token；與 /v1/catalog 同层級） ----------


def test_list_plans_public(client):
    resp = client.get("/v1/plans")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["count"] == len(data["plans"])
    assert {p["id"] for p in data["plans"]} == PLAN_IDS
    for p in data["plans"]:
        # 資源上限由 limits.container.max 換算（不得為 0＝解析失敗）
        assert p["max_cpu_millicores"] > 0
        assert p["max_memory_mb"] > 0
        assert isinstance(p["requires_verification"], bool)
        # 诚實原则：價格未定案（任務 3.10）→ null；定案後此处随 yaml 更新
        assert p["price_cents"] is None


def test_list_plans_limits_match_yaml(client):
    resp = client.get("/v1/plans")
    by_id = {p["id"]: p for p in resp.json()["plans"]}
    # plans.yaml：shared-mini max {cpu: 500m, memory: 1Gi}
    assert by_id["shared-mini"]["max_cpu_millicores"] == 500
    assert by_id["shared-mini"]["max_memory_mb"] == 1024
    assert by_id["shared-mini"]["requires_verification"] is False
    # plans.yaml：shared-std max {cpu: "1", memory: 2Gi}
    assert by_id["shared-std"]["max_cpu_millicores"] == 1000
    assert by_id["shared-std"]["max_memory_mb"] == 2048
    assert by_id["shared-std"]["requires_verification"] is True


def test_get_plan_detail_and_404(client):
    ok = client.get("/v1/plans/shared-mini")
    assert ok.status_code == 200
    assert ok.json()["id"] == "shared-mini"
    missing = client.get("/v1/plans/no-such-plan")
    assert missing.status_code == 404


# ---------- POST /v1/apps 带 plan（工作包 UC：選择→建 app 真的走到） ----------


def test_create_app_with_plan_persisted(client, tenant):
    resp = _create_app(client, plan="shared-mini")
    assert resp.status_code == 201, resp.text
    assert resp.json()["run_options"]["plan"] == "shared-mini"


def test_create_app_unknown_plan_rejected(client, tenant):
    resp = _create_app(client, name="ghost", plan="no-such-plan")
    assert resp.status_code == 422
    assert "方案不存在" in resp.json()["detail"]


def test_create_app_cpu_exceeds_plan_limit(client, tenant):
    # shared-mini 上限 500m（limits.container.max.cpu）
    resp = _create_app(client, name="big", cpu_millicores=1000, plan="shared-mini")
    assert resp.status_code == 422
    assert "cpu" in resp.json()["detail"]


def test_create_app_memory_exceeds_plan_limit(client, tenant):
    # shared-mini 上限 1Gi＝1024Mi（limits.container.max.memory）
    resp = _create_app(client, name="big", memory_mb=2048, plan="shared-mini")
    assert resp.status_code == 422
    assert "memory" in resp.json()["detail"]


def test_new_tenant_restricted_to_shared_mini(client, tenant):
    # tenant fixture 預设為 TrustLevel.NEW；shared-std 需驗證 → 403
    resp = _create_app(client, name="std", cpu_millicores=500, memory_mb=512,
                       plan="shared-std")
    assert resp.status_code == 403
    assert "驗證" in resp.json()["detail"]


def test_verified_tenant_can_pick_shared_std(client, tenant, db_session):
    tenant.trust_level = TrustLevel.STANDARD
    db_session.commit()
    resp = _create_app(client, name="std", cpu_millicores=500, memory_mb=512,
                       plan="shared-std")
    assert resp.status_code == 201, resp.text
    assert resp.json()["run_options"]["plan"] == "shared-std"


def test_create_app_without_plan_still_works(client, tenant):
    # 向後兼容：不带 plan 的既有呼叫端不受影響（run_options 無 plan 键）
    resp = _create_app(client)
    assert resp.status_code == 201, resp.text
    assert "plan" not in resp.json()["run_options"]