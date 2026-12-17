"""dispatch-engine → Kubernetes 叢集派送橋接（任務 1.37 延伸，WORKPKG-HX）。

把 :func:`engine.decide` 的 Decision 轉成 Kubernetes 派送manifest，
並經 `kubectl`（子行程，免 kubernetes 函式庫）apply 與觀察。

池 → 集群映射（2026-12-16 Lab 實測環境）：

| 池 | runtimeClassName | nodeSelector | 集群現況 |
|---|---|---|---|
| shared | kata | node-restriction.kubernetes.io/pool=shared | ✅ 可用（KVM 節點 ip-172-31-6-23，m8i.large 嵌套虛擬化） |
| dedicated-x86 / dedicated-gpu / dedicated-arm64 / dedicated-windows-2022 | — | 對應 pool 標籤 | ⛔ Lab 尚無對應節點池 → :class:`PoolGapError` |
| reject / coming_soon | 不產生 manifest | — | 依規拒絕／等待 Phase 2 |

注意：
- 仅新增檔案，不改動 engine.py／matrix.py／測試。
- 不含任何金鑰；kubeconfig 路徑由呼叫端經 KUBECONFIG 環境變數提供。
"""

from __future__ import annotations

import json
import subprocess
import time
from typing import Any

from engine import (
    POOL_DEDICATED_ARM64,
    POOL_DEDICATED_GPU,
    POOL_DEDICATED_WINDOWS,
    POOL_DEDICATED_X86,
    POOL_REJECT,
    POOL_SHARED,
    STATUS_COMING_SOON,
    STATUS_OK,
    STATUS_REJECTED,
    decide_dict,
)

__all__ = [
    "PoolGapError",
    "decision_to_manifest",
    "kubectl_apply",
    "kubectl_wait_running",
    "dispatch",
]

# Lab 集群唯一具 KVM（嵌套虛擬化）的節點；shared 池 Kata pod 需 pins 于此，
# 否则會排到無 /dev/kvm 的 t3.large 而 RunContainerError（WORKPKG-AV 1.13）。
SHARED_KVM_NODE = "ip-172-31-6-23"

POOL_NODE_SELECTOR = {
    POOL_SHARED: {
        "node-restriction.kubernetes.io/pool": "shared",
        "kubernetes.io/hostname": SHARED_KVM_NODE,
    },
    POOL_DEDICATED_X86: {"node-restriction.kubernetes.io/pool": "dedicated-x86"},
    POOL_DEDICATED_GPU: {"node-restriction.kubernetes.io/pool": "dedicated-gpu"},
    POOL_DEDICATED_ARM64: {"node-restriction.kubernetes.io/pool": "dedicated-arm64"},
    POOL_DEDICATED_WINDOWS: {"node-restriction.kubernetes.io/pool": "dedicated-windows-2022"},
}

# Lab 集群已存在的池（2026-12-16 kubectl get nodes -L 實測）
EXISTING_POOLS = {POOL_SHARED}


class PoolGapError(RuntimeError):
    """決策指向的節點池在目標集群尚不存在（差距，非錯誤使用）。"""


def decision_to_manifest(
    decision: dict,
    image: str,
    namespace: str,
    name: str,
    *,
    cpu_request: str = "100m",
    memory_request: str = "128Mi",
    command: list[str] | None = None,
) -> dict | None:
    """Decision → Pod manifest。reject／coming_soon 回傳 None（不派送）。

    dedicated-* 池若集群尚無對應節點， raise :class:`PoolGapError`。
    """
    pool = decision["pool"]
    status = decision["status"]

    if status == STATUS_REJECTED or pool == POOL_REJECT:
        return None
    if status == STATUS_COMING_SOON:
        return None

    if pool not in EXISTING_POOLS:
        raise PoolGapError(
            f"決策派送池 {pool!r} 在目標集群尚無對應節點池"
            f"（node-restriction.kubernetes.io/pool={pool} 無節點）；差距記錄見 WORKPKG-HX.md"
        )

    runtime_class = "kata" if pool == POOL_SHARED else None
    spec: dict[str, Any] = {
        "nodeSelector": POOL_NODE_SELECTOR[pool],
        "containers": [
            {
                "name": "app",
                "image": image,
                "resources": {
                    "requests": {"cpu": cpu_request, "memory": memory_request},
                },
            }
        ],
        "restartPolicy": "Never",
    }
    if command:
        spec["containers"][0]["command"] = command
    if runtime_class:
        spec["runtimeClassName"] = runtime_class

    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": name,
            "namespace": namespace,
            "labels": {
                "hwyuan.uk/dispatch-pool": pool,
                "hwyuan.uk/dispatch-status": status,
            },
            "annotations": {
                "hwyuan.uk/dispatch-reasons": json.dumps(
                    decision.get("reasons", []), ensure_ascii=False
                ),
                "hwyuan.uk/dispatch-notes": json.dumps(
                    decision.get("notes", []), ensure_ascii=False
                ),
            },
        },
        "spec": spec,
    }


def kubectl_apply(manifest: dict, kubeconfig: str | None = None) -> str:
    """kubectl apply -f -（manifest 經 stdin）；回傳 stdout。"""
    import yaml  # pyyaml：倉庫 CI 已有依賴

    payload = yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False)
    proc = subprocess.run(
        ["kubectl", "apply", "-f", "-"],
        input=payload, capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"kubectl apply 失敗: {proc.stderr.strip()}")
    return proc.stdout.strip()


def kubectl_wait_running(
    namespace: str, name: str, timeout_s: int = 120
) -> dict:
    """輪詢 Pod 状态直到 Running／Succeeded／Failed／超时；回最後一次 status。"""
    deadline = time.time() + timeout_s
    last: dict = {}
    while time.time() < deadline:
        proc = subprocess.run(
            [
                "kubectl", "get", "pod", name, "-n", namespace,
                "-o", "jsonpath={.status.phase}|{.spec.nodeName}|{.status.message}",
            ],
            capture_output=True, text=True, timeout=30,
        )
        if proc.returncode == 0 and proc.stdout:
            phase, node, msg = proc.stdout.split("|", 2)
            last = {"phase": phase, "node": node, "message": msg}
            if phase in ("Running", "Succeeded", "Failed"):
                return last
        time.sleep(5)
    last.setdefault("phase", "Unknown")
    last["message"] = f"timeout after {timeout_s}s"
    return last


def dispatch(
    image_info: dict,
    run_options: dict | None,
    *,
    image: str,
    namespace: str,
    name: str,
    config: dict | None = None,
    apply: bool = False,
    wait_timeout_s: int = 120,
    **manifest_kw,
) -> dict:
    """完整一輪：decide → manifest →（可選）apply → 観察。

    回傳：
    - ``decision``：engine.decide_dict 輸出
    - ``manifest``：None（reject／coming_soon）或 Pod manifest
    - ``gap``：PoolGapError 訊息（若有）
    - ``apply_result``／``observed``：仅 apply=True 時
    """
    decision = decide_dict(image_info, run_options, config)
    result: dict[str, Any] = {"decision": decision, "manifest": None, "gap": None}
    try:
        manifest = decision_to_manifest(decision, image, namespace, name, **manifest_kw)
    except PoolGapError as exc:
        result["gap"] = str(exc)
        return result
    result["manifest"] = manifest
    if manifest is None:
        return result
    if apply:
        result["apply_result"] = kubectl_apply(manifest)
        result["observed"] = kubectl_wait_running(namespace, name, wait_timeout_s)
    return result
