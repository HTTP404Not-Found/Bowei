"""應用層真集群操作（工作包 V4）：pod 重啟與一次性 Job。

背景（SW／MK／MJ 發現）：``POST /v1/apps/{id}:restart`` 原本只累計重啟
計數＋best-effort Argo apply（memory backend，不會真重啟 workload）；
``POST /v1/apps/{id}:run-job`` 只寫一筆 ``JobRun(queued)``、沒有人執行。
本模組把兩個端點接成真操作：

- ``KubectlAppOps``：以 ``kubectl`` 子程序對真集群操作（runner 可注入，
  預設 subprocess；指令以 argv list 組裝、不经 shell；不寫入任何
  kubeconfig／憑据，認證由 kubectl 環境 KUBECONFIG／IRSA／in-cluster
  ServiceAccount 提供——與 ``cluster_executor.py``／``argocd_kubectl.py``
  同一模式）。
- ``MockAppOps``：確定性 mock（記錄呼叫、不动集群、``implements_real_ops
  = False``），測試與本機 demo 預設使用；router 據此保持骨架行為。
- Factory ``get_app_ops()``：環境變數 ``K8S_APP_OPS_BACKEND``＝``kubectl``
  時回傳真集群 executor，否則（預設）回傳 mock；router 協定不變。

restart 語意（V4 task 2）：

1. 在 tenant namespace 找應用的 Deployment（label ``hwyuan.uk/app-id``
   ＝ app.id，或名称 ``== app.name``）；
2. 記錄目前 pod UID → ``kubectl rollout restart deployment/<name>`` →
   ``kubectl rollout status --timeout=Ns`` 等待完成 → 記錄新 pod UID；
   UID 沒換代表沒有真重建 → ``AppOpsError``（router 映射 502）。
3. 無 Deployment 時退化為「刪除 controller 管理的 pod」（檢查
   ``ownerReferences``，由 ReplicaSet／StatefulSet 重建）並輪詢等待新
   UID；裸 pod（無 owner）拒絕操作，避免誤刪不會回來的 pod。

run-job 語意（V4 task 3）：

1. 組 ``batch/v1`` Job manifest（``image``＝app.image、``command`` 可覆寫、
   ``backoffLimit=0``、``ttlSecondsAfterFinished=3600``）→ ``kubectl apply -f -``；
2. 輪詢 ``kubectl get job -o json`` 至終態（succeeded／failed）或逾時；
   Job 的 pod template **不带** ``hwyuan.uk/app-id`` label，避免 job pod
   被 ``k8s_exec_real.select_pod`` 誤選為 terminal／attach 目標。

所需 RBAC（``deploy/lab-override/rbac.yaml``，工作包 V4 補上）：
``apps/deployments`` get/list/watch/patch/update（rollout restart／status）、
``batch/jobs`` create/get/list（apply／get job）。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from typing import Callable, Optional, Protocol

from app.models import App
from app.services.k8s_exec import INSTANCE_LABEL, instance_label_value

# ---------------------------------------------------------------------------
# 常數與例外
# ---------------------------------------------------------------------------

#: 子程序預設逾時（秒）。
COMMAND_TIMEOUT_S = 150

#: ``kubectl rollout status`` 等待重啟完成的上限（秒），可由環境變數覆寫。
DEFAULT_RESTART_TIMEOUT_S = 90

#: ``kubectl get job`` 輪詢間隔（秒）。
JOB_POLL_INTERVAL_S = 3.0

#: run-job 等待 Job 終態的預設上限（秒）。
DEFAULT_JOB_WAIT_TIMEOUT_S = 90

#: Job 建立後保留時間（秒），到期由 kubelet／GC 清理。
JOB_TTL_SECONDS_AFTER_FINISHED = 3600

#: pod 比對 label 約定（與 ``k8s_exec_real``／設計文件 §4 一致）。
APP_ID_LABEL = "hwyuan.uk/app-id"


class AppOpsError(RuntimeError):
    """集群操作失敗（kubectl 非零結束、找不到 workload、UID 未換等）。

    Router 映射為 502（detail 含原因）；:run-job 建立失敗時另把
    ``JobRun`` 標記 ``failed`` 後再擲出。
    """


class PodNotFoundError(AppOpsError):
    """DB1：請求的 pod 不存在或不屬於此應用（router 映射為 404）。"""


class RestartTimeoutError(AppOpsError):
    """QF1：重啟已觸發成功、但等待逾時未完成（例如 pod Pending 等節點資源）。

    這不是失敗：rollout 已觸發，pod 稍後可能自行就緒。router／背景 worker
    應以此回報「重啟中／pending」（``app.restart_pending``），而非記
    「重啟失敗」（``app.restart_failed``）＋raw kubectl error。
    """


def restart_timeout_s() -> int:
    """重啟等待上限：環境變數 ``K8S_RESTART_TIMEOUT_S`` 可覆寫。"""
    raw = os.environ.get("K8S_RESTART_TIMEOUT_S", "")
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_RESTART_TIMEOUT_S
    return value if value > 0 else DEFAULT_RESTART_TIMEOUT_S


# ---------------------------------------------------------------------------
# 指令組裝（純函數、可單獨測試、逐字斷言）
# ---------------------------------------------------------------------------


def _kubectl_bin(kubectl_bin: str = "kubectl") -> str:
    return kubectl_bin


def build_get_deployments_command(namespace: str, kubectl_bin: str = "kubectl") -> list[str]:
    return [kubectl_bin, "get", "deployments", "-n", namespace, "-o", "json"]


def build_get_pods_command(namespace: str, kubectl_bin: str = "kubectl") -> list[str]:
    return [kubectl_bin, "get", "pods", "-n", namespace, "-o", "json"]


def build_rollout_restart_command(deployment: str, namespace: str, kubectl_bin: str = "kubectl") -> list[str]:
    return [kubectl_bin, "rollout", "restart", f"deployment/{deployment}", "-n", namespace]


def build_rollout_status_command(
    deployment: str, namespace: str, timeout_s: int, kubectl_bin: str = "kubectl"
) -> list[str]:
    return [
        kubectl_bin,
        "rollout",
        "status",
        f"deployment/{deployment}",
        "-n",
        namespace,
        f"--timeout={timeout_s}s",
    ]


def build_delete_pod_command(pod: str, namespace: str, kubectl_bin: str = "kubectl") -> list[str]:
    return [kubectl_bin, "delete", "pod", pod, "-n", namespace, "--wait=false"]


def build_force_delete_app_pods_command(
    pod_names: list[str], namespace: str, kubectl_bin: str = "kubectl"
) -> list[str]:
    """PO1：强制清除应用的全部 pod（用户删 app 时的收尾清理）。

    ``kubectl delete pod <names…> --force --grace-period=0 --wait=false``：
    ``--force``＋``--grace-period=0`` 直接自 API 移除 pod 物件（不等待
    kubelet 确认），可清掉卡 ``Terminating``（foregroundDeletion finalizer
    滞留）的残留 pod；``--wait=false`` 秒级返回。
    """
    return [
        kubectl_bin,
        "delete",
        "pod",
        *pod_names,
        "-n",
        namespace,
        "--force",
        "--grace-period=0",
        "--wait=false",
    ]


def build_apply_job_command(namespace: str, kubectl_bin: str = "kubectl") -> list[str]:
    return [kubectl_bin, "apply", "-f", "-", "-n", namespace]


def build_get_job_command(job: str, namespace: str, kubectl_bin: str = "kubectl") -> list[str]:
    return [kubectl_bin, "get", "job", job, "-n", namespace, "-o", "json"]


def job_pull_secret_name() -> Optional[str]:
    """Job pod 的 imagePullSecrets 名稱（env ``K8S_JOB_PULL_SECRET``；未設回 None）。

    lab 集群的 tenant namespace 放 ``ecr-pull`` secret；私有 ECR 映像若节点
    無憑据（且無快取）會拉不下來，:run-job 的 Job 需要带 secrets 才穩。
    """
    value = os.environ.get("K8S_JOB_PULL_SECRET", "").strip()
    return value or None


def build_job_manifest(
    name: str,
    namespace: str,
    image: str,
    command: Optional[list[str]] = None,
    app_id: Optional[str] = None,
) -> dict:
    """Job manifest（dict，送給 ``kubectl apply -f -`` 的 stdin）。

    - ``backoffLimit=0``：失敗即終態，便於 :run-job 同步等待結果。
    - Job metadata 带 ``hwyuan.uk/app-id`` label（便於列舉／清理）；
      **pod template 不帶**，避免 job pod 被 terminal／attach 誤選。
    - ``K8S_JOB_PULL_SECRET`` 设了才加 imagePullSecrets（預設不加，保持通用）。
    """
    container: dict = {"name": "job", "image": image}
    if command:
        container["command"] = command
    metadata: dict = {
        "name": name,
        "namespace": namespace,
        "labels": {"hwyuan.uk/managed-by": "portal-run-job"},
    }
    if app_id:
        metadata["labels"][APP_ID_LABEL] = app_id
    pod_spec: dict = {"containers": [container], "restartPolicy": "Never"}
    pull_secret = job_pull_secret_name()
    if pull_secret:
        pod_spec["imagePullSecrets"] = [{"name": pull_secret}]
    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": metadata,
        "spec": {
            "backoffLimit": 0,
            "ttlSecondsAfterFinished": JOB_TTL_SECONDS_AFTER_FINISHED,
            "template": {
                "metadata": {"labels": {"hwyuan.uk/job-name": name}},
                "spec": pod_spec,
            },
        },
    }


# ---------------------------------------------------------------------------
# JSON 解析（純函數）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PodRef:
    """pod 摘要（restart 前後比對 UID 用）。"""

    name: str
    uid: str
    phase: str = ""
    owned: bool = False

    def as_dict(self) -> dict:
        return {"name": self.name, "uid": self.uid, "phase": self.phase, "owned": self.owned}


def parse_pods(payload: dict) -> list[dict]:
    """``kubectl get pods -o json`` → 原始 pod 列表。"""
    return list(payload.get("items") or [])


def filter_app_pods(pods: list[dict], app: App) -> list[dict]:
    """從 namespace 內全部 pod 筛出應用的 pod（與 ``select_pod`` 同規則）。

    先 label ``hwyuan.uk/app-id == app.id``，再 fallback ``name == app.name``，
    最後工作包 BR1 fallback ArgoCD／Helm instance label
    （``app.kubernetes.io/instance == <tenant.username>--<app.name>``）；
    restart 語意下**不限 phase**（Pending／CrashLoop 的 pod 也要能重啟）。
    """
    by_label = [
        pod
        for pod in pods
        if (pod.get("metadata", {}).get("labels") or {}).get(APP_ID_LABEL) == app.id
    ]
    if by_label:
        return by_label
    by_name = [pod for pod in pods if pod.get("metadata", {}).get("name") == app.name]
    if by_name:
        return by_name
    # 工作包 BR1：ArgoCD／Helm 部署 fallback——instance label。
    instance = instance_label_value(app)
    if instance:
        return [
            pod
            for pod in pods
            if (pod.get("metadata", {}).get("labels") or {}).get(INSTANCE_LABEL)
            == instance
        ]
    return []


def pod_diagnostics(pods: list[dict], app: App) -> list[dict]:
    """WORKPKG-CW1：應用的 pod → 可讀診斷摘要（``app.deploy_stalled`` audit 用）。

    每 pod 抽：phase、node、restarts、容器 waiting reason／message（如
    CrashLoopBackOff、ContainerCreating）、最近 terminated 的 exitCode／reason
    （如 exit 0——常駐映像無 TTY 立刻結束的典型訊號）、PodScheduled=False 的
    排程訊息（如 FailedScheduling "0/6 nodes are available: …"）。best-effort：
    欄位缺失就跳过，不擲例外。
    """
    out: list[dict] = []
    for pod in filter_app_pods(pods, app):
        status = pod.get("status") or {}
        entry: dict = {
            "name": (pod.get("metadata") or {}).get("name", ""),
            "phase": status.get("phase", ""),
            "node": (pod.get("spec") or {}).get("nodeName") or None,
        }
        for cond in status.get("conditions") or []:
            if cond.get("type") == "PodScheduled" and cond.get("status") != "True":
                entry["schedulable"] = False
                entry["schedule_reason"] = cond.get("reason") or ""
                entry["schedule_message"] = (cond.get("message") or "")[:300]
        for cs in status.get("containerStatuses") or []:
            state = cs.get("state") or {}
            waiting = state.get("waiting") or {}
            # 当前 terminated（容器已結束）优先；否则取 lastState.terminated
            # （CrashLoop 场景：exit 0 等结束码记在 lastState）。
            terminated = state.get("terminated") or {}
            if not terminated:
                terminated = (cs.get("lastState") or {}).get("terminated") or {}
            if waiting.get("reason"):
                entry.setdefault("waiting_reason", waiting["reason"])
                entry.setdefault("waiting_message", (waiting.get("message") or "")[:200])
            if terminated:
                entry.setdefault("last_exit_code", terminated.get("exitCode"))
                entry.setdefault("last_exit_reason", terminated.get("reason") or "")
            if cs.get("restartCount"):
                entry.setdefault("restarts", cs["restartCount"])
        out.append(entry)
    return out


def pod_refs(pods: list[dict]) -> list[PodRef]:
    """pod 列表 → PodRef 摘要（含 owner 與 phase）。"""
    refs: list[PodRef] = []
    for pod in pods:
        metadata = pod.get("metadata", {})
        refs.append(
            PodRef(
                name=metadata.get("name", ""),
                uid=metadata.get("uid", ""),
                phase=(pod.get("status", {}) or {}).get("phase", ""),
                owned=bool(metadata.get("ownerReferences")),
            )
        )
    return refs


def find_deployment(payload: dict, app: App) -> Optional[dict]:
    """從 ``kubectl get deployments -o json`` 找應用的 Deployment。

    規則同 pod 選取：label ``hwyuan.uk/app-id == app.id`` 優先，再
    ``metadata.name == app.name``，最後工作包 BR1 fallback ArgoCD／Helm
    instance label（``app.kubernetes.io/instance ==
    <tenant.username>--<app.name>``）；取第一筆（確定性：依出現順序）。
    """
    items = list(payload.get("items") or [])
    for dep in items:
        labels = (dep.get("metadata", {}) or {}).get("labels") or {}
        if labels.get(APP_ID_LABEL) == app.id:
            return dep
    for dep in items:
        if (dep.get("metadata", {}) or {}).get("name") == app.name:
            return dep
    # 工作包 BR1：ArgoCD／Helm 部署 fallback——instance label。
    instance = instance_label_value(app)
    if instance:
        for dep in items:
            labels = (dep.get("metadata", {}) or {}).get("labels") or {}
            if labels.get(INSTANCE_LABEL) == instance:
                return dep
    return None


def deployment_name(dep: dict) -> str:
    return (dep.get("metadata", {}) or {}).get("name", "")


def job_phase(job: dict) -> str:
    """``kubectl get job -o json`` → ``succeeded``／``failed``／``running``／``pending``。

    以 conditions 為主（backoffLimit=0 時 Failed condition 即終態）；
    其劣用 ``status.succeeded``／``failed``／``active`` 計數。
    """
    status = job.get("status", {}) or {}
    for condition in status.get("conditions") or []:
        if condition.get("status") != "True":
            continue
        ctype = condition.get("type")
        if ctype in ("Complete", "SuccessCriteriaMet"):
            # SuccessCriteriaMet：job 控制器達標即設（實測 k8s 1.37 快速完成的
            # job 只有此 condition、無 Complete）；backoffLimit=0 下即成功終態。
            return "succeeded"
        if ctype == "Failed":
            return "failed"
    if int(status.get("succeeded") or 0) >= 1:
        return "succeeded"
    if int(status.get("failed") or 0) >= 1:
        return "failed"
    # 快速完成時計數可能還在 uncountedTerminatedPods（pod 終態未彙入計數欄）
    uncounted = status.get("uncountedTerminatedPods") or {}
    if uncounted.get("succeeded"):
        return "succeeded"
    if int(status.get("active") or 0) >= 1:
        return "running"
    return "pending"


def job_summary(job: dict) -> dict:
    """Job 狀態摘要（寫入 JobRun.detail.result）。"""
    status = job.get("status", {}) or {}
    message = ""
    for condition in status.get("conditions") or []:
        if condition.get("message"):
            message = str(condition["message"])[:300]
            break
    uncounted = status.get("uncountedTerminatedPods") or {}
    return {
        "phase": job_phase(job),
        "active": int(status.get("active") or 0),
        "succeeded": int(status.get("succeeded") or 0) + len(uncounted.get("succeeded") or []),
        "failed": int(status.get("failed") or 0) + len(uncounted.get("failed") or []),
        "message": message,
    }


# ---------------------------------------------------------------------------
# 子程序 runner
# ---------------------------------------------------------------------------


def _subprocess_runner(
    argv: list[str], timeout_s: int = COMMAND_TIMEOUT_S, input_text: Optional[str] = None
) -> dict:
    """預設執行器：subprocess.run（argv list，不经 shell；stdin 可餵 manifest）。

    回傳 ``{"rc": int, "stdout": str, "stderr": str}``；非零 rc **不**擲例外
    （呼叫端依指令語意決定：``get job`` 的 NotFound 屬正常、apply 失敗屬
    AppOpsError）。FileNotFoundError／逾時才擲 ``AppOpsError``。
    """
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            input=input_text,
        )
    except FileNotFoundError as exc:
        raise AppOpsError(f"kubectl 不存在：{exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise AppOpsError(f"kubectl 逾時（{timeout_s}s）：{' '.join(argv)}") from exc
    return {
        "rc": proc.returncode,
        "stdout": proc.stdout or "",
        "stderr": proc.stderr or "",
    }


# ---------------------------------------------------------------------------
# Executor 介面與實作
# ---------------------------------------------------------------------------


class AppOps(Protocol):
    """應用層集群操作介面（結構性型別；MockAppOps／KubectlAppOps 皆實作）。"""

    implements_real_ops: bool

    def restart(self, app: App, namespace: str, timeout_s: int = ..., sleep: Callable = ...) -> dict: ...
    def trigger_restart(self, app: App, namespace: str) -> dict: ...

    def await_restart(self, app: App, namespace: str, trigger: dict, timeout_s: int = ..., sleep: Callable = ...) -> dict: ...

    def deployment_ready(self, app: App, namespace: str) -> Optional[int]: ...

    def app_pod_diagnostics(self, app: App, namespace: str) -> list[dict]: ...

    def delete_pod(self, app: App, namespace: str, pod_name: str) -> dict: ...

    def force_delete_app_pods(self, app: App, namespace: str) -> dict: ...

    def app_workload_failure_reason(self, app: App, namespace: str) -> Optional[str]: ...

    def create_job(self, app: App, namespace: str, job_name: str, image: str, command: Optional[list[str]] = None) -> dict: ...

    def get_job(self, namespace: str, job_name: str) -> Optional[dict]: ...


@dataclass
class MockAppOps:
    """確定性 mock：記錄呼叫、不动集群（測試與本機 demo 預設）。

    ``implements_real_ops = False``：router 據此跳过集群操作、保持骨架
    行為（:restart 只計數、:run-job 只寫 queued）。
    """

    implements_real_ops = False
    calls: list = field(default_factory=list)

    def restart(self, app: App, namespace: str, timeout_s: int = DEFAULT_RESTART_TIMEOUT_S, sleep: Callable = time.sleep) -> dict:
        self.calls.append(("restart", app.id, namespace, timeout_s))
        return {"method": "mock", "deployment": None, "pods_before": [], "pods_after": [], "mock": True}

    def create_job(self, app: App, namespace: str, job_name: str, image: str, command: Optional[list[str]] = None) -> dict:
        self.calls.append(("create_job", app.id, namespace, job_name, image, command))
        return {"created": job_name, "mock": True}

    def get_job(self, namespace: str, job_name: str) -> Optional[dict]:
        self.calls.append(("get_job", namespace, job_name))
        return None

    def app_pod_diagnostics(self, app: App, namespace: str) -> list[dict]:
        """mock：無集群可查，回空 list（deploy_stalled audit 仍帶 ArgoCD 狀態）。"""
        self.calls.append(("app_pod_diagnostics", app.id, namespace))
        return []

    def delete_pod(self, app: App, namespace: str, pod_name: str) -> dict:
        """mock：記錄呼叫、回骨架結果（不動集群）。"""
        self.calls.append(("delete_pod", app.id, namespace, pod_name))
        return {"deleted": pod_name, "namespace": namespace, "mock": True}

    def force_delete_app_pods(self, app: App, namespace: str) -> dict:
        """PO1 mock：記錄呼叫、回空清單（骨架後端無集群可清）。"""
        self.calls.append(("force_delete_app_pods", app.id, namespace))
        return {"deleted": [], "namespace": namespace, "mock": True}

    def app_workload_failure_reason(self, app: App, namespace: str) -> Optional[str]:
        """mock：無集群可查 ReplicaFailure，回 None（DD1：原因只能來自 live 集群）。"""
        self.calls.append(("app_workload_failure_reason", app.id, namespace))
        return None


class KubectlAppOps:
    """经 kubectl 子程序對真集群做 pod 重啟與一次性 Job（工作包 V4）。

    - 指令組裝見 ``build_*`` 函式（可單獨測試、逐字斷言）。
    - ``runner(argv, timeout_s, input_text) -> {"rc","stdout","stderr"}`` 可注入；
      測試用 fake runner，不打真集群。
    - ``sleep`` 可注入（等待輪詢用），測試不必真等。
    """

    implements_real_ops = True

    def __init__(
        self,
        runner: Optional[Callable] = None,
        kubectl_bin: str = "kubectl",
        sleep: Callable[[float], None] = time.sleep,
        poll_interval_s: float = JOB_POLL_INTERVAL_S,
    ) -> None:
        self._runner = runner or _subprocess_runner
        self._kubectl_bin = kubectl_bin
        self._sleep = sleep
        self._poll_interval_s = poll_interval_s

    # -- 内部 helper -------------------------------------------------------

    def _run(self, argv: list[str], timeout_s: int = COMMAND_TIMEOUT_S, input_text: Optional[str] = None) -> dict:
        result = self._runner(argv, timeout_s=timeout_s, input_text=input_text)
        if result.get("rc", 0) != 0:
            stderr = (result.get("stderr") or "").strip()[:500]
            raise AppOpsError(f"kubectl 結束碼 {result.get('rc')}：{stderr or ' '.join(argv)}")
        return result

    def _get_json(self, argv: list[str], timeout_s: int = COMMAND_TIMEOUT_S) -> dict:
        result = self._run(argv, timeout_s=timeout_s)
        try:
            return json.loads(result.get("stdout") or "{}")
        except json.JSONDecodeError as exc:
            raise AppOpsError(f"kubectl 輸出非 JSON：{exc}") from exc

    # -- restart -----------------------------------------------------------

    def trigger_restart(self, app: App, namespace: str) -> dict:
        """CH1：只「觸發」重啟、不同步等 completion（秒級返回）。

        舊版 restart() 同步等 rollout status（最長 90s）＋sync，超過前端 15s
        request timeout → 使用者永遠看到「請求逾時」但後端其實已觸發重啟。
        端點改為：trigger_restart 同步觸發 → 202 快速返回 → 背景 worker 跑
        await_restart 等 completion＋驗證 UID，結果寫 audit＋SSE 事件。

        回傳 evidence（含 pending=True）；找不到 workload／裸 pod → AppOpsError
        （端點 502、**不动資料庫**）。
        """
        dep = find_deployment(
            self._get_json(build_get_deployments_command(namespace, self._kubectl_bin)), app
        )
        if dep is not None:
            name = deployment_name(dep)
            pods_before = pod_refs(
                filter_app_pods(
                    parse_pods(self._get_json(build_get_pods_command(namespace, self._kubectl_bin))),
                    app,
                )
            )
            self._run(build_rollout_restart_command(name, namespace, self._kubectl_bin))
            return {
                "method": "rollout-restart",
                "deployment": name,
                "pods_before": [ref.as_dict() for ref in pods_before],
                "pods_after": [],
                "pending": True,
            }

        # 無 Deployment：退化為刪除受 controller 管理的 pod（自動重建）。
        pods = filter_app_pods(
            parse_pods(self._get_json(build_get_pods_command(namespace, self._kubectl_bin))), app
        )
        refs = pod_refs(pods)
        if not refs:
            raise AppOpsError("namespace 內找不到此應用的 Deployment 或 pod，無法重啟")
        owned = [ref for ref in refs if ref.owned]
        if not owned:
            raise AppOpsError("應用的 pod 没有 controller（裸 pod），拒绝刪除以免不會重建")
        for ref in owned:
            self._run(build_delete_pod_command(ref.name, namespace, self._kubectl_bin))
        return {
            "method": "delete-pod",
            "deployment": None,
            "pods_before": [ref.as_dict() for ref in refs],
            "pods_after": [],
            "pending": True,
        }

    def await_restart(
        self,
        app: App,
        namespace: str,
        trigger: dict,
        timeout_s: int = DEFAULT_RESTART_TIMEOUT_S,
        sleep: Optional[Callable[[float], None]] = None,
    ) -> dict:
        """等待 trigger_restart 觸發的重啟完成，並驗證 pod 真的重建（UID 換新）。

        QF1：等待逾時（rollout status timeout／pod 重建逾時）→ ``RestartTimeoutError``
        ——重啟已觸發、pod 可能还在等節點資源，背景 worker 應回報
        ``app.restart_pending``（重啟中），而非「重啟失敗」。
        其他失敗（UID 没換、无 Running pod 等）→ ``AppOpsError``（worker 記
        app.restart_failed）。供 restart()（同步相容路徑）與 CH1 背景 worker 共用。
        """
        sleeper = sleep or self._sleep
        method = trigger.get("method")
        pods_before = trigger.get("pods_before") or []
        before_uids = {ref.get("uid") for ref in pods_before if ref.get("uid")}

        if method == "rollout-restart":
            name = trigger["deployment"]
            try:
                self._run(
                    build_rollout_status_command(name, namespace, timeout_s, self._kubectl_bin),
                    timeout_s=timeout_s + 30,
                )
            except AppOpsError as exc:
                msg = str(exc)
                if "timed out waiting for the condition" in msg or "kubectl 逾時" in msg:
                    # QF1：rollout status 逾時≠重啟失敗——pod 可能係 Pending 等節點
                    # 資源，稍後會自行就緒。報 pending，worker 寫 app.restart_pending。
                    raise RestartTimeoutError(
                        f"重啟等待逾時（{timeout_s}s）：pod 尚未就緒（可能等待節點資源，稍後會自動完成）"
                    ) from exc
                raise
            refs_after = pod_refs(
                filter_app_pods(
                    parse_pods(self._get_json(build_get_pods_command(namespace, self._kubectl_bin))),
                    app,
                )
            )
            running_after = [ref for ref in refs_after if ref.phase == "Running"]
            if not running_after:
                raise AppOpsError(f"rollout restart 後沒有 Running pod（deployment {name}）")
            after_uids = {ref.uid for ref in running_after}
            if before_uids and after_uids <= before_uids:
                raise AppOpsError(
                    f"rollout restart 後 pod UID 没換（deployment {name}），未真重建"
                )
            # rollout status 成功後舊 pod 可能仍在 terminationGracePeriod 列 Running；
            # 排除舊 UID，只顯示新 pod 當證據。
            fresh = [ref for ref in refs_after if ref.uid not in before_uids]
            return {
                "method": "rollout-restart",
                "deployment": name,
                "pods_before": pods_before,
                "pods_after": [ref.as_dict() for ref in (fresh or refs_after)],
            }

        # delete-pod 路径：輪詢等新 UID 的 Running pod。
        deadline = time.monotonic() + timeout_s
        while True:
            refs_after = pod_refs(
                filter_app_pods(
                    parse_pods(self._get_json(build_get_pods_command(namespace, self._kubectl_bin))),
                    app,
                )
            )
            fresh = [
                ref for ref in refs_after
                if ref.phase == "Running" and ref.uid not in before_uids
            ]
            if fresh:
                return {
                    "method": "delete-pod",
                    "deployment": None,
                    "pods_before": pods_before,
                    "pods_after": [ref.as_dict() for ref in refs_after],
                }
            if time.monotonic() >= deadline:
                break
            sleeper(self._poll_interval_s)
        raise RestartTimeoutError(
            f"重啟等待逾時（{timeout_s}s）：pod 重建未完成（可能仍在等待節點資源）"
        )

    def restart(
        self,
        app: App,
        namespace: str,
        timeout_s: int = DEFAULT_RESTART_TIMEOUT_S,
        sleep: Optional[Callable[[float], None]] = None,
    ) -> dict:
        """同步重啟（trigger＋await 合体；保留給 ops 層測試／向後相容）。

        CH1 端點路徑改走 trigger_restart（202）＋背景 await_restart。
        """
        trigger = self.trigger_restart(app, namespace)
        return self.await_restart(app, namespace, trigger, timeout_s=timeout_s, sleep=sleep)

    def deployment_ready(self, app: App, namespace: str) -> Optional[int]:
        """CH1：live 查詢此應用 Deployment 的 readyReplicas。

        None＝不存在／查詢失敗（呼叫端退回原有判定）；≥1＝集群實際有 ready 副本。
        用途：ArgoCD health 可能因 ProgressDeadlineExceeded 標 Degraded，但舊 RS
        仍在服務——不能據此把 app 標成 ERROR（狀態不正確根因之一）。
        """
        try:
            dep = find_deployment(
                self._get_json(build_get_deployments_command(namespace, self._kubectl_bin)), app
            )
        except AppOpsError:
            return None
        if dep is None:
            return None
        status = dep.get("status") or {}
        try:
            return int(status.get("readyReplicas") or 0)
        except (TypeError, ValueError):
            return None

    def app_pod_diagnostics(self, app: App, namespace: str) -> list[dict]:
        """WORKPKG-CW1：此應用 pod 的診斷摘要（deploy_stalled audit 帶實際狀態）。

        best-effort：kubectl 失敗／無 pod 回空列表，不擲例外（呼叫端為 audit
        增強，不能因診斷失敗中斷狀態回寫）。
        """
        try:
            payload = self._get_json(build_get_pods_command(namespace, self._kubectl_bin))
        except AppOpsError:
            return []
        return pod_diagnostics(parse_pods(payload), app)

    def delete_pod(self, app: App, namespace: str, pod_name: str) -> dict:
        """DB1：刪除單一 pod（使用者清腳屍）。

        Ownership 檢查：先列 namespace 內 pods，經 ``filter_app_pods``
        （app-id label → name → instance label 三段比對）筛出属于此應用的
        pod；目標不在清單內擲 ``PodNotFoundError``（router 映射 404）。
        ``build_delete_pod_command`` 已含 ``--wait=false``，秒級返回。
        Deployment 管理的 pod 刪除後由 controller 自動重建。
        """
        payload = self._get_json(build_get_pods_command(namespace, self._kubectl_bin))
        names = {
            str((p.get("metadata") or {}).get("name", ""))
            for p in filter_app_pods(parse_pods(payload), app)
        }
        if pod_name not in names:
            raise PodNotFoundError(f"pod {pod_name} 不存在或不屬於此應用，拒绝刪除")
        self._run(build_delete_pod_command(pod_name, namespace, self._kubectl_bin))
        return {"deleted": pod_name, "namespace": namespace, "mock": False}

    def force_delete_app_pods(self, app: App, namespace: str) -> dict:
        """PO1：强制清除应用的全部 pod（用户删 app 时的收尾清理）。

        先 ``kubectl get pods -o json``，经 ``filter_app_pods`` 三段匹配
        （app-id label → name → instance label）筛出属于此应用的 pod，
        再一条 ``kubectl delete pod <names…> --force --grace-period=0
        --wait=false`` 全部强删——卡 ``Terminating``（foregroundDeletion
        finalizer 滞留）的残留 pod 也会被自 API 直接移除。

        回傳 ``{"deleted": [pod 名…], "namespace": …, "mock": False}``；
        应用没有 pod 时不发 delete、回空清单。kubectl 失败擲
        ``AppOpsError``（呼叫端 best-effort，失败写 audit）。
        """
        payload = self._get_json(build_get_pods_command(namespace, self._kubectl_bin))
        names = [
            str((p.get("metadata") or {}).get("name", ""))
            for p in filter_app_pods(parse_pods(payload), app)
        ]
        names = [name for name in names if name]
        if not names:
            return {"deleted": [], "namespace": namespace, "mock": False}
        self._run(build_force_delete_app_pods_command(names, namespace, self._kubectl_bin))
        return {"deleted": names, "namespace": namespace, "mock": False}

    def app_workload_failure_reason(self, app: App, namespace: str) -> Optional[str]:
        """WORKPKG-DD1：app 完全沒有 pod 時的工作負載層失敗原因（best-effort）。

        Pod 建立被准入拒絕（實測：VAP ``tenant-image-source`` 拒 tenant 自建映像）
        時 ReplicaSet ``ReplicaFailure=True／FailedCreate``、pod 永遠不會出現——
        ``app_pod_diagnostics`` 只能回空 list，deploy_stalled audit 就只有
        ``pods: []`` 而無從查起。此處讀 Deployment 的 ``ReplicaFailure`` condition
        message（內含准入拒絕原文，如 ValidatingAdmissionPolicy … denied request）。
        查詢失敗／deployment 不存在／無此 condition 回 None。
        """
        try:
            payload = self._get_json(build_get_deployments_command(namespace, self._kubectl_bin))
        except AppOpsError:
            return None
        dep = find_deployment(payload, app)
        if dep is None:
            return None
        for cond in (dep.get("status") or {}).get("conditions") or []:
            if cond.get("type") == "ReplicaFailure" and cond.get("status") == "True":
                reason = (cond.get("reason") or "").strip() or "ReplicaFailure"
                message = (cond.get("message") or "").strip()
                return f"{reason}: {message}"[:500] if message else reason
        return None

    def create_job(
        self,
        app: App,
        namespace: str,
        job_name: str,
        image: str,
        command: Optional[list[str]] = None,
    ) -> dict:
        """建真 K8s Job（``kubectl apply -f -``）；失敗擲 ``AppOpsError``。"""
        manifest = build_job_manifest(job_name, namespace, image, command=command, app_id=app.id)
        self._run(
            build_apply_job_command(namespace, self._kubectl_bin),
            input_text=json.dumps(manifest),
        )
        return {"created": job_name, "namespace": namespace, "image": image, "command": command}

    def get_job(self, namespace: str, job_name: str) -> Optional[dict]:
        """取 Job 狀態；NotFound 回 None，其他錯誤擲 ``AppOpsError``。"""
        result = self._runner(
            build_get_job_command(job_name, namespace, self._kubectl_bin)
        )
        if result.get("rc", 0) != 0:
            stderr = (result.get("stderr") or "").strip()
            if "NotFound" in stderr or "not found" in stderr:
                return None
            raise AppOpsError(f"kubectl get job 失敗：{stderr[:500]}")
        try:
            return json.loads(result.get("stdout") or "{}")
        except json.JSONDecodeError as exc:
            raise AppOpsError(f"kubectl get job 輸出非 JSON：{exc}") from exc


def wait_for_job(
    ops: "KubectlAppOps | MockAppOps",
    namespace: str,
    job_name: str,
    timeout_s: int = DEFAULT_JOB_WAIT_TIMEOUT_S,
    poll_interval_s: float = JOB_POLL_INTERVAL_S,
    sleep: Optional[Callable[[float], None]] = None,
) -> dict:
    """輪詢 Job 至終態或逾時；回傳 ``job_summary`` 或 ``{"phase": "running", "timeout": True}``。

    ``sleep`` 可注入（測試不必真等；呼叫時才解析，monkeypatch 也生效）。
    """
    sleeper = sleep or time.sleep
    deadline = time.monotonic() + timeout_s
    while True:
        job = ops.get_job(namespace, job_name)
        if job is not None:
            summary = job_summary(job)
            if summary["phase"] in ("succeeded", "failed"):
                return summary
        else:
            summary = {"phase": "pending", "active": 0, "succeeded": 0, "failed": 0, "message": "job 尚不存在"}
        if time.monotonic() >= deadline:
            return {"phase": "running", "timeout": True, "last": summary}
        sleeper(poll_interval_s)


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

_app_ops_singleton: Optional[KubectlAppOps | MockAppOps] = None


def get_app_ops() -> KubectlAppOps | MockAppOps:
    """应用層集群操作 factory（與 ``k8s_exec.get_exec_client()`` 同模式）。

    ``K8S_APP_OPS_BACKEND=kubectl`` → ``KubectlAppOps``（真集群）；
    其他（預設）→ ``MockAppOps``（本機無叢集時保持骨架行為）。
    """
    global _app_ops_singleton
    backend = os.environ.get("K8S_APP_OPS_BACKEND", "mock").strip().lower()
    if _app_ops_singleton is not None and getattr(_app_ops_singleton, "_backend", backend) == backend:
        return _app_ops_singleton
    if backend == "kubectl":
        _app_ops_singleton = KubectlAppOps()
    else:
        _app_ops_singleton = MockAppOps()
    _app_ops_singleton._backend = backend  # type: ignore[attr-defined]
    return _app_ops_singleton