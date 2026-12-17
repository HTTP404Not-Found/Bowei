"""docker-run-parser（任務 1.37a）

【工作包 JE 鏡像】本檔為 hwyuan-operators/docker-run-parser/parser.py 的鏡像
（部署邊界：portal backend 不跨 repo import，語意必須保持一致；一致性由
tests/test_docker_run.py 的 parity 測試把關）。修改請兩處同步。

把一行 `docker run ...` 指令解析成結構化的 run_options，
對應 architecture.md〈介面定義 4〉的 `docker run` 參數對應表。

純本地邏輯，無網路呼叫、無子行程。主入口：`parse_docker_run(line) -> dict`。

設計要點：
- 支援的參數（DoD 1.37a 要求）：-p、-e、-v、--cap-add、--sysctl、--shm-size、
  --tmpfs、--read-only、--add-host、--hostname、--ulimit、--init、--gpus、
  --privileged、--device、--network、--restart、-w、-u、--entrypoint、鏡像與 cmd。
- 不支援的參數回傳 warnings（不中斷解析）。
- 需要宿主層級的參數（--network host、--pid host、--ipc host、宿主路徑 bind mount、
  --device 宿主裝置）標註 `host_level=True` 與 `dedicated_reasons`，
  供 dispatch-engine 改派專屬節點（架構圖 2 的 NeedHost 分支）。
- `--gpus` 標註 `gpu_required=True`（對應專屬 GPU 節點）。
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field

# 需要值的長參數（--flag value 或 --flag=value）
_LONG_VALUE_FLAGS = {
    "publish": "ports",
    "env": "env",
    "volume": "volumes",
    "cap-add": "cap_add",
    "cap-drop": "cap_drop",
    "sysctl": "sysctls",
    "shm-size": "shm_size",
    "tmpfs": "tmpfs",
    "add-host": "add_hosts",
    "hostname": "hostname",
    "ulimit": "ulimits",
    "gpus": "gpus",
    "device": "devices",
    "network": "network",
    "restart": "restart",
    "workdir": "workdir",
    "user": "user",
    "entrypoint": "entrypoint",
    "pid": "pid",
    "ipc": "ipc",
    "memory": "memory",
    "cpus": "cpus",
    "name": "name",
    "security-opt": "security_opts",
}

# 布林旗標（不帶值）
_LONG_BOOL_FLAGS = {
    "read-only": "read_only",
    "init": "init",
    "privileged": "privileged",
    "rm": "auto_remove",
    "detach": "detach",
    "interactive": "interactive",
    "tty": "tty",
}

# 短參數：字元 -> (處理方式)
# ("value", 欄位) 表示需要值；("bool", 欄位) 表示旗標
_SHORT_FLAGS = {
    "p": ("value", "ports"),
    "e": ("value", "env"),
    "v": ("value", "volumes"),
    "w": ("value", "workdir"),
    "u": ("value", "user"),
    "h": ("value", "hostname"),
    "i": ("bool", "interactive"),
    "t": ("bool", "tty"),
    "d": ("bool", "detach"),
}

# docker.sock 的宿主路徑（介面定義 4：Pod 內私有 dind，不算宿主層級）
_DOCKER_SOCK_PATHS = {"/var/run/docker.sock", "/run/docker.sock"}


@dataclass
class RunOptions:
    """解析結果。`to_dict()` 給上游（dispatch-engine、部署精靈）使用。"""

    image: str | None = None
    cmd: list[str] = field(default_factory=list)
    ports: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    volumes: list[dict] = field(default_factory=list)
    cap_add: list[str] = field(default_factory=list)
    cap_drop: list[str] = field(default_factory=list)
    sysctls: dict[str, str] = field(default_factory=dict)
    shm_size: str | None = None
    tmpfs: list[str] = field(default_factory=list)
    read_only: bool = False
    add_hosts: dict[str, str] = field(default_factory=dict)
    hostname: str | None = None
    ulimits: dict[str, str] = field(default_factory=dict)
    init: bool = False
    gpus: str | None = None
    privileged: bool = False
    devices: list[str] = field(default_factory=list)
    network: str | None = None
    pid: str | None = None
    ipc: str | None = None
    restart: str | None = None
    workdir: str | None = None
    user: str | None = None
    entrypoint: str | list[str] | None = None
    memory: str | None = None
    cpus: str | None = None
    name: str | None = None
    security_opts: list[str] = field(default_factory=list)
    auto_remove: bool = False
    detach: bool = False
    interactive: bool = False
    tty: bool = False
    docker_socket: bool = False
    host_level: bool = False
    dedicated_reasons: list[str] = field(default_factory=list)
    gpu_required: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "image": self.image,
            "cmd": self.cmd,
            "ports": self.ports,
            "env": self.env,
            "volumes": self.volumes,
            "cap_add": self.cap_add,
            "cap_drop": self.cap_drop,
            "sysctls": self.sysctls,
            "shm_size": self.shm_size,
            "tmpfs": self.tmpfs,
            "read_only": self.read_only,
            "add_hosts": self.add_hosts,
            "hostname": self.hostname,
            "ulimits": self.ulimits,
            "init": self.init,
            "gpus": self.gpus,
            "privileged": self.privileged,
            "devices": self.devices,
            "network": self.network,
            "pid": self.pid,
            "ipc": self.ipc,
            "restart": self.restart,
            "workdir": self.workdir,
            "user": self.user,
            "entrypoint": self.entrypoint,
            "memory": self.memory,
            "cpus": self.cpus,
            "name": self.name,
            "security_opts": self.security_opts,
            "auto_remove": self.auto_remove,
            "detach": self.detach,
            "interactive": self.interactive,
            "tty": self.tty,
            "docker_socket": self.docker_socket,
            "host_level": self.host_level,
            "dedicated_reasons": self.dedicated_reasons,
            "gpu_required": self.gpu_required,
            "warnings": self.warnings,
        }


def _is_host_bind_source(source: str) -> bool:
    """宿主路徑 bind mount 的來源是否為絕對路徑（相對於命名卷）。"""
    return source.startswith("/")


def _classify_volume(opts: RunOptions, spec: str) -> None:
    """解析 -v/--volume 的 `src:tgt[:mode]` 規格。"""
    parts = spec.split(":")
    if len(parts) < 2:
        opts.warnings.append(f"-v 規格缺少容器內路徑：{spec!r}（略過）")
        return
    source, target = parts[0], parts[1]
    mode = parts[2] if len(parts) > 2 else "rw"
    if source in _DOCKER_SOCK_PATHS:
        # 介面定義 4：docker.sock → Pod 內私有 dind（共享 Kata），不改派專屬節點
        opts.docker_socket = True
        opts.volumes.append({"type": "docker-socket", "source": source, "target": target, "mode": mode})
        return
    if _is_host_bind_source(source):
        opts.volumes.append({"type": "bind", "source": source, "target": target, "mode": mode})
        opts.host_level = True
        opts.dedicated_reasons.append(f"宿主路徑 bind mount：{source} → {target}（介面定義 4：只限專屬節點）")
    else:
        opts.volumes.append({"type": "volume", "source": source, "target": target, "mode": mode})


def _set_kv(opts: RunOptions, key: str, value: str) -> None:
    """`-e FOO=bar` 與 `-e FOO`（值留空）皆可。"""
    if "=" in value:
        k, v = value.split("=", 1)
        opts.env[k] = v
    else:
        opts.env[value] = ""


def parse_docker_run(line: str) -> RunOptions:
    """解析一行 docker run 指令（可含或不含前綴 `docker run`）。"""
    opts = RunOptions()
    try:
        tokens = shlex.split(line)
    except ValueError as exc:
        opts.warnings.append(f"指令引號不平衡：{exc}")
        return opts

    # 去掉前綴
    if tokens and tokens[0] in ("docker", "/usr/bin/docker", "podman"):
        tokens = tokens[1:]
    if tokens and tokens[0] == "run":
        tokens = tokens[1:]

    image_seen = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]

        if tok == "--":
            # `--` 之後全部是應用的 cmd
            opts.cmd.extend(tokens[i + 1:])
            break

        if not tok.startswith("-"):
            if not image_seen:
                opts.image = tok
                image_seen = True
            else:
                opts.cmd.append(tok)
            i += 1
            continue

        if image_seen:
            # docker 語義：鏡像之後的 token 全部屬於應用 cmd（含 -c 等）
            opts.cmd.append(tok)
            i += 1
            continue

        # 拆 --flag=value 或 -pvalue（短參數黏值）
        body = tok[2:] if tok.startswith("--") else tok[1:]
        if "=" in body and tok.startswith("--"):
            flag, inline_val = body.split("=", 1)
        elif not tok.startswith("--") and len(body) > 1 and body[0] in _SHORT_FLAGS:
            flag, inline_val = body[0], body[1:]
            if _SHORT_FLAGS[body[0]][0] == "bool":
                flag, inline_val = body[0], None  # bool 短參數不吞值
        else:
            flag, inline_val = body, None

        if tok.startswith("--"):
            if flag in _LONG_VALUE_FLAGS:
                field_name = _LONG_VALUE_FLAGS[flag]
                if inline_val is None:
                    if i + 1 >= len(tokens):
                        opts.warnings.append(f"--{flag} 缺少值（略過）")
                        break
                    inline_val = tokens[i + 1]
                    i += 1
                _apply_value(opts, field_name, flag, inline_val)
            elif flag in _LONG_BOOL_FLAGS:
                setattr(opts, _LONG_BOOL_FLAGS[flag], True)
            else:
                opts.warnings.append(f"不支援的參數：--{flag}（已忽略）")
        else:
            # 可能是 -it 合併短參數
            for ch in body:
                if ch not in _SHORT_FLAGS:
                    opts.warnings.append(f"不支援的參數：-{ch}（已忽略）")
                    continue
                kind, field_name = _SHORT_FLAGS[ch]
                if kind == "bool":
                    setattr(opts, field_name, True)
                else:
                    if inline_val is not None:
                        _apply_value(opts, field_name, ch, inline_val)
                    else:
                        if i + 1 >= len(tokens):
                            opts.warnings.append(f"-{ch} 缺少值（略過）")
                            break
                        _apply_value(opts, field_name, ch, tokens[i + 1])
                        i += 1
        i += 1

    _finalize(opts)
    return opts


def _apply_value(opts: RunOptions, field_name: str, flag: str, value: str) -> None:
    if field_name == "ports":
        opts.ports.append(value)
    elif field_name == "env":
        _set_kv(opts, flag, value)
    elif field_name == "volumes":
        _classify_volume(opts, value)
    elif field_name in ("cap_add", "cap_drop", "tmpfs", "devices", "security_opts"):
        getattr(opts, field_name).append(value)
    elif field_name == "sysctls":
        if "=" in value:
            k, v = value.split("=", 1)
            opts.sysctls[k] = v
        else:
            opts.warnings.append(f"--sysctl 缺少 =值：{value!r}（略過）")
    elif field_name == "ulimits":
        if "=" in value:
            k, v = value.split("=", 1)
            opts.ulimits[k] = v
        else:
            opts.warnings.append(f"--ulimit 缺少 =值：{value!r}（略過）")
    elif field_name == "add_hosts":
        if ":" in value:
            k, v = value.split(":", 1)
            opts.add_hosts[k] = v
        else:
            opts.warnings.append(f"--add-host 缺少 :位址：{value!r}（略過）")
    elif field_name == "gpus":
        opts.gpus = value
    elif field_name in ("network", "pid", "ipc"):
        setattr(opts, field_name, value)
        if value == "host":
            opts.host_level = True
            opts.dedicated_reasons.append(f"--{field_name} host（介面定義 4：只限專屬節點）")
    else:
        setattr(opts, field_name, value)


def _finalize(opts: RunOptions) -> None:
    if opts.gpus is not None and opts.gpus not in ("", "none"):
        opts.gpu_required = True
    for dev in opts.devices:
        opts.host_level = True
        opts.dedicated_reasons.append(f"--device 宿主裝置：{dev}（架構圖 2 NeedHost：宿主裝置 → 專屬節點）")
    # 去重 dedicated_reasons 同時保持順序
    seen = set()
    uniq = []
    for r in opts.dedicated_reasons:
        if r not in seen:
            seen.add(r)
            uniq.append(r)
    opts.dedicated_reasons = uniq


def parse(line: str) -> dict:
    """ convenience：直接回傳 dict。"""
    return parse_docker_run(line).to_dict()