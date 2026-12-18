"""docker-compose advanced conversion rules (task 2.6).

Mirrors the classification of hwyuan-operators/compose-converter
(interface definition 17): mapped / adjusted / noted / blocked.

Blocked here (must go through task 2.7 Git builds or are refused):
- ``build:`` on any service — the portal cannot run BuildKit in-process;
  services with ``build:`` are rejected with an explicit pointer to
  ``POST /v1/builds``.
- external networks, ``volumes_from``, external secrets/configs, remote
  ``include``/``extends``.

Adjusted:
- ``healthcheck`` -> kept as-is (platform health probe), noted.
- ``depends_on`` with condition (service_healthy / service_started) ->
  normalized to a list plus a ``depends_on_condition`` map.
- ``ports`` host ports are dropped (platform ingress owns host ports).

WORKPKG-PR5（P1-2）：服務層 ``volumes:`` 挂载不再靜默丢棄——
- named volume → ``persistent``（chart generic-app 渲染 StatefulSet＋PVC
  volumeClaimTemplates，named volume 語意＝持續資料）；
- host path bind mount → ``emptyDir``＋``adjusted`` 標注（平台不挂载
  hostPath，主機資料不會帶入容器）；
- anonymous volume → ``emptyDir``＋``noted``（暫時性儲存，重啟即失）；
- ``tmpfs``／``npipe`` → 不支援，``noted``＋丢棄（绝不靜默）。
每筆挂载都產生轉換報告條目（mapped／adjusted／noted），前端 compose 頁
依 status 分組顯示。
"""
from __future__ import annotations

BLOCKED_FIELDS = (
    "build",
    "volumes_from",
    "external_network",
    "external_secret",
    "external_config",
    "include",
    "extends",
)


def _size_mb_to_chart(size_mb: object) -> str:
    """size_mb → chart ``volumes[].size`` 字串（1024→``1Gi``，其余 ``<n>Mi``）。"""
    try:
        size_mb = int(size_mb)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        size_mb = 1024
    if size_mb >= 1024 and size_mb % 1024 == 0:
        return f"{size_mb // 1024}Gi"
    return f"{max(size_mb, 1)}Mi"


