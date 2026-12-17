"""quota_bridge 測試（任務 1.37 G4，工作包 UA6）。仅新增档案。"""

from __future__ import annotations

import json

import pytest

from quota_bridge import QuotaCheck, check_plan, dispatch_with_quota, namespace_quota
from matrix import PLAN_QUOTAS, plan_quota


# ---------------------------------------------------------------------------
# check_plan（方案配額，純函式）
# ---------------------------------------------------------------------------

def test_check_plan_ok_within_starter():
    check = check_plan("starter", cpu_millicores=400, memory_mib=400)
    assert check.ok
    assert check.violations == []
    assert check.quota == plan_quota("starter")


def test_check_plan_cpu_violation():
    check = check_plan("starter", cpu_millicores=600)
    assert not check.ok
    assert any("CPU" in v for v in check.violations)


def test_check_plan_memory_violation():
    check = check_plan("standard", memory_mib=3000)
    assert not check.ok
    assert any("記憶體" in v for v in check.violations)


def test_check_plan_both_violations():
    check = check_plan("starter", cpu_millicores=9999, memory_mib=9999)
    assert len(check.violations) == 2


def test_check_plan_image_over_limit_flagged_not_blocked():
    GiB = 1024**3
    check = check_plan("starter", compressed_bytes=6 * GiB)
    assert check.image_over_limit is True
    assert check.ok  # 超限→专属节点，不在本层封锁


def test_check_plan_unknown_plan_raises():
    with pytest.raises(KeyError):
        check_plan("enterprise")


def test_all_plans_quota_sane():
    for plan, quota in PLAN_QUOTAS.items():
        assert quota["cpu_millicores"] > 0
        assert quota["memory_mib"] > 0
        assert quota["image_bytes"] > 0
        assert quota["replicas"] >= 1


# ---------------------------------------------------------------------------
# namespace_quota（注入 runner，免真 kubectl）
# ---------------------------------------------------------------------------

class _FakeProc:
    def __init__(self, stdout: str):
        self.stdout = stdout


def test_namespace_quota_empty():
    quotas = namespace_quota("demo", runner=lambda argv: _FakeProc(""))
    assert quotas == {}


def test_namespace_quota_parses_hard_and_used():
    payload = {
        "items": [{
            "metadata": {"name": "plan-starter"},
            "spec": {"hard": {"limits.cpu": "500m", "limits.memory": "512Mi"}},
            "status": {"used": {"limits.cpu": "100m"}},
        }],
    }
    quotas = namespace_quota("demo", runner=lambda argv: _FakeProc(json.dumps(payload)))
    assert "plan-starter" in quotas
    assert "500m" in quotas["plan-starter"]["hard"]
    assert "100m" in quotas["plan-starter"]["used"]


# ---------------------------------------------------------------------------
# dispatch_with_quota（注入 dispatcher，免真派送）
# ---------------------------------------------------------------------------

def _fake_dispatcher(image_info, run_options, **kw):
    return {"decision": {"pool": "shared", "status": "ok"},
            "manifest": {"kind": "Pod"}, "gap": None}


def test_dispatch_blocked_on_violation():
    called = []

    def dispatcher(*a, **kw):
        called.append(1)
        return _fake_dispatcher(*a, **kw)

    result = dispatch_with_quota(
        {"os": "linux", "architectures": ["linux/amd64"]}, {},
        plan="starter", cpu_millicores=600, dispatcher=dispatcher)
    assert result["blocked"] is True
    assert result["decision"] is None
    assert result["manifest"] is None
    assert called == []  # fail-closed：未呼叫底層派送
    assert result["quota"]["plan"] == "starter"


def test_dispatch_passes_through_when_ok():
    result = dispatch_with_quota(
        {"os": "linux", "architectures": ["linux/amd64"]}, {},
        plan="standard", cpu_millicores=1000, memory_mib=1024,
        dispatcher=_fake_dispatcher,
        image="nginx:1.27", namespace="demo", name="app-01")
    assert result["blocked"] is False
    assert result["decision"]["pool"] == "shared"
    assert result["manifest"]["kind"] == "Pod"


def test_dispatch_gap_propagated():
    def dispatcher(*a, **kw):
        return {"decision": {"pool": "dedicated-arm64", "status": "ok"},
                "manifest": None, "gap": "Lab 尚無 dedicated-arm64 節點池"}

    result = dispatch_with_quota(
        {"os": "linux", "architectures": ["linux/arm64"]}, {},
        plan="pro", dispatcher=dispatcher)
    assert result["blocked"] is False
    assert "dedicated-arm64" in result["gap"]


def test_quota_check_to_dict_roundtrip():
    check = QuotaCheck(plan="pro", ok=True, quota={"cpu_millicores": 8000})
    assert check.to_dict()["plan"] == "pro"
    assert check.to_dict()["ok"] is True