"""WORKPKG-PA4 測試：每埠对外網址（per-port hostname）＋ TLS SNI passthrough。

範圍：
- ``schemas.PortSpec.expose``：新增 ``tls``；前端詞彙 ``only-cluster`` 正規化為
  ``none``（PA3 PortEditor 送 only-cluster 不再 422）。
- ``port_validation.validate_ports``：expose=tls 計入 max_external_ports；
  only-cluster＝仅集群内、不計配額；「最多 1 個 HTTP 埠」規則不变（PA1）。
- ``argocd_kubectl._helm_parameters``：主 http 埠 → bare ``<subdomain>``（不变）；
  其余 http 埠与所有 tls 埠 → ``<port>-<subdomain>``（例
  ``8080-myapp-user1.apps.hwyuan.uk``）；tcp／udp／none 埠不送 hostname；
  頂層 ``hostname``（向下相容回落）照送。

全部離線（FakeRunner），零集群呼叫、零網路請求。
"""
from __future__ import annotations

import pytest

from app.schemas import PortSpec
from app.services.argocd_kubectl import (
    KubectlArgoCDClient,
    _helm_parameters,
)
from app.services.app_reconciler import AppSpec
from app.services.port_validation import PortValidationError, validate_ports


class FakeRunner:
    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin=None, **kwargs):
        self.calls.append((list(argv), stdin))
        if self.responses:
            return self.responses.pop(0)
        return 0, "", ""


def _params(ports, subdomain="web-alice.apps.hwyuan.uk", **run_opts):
    ro = {"ports": ports}
    ro.update(run_opts)
    values = {"mode": "service", "run_options": ro}
    if subdomain is not None:
        values["subdomain"] = subdomain
    spec = AppSpec(
        name="alice--web", image="nginx:1.27", replicas=1, values=values,
    )
    client = KubectlArgoCDClient(
        runner=FakeRunner(), repo_url="https://charts.example/r",
        chart_path="charts/generic-app",
    )
    m = client.build_manifest(spec)
    return {p["name"]: p["value"] for p in m["spec"]["source"]["helm"]["parameters"]}


# ---------------------------------------------------------------------------
# 1) PortSpec schema：tls＋only-cluster 别名
# ---------------------------------------------------------------------------


def test_port_spec_accepts_tls_expose():
    # PA4 新形態：TLS SNI passthrough（chart 渲染独立 ingressroute-tls.yaml）
    spec = PortSpec(containerPort=5432, expose="tls")
    assert spec.expose == "tls"
    assert spec.container_port == 5432


def test_port_spec_expose_case_insensitive():
    assert PortSpec(containerPort=5432, expose="TLS").expose == "tls"
    assert PortSpec(containerPort=80, expose="HTTP").expose == "http"


def test_port_spec_only_cluster_alias_normalized_to_none():
    # PA3 前端詞彙 only-cluster → 後端詞彙 none（PA4 整合修正：不再 422）
    assert PortSpec(containerPort=9000, expose="only-cluster").expose == "none"


def test_port_spec_port_alias_still_works():
    # PA1 的 AliasChoices 向下相容不动（container_port／containerPort／port）
    assert PortSpec(port=8080, expose="http").container_port == 8080


# ---------------------------------------------------------------------------
# 2) validate_ports：tls 計入对外配額；only-cluster 不计；http ≤1 不变
# ---------------------------------------------------------------------------


def test_tls_counts_toward_max_external_ports():
    # PA4：tls 是对外形态（443 SNI 直通）→ 计入 max_external_ports
    validate_ports(
        [
            {"containerPort": 8080, "expose": "http"},
            {"containerPort": 5432, "expose": "tls"},
        ],
        1,
    )  # 1 個对外 tls＝上限 1，不報錯
    with pytest.raises(PortValidationError):
        validate_ports(
            [
                {"containerPort": 8080, "expose": "http"},
                {"containerPort": 5432, "expose": "tls"},
            ],
            0,
        )  # 上限 0 → tls 溢出


def test_only_cluster_not_counted_as_external():
    # only-cluster＝仅集群内 Service，不占对外配額
    validate_ports(
        [
            {"containerPort": 8080, "expose": "http"},
            {"containerPort": 9000, "expose": "only-cluster"},
        ],
        0,
    )


def test_two_http_ports_still_rejected_pa1_rule_unchanged():
    # PA1 的「最多 1 個 HTTP 暴露埠」规则不在 PA4 放寬（路由层已备好多 http
    # 埠支援，放寬验证是后续产品决策——見 docs/WORKPKG-PA4.md）
    with pytest.raises(PortValidationError, match="HTTP"):
        validate_ports(
            [
                {"containerPort": 8080, "expose": "http"},
                {"containerPort": 3000, "expose": "http"},
            ],
            5,
        )


