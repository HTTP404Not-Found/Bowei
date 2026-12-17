"""工作包 GC（BL-061）測試：tenant chart GNP apiGroup 探測／注入。

驗證重點：
- canal（crd.projectcalico.org/v1）與 calico（projectcalico.org/v3）別名正規化、
  不合法值 fail-fast。
- 讀 CRD JSON（spec.group＋served versions）探測；同時存在時偏好 projectcalico.org。
- 決策優先序：override／環境變數 → 探測 → 回落預設；strict 模式探測失敗即拋錯。
- helm 召喚參數與 values 均帶入 calicoGlobalPolicy.apiGroup；不修改 base_values。
- 若環境有 helm 與 tenant chart，實際算繪驗證 apiVersion 正確（無則 skip）。

執行：``cd hwyuan-portal/backend && .venv/bin/python -m pytest tests/test_workpkg_gc.py -q``
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.services import tenant_chart as tc

_CRD_PATH = (
    Path(__file__).resolve().parents[3]
    / "hwyuan-charts"
    / "charts"
    / "tenant"
)


def _crd(group: str, version: str = "v1", *, served: bool = True, kind: str = "GlobalNetworkPolicy") -> dict:
    return {
        "apiVersion": "apiextensions.k8s.io/v1",
        "kind": "CustomResourceDefinition",
        "metadata": {"name": f"globalnetworkpolicies.{group}"},
        "spec": {
            "group": group,
            "names": {"kind": kind, "plural": "globalnetworkpolicies"},
            "versions": [{"name": version, "served": served, "storage": served}],
        },
    }


def _crd_list(*items: dict) -> str:
    return json.dumps({"apiVersion": "v1", "kind": "List", "items": list(items)})


def _fake_runner(payload: str, calls: list | None = None):
    def runner(argv):
        if calls is not None:
            calls.append(list(argv))
        return payload

    return runner


# ---------------------------------------------------------------------------
# 正規化
# ---------------------------------------------------------------------------


def test_normalize_accepts_canal_and_calico_aliases():
    assert tc.normalize_gnp_api_group("canal") == "crd.projectcalico.org/v1"
    assert tc.normalize_gnp_api_group("calico") == "projectcalico.org/v3"
    assert tc.normalize_gnp_api_group(" Canal ") == "crd.projectcalico.org/v1"
    assert tc.normalize_gnp_api_group("crd.projectcalico.org") == "crd.projectcalico.org/v1"
    assert tc.normalize_gnp_api_group("projectcalico.org/v3") == "projectcalico.org/v3"


@pytest.mark.parametrize("bad", ["", "   ", "flannel", "crd.projectcalico.org/v1;rm -rf /", "a/b/c"])
def test_normalize_rejects_invalid_values(bad):
    with pytest.raises(ValueError):
        tc.normalize_gnp_api_group(bad)


# ---------------------------------------------------------------------------
# 探測
# ---------------------------------------------------------------------------


def test_probe_canal_crd_returns_v1():
    raw = _crd_list(_crd("crd.projectcalico.org", "v1"))
    decision = tc.probe_gnp_api_group(runner=_fake_runner(raw))
    assert decision.api_group == "crd.projectcalico.org/v1"
    assert decision.source == "probe"


def test_probe_calico_crd_returns_v3():
    raw = _crd_list(_crd("projectcalico.org", "v3"))
    decision = tc.probe_gnp_api_group(runner=_fake_runner(raw))
    assert decision.api_group == "projectcalico.org/v3"
    assert decision.source == "probe"


def test_probe_prefers_projectcalico_when_both_groups_exist():
    raw = _crd_list(_crd("crd.projectcalico.org", "v1"), _crd("projectcalico.org", "v3"))
    decision = tc.probe_gnp_api_group(runner=_fake_runner(raw))
    assert decision.api_group == "projectcalico.org/v3"


def test_probe_picks_served_version_and_ignores_unserved():
    crd = _crd("crd.projectcalico.org", "v1")
    crd["spec"]["versions"] = [
        {"name": "v1alpha1", "served": False, "storage": False},
        {"name": "v1", "served": True, "storage": True},
    ]
    decision = tc.probe_gnp_api_group(runner=_fake_runner(_crd_list(crd)))
    assert decision.api_group == "crd.projectcalico.org/v1"


def test_probe_ignores_non_gnp_crds():
    raw = _crd_list(_crd("crd.projectcalico.org", "v1", kind="IPPool"))
    with pytest.raises(tc.GnpProbeError):
        tc.probe_gnp_api_group(runner=_fake_runner(raw))


def test_probe_raises_on_invalid_json_or_empty_items():
    with pytest.raises(tc.GnpProbeError):
        tc.probe_gnp_api_group(runner=_fake_runner("not-json"))
    with pytest.raises(tc.GnpProbeError):
        tc.probe_gnp_api_group(runner=_fake_runner(json.dumps({"items": []})))


def test_probe_uses_kubectl_get_crd_and_kubeconfig():
    calls: list = []
    raw = _crd_list(_crd("crd.projectcalico.org", "v1"))
    tc.probe_gnp_api_group(
        runner=_fake_runner(raw, calls),
        kubeconfig="/tmp/kubeconfig.yaml",
    )
    assert calls == [
        ["kubectl", "get", "crd", "-o", "json", "--kubeconfig", "/tmp/kubeconfig.yaml"]
    ]


def test_probe_wraps_runner_exception():
    def boom(argv):
        raise RuntimeError("kubectl crashed")

    with pytest.raises(tc.GnpProbeError, match="kubectl crashed"):
        tc.probe_gnp_api_group(runner=boom)


# ---------------------------------------------------------------------------
# 決策優先序
# ---------------------------------------------------------------------------


def test_resolve_override_beats_probe_without_calling_kubectl():
    def never_called(argv):  # pragma: no cover - 若被呼叫即失敗
        raise AssertionError("override 存在時不應執行探測")

    decision = tc.resolve_gnp_api_group(override="canal", probe_runner=never_called, env={})
    assert decision.api_group == "crd.projectcalico.org/v1"
    assert decision.source == "config"


def test_resolve_env_override_applies():
    raw = _crd_list(_crd("crd.projectcalico.org", "v1"))
    decision = tc.resolve_gnp_api_group(
        env={"TENANT_GNP_API_GROUP": "calico"},
        probe_runner=_fake_runner(raw),
    )
    assert decision.api_group == "projectcalico.org/v3"
    assert decision.source == "config"


def test_resolve_env_invalid_value_fails_fast():
    with pytest.raises(ValueError):
        tc.resolve_gnp_api_group(env={"TENANT_GNP_API_GROUP": "nonsense"}, probe_runner=_fake_runner("x"))


def test_resolve_probe_success_ignores_default():
    raw = _crd_list(_crd("crd.projectcalico.org", "v1"))
    decision = tc.resolve_gnp_api_group(env={}, probe_runner=_fake_runner(raw))
    assert decision.api_group == "crd.projectcalico.org/v1"
    assert decision.source == "probe"


def test_resolve_probe_failure_falls_back_to_chart_default():
    def broken(argv):
        raise RuntimeError("no kubectl")

    decision = tc.resolve_gnp_api_group(env={}, probe_runner=broken)
    assert decision.api_group == "projectcalico.org/v3"
    assert decision.source == "fallback"
    assert "no kubectl" in decision.detail


def test_resolve_strict_raises_on_probe_failure():
    def broken(argv):
        raise RuntimeError("no kubectl")

    with pytest.raises(tc.GnpProbeError):
        tc.resolve_gnp_api_group(env={}, probe_runner=broken, strict=True)


# ---------------------------------------------------------------------------
# helm 參數／values 注入
# ---------------------------------------------------------------------------


def test_build_gnp_helm_args():
    assert tc.build_gnp_helm_args("canal") == [
        "--set",
        "calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1",
    ]
    assert tc.build_gnp_helm_args(tc.CALICO_GNP_API_GROUP) == [
        "--set",
        "calicoGlobalPolicy.apiGroup=projectcalico.org/v3",
    ]


def test_tenant_chart_values_injects_api_group_without_mutating_base():
    base = {"calicoGlobalPolicy": {"enabled": True, "deniedNets": ["169.254.0.0/16"]}, "tier": "shared"}
    values = tc.tenant_chart_values(
        "alice", api_group="canal", tier="dedicated", base_values=base
    )
    assert values["tenant"] == "alice"
    assert values["tier"] == "dedicated"
    assert values["calicoGlobalPolicy"]["apiGroup"] == "crd.projectcalico.org/v1"
    assert values["calicoGlobalPolicy"]["enabled"] is True
    # base 不被修改（deep copy）
    assert "apiGroup" not in base["calicoGlobalPolicy"]
    assert base["tier"] == "shared"


def test_tenant_chart_values_requires_tenant_and_mapping():
    with pytest.raises(ValueError):
        tc.tenant_chart_values("", api_group="canal")
    with pytest.raises(ValueError):
        tc.tenant_chart_values("alice", api_group="calico", base_values={"calicoGlobalPolicy": "x"})


def test_tenant_chart_helm_command_upgrade_includes_api_group_and_tier():
    cmd = tc.tenant_chart_helm_command(
        "alice",
        chart_path="charts/tenant",
        api_group="canal",
        tier="dedicated",
        release="tenant-alice",
        namespace="tenants",
    )
    assert cmd[:4] == ["helm", "upgrade", "--install", "tenant-alice"]
    assert "charts/tenant" in cmd
    assert cmd.count("--set") == 3
    assert "tenant=alice" in cmd
    assert "tier=dedicated" in cmd
    assert "calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1" in cmd
    assert "--namespace" in cmd and "tenants" in cmd


def test_tenant_chart_helm_command_template_without_tier_and_extra_args():
    cmd = tc.tenant_chart_helm_command(
        "bob",
        chart_path="charts/tenant",
        api_group="calico",
        action="template",
        helm_bin="/usr/local/bin/helm",
        extra_args=["--debug"],
    )
    assert cmd[:4] == ["/usr/local/bin/helm", "template", "tenant-bob", "charts/tenant"]
    assert cmd[-1] == "--debug"
    assert "tier=" not in " ".join(cmd)
    assert "calicoGlobalPolicy.apiGroup=projectcalico.org/v3" in cmd


def test_tenant_chart_helm_command_validates_inputs():
    with pytest.raises(ValueError):
        tc.tenant_chart_helm_command("alice", chart_path="c", api_group="canal", action="install")
    with pytest.raises(ValueError):
        tc.tenant_chart_helm_command("", chart_path="c", api_group="canal")


def test_prepare_tenant_chart_command_probes_and_injects():
    raw = _crd_list(_crd("crd.projectcalico.org", "v1"))
    cmd, decision = tc.prepare_tenant_chart_command(
        "alice",
        chart_path="charts/tenant",
        tier="shared",
        env={},
        probe_runner=_fake_runner(raw),
    )
    assert decision.api_group == "crd.projectcalico.org/v1"
    assert decision.source == "probe"
    assert "calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1" in cmd
    assert "tenant=alice" in cmd
    assert "tier=shared" in cmd


def test_prepare_tenant_chart_command_strict_probe_failure_propagates():
    def broken(argv):
        raise RuntimeError("cluster down")

    with pytest.raises(tc.GnpProbeError):
        tc.prepare_tenant_chart_command(
            "alice", chart_path="charts/tenant", env={}, probe_runner=broken, strict=True
        )


def test_cli_helm_args_output(capsys):
    rc = tc.main(["--override", "canal", "--helm-args"])
    assert rc == 0
    out = capsys.readouterr().out.strip()
    assert out == "--set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1"


def test_cli_json_output(capsys):
    rc = tc.main(["--override", "calico"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["apiGroup"] == "projectcalico.org/v3"
    assert payload["source"] == "config"


# ---------------------------------------------------------------------------
# 真實 chart 算繪（環境有 helm＋chart 才跑）
# ---------------------------------------------------------------------------

_helm_ready = shutil.which("helm") is not None and (_CRD_PATH / "Chart.yaml").exists()


@pytest.mark.skipif(not _helm_ready, reason="環境無 helm 或 tenant chart")
def test_real_chart_render_uses_injected_api_group():
    cmd, decision = tc.prepare_tenant_chart_command(
        "gc-test",
        chart_path=str(_CRD_PATH),
        action="template",
        override="canal",
        env={},
    )
    assert decision.api_group == "crd.projectcalico.org/v1"
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    # chart 以 ``| quote`` 渲染 apiVersion（YAML 帶引號）；去引號後再比對
    # （工作包 IN  incidental fix：原斷言未考慮 quote，屬既有失敗）
    plain = proc.stdout.replace('"', "")
    assert "apiVersion: crd.projectcalico.org/v1" in plain
    assert "apiVersion: projectcalico.org/v3" not in plain
    # 對照：calico 覆寫要拿到 v3
    cmd_v3, _ = tc.prepare_tenant_chart_command(
        "gc-test",
        chart_path=str(_CRD_PATH),
        action="template",
        override="calico",
        env={},
    )
    proc_v3 = subprocess.run(cmd_v3, capture_output=True, text=True, check=False)
    assert proc_v3.returncode == 0, proc_v3.stderr
    assert "apiVersion: projectcalico.org/v3" in proc_v3.stdout.replace('"', "")