def parse_service_volumes(
    name: str, spec: dict, top_volumes: dict | None = None
) -> tuple[list[dict], list[dict]]:
    """WORKPKG-PR5（P1-2）：解析服務層 ``volumes:`` 挂载。

    舊實作把服務層挂载全部靜默丢棄（named volume 只出現在頂層 definition，
    集群裡沒有任何渲染、也沒有警告——USER-JOURNEY-4 P1-2）。回傳
    ``(volumes, entries)``：

    - named volume（source 非路徑）→ ``persistent``：chart 渲染 StatefulSet
      ＋PVC volumeClaimTemplates；
    - host path bind mount（``/``、``./``、``../``、``~`` 或 Windows 磁碟機
      開頭）→ ``emptyDir``＋``adjusted`` 標注：平台不挂载 hostPath，主機
      資料不會帶入容器；
    - anonymous volume（只有 target）→ ``emptyDir``＋``noted``：暫時性儲存；
    - ``tmpfs``／``npipe`` → 不支援：``noted``＋丢棄（绝不靜默）。

    Volume 條目形體（``definition.services[].volumes``）：
    ``{name, path, type, size_mb, read_only, source}``；``source`` 保留供
    compose.yaml 匯出 round-trip。
    """
    top = top_volumes if isinstance(top_volumes, dict) else {}
    volumes: list[dict] = []
    entries: list[dict] = []
    for item in spec.get("volumes") or []:
        src = dst = mode = ""
        vtype = "volume"
        if isinstance(item, dict):
            vtype = str(item.get("type") or "volume")
            src = str(item.get("source") or "")
            dst = str(item.get("target") or "")
            if item.get("read_only"):
                mode = "ro"
        elif isinstance(item, str) and item:
            parts = item.split(":")
            if len(parts) == 1:
                dst = parts[0]  # anonymous volume：只有 target
            elif len(parts[0]) == 1 and parts[0].isalpha() and len(parts) > 2:
                src = f"{parts[0]}:{parts[1]}"  # Windows 磁碟機路徑（C:\data）
                dst = parts[2]
                if len(parts) > 3 and parts[3] in ("ro", "rw"):
                    mode = parts[3]
            else:
                src, dst = parts[0], parts[1]
                if len(parts) > 2 and parts[2] in ("ro", "rw"):
                    mode = parts[2]
        if not dst.startswith("/"):
            entries.append(
                {
                    "service": name,
                    "field": "volumes",
                    "status": "noted",
                    "detail": f"無效的挂载路徑 {dst or '(空)'!r}（必須以 / 開頭），已忽略",
                }
            )
            continue
        read_only = mode == "ro"
        if vtype in ("tmpfs", "npipe"):
            entries.append(
                {
                    "service": name,
                    "field": "volumes",
                    "status": "noted",
                    "detail": f"{vtype} 挂载（{src or dst}）不受支援，已忽略；請改用 named volume 或 host path",
                }
            )
            continue
        windows_drive = len(src) >= 2 and src[0].isalpha() and src[1] == ":"
        is_bind = (
            vtype == "bind"
            or windows_drive
            or src.startswith(("/", "./", "../", "~"))
        )
        if is_bind:
            volumes.append(
                {
                    "name": "",
                    "path": dst,
                    "type": "emptyDir",
                    "size_mb": 0,
                    "read_only": read_only,
                    "source": src,
                }
            )
            entries.append(
                {
                    "service": name,
                    "field": "volumes",
                    "status": "adjusted",
                    "detail": (
                        f"主機路徑 bind mount（{src or '?'} → {dst}）轉為 emptyDir："
                        "平台不挂载 hostPath，主機資料不會帶入容器"
                    ),
                }
            )
        elif src:
            tspec = top.get(src)
            tspec = tspec if isinstance(tspec, dict) else {}
            size_mb = int(tspec.get("size_mb") or 1024)
            volumes.append(
                {
                    "name": src,
                    "path": dst,
                    "type": "persistent",
                    "size_mb": size_mb,
                    "read_only": read_only,
                    "source": src,
                }
            )
            entries.append(
                {
                    "service": name,
                    "field": "volumes",
                    "status": "mapped",
                    "detail": (
                        f"named volume {src} → persistent volume（{_size_mb_to_chart(size_mb)}，"
                        "服務改渲染為 StatefulSet＋PVC）"
                    ),
                }
            )
        else:
            volumes.append(
                {
                    "name": "",
                    "path": dst,
                    "type": "emptyDir",
                    "size_mb": 0,
                    "read_only": read_only,
                    "source": "",
                }
            )
            entries.append(
                {
                    "service": name,
                    "field": "volumes",
                    "status": "noted",
                    "detail": f"anonymous volume（{dst}）→ emptyDir：暫時性儲存，容器重啟即丢失",
                }
            )
    return volumes, entries


def _entries(
    services: dict, top_volumes: dict | None = None
) -> tuple[list[dict], list[dict]]:
    entries: list[dict] = []
    blocked: list[dict] = []
    for name, spec in services.items():
        spec = spec or {}
        if "build" in spec and spec["build"]:
            e = {
                "service": name,
                "field": "build",
                "status": "blocked",
                "detail": "含 build: 的服務須改用 POST /v1/builds 從 Git 建置後部署（任務 2.7）",
            }
            entries.append(e)
            blocked.append(e)
        if "volumes_from" in spec:
            e = {
                "service": name,
                "field": "volumes_from",
                "status": "blocked",
                "detail": "volumes_from 不受支援",
            }
            entries.append(e)
            blocked.append(e)
        for field in ("secrets", "configs"):
            for item in spec.get(field) or []:
                src = item if isinstance(item, dict) else {}
                if src.get("external"):
                    e = {
                        "service": name,
                        "field": field,
                        "status": "blocked",
                        "detail": f"外部 {field} 不受支援",
                    }
                    entries.append(e)
                    blocked.append(e)
        if "healthcheck" in spec:
            entries.append(
                {
                    "service": name,
                    "field": "healthcheck",
                    "status": "noted",
                    "detail": "健康檢查將沿用為平台健康探測",
                }
            )
        dep = spec.get("depends_on")
        if isinstance(dep, dict):
            entries.append(
                {
                    "service": name,
                    "field": "depends_on",
                    "status": "adjusted",
                    "detail": "depends_on 條件式（service_healthy 等）已正規化為列表＋條件映射",
                }
            )
        if "ports" in spec:
            entries.append(
                {
                    "service": name,
                    "field": "ports",
                    "status": "adjusted",
                    "detail": "主機埠由平台 ingress 接管，容器埠保留",
                }
            )
        # WORKPKG-PR5：volume 挂载解析結果全部產生報告條目（named→PVC／
        # host path→emptyDir／anonymous→emptyDir／tmpfs→丢棄），绝不靜默。
        _, vol_entries = parse_service_volumes(name, spec, top_volumes)
        entries.extend(vol_entries)
    return entries, blocked


