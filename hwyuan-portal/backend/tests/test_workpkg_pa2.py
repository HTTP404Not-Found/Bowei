"""WORKPKG-PA2 測試：dict port 的 protocol 下傳 chart＋穩定埠名稱規則。

範圍（計畫階段 A 第 3 項）：
- ``_helm_parameters``：dict port 含 ``protocol``（TCP／UDP）→ helm 参数
  ``ports[i].protocol``（舊寫死 TCP → UDP 無法生效）。
- 名稱規則穩定：HTTP 主埠＝``http``、其餘＝``port-<n>-<proto>``；
  dict 未填 name 不再一律預設 ``http``（避免同名）；显式 name 撞名加後綴。

全部離線（FakeRunner），零集群呼叫、零網路請求。
"""
from __future__ import annotations

import pytest

from app.services.argocd_kubectl import (
    KubectlArgoCDClient,
    KubectlError,
    _helm_parameters,
)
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


def _params(ports, **run_opts):
    ro = {"ports": ports}
    ro.update(run_opts)
    spec = AppSpec(
        name="alice--web", image="nginx:1.27", replicas=1,
        values={
            "mode": "service",
            "run_options": ro,
            "subdomain": "web-alice.apps.hwyuan.uk",
        },
    )
    client = KubectlArgoCDClient(
        runner=FakeRunner(), repo_url="https://charts.example/r",
        chart_path="charts/generic-app",
    )
    m = client.build_manifest(spec)
    return {p["name"]: p["value"] for p in m["spec"]["source"]["helm"]["parameters"]}


# ---------------------------------------------------------------------------
# 1) protocol 下傳（UDP 生效鏈）
# ---------------------------------------------------------------------------


def test_dict_port_udp_protocol_passed_through():
    # PA2 根因：舊實作寫死 ports[i].protocol=TCP → UDP 埠經 chart 渲染成 TCP，
    # Service／NetworkPolicy 全部失效。
    params = _params([{"containerPort": 5353, "protocol": "UDP", "expose": "udp"}])
    assert params["ports[0].protocol"] == "UDP"
    assert params["ports[0].expose"] == "udp"
    assert params["ports[0].containerPort"] == "5353"


def test_dict_port_tcp_explicit_and_default():
    # 显式 TCP → TCP；未填 protocol → 預設 TCP（向下相容）
    params = _params([
        {"containerPort": 80, "protocol": "TCP", "expose": "http"},
        {"containerPort": 9000, "expose": "none"},
    ])
    assert params["ports[0].protocol"] == "TCP"
    assert params["ports[1].protocol"] == "TCP"


def test_dict_port_protocol_case_insensitive_and_invalid_falls_back():
    # 小寫／混合大小寫正規化為 chart schema 列舉值（TCP|UDP）
    params = _params([
        {"containerPort": 53, "protocol": "udp", "expose": "udp"},
        {"containerPort": 54, "protocol": "sctp", "expose": "tcp"},
    ])
    assert params["ports[0].protocol"] == "UDP"
    assert params["ports[1].protocol"] == "TCP"  # 未知協定回落，不送非法值


def test_int_ports_are_tcp():
    # int 形式（舊資料）＝TCP，且名稱規則穩定
    params = _params([80, 8080], primary_port=8080)
    assert params["ports[0].name"] == "port-80-tcp"
    assert params["ports[0].protocol"] == "TCP"
    assert params["ports[1].name"] == "http"
    assert params["ports[1].protocol"] == "TCP"


# ---------------------------------------------------------------------------
# 2) 名稱規則穩定（http／port-<n>-<proto>，避免同名）
# ---------------------------------------------------------------------------


def test_unnamed_dict_ports_get_stable_unique_names():
    # 舊行為：未填 name 一律 "http" → 多埠同名，Service 渲染失敗。
    # 新行為：expose=http → "http"；其餘 → port-<n>-<proto>。
    params = _params([
        {"containerPort": 8080, "expose": "http"},
        {"containerPort": 3000, "protocol": "TCP", "expose": "tcp"},
        {"containerPort": 5353, "protocol": "UDP", "expose": "udp"},
    ])
    names = [params[f"ports[{i}].name"] for i in range(3)]
    assert names == ["http", "port-3000-tcp", "port-5353-udp"]
    assert len(set(names)) == 3  # 唯一（Service port name 需求）


def test_same_port_number_tcp_udp_no_collision():
    # 同一埠號不同協定（如 53）：舊名稱規則 port-53 會撞名。
    params = _params([
        {"containerPort": 53, "protocol": "TCP", "expose": "tcp"},
        {"containerPort": 53, "protocol": "UDP", "expose": "udp"},
    ])
    names = [params["ports[0].name"], params["ports[1].name"]]
    assert names == ["port-53-tcp", "port-53-udp"]


def test_explicit_names_preserved_and_dedupe_suffix():
    # 显式 name 照用；撞名時加數字後綴（不 silently 改使用者名稱）
    params = _params([
        {"name": "metrics", "containerPort": 9090, "expose": "none"},
        {"name": "metrics", "containerPort": 9091, "expose": "none"},
    ])
    assert params["ports[0].name"] == "metrics"
    assert params["ports[1].name"] == "metrics-2"


def test_mixed_int_and_dict_ports_unique_names():
    # int 主埠 http＋dict 埠混用：名稱不冲突
    params = _params([80, {"containerPort": 80, "protocol": "UDP", "expose": "none"}],
                     primary_port=80)
    names = [params["ports[0].name"], params["ports[1].name"]]
    assert names == ["http", "port-80-udp"]


# ---------------------------------------------------------------------------
# 3) 既有語義回規（BO1／BQ1 不变）
# ---------------------------------------------------------------------------


def test_ssh_only_still_raises():
    with pytest.raises(KubectlError, match="SSH"):
        _params([22])


def test_default_port_80_http_unchanged():
    params = _params([])
    assert params["ports[0].containerPort"] == "80"
    assert params["ports[0].name"] == "http"
    assert params["ports[0].expose"] == "http"
    assert params["ports[0].protocol"] == "TCP"