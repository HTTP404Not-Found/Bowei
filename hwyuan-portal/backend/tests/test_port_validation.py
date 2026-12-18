"""WORKPKG-PA1: PortSpec schema + port_validation 单元测试（零網路、零集群）。"""
import pytest
from pydantic import ValidationError

from app.schemas import PortSpec, RunOptions
from app.services.port_validation import (
    PortValidationError,
    normalize_port,
    ports_differ,
    resolve_max_external_ports,
    validate_ports,
)


# ---------- PortSpec schema ----------
def test_legacy_int_ports_unchanged():
    ro = RunOptions.model_validate({"ports": [80], "env": {"K": "V"}})
    assert ro.ports == [80]
    # 舊資料序列化仍是 int（旧精靈／旧断言不动）
    assert ro.model_dump()["ports"] == [80]


def test_dict_port_container_port_key():
    ro = RunOptions.model_validate({"ports": [{"containerPort": 8080, "expose": "http"}]})
    p = ro.ports[0]
    assert isinstance(p, PortSpec)
    assert p.container_port == 8080
    assert p.protocol == "TCP"  # 默认
    assert p.expose == "http"


def test_dict_port_accepts_three_key_forms():
    for key in ("port", "containerPort", "container_port"):
        ro = RunOptions.model_validate({"ports": [{key: 5678}]})
        assert ro.ports[0].container_port == 5678


def test_protocol_and_expose_case_normalized():
    ro = RunOptions.model_validate(
        {"ports": [{"containerPort": 5353, "protocol": "udp", "expose": "HTTP"}]}
    )
    p = ro.ports[0]
    assert p.protocol == "UDP"
    assert p.expose == "http"


def test_unknown_protocol_falls_back_to_tcp():
    ro = RunOptions.model_validate({"ports": [{"containerPort": 80, "protocol": "sctp"}]})
    assert ro.ports[0].protocol == "TCP"


def test_invalid_expose_rejected():
    with pytest.raises(ValidationError):
        PortSpec(container_port=80, expose="ftp")


def test_container_port_range_enforced_by_schema():
    with pytest.raises(ValidationError):
        PortSpec(container_port=0)
    with pytest.raises(ValidationError):
        PortSpec(container_port=70000)


def test_dump_contains_both_container_port_and_port_keys():
    # argocd_kubectl 读 containerPort；template_ports 读 port——兩個都要在
    ro = RunOptions.model_validate(
        {"ports": [{"containerPort": 8080, "expose": "http", "name": "web"}]}
    )
    dumped = ro.model_dump()["ports"][0]
    assert dumped["containerPort"] == 8080
    assert dumped["port"] == 8080
    assert dumped["protocol"] == "TCP"
    assert dumped["expose"] == "http"
    assert dumped["name"] == "web"


def test_mixed_int_and_spec():
    ro = RunOptions.model_validate({"ports": [22, {"containerPort": 3000, "expose": "http"}]})
    assert ro.ports[0] == 22
    assert isinstance(ro.ports[1], PortSpec)
    assert ro.ports[1].container_port == 3000


# ---------- validate_ports ----------
def test_valid_single_http_and_internal():
    validate_ports(
        [
            {"containerPort": 8080, "expose": "http"},
            {"containerPort": 9000, "expose": "none"},
        ],
        5,
    )


def test_legacy_int_ports_pass():
    # int 埠不計对外配額；通用規則主埠＝80（HTTP 候選）→ 1 個 http，合法
    validate_ports([80, 3000], 0)
    # SSH 22 + 主埠 3000（gitea 旧例）→ 合法
    validate_ports([22, 3000], 0)


def test_out_of_range_int_rejected():
    with pytest.raises(PortValidationError) as ei:
        validate_ports([0], 5)
    assert any(e["path"] == "run_options.ports[0].container_port" for e in ei.value.errors)


