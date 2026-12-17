#!/usr/bin/env python
"""工作包 UA8（2.7）：build runner 前置條件 live 探測。

2.7 的 DoD（BuildKit 於 Kata 節點內建置、push 至 tenants/<租戶>/ 倉庫、
以 digest 部署）需要**叢集端**先部署 BuildKit；portal 端 seam 已就緒
（``services.builds.set_build_runner``＋``make_build_runner(executor)``），
executor 未接線時 job 維持 queued 並如實回報（不偽造 digest）。

本脚本唯讀探測目標叢集（kubeconfig 只讀、persist_config=False）：
1. 叢集可達性。
2. 是否存在 buildkit 工作負載（pod／deployment／daemonset 之名稱或 label
   含 ``buildkit``）。
3. 節點清單（供對照 Kata 節點配置）。

結束碼：
    0＝找到 BuildKit 工作負載（2.7 前置條件就绪，可接 executor）
    1＝找不到（2.7 维持「部分」，標「待處理」——需叢集端部署 BuildKit）
    2＝叢集不可達

用法：
    KUBECONFIG=/path/kubeconfig.yaml .venv/bin/python scripts/verify_build_runner_live.py
    # 或 --kubeconfig /path/kubeconfig.yaml --timeout 30
"""
from __future__ import annotations

import argparse
import sys


def main() -> int:
    ap = argparse.ArgumentParser(description="2.7 build runner 前置條件探測（唯讀）")
    ap.add_argument("--kubeconfig", default=None, help="kubeconfig 路徑（預設取 KUBECONFIG）")
    ap.add_argument("--timeout", type=int, default=20, help="API timeout（秒）")
    args = ap.parse_args()

    try:
        from kubernetes import client, config
    except ImportError:
        print("CLUSTER-UNREACHABLE: kubernetes client 未安裝")
        return 2

    try:
        if args.kubeconfig:
            config.load_kube_config(config_file=args.kubeconfig, persist_config=False)
        else:
            config.load_kube_config(persist_config=False)
    except Exception as exc:
        print(f"CLUSTER-UNREACHABLE: {type(exc).__name__}: {str(exc)[:300]}")
        return 2

    core = client.CoreV1Api()
    apps = client.AppsV1Api()
    try:
        nodes = core.list_node(timeout_seconds=args.timeout)
        pods = core.list_pod_for_all_namespaces(timeout_seconds=args.timeout)
        deps = apps.list_deployment_for_all_namespaces(timeout_seconds=args.timeout)
        dss = apps.list_daemon_set_for_all_namespaces(timeout_seconds=args.timeout)
    except Exception as exc:
        print(f"CLUSTER-UNREACHABLE: {type(exc).__name__}: {str(exc)[:300]}")
        return 2

    def _hits(name, labels) -> bool:
        hay = (name or "").lower() + " " + " ".join(
            f"{k}={v}" for k, v in (labels or {}).items()
        ).lower()
        return "buildkit" in hay

    found: list[str] = []
    for p in pods.items:
        if _hits(p.metadata.name, p.metadata.labels):
            found.append(f"pod/{p.metadata.name}（ns={p.metadata.namespace}）")
    for d in deps.items:
        if _hits(d.metadata.name, d.metadata.labels):
            found.append(f"deployment/{d.metadata.name}（ns={d.metadata.namespace}）")
    for d in dss.items:
        if _hits(d.metadata.name, d.metadata.labels):
            found.append(f"daemonset/{d.metadata.name}（ns={d.metadata.namespace}）")

    print(f"nodes: {len(nodes.items)}")
    for n in nodes.items:
        taints = getattr(n.spec, "taints", None) or []
        print(f"  - {n.metadata.name}（taints={len(taints)}）")

    if found:
        print("BUILDKIT-WORKLOADS:")
        for f in found:
            print(f"  - {f}")
        print("結論：找到 BuildKit 工作負載；2.7 前置條件就绪，可於 portal 接 executor。")
        return 0

    print("未找到任何 buildkit 工作負載（pod／deployment／daemonset）。")
    print("結論：2.7 build runner 维持「部分」，標「待處理」——")
    print("  需叢集端先部署 BuildKit（Kata 節點內），portal 端 seam 已就緒")
    print("  （services.builds.set_build_runner＋make_build_runner(executor)）。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
