"""WORKPKG-PR5：compose volumes 靜默缺口修正測試（USER-JOURNEY-4 P1-2）。

覆蓋：
1. ``compose_convert.parse_service_volumes``：named→persistent／host path→
   emptyDir／anonymous→emptyDir／tmpfs→丢棄，每筆都帶報告條目
   （mapped／adjusted／noted），绝不靜默。
2. ``convert_compose_advanced``：服務層 volumes 進 definition；隱式 named
   volume 收進頂層 volumes。
3. ``stack_deploy.chart_volumes``／``build_spec``：definition → chart
   ``volumes[]``（size 字串／卷名去重／DNS 消毒）。
4. ``argocd_kubectl._helm_parameters``：``volumes[i].*`` 參數送進 helm
   （kubectl 為生產 backend 路徑）。
5. ``direct_deploy.build_manifests``：emptyDir 渲染 volumeMounts／volumes；
   persistent 以 DeployError fail-loud。
6. API 層：POST /v1/stacks（compose）definition 带服務 volumes；
   GET compose.yaml 匯出不丢挂载（round-trip）。

全部離線（無需集群／ArgoCD）。
"""
from __future__ import annotations

import pytest
import yaml

from app.services import direct_deploy, stack_deploy
from app.services.app_reconciler import AppSpec
from app.services.argocd_kubectl import _helm_parameters
from app.services.compose_convert import (
    convert_compose_advanced,
    parse_service_volumes,
    validate_compose,
)
from app.services.direct_deploy import DeployError

HDRS = {"X-Test-Sub": "test-sub-alice"}

# USER-JOURNEY-4 P1-2 的測試 compose（web＋cache，各帶 named volume 挂载）
PC1_COMPOSE = {
    "services": {
        "web": {
            "image": "nginx:alpine",
            "ports": ["8080:80"],
            "volumes": ["web-content:/usr/share/nginx/html"],
            "depends_on": ["cache"],
        },
        "cache": {
            "image": "redis:alpine",
            "ports": ["6379:6379"],
            "volumes": ["redis-data:/data"],
        },
    },
    "volumes": {"web-content": None, "redis-data": None},
}


# ---------------------------------------------------------------------------
# 1) parse_service_volumes：解析＋報告條目
# ---------------------------------------------------------------------------

def test_named_volume_maps_to_persistent():
    vols, entries = parse_service_volumes(
        "web",
        {"volumes": ["web-content:/usr/share/nginx/html"]},
        {"web-content": {"size_mb": 2048}},
    )
    assert vols == [
        {
            "name": "web-content",
            "path": "/usr/share/nginx/html",
            "type": "persistent",
            "size_mb": 2048,
            "read_only": False,
            "source": "web-content",
        }
    ]
    assert len(entries) == 1
    assert entries[0]["status"] == "mapped"
    assert entries[0]["service"] == "web"
    assert "2Gi" in entries[0]["detail"]


def test_host_path_bind_becomes_emptydir_with_warning():
    vols, entries = parse_service_volumes(
        "web",
        {
            "volumes": [
                {
                    "type": "bind",
                    "source": "/etc/localtime",
                    "target": "/etc/localtime",
                    "read_only": True,
                }
            ]
        },
    )
    assert vols[0]["type"] == "emptyDir"
    assert vols[0]["read_only"] is True
    assert vols[0]["source"] == "/etc/localtime"
    assert entries[0]["status"] == "adjusted"
    assert "hostPath" in entries[0]["detail"]


def test_anonymous_volume_becomes_emptydir_noted():
    vols, entries = parse_service_volumes("web", {"volumes": ["/var/lib/data"]})
    assert vols[0]["type"] == "emptyDir"
    assert vols[0]["name"] == ""
    assert entries[0]["status"] == "noted"


def test_tmpfs_dropped_with_explicit_warning():
    vols, entries = parse_service_volumes(
        "web", {"volumes": [{"type": "tmpfs", "target": "/run"}]}
    )
    assert vols == []
    assert entries[0]["status"] == "noted"
    assert "tmpfs" in entries[0]["detail"]


def test_invalid_target_path_warned_and_dropped():
    vols, entries = parse_service_volumes("web", {"volumes": ["data:relative/path"]})
    assert vols == []
    assert entries[0]["status"] == "noted"


