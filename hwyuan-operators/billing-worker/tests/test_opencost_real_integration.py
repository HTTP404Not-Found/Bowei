"""1.45 整合測試：HttpOpenCostClient 對上真实 OpenCost /allocation 回應形狀。

fixture 為 2026-12-16 自 Lab 集群 port-forward（svc/opencost 9003，
OpenCost chart 2.5.36／appVersion 1.121.5，collectorDataSource 模式）
取样的真实 API 回应；仅将节点 IP 匿名化（ip-172-31-0-41 → ip-10-0-0-1），
JSON 结构与栏位未改动。

这些测试锁住「真实形状 ≠ 旧 mock 形状」的解析：若有人改坏
``sum_namespace_cost`` 对真实形状的支援，这里会先红。
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from billing_worker import reconcile_hour
from billing_worker.opencost_client import (
    HttpOpenCostClient,
    OpenCostError,
    sum_namespace_cost,
)

D = Decimal
FIXTURES = Path(__file__).resolve().parent / "fixtures"

AGG_NS = json.loads(
    (FIXTURES / "opencost_allocation_aggregate_ns_real.json").read_text(encoding="utf-8")
)
ROWS = json.loads(
    (FIXTURES / "opencost_allocation_rows_real_trimmed.json").read_text(encoding="utf-8")
)


def client_with(payload) -> HttpOpenCostClient:
    body = json.dumps(payload)
    return HttpOpenCostClient("http://opencost:9003", fetch=lambda url: (200, body))


def test_fixture_is_real_shape():
    """fixture 本身符合真实 API 形状（防 fixture 被改坏而测试空转）。"""
    assert AGG_NS["code"] == 200
    assert isinstance(AGG_NS["data"], list) and len(AGG_NS["data"]) == 1
    container = AGG_NS["data"][0]
    assert "demo" in container and "kube-system" in container
    demo = container["demo"]
    assert demo["properties"]["namespace"] == "demo"
    assert "totalCost" in demo  # 真实形状：顶层 totalCost（非 costs.totalCost）
    assert "costs" not in demo


def test_real_aggregate_shape_namespace_cost():
    c = client_with(AGG_NS)
    row = AGG_NS["data"][0]["demo"]
    assert c.namespace_cost("demo", "1h") == D(str(row["totalCost"]))


def test_real_aggregate_shape_every_namespace_parses():
    for ns, row in AGG_NS["data"][0].items():
        assert sum_namespace_cost(AGG_NS, ns) == D(str(row["totalCost"])), ns


def test_real_aggregate_shape_missing_namespace_returns_zero():
    c = client_with(AGG_NS)
    assert c.namespace_cost("tenant-nonexistent", "1h") == D("0")


def test_real_rows_shape_sums_multiple_rows_per_namespace():
    """无 aggregate 的真实形状：同一 namespace 多列（多 pod）须加总。"""
    expected = D("0")
    matched = 0
    for row in ROWS["data"][0].values():
        if row["properties"]["namespace"] == "demo":
            expected += D(str(row["totalCost"]))
            matched += 1
    assert matched >= 1
    assert sum_namespace_cost(ROWS, "demo") == expected


def test_real_shape_reconcile_end_to_end():
    """真实 fixture 接 reconcile_hour：多退少补金额正确。"""
    c = client_with(AGG_NS)
    row = AGG_NS["data"][0]["hpa-test"]
    actual = D(str(row["totalCost"]))
    estimated = actual - D("0.01")  # 预估比实际少 0.01 → 应补扣 0.01
    result = reconcile_hour(c, "hpa-test", "1h", estimated, D("10"))
    assert result.actual == actual
    assert result.adjustment == D("0.01")
    assert result.balance_after == D("10") - D("0.01")


def test_real_api_400_on_absolute_window_raises():
    """实测：部署中的 OpenCost 对绝对时间 window 回 400（见模块 docstring）。"""
    body = "Invalid 'window' parameter: illegal window: 2026-12-16T06:00:00Z"
    c = HttpOpenCostClient("http://opencost:9003", fetch=lambda url: (400, body))
    with pytest.raises(OpenCostError):
        c.namespace_cost("demo", "2026-12-16T06:00:00Z")


def test_url_uses_real_endpoint_and_params():
    c = client_with(AGG_NS)
    c.namespace_cost("demo", "1h")
    url = c.calls[0]
    assert url.startswith("http://opencost:9003/allocation/compute?")
    assert "window=1h" in url
    assert "aggregate=namespace" in url


def test_old_mock_shape_still_supported():
    """回归：旧 mock 形状（costs.totalCost）仍可解析，不破坏既有行为。"""
    payload = {"data": [
        {"properties": {"namespace": "tenant-alice"}, "costs": {"totalCost": "0.0700"}},
    ]}
    assert sum_namespace_cost(payload, "tenant-alice") == D("0.0700")