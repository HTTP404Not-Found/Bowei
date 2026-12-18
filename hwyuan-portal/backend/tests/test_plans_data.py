"""tests/test_plans_data.py — plans.yaml 資料層測試（task 2.22）。"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from app.services.plans_data import (
    DEFAULT_PLANS_PATH,
    Plans,
    PlanSchemaError,
    get_all_plans,
    get_plan,
    get_plans,
    load_plans,
    validate_plan,
)

EXPECTED_IDS = [
    "shared-mini", "shared-std", "shared-pro",
    "dedicated-linux", "dedicated-gpu", "dedicated-win2022",
]


@pytest.fixture(scope="module")
def plans() -> list:
    return load_plans()


@pytest.fixture(scope="module")
def plans_by_id(plans) -> dict:
    return {p["id"]: p for p in plans}


def test_default_plans_file_exists():
    assert DEFAULT_PLANS_PATH.exists(), f"missing {DEFAULT_PLANS_PATH}"


def test_load_plans_has_six_expected_plans(plans, plans_by_id):
    assert len(plans) == 6
    assert [p["id"] for p in plans] == EXPECTED_IDS
    assert set(plans_by_id) == set(EXPECTED_IDS)


def test_all_plans_pass_schema_validation(plans):
    # load_plans(validate=True) already validated; double-check explicitly
    for i, entry in enumerate(plans):
        assert validate_plan(entry, i)["id"] == entry["id"]


def test_shared_mini_is_default_and_port_unlimited(plans_by_id):
    # WORKPKG-QT1（2026-12-18）：對外 port 不設限——shared-mini
    # max_external_ports／services_nodeports 由 0 改為 65535（實質無上限）
    mini = plans_by_id["shared-mini"]
    assert mini["requires_verification"] is False
    assert mini["max_external_ports"] == 65535
    assert mini["quota"]["services_nodeports"] == 65535
    assert mini["image_max_size_mb"] == 512


def test_other_plans_require_verification(plans_by_id):
    for pid, p in plans_by_id.items():
        if pid != "shared-mini":
            assert p["requires_verification"] is True, pid


def test_external_ports_match_nodeport_quota(plans_by_id):
    # WORKPKG-QT1：shared-mini 0 → 65535（不設限）；其他方案不动
    expected_ports = {
        "shared-mini": 65535, "shared-std": 5, "shared-pro": 20,
        "dedicated-linux": 50, "dedicated-gpu": 20, "dedicated-win2022": 20,
    }
    for pid, ports in expected_ports.items():
        p = plans_by_id[pid]
        assert p["max_external_ports"] == ports, pid
        assert p["quota"]["services_nodeports"] == ports, pid
        assert p["quota"]["services_loadbalancers"] == 0, pid


def test_tiers_and_image_limits(plans_by_id):
    assert plans_by_id["shared-mini"]["tier"] == "shared"
    assert plans_by_id["shared-std"]["tier"] == "shared"
    assert plans_by_id["shared-pro"]["tier"] == "shared"
    for pid in ("dedicated-linux", "dedicated-gpu", "dedicated-win2022"):
        assert plans_by_id[pid]["tier"] == "dedicated", pid
    sizes = {pid: plans_by_id[pid]["image_max_size_mb"] for pid in EXPECTED_IDS}
    assert sizes == {
        "shared-mini": 512, "shared-std": 1024, "shared-pro": 2048,
        "dedicated-linux": 5120, "dedicated-gpu": 10240,
        "dedicated-win2022": 10240,
    }


def test_requests_never_exceed_limits(plans_by_id):
    for pid, p in plans_by_id.items():
        q = p["quota"]
        assert float(q["requests_cpu"]) <= float(q["limits_cpu"]), pid
        assert q["requests_memory_mib"] <= q["limits_memory_mib"], pid


def test_gpu_and_os_constraints(plans_by_id):
    gpu = plans_by_id["dedicated-gpu"]
    assert gpu["gpu"]["requests_nvidia_com_gpu"] >= 1
    assert gpu["quota"]["requests_nvidia_com_gpu"] >= 1
    win = plans_by_id["dedicated-win2022"]
    assert win["os_constraint"]["os_version_prefix"] == "10.0.20348."
    for pid in ("shared-mini", "shared-std", "shared-pro", "dedicated-linux"):
        assert plans_by_id[pid].get("gpu") is None, pid


def test_compose_limits_and_pending_prices(plans_by_id):
    for pid, p in plans_by_id.items():
        c = p["compose"]
        assert 1 <= c["services_per_stack"] <= 50, pid
        assert c["compose_file_max_kib"] == 256, pid
        assert c["project_archive_max_mib"] == 10, pid
        # 價格一律待確認（任務 3.10 成本模型）→ null
        assert p["price_cents"] is None, pid


def test_get_plan_and_get_all_plans_helpers():
    assert get_plan("shared-pro")["tier"] == "shared"
    assert get_plan("no-such-plan") is None
    assert {p["id"] for p in get_all_plans()} == set(EXPECTED_IDS)
    facade = get_plans()
    assert facade.count() == 6
    assert set(facade.tiers()) == {"shared", "dedicated"}
    assert len(facade.by_tier("dedicated")) == 3
    assert facade.image_max_size_mb("shared-mini") == 512
    assert facade.image_max_size_mb("nope") is None


# ---------- 驗證器：壞資料必須被擋下 ----------

def _mini_plans_file(tmp_path: Path, mutate) -> Path:
    raw = yaml.safe_load(DEFAULT_PLANS_PATH.read_text(encoding="utf-8"))
    mutate(raw)
    p = tmp_path / "plans.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return p


def test_duplicate_ids_rejected(tmp_path):
    def mutate(raw):
        raw["plans"].append(copy.deepcopy(raw["plans"][0]))
    p = _mini_plans_file(tmp_path, mutate)
    with pytest.raises(PlanSchemaError) as exc:
        load_plans(p)
    assert "duplicate" in str(exc.value)


def test_missing_quota_key_rejected(tmp_path):
    def mutate(raw):
        del raw["plans"][0]["quota"]["pods"]
    p = _mini_plans_file(tmp_path, mutate)
    with pytest.raises(PlanSchemaError) as exc:
        load_plans(p)
    assert "pods" in str(exc.value)


def test_bad_tier_rejected(tmp_path):
    def mutate(raw):
        raw["plans"][0]["tier"] = "premium"
    p = _mini_plans_file(tmp_path, mutate)
    with pytest.raises(PlanSchemaError):
        load_plans(p)


def test_shared_mini_with_ports_allowed(tmp_path):
    # WORKPKG-QT1（2026-12-18）：原本「shared-mini 帶埠 → 拒绝」的驗證已移除；
    # 任意 ≥0 的 max_external_ports（＝services_nodeports）都应通過验证
    def mutate(raw):
        raw["plans"][0]["max_external_ports"] = 3
        raw["plans"][0]["quota"]["services_nodeports"] = 3
    p = _mini_plans_file(tmp_path, mutate)
    loaded = load_plans(p)
    assert loaded[0]["max_external_ports"] == 3


def test_nodeport_quota_must_match_max_external_ports(tmp_path):
    # QT1 後仍保留的一致性檢查：services_nodeports ≠ max_external_ports → 拒绝
    def mutate(raw):
        raw["plans"][0]["max_external_ports"] = 3   # nodeports 留在 65535 → 不一致
    p = _mini_plans_file(tmp_path, mutate)
    with pytest.raises(PlanSchemaError) as exc:
        load_plans(p)
    assert "must equal max_external_ports" in str(exc.value)


def test_loadbalancer_quota_must_be_zero(tmp_path):
    def mutate(raw):
        raw["plans"][1]["quota"]["services_loadbalancers"] = 1
    p = _mini_plans_file(tmp_path, mutate)
    with pytest.raises(PlanSchemaError):
        load_plans(p)


def test_requests_above_limits_rejected(tmp_path):
    def mutate(raw):
        raw["plans"][1]["quota"]["limits_cpu"] = "1"  # requests_cpu 4 > 1
    p = _mini_plans_file(tmp_path, mutate)
    with pytest.raises(PlanSchemaError):
        load_plans(p)


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_plans(tmp_path / "nope.yaml")