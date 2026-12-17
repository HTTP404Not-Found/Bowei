"""工作包 W4b 測試：1.53 租戶應用總量配額檢查（POST /v1/apps × plans.yaml max_apps）。

全部離線（in-memory SQLite＋TestClient＋真实 plans.yaml），零集群呼叫、零網路。
"""
from __future__ import annotations



import pytest
import yaml

from app.models import TrustLevel
from app.services import quotas
from app.services.plans_data import (
    DEFAULT_PLANS_PATH,
    PlanSchemaError,
    load_plans,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _create_app(client, name="web", image="nginx:latest", **extra):
    payload = {
        "name": name,
        "image": image,
        "replicas": 1,
        "cpu_millicores": 250,
        "memory_mb": 256,
    }
    payload.update(extra)
    return client.post("/v1/apps", json=payload, headers=HDRS)


# ---------------------------------------------------------------------------
# 資料層：plans.yaml max_apps 欄位
# ---------------------------------------------------------------------------


def test_plans_yaml_declares_max_apps_for_all_plans():
    plans = load_plans()
    assert len(plans) == 6
    for entry in plans:
        assert isinstance(entry.get("max_apps"), int) and entry["max_apps"] > 0, (
            f"plan {entry['id']} missing valid max_apps")


def test_max_apps_schema_rejects_bad_value(tmp_path):
    raw = yaml.safe_load(DEFAULT_PLANS_PATH.read_text(encoding="utf-8"))
    raw["plans"][0]["max_apps"] = 0
    p = tmp_path / "plans.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(PlanSchemaError) as exc:
        load_plans(p)
    assert "max_apps" in str(exc.value)


def test_max_apps_schema_rejects_non_int(tmp_path):
    raw = yaml.safe_load(DEFAULT_PLANS_PATH.read_text(encoding="utf-8"))
    raw["plans"][0]["max_apps"] = "many"
    p = tmp_path / "plans.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(PlanSchemaError) as exc:
        load_plans(p)
    assert "max_apps" in str(exc.value)


# ---------------------------------------------------------------------------
# 服務層：check_app_count
# ---------------------------------------------------------------------------


def test_check_app_count_passes_at_limit(tenant):
    # shared-mini max_apps = 5；含欲新增在內共 5 個 → 通過
    limits = quotas.check_app_count(tenant, 5)
    assert limits.plan_id == "shared-mini"
    assert limits.max_apps == 5


def test_check_app_count_raises_over_limit(tenant):
    with pytest.raises(quotas.QuotaViolation) as exc:
        quotas.check_app_count(tenant, 6)
    assert "租戶應用總量" in str(exc.value)
    assert exc.value.limit == 5
    assert exc.value.plan_id == "shared-mini"


def test_check_app_count_plan_override(tenant, monkeypatch):
    # body.plan 指定 shared-pro（max_apps=20）→ 6 個不超過
    limits = quotas.check_app_count(tenant, 6, plan_id="shared-pro")
    assert limits.plan_id == "shared-pro"
    assert limits.max_apps == 20
    # 21 個 → 拒絕
    with pytest.raises(quotas.QuotaViolation):
        quotas.check_app_count(tenant, 21, plan_id="shared-pro")


def test_check_app_count_unknown_plan_raises(tenant):
    with pytest.raises(quotas.QuotaViolation) as exc:
        quotas.check_app_count(tenant, 1, plan_id="no-such-plan")
    assert exc.value.kind == "plan"


def test_check_app_count_no_limit_when_field_absent(tenant, monkeypatch):
    # max_apps 未設定（可選欄位）→ 不限制，向後相容
    monkeypatch.setattr(
        quotas, "get_plan",
        lambda pid: {"id": pid, "image_max_size_mb": 1, "quota": {}},
    )
    limits = quotas.check_app_count(tenant, 999)
    assert limits.max_apps is None


# ---------------------------------------------------------------------------
# API 層：POST /v1/apps
# ---------------------------------------------------------------------------


def test_api_rejects_over_plan_max_apps(client, tenant, db_session):
    # tenant.quota_apps（DB 層）放大到 100，让方案层 max_apps=5 成为瓶颈
    tenant.quota_apps = 100
    db_session.commit()
    for i in range(5):
        resp = _create_app(client, name=f"app{i}")
        assert resp.status_code == 201, resp.text
    resp = _create_app(client, name="app5")
    assert resp.status_code == 422
    assert "租戶應用總量" in resp.json()["detail"]


def test_api_deleted_apps_not_counted(client, tenant, db_session):
    # 删 1 个后总数回到 4 → 第 5 个新建仍可通过（软删除不计入总量）
    tenant.quota_apps = 100
    db_session.commit()
    for i in range(5):
        assert _create_app(client, name=f"app{i}").status_code == 201
    app_id = client.get("/v1/apps", headers=HDRS).json()[0]["id"]
    assert client.delete(f"/v1/apps/{app_id}", headers=HDRS).status_code == 204
    resp = _create_app(client, name="app5")
    assert resp.status_code == 201, resp.text


def test_api_plan_override_uses_selected_plan(client, tenant, db_session):
    # body.plan=shared-pro（max_apps=20）时以所选方案为准，不受 shared-mini 5 限制
    tenant.quota_apps = 100
    tenant.trust_level = TrustLevel.STANDARD
    db_session.commit()
    for i in range(6):
        resp = _create_app(client, name=f"pro{i}", plan="shared-pro")
        assert resp.status_code == 201, resp.text
    resp = _create_app(client, name="pro6", plan="shared-pro")
    # 6 ≤ 20 → 仍应通过；再确认超限路径：直接建到 21 个太慢，改验服务层已覆盖
    assert resp.status_code == 201, resp.text


def test_api_db_quota_still_enforced(client, tenant, db_session):
    # 回归：DB 层 quota_apps（403）仍先于方案层（422）生效
    tenant.quota_apps = 1
    db_session.commit()
    assert _create_app(client).status_code == 201
    resp = _create_app(client, name="web2")
    assert resp.status_code == 403
    assert "配額" in resp.json()["detail"]