"""WORKPKG-V3：cluster→DB 節點同步（補 nodes 表無人寫入的缺口）。

背景（UA10 審計）：portal DB 的 ``nodes`` 表 0 筆、``GET /v1/admin/nodes``
永遠回 ``[]``——全 repo 沒有把集群節點資料寫進 DB 的程式。本服务用
kubectl 子程序讀真集群狀態，upsert 進 nodes 表：

- ``kubectl get nodes -o json``    → name／instance_type／zone／capacity／unschedulable
- ``kubectl get --raw /apis/metrics.k8s.io/v1beta1/nodes`` → 實際用量
  （需 metrics.k8s.io RBAC；失敗時用量保留舊值。不用 ``kubectl top nodes
  -o json``：部分 kubectl 版本的 top plugin 不认 -o，--raw 直接打
  metrics API 最稳，回传 NodeMetricsList JSON、结构与 top -o json 相同；
  失败時 graceful degradation：保留舊值、不归零、不中斷同步）
- ``kubectl get pods -A -o json``  → per-node pod_count（排除 Succeeded／Failed）
  ＋ per-node requests 加總（WORKPKG-W3／UA10-B1：各 pod 容器
  ``resources.requests`` 加總写入 cpu_requested_millicores／memory_requested_mb）

WORKPKG-W3（UA10-B2）另提供 ``list_node_pods()``：單節點 pod 明細
（供 GET /v1/admin/nodes/{node_id}/pods），含租戶著色解析
（pod label ``hwyuan.uk/app-id`` join apps 表；namespace join tenants 表）。

設計（對齊 ``app/jobs/retention_purge.py`` 的排程器模式）：

- ``runner(argv) -> str`` 可注入（測試用 fake runner，不打真集群）；
  預設為 subprocess kubectl（错误訊息慣例同 ``cluster_executor``）。
- 單輪失败不丟例外：回傳 summary dict（created／updated／removed／
  usage_available／pod_counts_available／node_count／errors），错误只記 log。
- status 不盲目覆盖：``draining`` 是 operator 动作（drain 端點），同步只
  反映 ``active``↔``cordoned``（含 removed→重新出現）與「集群看不到的
  节点→removed」。
- 用量／pod_count 只在对应指令成功時写入；失敗保留旧值（不把真資料
  归零）。
"""
from __future__ import annotations

import json
import logging
import subprocess
from typing import Callable

from sqlalchemy.orm import Session

from app.models import App, Node, Tenant
from app.services.cluster_executor import ClusterCommandError

logger = logging.getLogger("hwyuan.node_sync")

#: kubectl 子程序預設逾時（秒）。pods -A -o json 在大集群可能較慢，
#: 給 60s（cluster_executor 的指令預設 30s）。
DEFAULT_TIMEOUT_S = 60

#: 記憶體单位換算（→ MiB；models.Node.memory_capacity_mb 慣例為 MiB）。
_MEM_SUFFIXES: tuple[tuple[str, float], ...] = (
    ("Ki", 1.0 / 1024.0),
    ("Mi", 1.0),
    ("Gi", 1024.0),
    ("Ti", 1024.0**2),
    ("Pi", 1024.0**3),
    ("Ei", 1024.0**4),
)


def parse_cpu_millicores(value: str | int | float | None) -> int:
    """K8s CPU quantity → millicores。``"8"``→8000、``"500m"``→500、
    ``"585123644n"``（nanocores，metrics API 常用）→585、空→0。"""
    s = str(value or "").strip()
    if not s:
        return 0
    try:
        for suffix, factor in (("n", 1e-6), ("u", 1e-3), ("µ", 1e-3), ("m", 1.0)):
            if s.endswith(suffix):
                return int(round(float(s[: -len(suffix)]) * factor))
        return int(round(float(s) * 1000))
    except ValueError:
        logger.warning("無法解析 CPU quantity：%r", value)
        return 0


