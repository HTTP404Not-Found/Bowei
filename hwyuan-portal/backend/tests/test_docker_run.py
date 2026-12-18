"""工作包 JE／任務 1.37a：docker run 解析端點＋host 參數自動改派專屬節點。

覆蓋：
1. POST /v1/docker-run/parse（鑑權、各 host 參數→節點池改派、schema 1 拒絕）
2. POST /v1/apps 帶 docker_run_command → run_options["dispatch"] 權威派送決策
   ＋ audit log 記錄改派結果；拒絕決策 → 422
3. parity：backend 鏡像（app/services/docker_run_parser.py、dispatch_engine.py）
   與 hwyuan-operators 原檔對同一組輸入輸出一致（部署邊界：不跨 repo import，
   以一致性測試把關；operators 目录不存在時跳過）
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

HDRS = {"X-Test-Sub": "test-sub-alice"}

OPERATORS_DIR = Path("/home/ubuntu/hwyuan/hwyuan-operators")
PARSER_SRC = OPERATORS_DIR / "docker-run-parser" / "parser.py"
ENGINE_SRC = OPERATORS_DIR / "dispatch-engine" / "engine.py"

LINUX_AMD64 = {"os": "linux", "architectures": ["linux/amd64"], "schema_version": 2}
LINUX_ARM64 = {"os": "linux", "architectures": ["linux/arm64"], "schema_version": 2}


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    # dataclass 處理依賴 sys.modules 註冊，未註冊會拋
    # AttributeError: 'NoneType' object has no attribute '__dict__'
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------- 1. POST /v1/docker-run/parse ----------


def test_parse_requires_auth(client):
    resp = client.post("/v1/docker-run/parse", json={"command": "docker run nginx"})
    assert resp.status_code == 401


def test_parse_plain_command_shared(client):
    resp = client.post(
        "/v1/docker-run/parse",
        json={"command": "docker run -p 8080:80 -e FOO=bar nginx", "image_info": LINUX_AMD64},
        headers=HDRS,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["assumed_image"] is False
    assert body["run_options"]["image"] == "nginx"
    assert body["dispatch"]["pool"] == "shared"
    assert body["dispatch"]["status"] == "ok"


def test_parse_network_host_dedicated_x86(client):
    resp = client.post(
        "/v1/docker-run/parse",
        json={"command": "docker run --network host nginx", "image_info": LINUX_AMD64},
        headers=HDRS,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["run_options"]["host_level"] is True
    assert body["dispatch"]["pool"] == "dedicated-x86"


def test_parse_gpus_dedicated_gpu(client):
    resp = client.post(
        "/v1/docker-run/parse",
        json={"command": "docker run --gpus all nvidia/cuda:12.0-base", "image_info": LINUX_AMD64},
        headers=HDRS,
    )
    body = resp.json()
    assert body["run_options"]["gpu_required"] is True
    assert body["dispatch"]["pool"] == "dedicated-gpu"


def test_parse_docker_socket_stays_shared(client):
    resp = client.post(
        "/v1/docker-run/parse",
        json={
            "command": "docker run -v /var/run/docker.sock:/var/run/docker.sock nginx",
            "image_info": LINUX_AMD64,
        },
        headers=HDRS,
    )
    body = resp.json()
    assert body["run_options"]["docker_socket"] is True
    assert body["dispatch"]["pool"] == "shared"
    assert any("dind" in n for n in body["dispatch"]["notes"])


def test_parse_schema1_rejected(client):
    resp = client.post(
        "/v1/docker-run/parse",
        json={"command": "docker run nginx", "image_info": {"os": "linux", "schema_version": 1}},
        headers=HDRS,
    )
    body = resp.json()
    assert body["dispatch"]["pool"] == "reject"
    assert body["dispatch"]["status"] == "rejected"


def test_parse_defaults_image_to_linux_amd64(client):
    resp = client.post(
        "/v1/docker-run/parse",
        json={"command": "docker run -p 80:80 nginx"},
        headers=HDRS,
    )
    body = resp.json()
    assert body["assumed_image"] is True
    assert body["dispatch"]["pool"] == "shared"


# ---------- 2. POST /v1/apps 帶 docker_run_command（權威改派） ----------


def _create_payload(**extra):
    payload = {
        "name": "web",
        "image": "nginx:latest",
        "run_options": {"ports": [80], "env": {"K": "V"}},
    }
    payload.update(extra)
    return payload


def test_create_app_without_command_keeps_run_options(client, tenant):
    resp = client.post("/v1/apps", json=_create_payload(), headers=HDRS)
    assert resp.status_code == 201, resp.text
    ro = resp.json()["run_options"]
    # WORKPKG-CW1：RunOptions 新增 stdin／tty／args（保持終端開關與 args 傳遞）。
    assert ro == {"ports": [80], "env": {"K": "V"}, "volumes": [], "command": None,
                  "stdin": False, "tty": False, "args": None,
                  "primary_port": None,  # WORKPKG-BQ1：主埠欄位
                  # WORKPKG-QP1：CPU request／limit 拆分新欄位（未填＝None＝舊行為）。
                  "cpu_request_millicores": None}


def test_create_app_host_command_assigned_dedicated(client, tenant):
    resp = client.post(
        "/v1/apps",
        json=_create_payload(docker_run_command="docker run --network host nginx"),
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    ro = resp.json()["run_options"]
    assert ro["host_level"] is True
    assert ro["dispatch"]["pool"] == "dedicated-x86"
    assert ro["dispatch"]["status"] == "ok"


def test_create_app_gpu_command_assigned_dedicated_gpu(client, tenant):
    resp = client.post(
        "/v1/apps",
        json=_create_payload(docker_run_command="docker run --gpus all nvidia/cuda"),
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    ro = resp.json()["run_options"]
    assert ro["gpu_required"] is True
    assert ro["dispatch"]["pool"] == "dedicated-gpu"


def test_create_app_records_dispatch_in_audit(client, tenant, db_session):
    resp = client.post(
        "/v1/apps",
        json=_create_payload(docker_run_command="docker run --network host nginx"),
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    from app.models import AuditLog

    log = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.create")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert log is not None
    assert log.detail["dispatch_pool"] == "dedicated-x86"
    assert log.detail["dispatch_status"] == "ok"


def test_create_app_windows_without_os_version_rejected(client, tenant):
    resp = client.post(
        "/v1/apps",
        json=_create_payload(
            os="windows", docker_run_command="docker run --network host mcr.microsoft.com/windows/servercore"
        ),
        headers=HDRS,
    )
    assert resp.status_code == 422
    assert "派送決策拒絕" in resp.json()["detail"]


# ---------- 3. parity：mirror vs operators 原檔 ----------

PARITY_CASES = [
    ("docker run -p 8080:80 -e FOO=bar nginx", LINUX_AMD64),
    ("docker run --network host -v /etc:/host-etc:ro nginx", LINUX_AMD64),
    ("docker run --gpus all nvidia/cuda:12.0-base", LINUX_AMD64),
    ("docker run -v /var/run/docker.sock:/var/run/docker.sock nginx", LINUX_AMD64),
    ("docker run --privileged ubuntu", LINUX_AMD64),
    ("docker run --device /dev/snd:/dev/snd alpine", LINUX_AMD64),
    ("docker run --restart always -m 512m --cpus 1.5 hello-world", LINUX_ARM64),
]

requires_operators = pytest.mark.skipif(
    not (PARSER_SRC.exists() and ENGINE_SRC.exists()),
    reason="hwyuan-operators 目录不存在（部署边界外）",
)


@requires_operators
@pytest.mark.parametrize("command,image_info", PARITY_CASES)
def test_parser_parity(command, image_info):
    from app.services import docker_run_parser as mirror_parser

    orig = _load_module("orig_parser", PARSER_SRC)
    assert mirror_parser.parse(command) == orig.parse(command)


@requires_operators
@pytest.mark.parametrize("command,image_info", PARITY_CASES)
def test_engine_parity(command, image_info):
    from app.services import docker_run_parser as mirror_parser
    from app.services import dispatch_engine as mirror_engine

    orig_parser = _load_module("orig_parser_e", PARSER_SRC)
    orig_engine = _load_module("orig_engine", ENGINE_SRC)
    run_options = orig_parser.parse(command)
    assert mirror_engine.decide_dict(image_info, run_options) == orig_engine.decide_dict(
        image_info, run_options
    )


def test_missing_image_no_crash():
    from app.services import docker_run_parser

    opts = docker_run_parser.parse("docker run --network host")
    assert opts["image"] is None
    assert opts["host_level"] is True