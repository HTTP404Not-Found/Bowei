"""階段 A：自訂連接埠（驗證／chart 參數映射／PATCH）。"""
import pytest

from app.services import port_validation as pv
from app.services.app_reconciler import AppSpec
from app.services.argocd_kubectl import _helm_parameters

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _params(ports, **extra):
    spec = AppSpec(
        name="alice--web", image="nginx:latest", replicas=1,
        values={"mode": "service", "namespace": "t-alice", "subdomain": "web-alice.apps.hwyuan.uk",
                "run_options": {"ports": ports, **extra}},
    )
    return {p["name"]: p["value"] for p in _helm_parameters(spec)}


def test_validate_ok_and_legacy_ints():
    pv.validate_ports([80, {"container_port": 53, "protocol": "UDP", "expose": "udp"}], max_external_ports=5)


@pytest.mark.parametrize("ports,needle", [
    ([{"container_port": 80, "expose": "http"}, {"container_port": 80, "expose": "none"}], "重複"),
    ([{"container_port": 80, "expose": "http"}, {"container_port": 81, "expose": "http"}], "最多只能有 1 個"),
    ([{"container_port": 22, "expose": "http"}], "SSH"),
    ([{"container_port": 53, "protocol": "TCP", "expose": "udp"}], "UDP"),
    ([{"container_port": 80, "protocol": "UDP", "expose": "http"}], "只能使用 TCP"),
])
def test_validate_rejects(ports, needle):
    with pytest.raises(pv.PortValidationError) as e:
        pv.validate_ports(ports)
    assert needle in str(e.value)


def test_external_limit_counts_other_apps():
    ports = [{"container_port": 25565, "expose": "tcp"}]
    pv.validate_ports(ports, max_external_ports=2, other_external=1)
    with pytest.raises(pv.PortValidationError):
        pv.validate_ports(ports, max_external_ports=1, other_external=1)


def test_chart_params_udp_and_names():
    p = _params([
        {"container_port": 8080, "protocol": "TCP", "expose": "http"},
        {"container_port": 53, "protocol": "UDP", "expose": "udp"},
        {"container_port": 9000, "protocol": "TCP", "expose": "none", "name": "metrics"},
    ])
    assert p["ports[0].name"] == "http" and p["ports[0].expose"] == "http"
    assert p["ports[1].protocol"] == "UDP" and p["ports[1].name"] == "port-53-udp"
    assert p["ports[2].name"] == "metrics" and p["ports[2].expose"] == "none"


def test_chart_params_legacy_int_unchanged():
    p = _params([80, 22])
    assert p["ports[0].name"] == "http" and p["ports[1].expose"] == "tcp"


def _make(client):
    r = client.post("/v1/apps", json={"name": "web", "image": "nginx:latest",
                    "run_options": {"ports": [80]}, "replicas": 1,
                    "cpu_millicores": 250, "memory_mb": 256}, headers=HDRS)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_patch_ports_ok(client, tenant):
    app_id = _make(client)
    ports = [{"container_port": 8080, "protocol": "TCP", "expose": "http"},
             {"container_port": 9000, "protocol": "TCP", "expose": "none"}]
    r = client.patch(f"/v1/apps/{app_id}", json={"run_options": {"ports": ports}}, headers=HDRS)
    assert r.status_code == 200, r.text
    got = r.json()["run_options"]["ports"]
    assert got[0]["container_port"] == 8080 and got[1]["expose"] == "none"


def test_patch_ports_rejects_duplicate(client, tenant):
    app_id = _make(client)
    ports = [{"container_port": 8080, "expose": "http"}, {"container_port": 8080, "expose": "none"}]
    r = client.patch(f"/v1/apps/{app_id}", json={"run_options": {"ports": ports}}, headers=HDRS)
    assert r.status_code == 422 and "重複" in r.text


def test_patch_ports_external_over_plan_limit(client, tenant):
    # 預設方案 shared-mini：max_external_ports=0 → 任何對外 TCP/UDP 都被拒
    app_id = _make(client)
    ports = [{"container_port": 25565, "expose": "tcp"}]
    r = client.patch(f"/v1/apps/{app_id}", json={"run_options": {"ports": ports}}, headers=HDRS)
    assert r.status_code == 422 and "上限" in r.text