def parse_memory_mb(value: str | int | float | None) -> int:
    """K8s memory quantity → MiB。``"16Gi"``→16384、``"3849Mi"``→3849、
    ``"1024Ki"``→1、裸數字（bytes）→÷1024²、空／無法解析→0。"""
    s = str(value or "").strip()
    if not s:
        return 0
    for suffix, factor in _MEM_SUFFIXES:
        if s.endswith(suffix):
            try:
                return int(round(float(s[: -len(suffix)]) * factor))
            except ValueError:
                logger.warning("無法解析 memory quantity：%r", value)
                return 0
    try:
        return int(round(float(s) / (1024.0 * 1024.0)))
    except ValueError:
        logger.warning("無法解析 memory quantity：%r", value)
        return 0


#: pod 的租戶著色 label（與 app/services/k8s_app_ops.py 的 APP_ID_LABEL 同值；
#: 此處本地常數避免 services 間相互 import）。
APP_ID_LABEL = "hwyuan.uk/app-id"


def _pod_requests(pod: dict) -> tuple[int, int]:
    """單 pod 的 ``resources.requests`` 加總 → (cpu_millicores, memory_mb)。

    只計 ``spec.containers``（init containers 不與应用容器同時常駐，不計入，
    與排程器語意近似）；未声明 requests 的容器计 0。
    """
    cpu = 0
    mem = 0
    spec = pod.get("spec") or {}
    for container in spec.get("containers") or []:
        req = ((container.get("resources") or {}).get("requests")) or {}
        cpu += parse_cpu_millicores(req.get("cpu"))
        mem += parse_memory_mb(req.get("memory"))
    return cpu, mem


