"""WORKPKG-W3（UA10-B5）：控制節點（control-plane）即時狀態服務。

``GET /v1/admin/control-plane`` 的資料來源：即時查集群、不落 DB
（避免污染 nodes 表的「工作節點」語意）。

集群事实（2026-12-17 實測，RKE2）：控制面節點带 labels
``node-role.kubernetes.io/control-plane``／``node-role.kubernetes.io/etcd``；
RKE2 控制面元件以 static pod 跑在 kube-system
（``kube-apiserver-<node>``、``etcd-<node>``）。

各欄位語意（如實、不猜測；``None``＝無法判定）：

- ``ready``：node conditions 中 ``Ready=True``。
- ``api_ok``／``etcd_ok``：对应 static pod 存在且 ``phase=Running``。
  （偏離 UA10 提案的 ``etcdctl member list``：backend pod 無 etcd 憑證、
  exec 进 control-plane node 需额外 RBAC；static pod 健康是誠實代理，
  文件明記。）
- ``volume_gb``：``kubectl get --raw
  /api/v1/nodes/<name>/proxy/stats/summary`` 的 ``node.fs.capacityBytes``
  ÷10^9（GB， rounding 1 位）；不可讀時 None＋errors（graceful）。
- ``last_s3_snapshot``：K8s API 無此資訊（AWS 侧 EBS snapshot），一律 None。
- ``platform_pods``：kube-system 全部 pod（name／namespace／phase／ready／
  restarts），作為控制面元件健康的總覽代理；ready＝所有容器
  ``containerStatuses[].ready`` 且至少一個容器。

設計對齊 ``node_sync.py``：``runner(argv) -> str`` 可注入（測試用 fake
runner，不打真集群）；單步失败不丢例外：错误記在回傳 dict 的 ``errors``。
"""
from __future__ import annotations

import json
import logging
from typing import Callable

from app.services.cluster_executor import ClusterCommandError
from app.services.node_sync import DEFAULT_TIMEOUT_S

logger = logging.getLogger("hwyuan.control_plane")

#: 控制面節點角色 label（RKE2 server；master 為上游舊慣例，一并认）。
CONTROL_PLANE_ROLE_LABELS = (
    "node-role.kubernetes.io/control-plane",
    "node-role.kubernetes.io/master",
)


def is_control_plane_node(node: dict) -> bool:
    """node JSON 是否带 control-plane（或 master）角色 label。"""
    labels = ((node.get("metadata") or {}).get("labels")) or {}
    return any(label in labels for label in CONTROL_PLANE_ROLE_LABELS)


def _node_ready(node: dict) -> bool:
    conditions = ((node.get("status") or {}).get("conditions")) or []
    return any(
        c.get("type") == "Ready" and c.get("status") == "True" for c in conditions
    )


def _static_pod_running(pods: list[dict], prefix: str, node_name: str) -> bool | None:
    """kube-system pod 清單中找 ``<prefix><node_name>`` static pod。

    回傳是否 Running；找不到（或 pods 清單未取得→空清單）回 None
    （如實「無法判定」，不猜 false）。
    """
    target = f"{prefix}{node_name}"
    for pod in pods:
        meta = pod.get("metadata") or {}
        if meta.get("name") == target and meta.get("namespace") == "kube-system":
            return ((pod.get("status") or {}).get("phase")) == "Running"
    return None


def _platform_pod_row(pod: dict) -> dict:
    meta = pod.get("metadata") or {}
    status = pod.get("status") or {}
    container_statuses = status.get("containerStatuses") or []
    ready = bool(container_statuses) and all(
        cs.get("ready") for cs in container_statuses
    )
    restarts = sum(int(cs.get("restartCount") or 0) for cs in container_statuses)
    return {
        "name": meta.get("name") or "",
        "namespace": meta.get("namespace") or "kube-system",
        "phase": status.get("phase") or "",
        "ready": ready,
        "restarts": restarts,
    }


def get_control_plane_status(runner: Callable[..., str] | None = None) -> dict:
    """一輪控制節點狀態查詢；回傳 ``{nodes, platform_pods, errors}``。

    不丢例外：單步失败（如 stats summary 無 nodes/proxy RBAC）只記
    ``errors``、对应欄位回 None，其他欄位照常（graceful degradation）。
    """
    runner = runner or _default_runner
    errors: list[str] = []

    # 1) 节点清單＋控制面筛选
    node_specs: list[dict] = []
    try:
        doc = json.loads(runner(["kubectl", "get", "nodes", "-o", "json"]))
        node_specs = doc.get("items", [])
    except (ClusterCommandError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"get nodes: {exc}")
        logger.warning("control-plane：kubectl get nodes 失敗：%s", exc)
    cp_nodes = [n for n in node_specs if is_control_plane_node(n)]

    # 2) kube-system pods（static pod 狀態＋平台清單；best effort）
    kube_pods: list[dict] = []
    try:
        doc = json.loads(
            runner(["kubectl", "get", "pods", "-n", "kube-system", "-o", "json"])
        )
        kube_pods = doc.get("items", [])
    except (ClusterCommandError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"get pods -n kube-system: {exc}")
        logger.warning("control-plane：kubectl get pods -n kube-system 失敗：%s", exc)

    # 3) 逐控制節點：ready／static pod／volume（stats summary；best effort）
    nodes_out: list[dict] = []
    for node in cp_nodes:
        meta = node.get("metadata") or {}
        name = meta.get("name") or ""
        labels = meta.get("labels") or {}
        zone = labels.get("topology.kubernetes.io/zone")
        volume_gb: float | None = None
        try:
            doc = json.loads(
                runner(
                    [
                        "kubectl", "get", "--raw",
                        f"/api/v1/nodes/{name}/proxy/stats/summary",
                    ]
                )
            )
            fs = ((doc.get("node") or {}).get("fs")) or {}
            capacity = fs.get("capacityBytes")
            if isinstance(capacity, (int, float)) and capacity > 0:
                volume_gb = round(float(capacity) / 1e9, 1)
        except (ClusterCommandError, json.JSONDecodeError, ValueError, TypeError) as exc:
            errors.append(f"stats summary {name}: {exc}")
            logger.warning("control-plane：stats summary %s 失敗：%s", name, exc)
        nodes_out.append(
            {
                "name": name,
                "zone": zone,
                "ready": _node_ready(node),
                "api_ok": _static_pod_running(kube_pods, "kube-apiserver-", name),
                "etcd_ok": _static_pod_running(kube_pods, "etcd-", name),
                "volume_gb": volume_gb,
                "last_s3_snapshot": None,  # K8s API 無此資訊（AWS 侧），如實 null
            }
        )

    # 4) 平台 pod 清單（kube-system 全量，按名稱排序）
    platform_pods = sorted(
        (_platform_pod_row(p) for p in kube_pods), key=lambda p: p["name"]
    )

    return {"nodes": nodes_out, "platform_pods": platform_pods, "errors": errors}


def _default_runner(argv: list[str], timeout_s: int = DEFAULT_TIMEOUT_S) -> str:
    """預設執行器：复用 node_sync 的 subprocess kubectl（错误慣例一致）。"""
    from app.services.node_sync import _default_runner as node_sync_runner

    return node_sync_runner(argv, timeout_s=timeout_s)