"""plan-controller 單元測試：讀真實 plans.yaml、驗證、渲染、patch payload、dry-run／apply 注入 runner。

不連真實 K8s：所有 kubectl 執行以假 runner 注入。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

import plan_controller as pc

REPO_PLANS = pc.DEFAULT_PLANS_PATH  # hwyuan-portal/backend/data/plans.yaml（唯讀）


# ---------- fixtures ----------

@pytest.fixture(scope="module")
def real_plans() -> dict:
    return pc.load_plans(REPO_PLANS)


def _make_plan(**overrides) -> dict:
    plan = {
        "id": "shared-mini",
        "name": "共享池・入門",
        "tier": "shared",
        "requires_verification": False,
        "quota": {
            "requests_cpu": "1",
            "requests_memory_mib": 2048,
            "limits_cpu": "2",
            "limits_memory_mib": 4096,
            "pods": 5,
            "services": 5,
            "services_nodeports": 0,
            "services_loadbalancers": 0,
            "persistentvolumeclaims": 1,
            "requests_storage_gib": 1,
        },
        "limits": {
            "container": {
                "default_request": {"cpu": "100m", "memory": "128Mi"},
                "default": {"cpu": "500m", "memory": "512Mi"},
                "max": {"cpu": "1", "memory": "1Gi"},
                "min": {"cpu": "10m", "memory": "16Mi"},
            },
            "pod": {"max": {"cpu": "1", "memory": "2Gi"}},
        },
    }
    plan.update(overrides)
    return plan


class FakeRunner:
    """假 kubectl runner：記錄呼叫；可預設回傳成功或 'not found'。"""

    def __init__(self, rc: int = 0, stderr: str = ""):
        self.calls: list[tuple[list[str], str | None]] = []
        self.rc = rc
        self.stderr = stderr

    def __call__(self, argv, stdin_text):
        self.calls.append((argv, stdin_text))
        return subprocess.CompletedProcess(argv, self.rc, stdout="namespace/t-a\nnamespace/t-b\n", stderr=self.stderr)


# ---------- 載入與驗證（真實 plans.yaml） ----------

def test_load_real_plans_six_plans(real_plans):
    assert len(real_plans) == 6
    assert set(real_plans) == {
        "shared-mini", "shared-std", "shared-pro",
        "dedicated-linux", "dedicated-gpu", "dedicated-win2022",
    }


def test_real_plans_pass_validation(real_plans):
    pc.validate_plans(real_plans)  # 不拋錯即通過


def test_missing_file_raises(tmp_path):
    with pytest.raises(pc.PlanError):
        pc.load_plans(tmp_path / "nope.yaml")


def test_bad_yaml_raises(tmp_path):
    f = tmp_path / "bad.yaml"
    f.write_text("plans: [unclosed", encoding="utf-8")
    with pytest.raises(pc.PlanError):
        pc.load_plans(f)


def test_no_plans_key_raises(tmp_path):
    f = tmp_path / "empty.yaml"
    f.write_text("foo: 1", encoding="utf-8")
    with pytest.raises(pc.PlanError):
        pc.load_plans(f)


def test_loadbalancers_nonzero_rejected():
    plan = _make_plan()
    plan["quota"]["services_loadbalancers"] = 1
    with pytest.raises(pc.PlanError, match="loadbalancers"):
        pc.validate_plan(plan)


def test_requests_gt_limits_cpu_rejected():
    plan = _make_plan()
    plan["quota"]["requests_cpu"] = "4"
    with pytest.raises(pc.PlanError, match="requests_cpu"):
        pc.validate_plan(plan)


def test_requests_gt_limits_memory_rejected():
    plan = _make_plan()
    plan["quota"]["requests_memory_mib"] = 8192
    with pytest.raises(pc.PlanError, match="requests_memory_mib"):
        pc.validate_plan(plan)


def test_shared_mini_must_not_require_verification():
    plan = _make_plan(requires_verification=True)
    with pytest.raises(pc.PlanError, match="shared-mini"):
        pc.validate_plan(plan)


def test_shared_mini_may_have_nodeports():
    # WORKPKG-QT1（2026-12-18）：对外 port 不設限——shared-mini
    # services_nodeports 不再必須為 0（原本抛 PlanError）
    plan = _make_plan()
    plan["quota"]["services_nodeports"] = 65535
    pc.validate_plan(plan)  # 不拋錯即通過
    plan["quota"]["services_nodeports"] = 3
    pc.validate_plan(plan)


def test_dedicated_plan_requires_verification():
    plan = _make_plan(id="dedicated-linux", tier="dedicated", requires_verification=False)
    with pytest.raises(pc.PlanError, match="requires_verification"):
        pc.validate_plan(plan)


def test_unknown_tier_rejected():
    with pytest.raises(pc.PlanError, match="tier"):
        pc.validate_plan(_make_plan(tier="golden"))


def test_missing_quota_block_rejected():
    plan = _make_plan()
    del plan["quota"]
    with pytest.raises(pc.PlanError, match="quota"):
        pc.validate_plan(plan)


# ---------- 渲染 ----------

def test_quota_hard_key_mapping(real_plans):
    hard = pc.build_quota_hard(real_plans["shared-std"])
    assert hard["requests.cpu"] == "2"   # v0.2 GL 建議值（原 "4"）
    assert hard["requests.memory"] == "6Gi"  # 6144 MiB → 6Gi（原 8Gi）
    assert hard["limits.memory"] == "12Gi"   # 原 16Gi
    assert hard["pods"] == "20"
    assert hard["services.nodeports"] == "5"
    assert hard["services.loadbalancers"] == "0"
    assert hard["requests.storage"] == "20Gi"


def test_mib_not_divisible_keeps_mi():
    assert pc._mib_to_quantity(1536) == "1536Mi"
    assert pc._mib_to_quantity(2048) == "2Gi"


def test_gpu_plan_has_nvidia_quota(real_plans):
    hard = pc.build_quota_hard(real_plans["dedicated-gpu"])
    assert hard["requests.nvidia.com/gpu"] == "1"
    # 其他方案無 GPU 鍵
    assert "requests.nvidia.com/gpu" not in pc.build_quota_hard(real_plans["shared-std"])


def test_resource_quota_manifest_shape(real_plans):
    rq = pc.build_resource_quota(real_plans["shared-mini"], "t-demo")
    assert rq["kind"] == "ResourceQuota"
    assert rq["metadata"]["name"] == "plan-quota"
    assert rq["metadata"]["namespace"] == "t-demo"
    assert rq["metadata"]["labels"][pc.PLAN_LABEL] == "shared-mini"
    assert "requests.cpu" in rq["spec"]["hard"]


def test_limit_range_manifest_contains_container_and_pod(real_plans):
    lr = pc.build_limit_range(real_plans["shared-std"], "t-demo")
    assert lr["kind"] == "LimitRange"
    assert lr["metadata"]["name"] == "plan-limits"
    types = [item["type"] for item in lr["spec"]["limits"]]
    assert types == ["Container", "Pod"]
    container = lr["spec"]["limits"][0]
    assert container["defaultRequest"] == {"cpu": "100m", "memory": "128Mi"}
    assert container["max"]["memory"] == "2Gi"   # v0.2 GL R4（原 "4Gi"）


def test_render_yaml_roundtrips(real_plans):
    text = pc.render_yaml(pc.build_resource_quota(real_plans["shared-pro"], "t-demo"))
    parsed = yaml.safe_load(text)
    assert parsed["spec"]["hard"]["requests.cpu"] == "4"   # v0.2 GL 建議值（原 "16"）


# ---------- patch payload 與指令 ----------

def test_patch_payload_is_valid_json_dict(real_plans):
    payload = pc.build_patch_payload(real_plans["shared-pro"], "t-demo")
    text = json.dumps(payload)
    parsed = json.loads(text)
    assert parsed["kind"] == "ResourceQuota"
    assert parsed["metadata"]["namespace"] == "t-demo"
    assert parsed["spec"]["hard"]["services.nodeports"] == "20"


def test_patch_command_targets_plan_quota():
    payload = '{"spec":{"hard":{"requests.cpu":"1"}}}'
    cmd = pc.patch_command("t-demo", payload)
    assert cmd[:4] == ["kubectl", "patch", "resourcequota", "plan-quota"]
    assert "--namespace" in cmd and "t-demo" in cmd
    # 缺陷 A 回歸：kubectl v1.37 `--patch-file -` 不讀 stdin，必須改內聯 --patch。
    assert "--patch-file" not in cmd
    assert "-" not in cmd
    assert cmd[-1] == f"--patch={payload}"


# ---------- discover 與 apply（注入 runner，不碰真叢集） ----------

def test_discover_namespaces_filters_prefix():
    runner = FakeRunner()
    names = pc.discover_namespaces("t-", runner)
    assert names == ["t-a", "t-b"]


def test_discover_namespaces_failure_raises():
    runner = FakeRunner(rc=1, stderr="connection refused")
    with pytest.raises(pc.PlanError, match="kubectl"):
        pc.discover_namespaces("t-", runner)


def test_apply_dry_run_does_not_call_runner(real_plans):
    runner = FakeRunner()
    res = pc.apply_namespace(real_plans["shared-mini"], "t-demo", execute=False, runner=runner)
    assert res["executed"] is False
    assert runner.calls == []
    assert "plan-quota" in res["patch_payload"]


def test_apply_execute_replaces_quota_with_full_manifest(real_plans):
    runner = FakeRunner(rc=0)
    res = pc.apply_namespace(real_plans["shared-pro"], "t-demo", execute=True, runner=runner)
    assert res["executed"] is True
    assert res["error"] is None
    assert [c["returncode"] for c in res["commands"]] == [0, 0, 0]
    assert len(runner.calls) == 3
    delete_argv, delete_stdin = runner.calls[0]
    assert delete_argv[:4] == ["kubectl", "delete", "resourcequota", "plan-quota"]
    assert "--ignore-not-found" in delete_argv
    assert delete_stdin is None
    kinds = []
    for argv, stdin_text in runner.calls[1:]:
        assert argv == ["kubectl", "apply", "-f", "-"]
        kinds.append(yaml.safe_load(stdin_text)["kind"])
    assert kinds == ["ResourceQuota", "LimitRange"]
    quota = yaml.safe_load(runner.calls[1][1])
    assert quota["spec"]["hard"]["requests.cpu"] == "4"   # shared-pro v0.2（原 "16"）
    # 缺陷 A 回歸：execute 路徑不得再使用不吃 stdin 的 --patch-file。
    for argv, _ in runner.calls:
        assert "--patch-file" not in argv
        assert argv[:2] != ["kubectl", "patch"]


class ScriptedRunner:
    """依序回傳指定結果的假 runner；每個元素為 (rc, stderr)。"""

    def __init__(self, responses: list[tuple[int, str]]):
        self.responses = list(responses)
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin_text):
        self.calls.append((argv, stdin_text))
        rc, stderr = self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]
        return subprocess.CompletedProcess(argv, rc, stdout="", stderr=stderr)


def test_apply_execute_failure_is_not_executed_true(real_plans):
    runner = ScriptedRunner([(1, 'Error from server (Forbidden): nope')])
    res = pc.apply_namespace(real_plans["shared-mini"], "t-demo", execute=True, runner=runner)
    assert res["executed"] is False
    assert "Forbidden" in res["error"]
    assert len(runner.calls) == 1
    assert len(res["commands"]) == 1
    assert res["commands"][0]["returncode"] == 1


def test_apply_execute_stops_when_quota_apply_fails(real_plans):
    runner = ScriptedRunner([(0, ""), (1, "quota apply boom")])
    res = pc.apply_namespace(real_plans["shared-mini"], "t-demo", execute=True, runner=runner)
    assert res["executed"] is False
    assert res["error"] == "quota apply boom"
    assert len(runner.calls) == 2  # 不再嘗試 LimitRange
    assert [c["returncode"] for c in res["commands"]] == [0, 1]


def test_apply_execute_stops_when_limitrange_apply_fails(real_plans):
    runner = ScriptedRunner([(0, ""), (0, ""), (1, "limitrange boom")])
    res = pc.apply_namespace(real_plans["shared-mini"], "t-demo", execute=True, runner=runner)
    assert res["executed"] is False
    assert res["error"] == "limitrange boom"
    assert len(runner.calls) == 3


def test_cli_apply_execute_failure_exits_nonzero(real_plans, monkeypatch, capsys):
    runner = ScriptedRunner([(1, "delete forbidden")])
    monkeypatch.setattr(pc, "_real_runner", runner)
    rc = pc.main(["apply", "--plan", "shared-mini", "--namespaces", "t-demo", "--execute"])
    assert rc == 1
    out = capsys.readouterr().out
    data = json.loads(out[out.index("{"):])
    assert data["executed"] is False
    assert "delete forbidden" in data["error"]


def test_cli_apply_execute_partial_namespace_failure_exits_nonzero(monkeypatch, capsys):
    responses = [(0, ""), (0, ""), (0, "")] + [(1, "second ns failed")]
    runner = ScriptedRunner(responses)
    monkeypatch.setattr(pc, "_real_runner", runner)
    rc = pc.main(["apply", "--plan", "shared-mini", "--namespaces", "t-a,t-b", "--execute"])
    assert rc == 1
    out = capsys.readouterr().out
    # 兩個 namespace 各自印出一段 JSON；解析後確認第一個成功、第二個失敗。
    objs = []
    decoder = json.JSONDecoder()
    idx = 0
    while True:
        idx = out.find("{", idx)
        if idx < 0:
            break
        obj, end = decoder.raw_decode(out, idx)
        objs.append(obj)
        idx = end
    assert [o["executed"] for o in objs] == [True, False]
    assert "second ns failed" in objs[1]["error"]


def test_cli_apply_execute_success_exits_zero(monkeypatch, capsys):
    runner = FakeRunner(rc=0)
    monkeypatch.setattr(pc, "_real_runner", runner)
    rc = pc.main(["apply", "--plan", "shared-mini", "--namespaces", "t-demo", "--execute"])
    assert rc == 0
    out = capsys.readouterr().out
    data = json.loads(out[out.index("{"):])
    assert data["executed"] is True


class StatefulQuotaRunner:
    """模擬叢集 ResourceQuota 狀態：delete 清除、apply 以完整 manifest 覆蓋。

    刻意重現舊缺陷語義：若收到 kubectl patch --patch-file - 就回傳 kubectl v1.37 的錯誤。
    """

    def __init__(self):
        self.quotas: dict[str, dict] = {}
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin_text):
        self.calls.append((argv, stdin_text))
        if "--patch-file" in argv:
            return subprocess.CompletedProcess(
                argv, 1, stdout="", stderr="error: unable to read patch file: open -: no such file or directory"
            )
        if argv[:2] == ["kubectl", "delete"]:
            ns = argv[argv.index("--namespace") + 1]
            self.quotas.pop(ns, None)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
        if argv[:3] == ["kubectl", "apply", "-f"]:
            manifest = yaml.safe_load(stdin_text)
            if manifest["kind"] == "ResourceQuota":
                self.quotas[manifest["metadata"]["namespace"]] = manifest["spec"]["hard"]
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="unexpected command")


def test_apply_execute_downgrade_leaves_no_stale_gpu_key(real_plans):
    runner = StatefulQuotaRunner()
    up = pc.apply_namespace(real_plans["dedicated-gpu"], "t-demo", execute=True, runner=runner)
    assert up["executed"] is True
    assert runner.quotas["t-demo"]["requests.nvidia.com/gpu"] == "1"
    down = pc.apply_namespace(real_plans["shared-mini"], "t-demo", execute=True, runner=runner)
    assert down["executed"] is True
    # 缺陷 B 回歸：降級後完整覆蓋，不殘留 GPU 鍵。
    assert "requests.nvidia.com/gpu" not in runner.quotas["t-demo"]
    assert runner.quotas["t-demo"]["limits.memory"] == "2Gi"   # shared-mini v0.2：2048 MiB → 2Gi（原 4Gi）


# ---------- CLI（main 進程內呼叫） ----------

def test_cli_render_to_stdout(capsys):
    rc = pc.main(["render", "--namespace", "t-demo"])
    assert rc == 0
    out = capsys.readouterr().out
    assert out.count("kind: ResourceQuota") == 6
    assert out.count("kind: LimitRange") == 6


def test_cli_render_to_outdir(tmp_path, capsys):
    rc = pc.main(["render", "--out-dir", str(tmp_path / "plans")])
    assert rc == 0
    files = sorted(p.name for p in (tmp_path / "plans").iterdir())
    assert len(files) == 12  # 6 方案 × 2 物件
    assert "shared-mini--resourcequota.yaml" in files


def test_cli_patch_unknown_plan_exits_2(capsys):
    rc = pc.main(["patch", "--plan", "nope", "--namespace", "t-demo"])
    assert rc == 2
    assert "未知方案" in capsys.readouterr().err


def test_cli_apply_requires_namespaces(capsys):
    rc = pc.main(["apply", "--plan", "shared-mini"])
    assert rc == 2
    assert "--namespaces" in capsys.readouterr().err


def test_cli_apply_dry_run_lists_payload(capsys):
    rc = pc.main(["apply", "--plan", "shared-std", "--namespaces", "t-demo"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "[dry-run]" in out
    assert '\\"requests.cpu\\": \\"2\\"' in out  # patch_payload 為內嵌 JSON 字串（跳脫後）；v0.2 shared-std（原 "4"）
    parsed = json.loads(out[out.index("{"):])
    assert json.loads(parsed["patch_payload"])["spec"]["hard"]["requests.cpu"] == "2"   # v0.2（原 "4"）


def test_cli_bad_plans_path_exits_2(capsys, tmp_path):
    rc = pc.main(["--plans", str(tmp_path / "missing.yaml"), "render"])
    assert rc == 2
    assert "找不到" in capsys.readouterr().err