def test_validate_compose_reports_volume_entries():
    result = validate_compose(PC1_COMPOSE)
    vol_entries = [e for e in result["entries"] if e["field"] == "volumes"]
    assert len(vol_entries) == 2
    assert {e["status"] for e in vol_entries} == {"mapped"}
    assert result["ok"] is True


# ---------------------------------------------------------------------------
# 2) convert_compose_advanced：definition 帶服務層 volumes
# ---------------------------------------------------------------------------

def test_convert_advanced_keeps_service_volumes():
    out = convert_compose_advanced(PC1_COMPOSE)
    web = next(s for s in out["definition"]["services"] if s["name"] == "web")
    assert web["volumes"][0]["name"] == "web-content"
    assert web["volumes"][0]["type"] == "persistent"
    assert web["volumes"][0]["path"] == "/usr/share/nginx/html"


def test_convert_collects_implicit_named_volumes():
    compose = {
        "services": {
            "db": {
                "image": "postgres:16",
                "volumes": ["pgdata:/var/lib/postgresql/data"],
            }
        }
        # 頂層未宣告 volumes（compose 允許隱式宣告）
    }
    out = convert_compose_advanced(compose)
    names = [v["name"] for v in out["definition"]["volumes"]]
    assert "pgdata" in names


# ---------------------------------------------------------------------------
# 3) stack_deploy：chart_volumes + build_spec
# ---------------------------------------------------------------------------

def test_chart_volumes_shape_size_and_readonly():
    svc = {
        "volumes": [
            {
                "name": "web_content",
                "path": "/data",
                "type": "persistent",
                "size_mb": 1024,
                "read_only": False,
                "source": "web_content",
            },
            {
                "name": "",
                "path": "/tmp",
                "type": "emptyDir",
                "size_mb": 0,
                "read_only": True,
                "source": "",
            },
        ]
    }
    vols = stack_deploy.chart_volumes(svc)
    assert vols[0] == {
        "path": "/data",
        "type": "persistent",
        "name": "web-content",  # DNS label 消毒：_ → -
        "size": "1Gi",
    }
    assert vols[1]["type"] == "emptyDir"
    assert vols[1]["readOnly"] is True
    assert "size" not in vols[1]  # emptyDir 無 size


def test_chart_volumes_dedupes_names():
    svc = {
        "volumes": [
            {"name": "data", "path": "/a", "type": "persistent", "size_mb": 500},
            {"name": "data", "path": "/b", "type": "persistent", "size_mb": 2048},
        ]
    }
    vols = stack_deploy.chart_volumes(svc)
    assert vols[0]["name"] == "data"
    assert vols[1]["name"] == "data-2"
    assert vols[1]["size"] == "2Gi"


def test_build_spec_includes_volumes_and_persistent():
    tenant = type("T", (), {"namespace": "t-alice", "username": "alice"})()
    stack = type("S", (), {"name": "pc1-webcache", "id": "st1"})()
    svc = {
        "name": "web",
        "image": "nginx:alpine",
        "replicas": 1,
        "container_ports": [80],
        "volumes": [
            {
                "name": "web-content",
                "path": "/usr/share/nginx/html",
                "type": "persistent",
                "size_mb": 1024,
                "read_only": False,
                "source": "web-content",
            }
        ],
    }
    spec = stack_deploy.build_spec(tenant, stack, svc, "nginx:alpine")
    assert spec.values["volumes"][0]["type"] == "persistent"
    assert spec.values["persistent"] is True


# ---------------------------------------------------------------------------
# 4) _helm_parameters：volumes[i].* 送進 helm（生產 kubectl 路徑）
# ---------------------------------------------------------------------------

def _spec(values: dict, image: str = "nginx:alpine") -> AppSpec:
    return AppSpec(
        name="alice--pc1-webcache-web",
        image=image,
        replicas=1,
        values={
            "os": "linux",
            "mode": "service",
            "run_options": {"ports": [80]},
            "cpu_millicores": 250,
            "memory_mb": 256,
            "namespace": "t-alice",
            "app_id": "stack:st1:web",
            "subdomain": None,
            **values,
        },
    )