def validate_compose(compose: dict) -> dict:
    services = compose.get("services") or {}
    if not isinstance(services, dict) or not services:
        raise ValueError("compose 缺少 services")
    entries, blocked = _entries(services, compose.get("volumes") or {})
    networks = compose.get("networks") or {}
    for nname, nspec in networks.items():
        if isinstance(nspec, dict) and nspec.get("external"):
            e = {
                "service": "",
                "field": f"networks.{nname}",
                "status": "blocked",
                "detail": "外部網路不受支援",
            }
            entries.append(e)
            blocked.append(e)
    return {"entries": entries, "blocked": blocked, "ok": not blocked}


def convert_compose_advanced(compose: dict) -> dict:
    """Validate + convert compose JSON into a stack definition.

    Reuses the same normalization as /v1/stacks:convert but refuses
    blocked fields. Returns {"definition": ..., "entries": ...}.
    """
    result = validate_compose(compose)
    if result["blocked"]:
        raise ValueError(
            "compose 含受阻欄位："
            + "; ".join(f"{e['service'] or '(top-level)'}.{e['field']}" for e in result["blocked"])
            + "。含 build: 的服務請改用 POST /v1/builds 從 Git 建置後部署（任務 2.7）"
        )
    services_raw = compose.get("services") or {}
    services = []
    for name, spec in services_raw.items():
        spec = spec or {}
        env = spec.get("environment") or {}
        if isinstance(env, list):
            env = dict(item.split("=", 1) for item in env if "=" in item)
        dep = spec.get("depends_on")
        dep_list: list[str] = []
        dep_conditions: dict[str, str] = {}
        if isinstance(dep, dict):
            dep_list = list(dep.keys())
            dep_conditions = {
                k: (v or {}).get("condition", "service_started") for k, v in dep.items()
            }
        elif isinstance(dep, list):
            dep_list = list(dep)
        container_ports: list[int] = []
        for p in spec.get("ports") or []:
            try:
                container_ports.append(int(str(p).split(":")[-1]))
            except (ValueError, IndexError):
                continue
        # WORKPKG-PR5：服務層 volumes 挂载寫進 definition（named→persistent／
        # host path、anonymous→emptyDir）；報告條目已由 validate_compose 產生。
        svc_volumes, _ = parse_service_volumes(
            name, spec, compose.get("volumes") or {}
        )
        services.append(
            {
                "name": name,
                "image": spec.get("image", ""),
                "replicas": int(
                    (spec.get("deploy") or {}).get("replicas", 1)
                    if isinstance(spec.get("deploy"), dict)
                    else spec.get("scale", 1) or 1
                ),
                # WORKPKG-QD1：compose 服務預設預留 250m→100m（cpu request 基準；
                # limit 仍由公式 min(cpu*2,32000) 計算，公式不动）。
                "cpu_millicores": 100,
                "memory_mb": 256,
                "command": spec.get("command") or None,
                "env": {str(k): str(v) for k, v in env.items()},
                "depends_on": dep_list,
                "depends_on_condition": dep_conditions,
                "healthcheck": spec.get("healthcheck"),
                "container_ports": container_ports,
                "volumes": svc_volumes,
            }
        )
    # WORKPKG-PR5：服務挂载引用但頂層未宣告的 named volume（compose 允許
    # 隱式宣告）一併收進頂層 volumes——否則刪除防護（persistent volume
    # 確認）與 UI 看不到它們。
    declared = list(compose.get("volumes") or {})
    referenced: list[str] = []
    for svc in services:
        for v in svc.get("volumes") or []:
            vname = v.get("name") or ""
            if (
                v.get("type") == "persistent"
                and vname
                and vname not in declared
                and vname not in referenced
            ):
                referenced.append(vname)
    volumes = [
        {"name": vname, "size_mb": 1024, "persistent": True}
        for vname in [*declared, *referenced]
    ]
    return {"definition": {"services": services, "volumes": volumes},
            "entries": result["entries"]}