# ---------------------------------------------------------------------------
# 3) _helm_parameters：per-port hostname
# ---------------------------------------------------------------------------


def test_primary_http_port_keeps_bare_subdomain():
    # 主 http 埠 → bare <subdomain>（PA4 前行为不变）
    params = _params([{"containerPort": 8080, "expose": "http"}], primary_port=8080)
    assert params["ports[0].hostname"] == "web-alice.apps.hwyuan.uk"


def test_secondary_http_port_gets_port_prefixed_hostname():
    # 其余 http 埠 → <port>-<subdomain>（wildcard *.apps.hwyuan.uk 已蓋）
    params = _params(
        [
            {"containerPort": 8080, "expose": "http"},
            {"containerPort": 3000, "expose": "http"},
        ],
        primary_port=8080,
    )
    assert params["ports[0].hostname"] == "web-alice.apps.hwyuan.uk"
    assert params["ports[1].hostname"] == "3000-web-alice.apps.hwyuan.uk"


def test_tls_port_gets_port_prefixed_hostname():
    # tls 埠 → <port>-<subdomain>（HostSNI 分流，443 passthrough）
    params = _params(
        [
            {"containerPort": 8080, "expose": "http"},
            {"containerPort": 5432, "expose": "tls"},
        ],
        primary_port=8080,
    )
    assert params["ports[1].expose"] == "tls"
    assert params["ports[1].hostname"] == "5432-web-alice.apps.hwyuan.uk"


def test_tcp_udp_none_ports_have_no_hostname():
    # 纯 TCP／UDP（阶段 B NLB）与仅集群内埠：无对外 hostname，不送 key
    params = _params(
        [
            {"containerPort": 8080, "expose": "http"},
            {"containerPort": 3000, "expose": "tcp"},
            {"containerPort": 5353, "protocol": "UDP", "expose": "udp"},
            {"containerPort": 9000, "expose": "none"},
        ],
        primary_port=8080,
    )
    assert params["ports[0].hostname"] == "web-alice.apps.hwyuan.uk"
    for i in (1, 2, 3):
        assert f"ports[{i}].hostname" not in params


def test_only_cluster_normalized_and_no_hostname():
    # 前端詞彙 only-cluster → expose=none、无 hostname
    params = _params(
        [
            {"containerPort": 9000, "expose": "only-cluster"},
            {"containerPort": 8080, "expose": "http"},
        ],
        primary_port=8080,
    )
    assert params["ports[0].expose"] == "none"
    assert "ports[0].hostname" not in params
    assert params["ports[1].hostname"] == "web-alice.apps.hwyuan.uk"


def test_all_dict_ports_without_primary_first_http_gets_bare_hostname():
    # 全 dict 旧资料（primary 未定）：第一个 http 埠拿 bare subdomain
    # （维持 PA4 前行为），其余 http 埠加 <port>- 前缀
    params = _params(
        [
            {"containerPort": 8080, "expose": "http"},
            {"containerPort": 3000, "expose": "http"},
        ]
    )
    assert params["ports[0].hostname"] == "web-alice.apps.hwyuan.uk"
    assert params["ports[1].hostname"] == "3000-web-alice.apps.hwyuan.uk"


def test_int_ports_primary_bare_others_no_hostname():
    # int 旧形式：主埠（http）→ bare；其余 int 埠（tcp）→ 无 hostname
    params = _params([80, 8080], primary_port=8080)
    assert params["ports[1].hostname"] == "web-alice.apps.hwyuan.uk"
    assert "ports[0].hostname" not in params


def test_top_level_hostname_still_sent_for_chart_fallback():
    # 頂層 hostname（chart 回落＋旧行为相容）照送
    params = _params([{"containerPort": 8080, "expose": "http"}], primary_port=8080)
    assert params["hostname"] == "web-alice.apps.hwyuan.uk"


def test_empty_or_missing_subdomain_sends_no_hostname():
    # subdomain 未定（空字串／缺 key）→ 任何 hostname key 都不送
    for sub in ("", None):
        params = _params(
            [{"containerPort": 8080, "expose": "http"}, {"containerPort": 5432, "expose": "tls"}],
            subdomain=sub,
            primary_port=8080,
        )
        assert "hostname" not in params
        assert "ports[0].hostname" not in params
        assert "ports[1].hostname" not in params


def test_helm_parameters_signature_unchanged():
    # 函式签名不动（run_options 经 spec.values 带入）
    import inspect

    sig = inspect.signature(_helm_parameters)
    assert list(sig.parameters) == ["spec"]