"""WORKPKG-QP1 測試：CPU request／limit 拆分（新欄位 cpu_request_millicores）。

背景：tenant shared pool 節點只有 2000m CPU；request 500m＋kata overhead 100m
讓排队應用塞不進。QP1 把 request 與 limit 拆分：request 降到 250m（排程
reservaton 变少），limit 維持舊公式 min(cpu*2,32000)m（應用要用 CPU 照樣衝上去）。

全部離線（FakeRunner／in-memory），零集群呼叫、零網路請求。
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import RunOptions
from app.services.argocd_kubectl import KubectlArgoCDClient
from app.services.app_reconciler import AppSpec


class FakeRunner:
    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin=None, **kwargs):
        self.calls.append((list(argv), stdin))
        if self.responses:
            return self.responses.pop(0)
        return 0, "", ""


def _params(spec: AppSpec) -> dict[str, str]:
    client = KubectlArgoCDClient(
        runner=FakeRunner(), repo_url="https://charts.example/r",
        chart_path="charts/generic-app",
    )
    m = client.build_manifest(spec)
    return {p["name"]: p["value"] for p in m["spec"]["source"]["helm"]["parameters"]}


def _spec(values: dict) -> AppSpec:
    base = {
        "os": "linux", "mode": "service", "run_options": {"ports": []},
        "cpu_millicores": 500, "memory_mb": 512, "namespace": "t-alice",
        "app_id": "abc123", "subdomain": "web-alice.apps.hwyuan.uk",
    }
    base.update(values)
    return AppSpec(name="alice--web", image="nginx:1.27", replicas=1, values=base)


# ---------------------------------------------------------------------------
# 1) _helm_parameters：request／limit 拆分
# ---------------------------------------------------------------------------

def test_request_split_lower_request_keep_limit():
    """QP1 核心：cpu_request=250 → request 250m；limit 維持 2×cpu=1000m。"""
    params = _params(_spec({
        "run_options": {"ports": [], "cpu_request_millicores": 250},
    }))
    assert params["resources.requests.cpu"] == "250m"
    assert params["resources.limits.cpu"] == "1000m"


def test_without_new_field_keeps_old_behavior():
    """未填 cpu_request_millicores → request=cpu_millicores（舊行為，BO1 不破）。"""
    params = _params(_spec({"run_options": {"ports": []}}))
    assert params["resources.requests.cpu"] == "500m"
    assert params["resources.limits.cpu"] == "1000m"


def test_request_clamped_to_limit():
    """防呆：request 大於 limit 時 clamp 到 limit（API server 拒 request>limit）。"""
    params = _params(_spec({
        "run_options": {"ports": [], "cpu_request_millicores": 4000},
    }))
    assert params["resources.requests.cpu"] == "1000m"  # limit=2*500
    assert params["resources.limits.cpu"] == "1000m"


def test_memory_untouched():
    """QP1 只動 CPU；memory request／limit 公式不變。"""
    params = _params(_spec({
        "run_options": {"ports": [], "cpu_request_millicores": 250},
    }))
    assert params["resources.requests.memory"] == "512Mi"
    assert params["resources.limits.memory"] == "1024Mi"


# ---------------------------------------------------------------------------
# 2) RunOptions schema 驗證
# ---------------------------------------------------------------------------

def test_run_options_accepts_request_field():
    ro = RunOptions.model_validate({"ports": [3000], "cpu_request_millicores": 250})
    assert ro.cpu_request_millicores == 250
    assert ro.model_dump()["cpu_request_millicores"] == 250


def test_run_options_request_optional():
    ro = RunOptions.model_validate({"ports": []})
    assert ro.cpu_request_millicores is None


@pytest.mark.parametrize("bad", [0, -5, 70000])
def test_run_options_request_rejects_bad(bad):
    with pytest.raises(ValidationError):
        RunOptions.model_validate({"ports": [], "cpu_request_millicores": bad})