def test_helm_parameters_sends_volumes():
    params = {
        p["name"]: p["value"]
        for p in _helm_parameters(
            _spec(
                {
                    "volumes": [
                        {
                            "path": "/usr/share/nginx/html",
                            "type": "persistent",
                            "name": "web-content",
                            "size": "1Gi",
                        },
                        {"path": "/data", "type": "emptyDir", "readOnly": True},
                    ]
                }
            )
        )
    }
    assert params["volumes[0].path"] == "/usr/share/nginx/html"
    assert params["volumes[0].type"] == "persistent"
    assert params["volumes[0].name"] == "web-content"
    assert params["volumes[0].size"] == "1Gi"
    assert params["volumes[1].path"] == "/data"
    assert params["volumes[1].type"] == "emptyDir"
    assert params["volumes[1].readOnly"] == "true"


def test_helm_parameters_no_volumes_when_absent():
    params = {p["name"]: p["value"] for p in _helm_parameters(_spec({}))}
    assert not any(name.startswith("volumes[") for name in params)


# ---------------------------------------------------------------------------
# 5) direct backend：emptyDir 渲染／persistent fail-loud
# ---------------------------------------------------------------------------

def test_direct_builds_emptydir_volumes_and_mounts():
    manifests = direct_deploy.build_manifests(
        _spec(
            {
                "volumes": [
                    {"path": "/data", "type": "emptyDir", "name": "redis_data"}
                ]
            }
        )
    )
    deployment = next(m for m in manifests if m.get("kind") == "Deployment")
    pod_spec = deployment["spec"]["template"]["spec"]
    assert pod_spec["volumes"] == [{"name": "redis-data", "emptyDir": {}}]
    container = pod_spec["containers"][0]
    assert container["volumeMounts"] == [{"name": "redis-data", "mountPath": "/data"}]


def test_direct_persistent_volume_fails_loud():
    with pytest.raises(DeployError) as excinfo:
        direct_deploy.build_manifests(
            _spec(
                {
                    "volumes": [
                        {"path": "/data", "type": "persistent", "size": "1Gi"}
                    ]
                }
            )
        )
    assert "persistent volume" in str(excinfo.value)


# ---------------------------------------------------------------------------
# 6) API 層：建立（compose）＋ compose.yaml 匯出 round-trip
# ---------------------------------------------------------------------------

def test_create_stack_with_compose_keeps_service_volumes(client, tenant):
    resp = client.post(
        "/v1/stacks",
        json={"name": "pc1-webcache", "compose": PC1_COMPOSE},
        headers=HDRS,
    )
    assert resp.status_code == 202
    body = resp.json()
    definition = body["definition"]
    web = next(s for s in definition["services"] if s["name"] == "web")
    assert web["volumes"][0]["name"] == "web-content"
    assert web["volumes"][0]["type"] == "persistent"
    assert {v["name"] for v in definition["volumes"]} == {"web-content", "redis-data"}


def test_export_compose_yaml_includes_service_volumes(client, tenant):
    resp = client.post(
        "/v1/stacks",
        json={"name": "pc1-webcache", "compose": PC1_COMPOSE},
        headers=HDRS,
    )
    stack_id = resp.json()["id"]
    yaml_resp = client.get(f"/v1/stacks/{stack_id}/compose.yaml", headers=HDRS)
    assert yaml_resp.status_code == 200
    doc = yaml.safe_load(yaml_resp.text)
    assert doc["services"]["web"]["volumes"] == ["web-content:/usr/share/nginx/html"]
    assert doc["services"]["cache"]["volumes"] == ["redis-data:/data"]
    assert set(doc["volumes"]) == {"web-content", "redis-data"}


def test_simple_convert_endpoint_keeps_service_volumes(client, tenant):
    resp = client.post(
        "/v1/stacks:convert",
        json={
            "services": {"web": {"image": "nginx:alpine", "volumes": ["data:/data"]}},
            "volumes": {"data": {}},
        },
        headers=HDRS,
    )
    assert resp.status_code == 200
    body = resp.json()
    web = next(s for s in body["services"] if s["name"] == "web")
    assert web["volumes"][0]["type"] == "persistent"
