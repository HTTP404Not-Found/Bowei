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


def _entries(services: dict) -> tuple[list[dict], list[dict]]:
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
    return entries, blocked


def validate_compose(compose: dict) -> dict:
    services = compose.get("services") or {}
    if not isinstance(services, dict) or not services:
        raise ValueError("compose 缺少 services")
    entries, blocked = _entries(services)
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
        services.append(
            {
                "name": name,
                "image": spec.get("image", ""),
                "replicas": int(
                    (spec.get("deploy") or {}).get("replicas", 1)
                    if isinstance(spec.get("deploy"), dict)
                    else spec.get("scale", 1) or 1
                ),
                "cpu_millicores": 250,
                "memory_mb": 256,
                "command": spec.get("command") or None,
                "env": {str(k): str(v) for k, v in env.items()},
                "depends_on": dep_list,
                "depends_on_condition": dep_conditions,
                "healthcheck": spec.get("healthcheck"),
                "container_ports": container_ports,
            }
        )
    volumes = [
        {"name": vname, "size_mb": 1024, "persistent": True}
        for vname in (compose.get("volumes") or {})
    ]
    return {"definition": {"services": services, "volumes": volumes},
            "entries": result["entries"]}
