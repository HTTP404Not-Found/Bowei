"""WORKPKG-QE3：stack service env／command 渲染進 chart 測試。

根因（docs/WORKPKG-QE2-probe.md）：stack definition 的 db 服務有
``env``（MARIADB_ROOT_PASSWORD），但 ``stack_deploy.build_spec`` 不傳
service env → db StatefulSet ``env: None`` → mariadb 官方映像
「Database is uninitialized and password option is not specified」
→ CrashLoopBackOff。

覆蓋：
1. ``build_spec``：definition ``env``（dict）→ values ``run_options.env``；
   ``command``（list／string）→ ``run_options.command``（argv list）。
2. ``_helm_parameters``（生產 kubectl 路徑）：``run_options.env`` →
   ``env[i].name``／``env[i].value`` helm 參數；``command[i]`` 同理。
3. 使用者確認范疇（2026-12-18 OOB）：ports／replicas／資源（cpu／memory）
   也由 build_spec 正確進 values（既有行為回归確認）。

全部離線（無需集群／ArgoCD）。
"""
from __future__ import annotations

from app.services import stack_deploy
from app.services.argocd_kubectl import _helm_parameters


def _tenant_stack():
    tenant = type("T", (), {"namespace": "t-alice", "username": "alice"})()
    stack = type("S", (), {"name": "my-stack", "id": "st-qe3"})()
    return tenant, stack


def test_build_spec_passes_env_to_run_options():
    """db 服務 env（dict）必須進 values run_options.env（QE3 根因修正）。"""
    tenant, stack = _tenant_stack()
    svc = {
        "name": "db",
        "image": "mariadb:11",
        "replicas": 1,
        "container_ports": [3306],
        "env": {"MARIADB_ROOT_PASSWORD": "***"},
        "cpu_millicores": 100,
        "memory_mb": 256,
    }
    spec = stack_deploy.build_spec(tenant, stack, svc, "mariadb:11")
    assert spec.values["run_options"]["env"] == {
        "MARIADB_ROOT_PASSWORD": "***",
    }


def test_build_spec_env_values_coerced_to_string():
    """env 值非字串（int 等）一律轉字串——chart schema env.value 收 string。"""
    tenant, stack = _tenant_stack()
    svc = {
        "name": "app",
        "image": "nginx:alpine",
        "env": {"RETRIES": 3, "NOTE": None},
    }
    spec = stack_deploy.build_spec(tenant, stack, svc, "nginx:alpine")
    env = spec.values["run_options"]["env"]
    assert env["RETRIES"] == "3"
    assert env["NOTE"] == ""


def test_build_spec_command_list_and_string():
    """command：list 直送；string（compose shell 形式）拆成 argv list。"""
    tenant, stack = _tenant_stack()
    svc_list = {"name": "a", "image": "x", "command": ["echo", "hi there"]}
    spec = stack_deploy.build_spec(tenant, stack, svc_list, "x")
    assert spec.values["run_options"]["command"] == ["echo", "hi there"]

    svc_str = {"name": "b", "image": "x", "command": "echo hi there"}
    spec = stack_deploy.build_spec(tenant, stack, svc_str, "x")
    assert spec.values["run_options"]["command"] == ["echo", "hi", "there"]

    # 無 command／空值 → 不出現 key（不送空參數）
    svc_none = {"name": "c", "image": "x", "command": None, "env": {}}
    spec = stack_deploy.build_spec(tenant, stack, svc_none, "x")
    assert "command" not in spec.values["run_options"]
    assert "env" not in spec.values["run_options"]


def test_build_spec_ports_replicas_resources_in_values():
    """使用者確認范疇：ports／replicas／cpu／memory 由 build_spec 進 values。"""
    tenant, stack = _tenant_stack()
    svc = {
        "name": "web",
        "image": "nginx:alpine",
        "replicas": 2,
        "container_ports": [8080, 80],
        "cpu_millicores": 200,
        "memory_mb": 512,
    }
    spec = stack_deploy.build_spec(tenant, stack, svc, "nginx:alpine")
    assert spec.values["run_options"]["ports"] == [8080, 80]
    assert spec.replicas == 2
    assert spec.values["cpu_millicores"] == 200
    assert spec.values["memory_mb"] == 512


def test_helm_parameters_renders_stack_env_and_command():
    """端到端（build_spec → _helm_parameters）：env／command 進 helm 參數。

    這是生產 kubectl backend 路徑；db CrashLoop 的直接修復點。
    """
    tenant, stack = _tenant_stack()
    svc = {
        "name": "db",
        "image": "mariadb:11",
        "container_ports": [3306],
        "env": {"MARIADB_ROOT_PASSWORD": "***"},
        "command": ["mariadbd"],
    }
    spec = stack_deploy.build_spec(tenant, stack, svc, "mariadb:11@sha256:abc")
    params = {p["name"]: p["value"] for p in _helm_parameters(spec)}
    assert params["env[0].name"] == "MARIADB_ROOT_PASSWORD"
    assert params["env[0].value"] == "***"
    assert params["command[0]"] == "mariadbd"
    # ports 也照樣渲染（3306 非 SSH → primary=3306，name/expose=http）
    assert params["ports[0].containerPort"] == "3306"
    # 資源：100m request／200m limit、256Mi request（build_spec 預設）
    assert params["resources.requests.cpu"] == "100m"
    assert params["resources.limits.cpu"] == "200m"
    assert params["resources.requests.memory"] == "256Mi"