def _default_runner(argv: list[str], timeout_s: int = DEFAULT_TIMEOUT_S) -> str:
    """預設執行器：subprocess.run（argv list，不经 shell；错误慣例同
    ``cluster_executor._subprocess_runner``）。"""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout_s)
    except FileNotFoundError as exc:
        raise ClusterCommandError(f"kubectl 不存在：{exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ClusterCommandError(f"kubectl 逾時（{timeout_s}s）：{' '.join(argv)}") from exc
    if proc.returncode != 0:
        raise ClusterCommandError(
            f"kubectl 結束碼 {proc.returncode}：{(proc.stderr or '').strip()[:500]}"
        )
    return proc.stdout or ""


def sync_nodes(db: Session, runner: Callable[..., str] | None = None) -> dict:
    """一輪 cluster→DB 同步；回傳 summary（不丟例外，错误記在 errors）。

    - nodes 清單取得失敗 → 完全不动 DB，直接回 errors（避免把整表誤標
      removed）。
    - top／pods 失败 → 只影響 usage／pod_count（保留旧值）。
    - DB 内不在集群清單的节点 → status=removed（保留列給歷史查詢）。
    """
    runner = runner or _default_runner
    summary: dict = {
        "created": 0,
        "updated": 0,
        "removed": 0,
        "usage_available": False,
        "pod_counts_available": False,
        "requests_available": False,
        "node_count": 0,
        "errors": [],
    }

    # 1) 节点清單（必要；失败则本輪跳過、不动 DB）
    try:
        nodes_doc = json.loads(runner(["kubectl", "get", "nodes", "-o", "json"]))
    except (ClusterCommandError, json.JSONDecodeError, ValueError) as exc:
        summary["errors"].append(f"get nodes: {exc}")
        logger.error("node sync：kubectl get nodes 失敗，本輪跳過：%s", exc)
        return summary

    # 2) 實際用量（best effort；metrics.k8s.io 無權限時 graceful degrade）
    usage: dict[str, tuple[int, int]] = {}
    try:
        top_doc = json.loads(runner(["kubectl", "get", "--raw",
                                     "/apis/metrics.k8s.io/v1beta1/nodes"]))
        for item in top_doc.get("items", []):
            name = (item.get("metadata") or {}).get("name")
            u = item.get("usage") or {}
            if name:
                usage[name] = (
                    parse_cpu_millicores(u.get("cpu")),
                    parse_memory_mb(u.get("memory")),
                )
        summary["usage_available"] = True
    except (ClusterCommandError, json.JSONDecodeError, ValueError) as exc:
        summary["errors"].append(f"top nodes: {exc}")
        logger.warning("node sync：kubectl top nodes 失败（metrics.k8s.io？），用量保留旧值：%s", exc)

    # 3) per-node pod_count＋requests 加總（best effort；WORKPKG-W3／UA10-B1）
    #    WORKPKG-QJ1：pod 計數再分流——namespace 開頭 ``t-``（租戶 ns 命名
    #    ``t-<username>``）計用戶 pod，其余計系統 pod；user＋system＝pod_count。
    pod_counts: dict[str, int] = {}
    pod_counts_user: dict[str, int] = {}
    pod_counts_system: dict[str, int] = {}
    pod_requests: dict[str, tuple[int, int]] = {}
    try:
        pods_doc = json.loads(runner(["kubectl", "get", "pods", "-A", "-o", "json"]))
        for item in pods_doc.get("items", []):
            phase = (item.get("status") or {}).get("phase")
            if phase in ("Succeeded", "Failed"):
                continue
            node_name = (item.get("spec") or {}).get("nodeName")
            if node_name:
                namespace = (item.get("metadata") or {}).get("namespace") or ""
                pod_counts[node_name] = pod_counts.get(node_name, 0) + 1
                if namespace.startswith("t-"):
                    pod_counts_user[node_name] = pod_counts_user.get(node_name, 0) + 1
                else:
                    pod_counts_system[node_name] = pod_counts_system.get(node_name, 0) + 1
                cpu_req, mem_req = _pod_requests(item)
                prev_cpu, prev_mem = pod_requests.get(node_name, (0, 0))
                pod_requests[node_name] = (prev_cpu + cpu_req, prev_mem + mem_req)
        summary["pod_counts_available"] = True
        summary["requests_available"] = True
    except (ClusterCommandError, json.JSONDecodeError, ValueError) as exc:
        summary["errors"].append(f"get pods: {exc}")
        logger.warning("node sync：kubectl get pods 失敗，pod_count 保留旧值：%s", exc)

    # 4) upsert（natural key：Node.name，unique index）
    seen: set[str] = set()
    for item in nodes_doc.get("items", []):
        meta = item.get("metadata") or {}
        name = meta.get("name")
        if not name:
            continue
        seen.add(name)
        labels = meta.get("labels") or {}
        instance_type = (
            labels.get("node.kubernetes.io/instance-type")
            or labels.get("beta.kubernetes.io/instance-type")
            or ""
        )
        zone = (
            labels.get("topology.kubernetes.io/zone")
            or labels.get("failure-domain.beta.kubernetes.io/zone")
        )
        kvm = labels.get("node-restriction.kubernetes.io/kvm") == "true" or labels.get(
            "katacontainers.io/kata-runtime"
        ) == "true"
        capacity = (item.get("status") or {}).get("capacity") or {}
        cpu_cap = parse_cpu_millicores(capacity.get("cpu"))
        mem_cap = parse_memory_mb(capacity.get("memory"))
        unschedulable = bool((item.get("spec") or {}).get("unschedulable"))

        node = db.query(Node).filter(Node.name == name).one_or_none()
        if node is None:
            node = Node(
                name=name,
                instance_type=instance_type,
                zone=zone,
                cpu_capacity_millicores=cpu_cap,
                memory_capacity_mb=mem_cap,
                kvm=kvm,
                status="cordoned" if unschedulable else "active",
            )
            db.add(node)
            summary["created"] += 1
        else:
            summary["updated"] += 1
            node.instance_type = instance_type or node.instance_type
            node.kvm = kvm
            if zone:
                node.zone = zone
            if cpu_cap:
                node.cpu_capacity_millicores = cpu_cap
            if mem_cap:
                node.memory_capacity_mb = mem_cap
            # status 反映：draining 是 operator 动作（drain 端點），不覆盖；
            # removed 的节点重新出現 → 恢复 active／cordoned。
            if node.status in ("active", "cordoned", "removed"):
                node.status = "cordoned" if unschedulable else "active"

        if summary["usage_available"] and name in usage:
            node.cpu_used_millicores, node.memory_used_mb = usage[name]
        if summary["pod_counts_available"]:
            node.pod_count = pod_counts.get(name, 0)
            # WORKPKG-QJ1：用戶／系統分流同步寫入（pods 失敗保留旧值，同上）
            node.pod_count_user = pod_counts_user.get(name, 0)
            node.pod_count_system = pod_counts_system.get(name, 0)
        if summary["requests_available"]:
            # WORKPKG-W3（UA10-B1）：pods 成功時照樣更新 requests 加總
            # （集群無带 requests 的 pod → 0，如實反映）
            node.cpu_requested_millicores, node.memory_requested_mb = pod_requests.get(
                name, (0, 0)
            )

    # 5) 集群看不到的節點 → removed（nodes 清單已取得，此步安全）
    for node in db.query(Node).filter(Node.status != "removed").all():
        if node.name not in seen:
            node.status = "removed"
            summary["removed"] += 1

    db.commit()
    summary["node_count"] = db.query(Node).filter(Node.status != "removed").count()
    logger.info(
        "node sync 完成：created=%s updated=%s removed=%s nodes=%s usage=%s pods=%s errors=%s",
        summary["created"], summary["updated"], summary["removed"],
        summary["node_count"], summary["usage_available"],
        summary["pod_counts_available"], summary["errors"],
    )
    return summary


def list_node_pods(db: Session, node_name: str, runner: Callable[..., str] | None = None) -> list[dict]:
    """WORKPKG-W3（UA10-B2）：單節點 pod 明細（即時查集群、不落 DB）。

    ``kubectl get pods -A --field-selector=spec.nodeName=<name> -o json``，
    每筆含 name／namespace／phase（如實，含 Succeeded／Failed）與容器
    requests 加總；租戶著色解析：

    - ``app_id``＝pod label ``hwyuan.uk/app-id``（部署時写入，見
      ``k8s_app_ops.py``／``direct_deploy.py``；Job pod 刻意不帶此 label）。
    - ``tenant_id`` 先以 app_id join ``apps`` 表（App.tenant_id）、再以
      namespace join ``tenants`` 表（租戶 ns 命名 ``t-<username>``）解析；
      無属性时為 None（平台／系統 pod 如實為 null，不猜測）。

    集群指令失敗抛 ``ClusterCommandError``（router 轉 502，如實回報）。
    """
    runner = runner or _default_runner
    pods_doc = json.loads(
        runner(
            [
                "kubectl", "get", "pods", "-A",
                f"--field-selector=spec.nodeName={node_name}",
                "-o", "json",
            ]
        )
    )
    # 租戶解析映射（一次撈全，避免逐 pod 查詢）
    apps_by_id = {a.id: a for a in db.query(App).all()}
    tenants_by_ns = {t.namespace: t for t in db.query(Tenant).all()}

    rows: list[dict] = []
    for item in pods_doc.get("items", []):
        meta = item.get("metadata") or {}
        name = meta.get("name") or ""
        namespace = meta.get("namespace") or ""
        labels = meta.get("labels") or {}
        app_id = labels.get(APP_ID_LABEL) or None
        tenant_id = None
        tenant_name = None
        app_name = None
        app = apps_by_id.get(app_id) if app_id else None
        if app is not None:
            tenant_id = app.tenant_id
            app_name = app.name
        tenant = tenants_by_ns.get(namespace)
        if tenant is not None:
            tenant_id = tenant_id or tenant.id
            tenant_name = tenant.username
        phase = (item.get("status") or {}).get("phase") or ""
        cpu_req, mem_req = _pod_requests(item)
        rows.append(
            {
                "name": name,
                "namespace": namespace,
                "phase": phase,
                "cpu_millicores": cpu_req,
                "memory_mb": mem_req,
                "app_id": app_id,
                "tenant_id": tenant_id,
                "tenant_name": tenant_name,
                "app_name": app_name,
            }
        )
    rows.sort(key=lambda r: (r["namespace"], r["name"]))
    return rows