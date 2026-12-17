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

    先 label ``hwyuan.uk/app-id == app.id``，再 fallback ``name == app.name``；
    restart 語意下**不限 phase**（Pending／CrashLoop 的 pod 也要能重啟）。
    """
    by_label = [
        pod
        for pod in pods
        if (pod.get("metadata", {}).get("labels") or {}).get(APP_ID_LABEL) == app.id
    ]
    if by_label:
        return by_label
    return [pod for pod in pods if pod.get("metadata", {}).get("name") == app.name]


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
    ``metadata.name == app.name``；取第一筆（確定性：依出現順序）。
    """
    items = list(payload.get("items") or [])
    for dep in items:
        labels = (dep.get("metadata", {}) or {}).get("labels") or {}
        if labels.get(APP_ID_LABEL) == app.id:
            return dep
    for dep in items:
        if (dep.get("metadata", {}) or {}).get("name") == app.name:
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

    def restart(
        self,
        app: App,
        namespace: str,
        timeout_s: int = DEFAULT_RESTART_TIMEOUT_S,
        sleep: Optional[Callable[[float], None]] = None,
    ) -> dict:
        """真重啟應用的 workload，並験証 pod UID 換新。

        回傳 ``{"method", "deployment", "pods_before", "pods_after"}``；
        UID 没換／找不到 workload／等待逾時 → ``AppOpsError``。
        """
        sleeper = sleep or self._sleep
        dep = find_deployment(self._get_json(build_get_deployments_command(namespace, self._kubectl_bin)), app)

        if dep is not None:
            name = deployment_name(dep)
            pods_before = pod_refs(filter_app_pods(parse_pods(self._get_json(build_get_pods_command(namespace, self._kubectl_bin))), app))
            self._run(build_rollout_restart_command(name, namespace, self._kubectl_bin))
            self._run(
                build_rollout_status_command(name, namespace, timeout_s, self._kubectl_bin),
                timeout_s=timeout_s + 30,
            )
            pods_after_list = filter_app_pods(parse_pods(self._get_json(build_get_pods_command(namespace, self._kubectl_bin))), app)
            refs_after = pod_refs(pods_after_list)
            running_after = [ref for ref in refs_after if ref.phase == "Running"]
            if not running_after:
                raise AppOpsError(f"rollout restart 後沒有 Running pod（deployment {name}）")
            before_uids = {ref.uid for ref in pods_before}
            if {ref.uid for ref in running_after} <= before_uids and before_uids:
                raise AppOpsError(f"rollout restart 後 pod UID 没換（deployment {name}），未真重建")
            # pods_after 排除舊 UID 的 pod：rollout status 只保证新 RS 就緒，
            # 舊 pod 可能還在終止寬限期（terminationGracePeriod）仍列 Running；
            # 排除後回應只顯示重建後的新 pod（UID 換新的乾淨証拠）。
            fresh = [ref for ref in refs_after if ref.uid not in before_uids]
            return {
                "method": "rollout-restart",
                "deployment": name,
                "pods_before": [ref.as_dict() for ref in pods_before],
                "pods_after": [ref.as_dict() for ref in (fresh or refs_after)],
            }

        # 無 Deployment：退化為刪除 controller 管理的 pod，等控制器重建。
        pods = filter_app_pods(parse_pods(self._get_json(build_get_pods_command(namespace, self._kubectl_bin))), app)
        refs = pod_refs(pods)
        if not refs:
            raise AppOpsError("namespace 內找不到此應用的 Deployment 或 pod，無法重啟")
        owned = [ref for ref in refs if ref.owned]
        if not owned:
            raise AppOpsError("應用的 pod 没有 controller（裸 pod），拒绝刪除以免不會重建")
        for ref in owned:
            self._run(build_delete_pod_command(ref.name, namespace, self._kubectl_bin))
        before_uids = {ref.uid for ref in refs}
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            pods_after_list = filter_app_pods(parse_pods(self._get_json(build_get_pods_command(namespace, self._kubectl_bin))), app)
            pods_after = pod_refs(pods_after_list)
            fresh = [ref for ref in pods_after if ref.phase == "Running" and ref.uid not in before_uids]
            if fresh:
                return {
                    "method": "delete-pod",
                    "deployment": None,
                    "pods_before": [ref.as_dict() for ref in refs],
                    "pods_after": [ref.as_dict() for ref in pods_after],
                }
            sleeper(self._poll_interval_s)
        raise AppOpsError(f"等待 pod 重建逾時（{timeout_s}s），UID 未換新")

    # -- run-job -----------------------------------------------------------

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