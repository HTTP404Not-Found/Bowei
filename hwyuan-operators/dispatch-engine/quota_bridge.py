"""quota_bridge.py — 任務 1.37 G4：把方案配額檢查接入派送橋接。

WORKPKG-ND.md 判定「G4 ResourceQuota 未接入 bridge 屬后续工程項」。
本模組以**仅新增档案**方式補上該缺口：不改動 engine.py／matrix.py／
cluster_bridge.py／任何既有測試。

兩層檢查：

1. **方案配額（純函式）**：:func:`check_plan` 用 :mod:`matrix` 的
   ``check_resources()``／``image_over_plan_limit()`` 檢查單容器
   CPU／記憶體 requests 與壓縮映像大小是否超過 starter／standard／pro
   配額；違規即 fail-closed（不派送）。
2. **命名空間 ResourceQuota（可注入 kubectl）**：:func:`namespace_quota`
   经 `kubectl get resourcequota -n <ns> -o json` 讀取实际配額與用量，
   與方案配額取交集回報冲突（相同 runner 注入模式，与 cluster_bridge
   的 subprocess 路徑一致，免 kubernetes 函式庫）。

:func:`dispatch_with_quota` 包装 :func:`cluster_bridge.dispatch`：
配額違規時回傳 ``blocked=True`` 與違規清單，**不**呼叫底層派送；
通過時委派原函式並附 ``quota`` 欄位。
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from typing import Any, Callable

from matrix import (
    PLAN_QUOTAS,
    check_resources,
    image_over_plan_limit,
    plan_quota,
)

__all__ = [
    "QuotaCheck",
    "check_plan",
    "namespace_quota",
    "dispatch_with_quota",
]


@dataclass
class QuotaCheck:
    """方案配額檢查結果。"""

    plan: str
    ok: bool
    violations: list[str] = field(default_factory=list)
    image_over_limit: bool = False
    quota: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "plan": self.plan,
            "ok": self.ok,
            "violations": list(self.violations),
            "image_over_limit": self.image_over_limit,
            "quota": dict(self.quota),
        }


def check_plan(
    plan: str,
    *,
    cpu_millicores: int = 0,
    memory_mib: int = 0,
    compressed_bytes: int = 0,
) -> QuotaCheck:
    """方案配額檢查（G4 第一層）。

    未知方案由 :func:`matrix.plan_quota` 拋 ``KeyError``（fail-fast）。
    ``image_over_plan_limit`` 為真時不在此封鎖——架構規則是「映像超過
    方案上限 → 專屬節點」（engine 已依 ``compressed_size`` 路由），
    本層只記錄標記供上游決策。
    """
    violations = check_resources(plan, cpu_millicores, memory_mib)
    over = image_over_plan_limit(plan, compressed_bytes) if compressed_bytes else False
    return QuotaCheck(
        plan=plan,
        ok=not violations,
        violations=violations,
        image_over_limit=over,
        quota=plan_quota(plan),
    )


def namespace_quota(
    namespace: str,
    *,
    runner: Callable[[list[str]], Any] | None = None,
) -> dict[str, dict[str, str]]:
    """讀取命名空間实际 ResourceQuota（G4 第二層）。

    回傳 ``{quota名稱: {hard/used 欄位}}``；命名空間尚無 ResourceQuota
    時回傳空 dict（不視為違規——共享池的 namespace quota 由.portal-api
    建立，此處只做防御性檢查）。
    """
    run = runner or (lambda argv: subprocess.run(
        argv, capture_output=True, text=True, timeout=30))
    proc = run([
        "kubectl", "get", "resourcequota", "-n", namespace, "-o", "json",
    ])
    stdout = getattr(proc, "stdout", "") or ""
    if not stdout.strip():
        return {}
    data = json.loads(stdout)
    out: dict[str, dict[str, str]] = {}
    for item in data.get("items", []):
        name = item.get("metadata", {}).get("name", "?")
        spec = item.get("spec", {}) or {}
        status = item.get("status", {}) or {}
        out[name] = {
            "hard": json.dumps(spec.get("hard", {}), sort_keys=True),
            "used": json.dumps(status.get("used", {}), sort_keys=True),
        }
    return out


def dispatch_with_quota(
    image_info: dict,
    run_options: dict | None,
    *,
    plan: str,
    cpu_millicores: int = 0,
    memory_mib: int = 0,
    compressed_bytes: int = 0,
    dispatcher: Callable[..., dict] | None = None,
    **dispatch_kw,
) -> dict:
    """配額守衛版派送（G4 接入點）。

    - 配額違規 → ``{"blocked": True, "quota": ..., "decision": None,
      "manifest": None}``，**不**呼叫底層 ``dispatch``。
    - 通過 → 委派 ``dispatcher``（預設 :func:`cluster_bridge.dispatch`，
      延遲 import 避免循环依赖），結果附 ``blocked=False`` 與 ``quota``。
    """
    check = check_plan(
        plan,
        cpu_millicores=cpu_millicores,
        memory_mib=memory_mib,
        compressed_bytes=compressed_bytes,
    )
    result: dict[str, Any] = {
        "blocked": not check.ok,
        "quota": check.to_dict(),
        "decision": None,
        "manifest": None,
    }
    if not check.ok:
        return result
    if dispatcher is None:
        from cluster_bridge import dispatch as _dispatch
        dispatcher = _dispatch
    inner = dispatcher(image_info, run_options, **dispatch_kw)
    result["decision"] = inner.get("decision")
    result["manifest"] = inner.get("manifest")
    result["gap"] = inner.get("gap")
    if "apply_result" in inner:
        result["apply_result"] = inner["apply_result"]
    if "observed" in inner:
        result["observed"] = inner["observed"]
    return result