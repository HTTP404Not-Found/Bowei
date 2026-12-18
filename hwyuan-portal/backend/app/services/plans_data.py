"""方案（plan）資料載入器／驗證器／查詢（task 2.22 資料層）。

載入 ``backend/data/plans.yaml``（依據 docs/ops/plans-and-quotas.md），
驗證每筆方案後提供 ``get_plan``／``get_all_plans`` 等查詢 helper，
供 reconciler／API 在方案變更時套用 ResourceQuota／LimitRange 使用。

Schema（top-level ``plans:`` list 中每一筆）：

- ``id``                     str，唯一，slug ``[a-z0-9-]+``
- ``name``                   str，非空（繁中顯示名稱）
- ``tier``                   ``shared | dedicated``
- ``requires_verification``  bool；``shared-mini`` 必須 false（新帳號預設）
- ``max_external_ports``     int ≥ 0（= quota.services_nodeports）
- ``image_max_size_mb``      int > 0（映像壓縮後大小上限，MiB 計）
- ``volume_max_size_gib``    int > 0，可選（單一卷/PVC 大小上限，GiB 計；
  工作包 Z／1.11a 新增；缺省時 API 層不做卷上限驗証）
- ``quota``                  mapping，必填鍵：
    requests_cpu (str)、requests_memory_mib (int)、limits_cpu (str)、
    limits_memory_mib (int)、pods、services、services_nodeports、
    services_loadbalancers（必須 0）、persistentvolumeclaims、requests_storage_gib
    可選鍵：requests_nvidia_com_gpu (int ≥ 1)
- ``limits``                 mapping：``container``（default_request/default/
    max/min 皆為 cpu/memory）與 ``pod``（max），cpu 值為字串或 ``100m`` 形式
- ``compose``                mapping：services_per_stack (1..50)、
    compose_file_max_kib、project_archive_max_mib
- ``gpu``                    可選 mapping：requests_nvidia_com_gpu (int ≥ 1)；
    tier=dedicated 且 id=dedicated-gpu 時必須存在
- ``os_constraint``          可選 mapping：os_version_prefix (str)
- ``price_cents``            int ≥ 0 或 null（待確認，任務 3.10）

驗證失敗擲 :class:`PlanSchemaError`（含方案 id 與欄位路徑）。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

DEFAULT_PLANS_PATH = Path(__file__).resolve().parents[2] / "data" / "plans.yaml"

VALID_TIERS = {"shared", "dedicated"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
CPU_RE = re.compile(r"^(\d+(\.\d+)?|\d+m)$")  # "4"、"0.5"、"500m"

REQUIRED_QUOTA_KEYS = {
    "requests_cpu", "requests_memory_mib", "limits_cpu", "limits_memory_mib",
    "pods", "services", "services_nodeports", "services_loadbalancers",
    "persistentvolumeclaims", "requests_storage_gib",
}
REQUIRED_CONTAINER_LIMIT_KEYS = {"default_request", "default", "max", "min"}
REQUIRED_CPU_MEM_KEYS = {"cpu", "memory"}


class PlanSchemaError(Exception):
    """Raised when plans.yaml violates the schema."""

    def __init__(self, plan_id: str, field: str, message: str) -> None:
        self.plan_id = plan_id
        self.field = field
        super().__init__(f"plan '{plan_id}' field '{field}': {message}")


def _require(cond: bool, pid: str, field: str, msg: str) -> None:
    if not cond:
        raise PlanSchemaError(pid, field, msg)


def _require_cpu(value: Any, pid: str, field: str) -> None:
    _require(isinstance(value, str) and CPU_RE.match(value),
             pid, field, f"cpu must be a string like '4' or '500m', got {value!r}")


def validate_plan(entry: Any, index: int) -> Dict[str, Any]:
    """Validate one plan entry; returns the entry (as-is dict)."""
    _require(isinstance(entry, dict), f"#{index}", "entry", "must be a mapping")
    pid = str(entry.get("id", f"#{index}"))

    _require(isinstance(entry.get("id"), str) and ID_RE.match(entry["id"]),
             pid, "id", "must be a slug matching [a-z0-9-]+")
    _require(isinstance(entry.get("name"), str) and entry["name"].strip(),
             pid, "name", "must be a non-empty string")
    _require(entry.get("tier") in VALID_TIERS,
             pid, "tier", f"must be one of {sorted(VALID_TIERS)}")
    _require(isinstance(entry.get("requires_verification"), bool),
             pid, "requires_verification", "must be a boolean")
    _require(isinstance(entry.get("max_external_ports"), int)
             and entry["max_external_ports"] >= 0,
             pid, "max_external_ports", "must be an integer >= 0")
    _require(isinstance(entry.get("image_max_size_mb"), int)
             and entry["image_max_size_mb"] > 0,
             pid, "image_max_size_mb", "must be an integer > 0")
    # volume_max_size_gib（工作包 Z／1.11a 新增；可選欄位，存在時驗証型別）
    if "volume_max_size_gib" in entry:
        _require(isinstance(entry["volume_max_size_gib"], int)
                 and entry["volume_max_size_gib"] > 0,
                 pid, "volume_max_size_gib", "must be an integer > 0")
    # max_custom_domains（工作包 NZ／2.4 新增；可選欄位，存在時驗証型別）
    if "max_custom_domains" in entry:
        _require(isinstance(entry["max_custom_domains"], int)
                 and entry["max_custom_domains"] > 0,
                 pid, "max_custom_domains", "must be an integer > 0")
    # max_apps（工作包 W4b／1.53 新增；可選欄位，存在時驗証型別）
    if "max_apps" in entry:
        _require(isinstance(entry["max_apps"], int)
                 and entry["max_apps"] > 0,
                 pid, "max_apps", "must be an integer > 0")
    _require(entry.get("price_cents") is None
             or (isinstance(entry.get("price_cents"), int)
                 and entry["price_cents"] >= 0),
             pid, "price_cents", "must be a non-negative integer or null")

    # 信任分級：新帳號未驗證只能用 shared-mini
    if entry["id"] == "shared-mini":
        _require(entry["requires_verification"] is False,
                 pid, "requires_verification",
                 "shared-mini must be available without verification")
        # WORKPKG-QT1（2026-12-18）：對外 port 不設限——移除原本
        # 「shared-mini max_external_ports 必須為 0」的限制；现在只需
        # ≥0（上方已驗），配額一致性由 services_nodeports == max_external_ports
        # 的檢查（下方）繼續保證。
    else:
        _require(entry["requires_verification"] is True,
                 pid, "requires_verification",
                 "non-mini plans require verification")

    # quota
    quota = entry.get("quota")
    _require(isinstance(quota, dict), pid, "quota", "must be a mapping")
    missing = REQUIRED_QUOTA_KEYS - set(quota)
    _require(not missing, pid, "quota", f"missing keys: {sorted(missing)}")
    _require_cpu(quota["requests_cpu"], pid, "quota.requests_cpu")
    _require_cpu(quota["limits_cpu"], pid, "quota.limits_cpu")
    for key in ("requests_memory_mib", "limits_memory_mib", "pods", "services",
                "services_nodeports", "persistentvolumeclaims",
                "requests_storage_gib"):
        _require(isinstance(quota[key], int) and quota[key] >= 0,
                 pid, f"quota.{key}", "must be an integer >= 0")
    _require(quota["services_loadbalancers"] == 0,
             pid, "quota.services_loadbalancers",
             "tenants must not create load balancers (fixed 0)")
    # max_external_ports 即 NodePort 配額（文件第 1 節設計原則 4）
    _require(quota["services_nodeports"] == entry["max_external_ports"],
             pid, "quota.services_nodeports",
             "must equal max_external_ports")
    # requests 不得超過 limits（文件：方案 requests 為準，避免 overcommit）
    cpu_req = float(quota["requests_cpu"].rstrip("m")) * (
        0.001 if quota["requests_cpu"].endswith("m") else 1)
    cpu_lim = float(quota["limits_cpu"].rstrip("m")) * (
        0.001 if quota["limits_cpu"].endswith("m") else 1)
    _require(cpu_req <= cpu_lim, pid, "quota",
             "requests_cpu must be <= limits_cpu")
    _require(quota["requests_memory_mib"] <= quota["limits_memory_mib"],
             pid, "quota", "requests_memory_mib must be <= limits_memory_mib")

    if "requests_nvidia_com_gpu" in quota:
        _require(isinstance(quota["requests_nvidia_com_gpu"], int)
                 and quota["requests_nvidia_com_gpu"] >= 1,
                 pid, "quota.requests_nvidia_com_gpu", "must be an integer >= 1")

    # limits (LimitRange 模板)
    limits = entry.get("limits")
    _require(isinstance(limits, dict), pid, "limits", "must be a mapping")
    container = limits.get("container")
    _require(isinstance(container, dict), pid, "limits.container",
             "must be a mapping")
    _require(REQUIRED_CONTAINER_LIMIT_KEYS <= set(container),
             pid, "limits.container",
             f"missing keys: {sorted(REQUIRED_CONTAINER_LIMIT_KEYS - set(container))}")
    for spec in container.values():
        _require(isinstance(spec, dict) and REQUIRED_CPU_MEM_KEYS <= set(spec),
                 pid, "limits.container", "each entry needs cpu and memory")
        _require_cpu(spec["cpu"], pid, "limits.container.*.cpu")
    pod = limits.get("pod")
    _require(isinstance(pod, dict) and "max" in pod, pid, "limits.pod",
             "must be a mapping with 'max'")
    _require_cpu(pod["max"]["cpu"], pid, "limits.pod.max.cpu")

    # compose 上限（decisions.md 第 23 項）
    compose = entry.get("compose")
    _require(isinstance(compose, dict), pid, "compose", "must be a mapping")
    _require(isinstance(compose.get("services_per_stack"), int)
             and 1 <= compose["services_per_stack"] <= 50,
             pid, "compose.services_per_stack", "must be an integer in 1..50")
    for key in ("compose_file_max_kib", "project_archive_max_mib"):
        _require(isinstance(compose.get(key), int) and compose[key] > 0,
                 pid, f"compose.{key}", "must be a positive integer")

    # gpu：dedicated-gpu 必須有
    gpu = entry.get("gpu")
    if gpu is not None:
        _require(isinstance(gpu, dict), pid, "gpu", "must be a mapping")
        _require(isinstance(gpu.get("requests_nvidia_com_gpu"), int)
                 and gpu["requests_nvidia_com_gpu"] >= 1,
                 pid, "gpu.requests_nvidia_com_gpu", "must be an integer >= 1")
    if entry["id"] == "dedicated-gpu":
        _require(gpu is not None, pid, "gpu",
                 "dedicated-gpu must declare gpu quota")

    # os_constraint（可選；Windows 方案）
    osc = entry.get("os_constraint")
    if osc is not None:
        _require(isinstance(osc, dict)
                 and isinstance(osc.get("os_version_prefix"), str)
                 and osc["os_version_prefix"].strip(),
                 pid, "os_constraint",
                 "must be a mapping with a non-empty os_version_prefix")

    return dict(entry)


def load_plans(path: Optional[Path] = None,
               validate: bool = True) -> List[Dict[str, Any]]:
    """Load and (optionally) validate plans from the YAML file."""
    p = Path(path) if path else DEFAULT_PLANS_PATH
    if not p.exists():
        raise FileNotFoundError(f"plans file not found: {p}")
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    _require(isinstance(raw, dict) and isinstance(raw.get("plans"), list),
             "-", "plans", "top level must be a mapping with a 'plans' list")
    entries = raw["plans"]
    if validate:
        entries = [validate_plan(e, i) for i, e in enumerate(entries)]
    ids = [e["id"] for e in entries]
    dups = sorted({i for i in ids if ids.count(i) > 1})
    _require(not dups, "-", "id", f"duplicate plan ids: {dups}")
    return entries


class Plans:
    """In-memory query facade over the loaded plan list."""

    def __init__(self, plans: List[Dict[str, Any]]) -> None:
        self._plans = plans
        self._by_id = {p["id"]: p for p in plans}

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "Plans":
        return cls(load_plans(path))

    def all(self) -> List[Dict[str, Any]]:
        return list(self._plans)

    def count(self) -> int:
        return len(self._plans)

    def get_plan(self, plan_id: str) -> Optional[Dict[str, Any]]:
        """回傳指定方案（不存在回 None）。"""
        return self._by_id.get(plan_id)

    def tiers(self) -> List[str]:
        return sorted({p["tier"] for p in self._plans})

    def by_tier(self, tier: str) -> List[Dict[str, Any]]:
        return [p for p in self._plans if p["tier"] == tier]

    def image_max_size_mb(self, plan_id: str) -> Optional[int]:
        p = self.get_plan(plan_id)
        return p["image_max_size_mb"] if p else None

    def volume_max_size_gib(self, plan_id: str) -> Optional[int]:
        p = self.get_plan(plan_id)
        return p.get("volume_max_size_gib") if p else None


# 模块级单例（惰性加载，router／reconciler 可直接 use）
_plans: Optional[Plans] = None


def get_plans(path: Optional[Path] = None) -> Plans:
    global _plans
    if _plans is None:
        _plans = Plans.load(path)
    return _plans


def get_plan(plan_id: str, path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Convenience query: fetch one plan by id (None if unknown)."""
    return get_plans(path).get_plan(plan_id)


def get_all_plans(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    return get_plans(path).all()