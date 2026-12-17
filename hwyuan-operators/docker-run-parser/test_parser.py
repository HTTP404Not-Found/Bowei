"""docker-run-parser 單元測試（任務 1.37a DoD）。

涵蓋：一行 `docker run ...` 解析成結構化 run_options（-p、-e、-v、--cap-add、
--sysctl、--shm-size、--tmpfs、--read-only、--add-host、--hostname、--ulimit、
--init、--gpus、--privileged、--device、--network、--restart、-w、-u、--entrypoint、
鏡像與 cmd）、不支援參數回傳 warnings、宿主層級參數標註 dedicated。
"""

import pytest

from parser import RunOptions, parse, parse_docker_run


def test_minimal_image_only():
    r = parse("docker run nginx")
    assert r["image"] == "nginx"
    assert r["cmd"] == []
    assert r["warnings"] == []
    assert r["host_level"] is False


def test_image_with_cmd():
    r = parse("docker run ubuntu echo hello world")
    assert r["image"] == "ubuntu"
    assert r["cmd"] == ["echo", "hello", "world"]


def test_prefix_optional():
    r = parse("run nginx")
    assert r["image"] == "nginx"


def test_publish_ports():
    r = parse("docker run -p 8080:80 -p 443:443/udp nginx")
    assert r["ports"] == ["8080:80", "443:443/udp"]


def test_env_both_forms():
    r = parse("docker run -e FOO=bar -e BAZ --env QUX=1 nginx")
    assert r["env"] == {"FOO": "bar", "BAZ": "", "QUX": "1"}


def test_env_inline_equals():
    r = parse("docker run --env=FOO=bar=extra nginx")
    assert r["env"] == {"FOO": "bar=extra"}


def test_volume_bind_and_named():
    r = parse("docker run -v /data:/data:ro -v myvol:/var/lib/mysql nginx")
    vols = r["volumes"]
    assert vols[0] == {"type": "bind", "source": "/data", "target": "/data", "mode": "ro"}
    assert vols[1] == {"type": "volume", "source": "myvol", "target": "/var/lib/mysql", "mode": "rw"}
    # 宿主路徑 bind mount → host 層級，改派專屬
    assert r["host_level"] is True
    assert any("bind mount" in x for x in r["dedicated_reasons"])


def test_docker_socket_not_host_level():
    """介面定義 4：docker.sock → Pod 內私有 dind（共享 Kata），不改派專屬。"""
    r = parse("docker run -v /var/run/docker.sock:/var/run/docker.sock dind")
    assert r["docker_socket"] is True
    assert r["host_level"] is False
    assert r["volumes"][0]["type"] == "docker-socket"


def test_cap_add_and_drop():
    r = parse("docker run --cap-add SYS_ADMIN --cap-drop NET_RAW nginx")
    assert r["cap_add"] == ["SYS_ADMIN"]
    assert r["cap_drop"] == ["NET_RAW"]


def test_sysctl_and_ulimit_and_addhost():
    r = parse(
        "docker run --sysctl net.core.somaxconn=1024 "
        "--ulimit nofile=65535:65535 --add-host db:10.0.0.5 nginx"
    )
    assert r["sysctls"] == {"net.core.somaxconn": "1024"}
    assert r["ulimits"] == {"nofile": "65535:65535"}
    assert r["add_hosts"] == {"db": "10.0.0.5"}


def test_shm_tmpfs_readonly_init_hostname():
    r = parse(
        "docker run --shm-size 256m --tmpfs /run --read-only --init "
        "-h myhost nginx"
    )
    assert r["shm_size"] == "256m"
    assert r["tmpfs"] == ["/run"]
    assert r["read_only"] is True
    assert r["init"] is True
    assert r["hostname"] == "myhost"


def test_workdir_user_restart_network():
    r = parse("docker run -w /app -u 1000 --restart always --network bridge nginx")
    assert r["workdir"] == "/app"
    assert r["user"] == "1000"
    assert r["restart"] == "always"
    assert r["network"] == "bridge"
    assert r["host_level"] is False


def test_network_host_marks_dedicated():
    """DoD：需要宿主層級的參數自動改派專屬節點。"""
    r = parse("docker run --network host nginx")
    assert r["network"] == "host"
    assert r["host_level"] is True
    assert any("network" in x for x in r["dedicated_reasons"])