def test_missing_container_port_rejected():
    with pytest.raises(PortValidationError) as ei:
        validate_ports([{"expose": "http"}], 5)
    assert any("container_port" in e["path"] for e in ei.value.errors)


def test_duplicate_port_protocol_rejected():
    with pytest.raises(PortValidationError) as ei:
        validate_ports([80, 80], 5)
    assert any(e["path"] == "run_options.ports[1]" for e in ei.value.errors)


def test_same_port_different_protocol_ok():
    validate_ports(
        [
            {"containerPort": 53, "protocol": "TCP"},
            {"containerPort": 53, "protocol": "UDP"},
        ],
        5,
    )


def test_ssh_cannot_be_http():
    with pytest.raises(PortValidationError):
        validate_ports([{"containerPort": 22, "expose": "http"}], 5)


def test_ssh_cannot_be_primary_port():
    with pytest.raises(PortValidationError) as ei:
        validate_ports([22, 3000], 5, primary_port=22)
    assert any(e["path"] == "run_options.primary_port" for e in ei.value.errors)


def test_at_most_one_http_expose():
    with pytest.raises(PortValidationError):
        validate_ports(
            [
                {"containerPort": 8080, "expose": "http"},
                {"containerPort": 9000, "expose": "http"},
            ],
            5,
        )


def test_http_spec_plus_int_primary_conflict():
    # int 主埠部署端也会標 expose=http → 与显式 http 冲突，挡下
    with pytest.raises(PortValidationError):
        validate_ports([{"containerPort": 8080, "expose": "http"}, 3000], 5)


def test_external_quota_shared_mini_unlimited():
    # WORKPKG-QT1（2026-12-18）：shared-mini max_external_ports 0 → 65535
    # （不設限）→ 单个 expose=tcp 埠合法（原本会报「超過方案上限 0」）
    validate_ports([{"containerPort": 9000, "expose": "tcp"}], plan_id="shared-mini")
    validate_ports(
        [
            {"containerPort": 9000, "expose": "tcp"},
            {"containerPort": 9001, "expose": "udp"},
            {"containerPort": 9002, "expose": "tls"},
        ],
        plan_id="shared-mini",
    )


def test_external_quota_within_plan():
    # shared-std 上限 5 → 1 个对外 tcp 埠合法
    validate_ports([{"containerPort": 9000, "expose": "tcp"}], plan_id="shared-std")


def test_external_quota_exceeded():
    ports = [{"containerPort": 9000 + i, "expose": "udp"} for i in range(6)]
    with pytest.raises(PortValidationError):
        validate_ports(ports, plan_id="shared-std")


# ---------- 方案解析 ----------
def test_resolve_max_external_ports():
    # WORKPKG-QT1：shared-mini 0 → 65535（不設限）；回落路徑同樣吃新值
    assert resolve_max_external_ports(plan_id="shared-mini") == 65535
    assert resolve_max_external_ports(plan_id="shared-std") == 5
    # 未知方案／DB UUID（不在 plans.yaml）→ 回落 DEFAULT_PLAN_ID（shared-mini=65535）
    assert resolve_max_external_ports(plan_id="no-such-plan") == 65535
    assert resolve_max_external_ports(tenant_plan_id="8f1e2d3c-0000-uuid") == 65535
    assert resolve_max_external_ports() == 65535


# ---------- helpers ----------
def test_normalize_port_forms():
    assert normalize_port(80) == {"container_port": 80, "protocol": "TCP", "expose": None}
    assert normalize_port({"port": 5678})["container_port"] == 5678
    spec = PortSpec(container_port=9000, protocol="UDP", expose="udp")
    assert normalize_port(spec) == {
        "container_port": 9000,
        "protocol": "UDP",
        "expose": "udp",
    }


def test_ports_differ():
    assert not ports_differ([80], [80])
    assert not ports_differ(None, [])
    assert ports_differ([80], [{"containerPort": 8080, "expose": "http"}])