def test_pid_and_ipc_host_mark_dedicated():
    r = parse("docker run --pid host --ipc host nginx")
    assert r["pid"] == "host"
    assert r["ipc"] == "host"
    assert r["host_level"] is True
    assert len(r["dedicated_reasons"]) == 2


def test_entrypoint():
    r = parse('docker run --entrypoint /bin/sh nginx -c "echo hi"')
    assert r["entrypoint"] == "/bin/sh"
    assert r["cmd"] == ["-c", "echo hi"]


def test_gpus_marks_gpu_required():
    r = parse("docker run --gpus all nginx")
    assert r["gpus"] == "all"
    assert r["gpu_required"] is True


def test_gpus_none_not_gpu():
    r = parse("docker run --gpus none nginx")
    assert r["gpu_required"] is False


def test_privileged_flag():
    r = parse("docker run --privileged nginx")
    assert r["privileged"] is True
    # 介面定義 4：privileged 於共享 Kata VM 內可用，本身不改派
    assert r["host_level"] is False


def test_device_marks_dedicated():
    r = parse("docker run --device /dev/fuse:/dev/fuse nginx")
    assert r["devices"] == ["/dev/fuse:/dev/fuse"]
    assert r["host_level"] is True
    assert any("宿主裝置" in x for x in r["dedicated_reasons"])


def test_unsupported_flag_warns():
    r = parse("docker run --log-driver=syslog --pull=missing nginx")
    assert any("--log-driver" in w for w in r["warnings"])
    assert any("--pull" in w for w in r["warnings"])
    assert r["image"] == "nginx"


def test_short_merged_flags():
    r = parse("docker run -it --rm nginx")
    assert r["interactive"] is True
    assert r["tty"] is True
    assert r["auto_remove"] is True


def test_unknown_short_flag_warns():
    r = parse("docker run -x nginx")
    assert any("-x" in w for w in r["warnings"])


def test_double_dash_separator():
    r = parse("docker run nginx -- --flag-for-app arg")
    assert r["image"] == "nginx"
    assert r["cmd"] == ["--flag-for-app", "arg"]


def test_quoted_values():
    r = parse("""docker run -e 'MSG=hello world' nginx bash -c "echo done" """.strip())
    assert r["env"] == {"MSG": "hello world"}
    assert r["cmd"] == ["bash", "-c", "echo done"]


def test_missing_value_warns():
    r = parse("docker run -e")
    assert any("缺少值" in w for w in r["warnings"])


def test_bad_volume_spec_warns():
    r = parse("docker run -v onlysource nginx")
    assert any("容器內路徑" in w for w in r["warnings"])
    assert r["volumes"] == []


def test_unbalanced_quotes_warns():
    r = parse('docker run -e "FOO=bar nginx')
    assert any("引號" in w for w in r["warnings"])


def test_memory_cpus_name():
    r = parse("docker run --memory 512m --cpus 1.5 --name myapp nginx")
    assert r["memory"] == "512m"
    assert r["cpus"] == "1.5"
    assert r["name"] == "myapp"


def test_to_dict_is_plain_dict():
    r = parse("docker run nginx")
    assert isinstance(r, dict)
    assert RunOptions().to_dict()["image"] is None


def test_integration_with_dispatch_engine():
    """parser 輸出直接喂給 dispatch-engine：host 參數改派專屬、gpus 改派 GPU。"""
    import sys
    sys.path.insert(0, "/home/ubuntu/hwyuan/hwyuan-operators/dispatch-engine")
    from engine import POOL_DEDICATED_GPU, POOL_DEDICATED_X86, decide

    image_info = {"os": "linux", "os_version": "", "schema_version": 2,
                  "architectures": [{"os": "linux", "architecture": "amd64"}],
                  "compressed_size": None}

    r_gpu = parse("docker run --gpus all nvidia/cuda:12.0-base")
    d_gpu = decide(image_info, r_gpu)
    assert d_gpu.pool == POOL_DEDICATED_GPU

    r_host = parse("docker run --network host -v /etc:/host-etc:ro nginx")
    d_host = decide(image_info, r_host)
    assert d_host.pool == POOL_DEDICATED_X86

    r_plain = parse("docker run -p 8080:80 -e FOO=bar nginx")
    d_plain = decide(image_info, r_plain)
    assert d_plain.pool == "shared"