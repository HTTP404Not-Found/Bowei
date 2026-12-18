"""真實 k8s exec client（工作包 MK，task 1.40 / IL-2 接線）。

本模組實作 ``k8s_exec.ExecClient`` / ``ExecSession`` 介面的真實版本，
透過 ``kubernetes.aio``（官方 async client）的 WebSocket exec/attach
（subprotocol ``v4.channel.k8s.io``）連接 kubelet：

- **通道框架**（每幀第一byte為通道編號，live 實測驗證）：
  ``0`` stdin、``1`` stdout、``2`` stderr、``3`` error/status
  （metav1.Status JSON，含結束碼）、``4`` resize
  （JSON ``{"Width": cols, "Height": rows}``）。
- **kubeconfig 來源序**：explicit ``config_file`` → ``K8S_EXEC_KUBECONFIG``
  → ``KUBECONFIG``（支援 ``os.pathsep`` 多路徑）→ ``~/.kube/config``
  → in-cluster ServiceAccount（``KUBERNETES_SERVICE_HOST``）。
  只讀取、不寫回（``persist_config=False``）、不記錄任何金鑰內容。
- **Pod 解析**：namespace 優先取 ``app.tenant.namespace``（DB 為 source of
  truth，現況 ``t-<username>``），fallback ``pod_selector_for(app)`` 的
  ``tenant-<tenant_id>`` 約定；pod 比對先 label ``hwyuan.uk/app-id``
  （設計文件 §4 約定），再 fallback pod 名稱 == ``app.name``（現行 Argo
  部署現實），只取 ``Running``、依名稱排序取第一個（確定性）。
- **延遲 import**：``kubernetes`` / ``aiohttp`` 只在函式內 import——
  未安裝 kubernetes 的環境（CI ``.[dev]``）仍可 import 本模組與執行
  注入式測試（與 ``route53_boto.py`` 同一模式）。
- **測試注入 seam**：constructor 同時接受 ``pod_lister`` 與 ``ws_opener``
  （必須成對），離線測試無需真叢集。

開關：``K8S_EXEC_BACKEND=kubernetes`` 時 ``k8s_exec.get_exec_client()``
回傳本模組的 ``KubernetesExecClient``（singleton）；預設 mock（未接線）
時回傳 ``NotImplementedExecClient``，attach 端點維持 501。

Live 驗證：``scripts/verify_k8s_exec_live.py``（真叢集、手動執行、
資源一定清理）。設計文件見 ``docs/design-logs-terminal.md`` §4/§5。
"""
from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional

from app.models import App
from app.services.k8s_exec import (
    INSTANCE_LABEL,
    instance_label_value,
    pod_selector_for,
)

# v4.channel.k8s.io 通道編號（與 kubernetes stream/ws_client 常數一致，
# live probe 實測確認）。
STDIN_CHANNEL = 0
STDOUT_CHANNEL = 1
STDERR_CHANNEL = 2
ERROR_CHANNEL = 3
RESIZE_CHANNEL = 4

# WebSocket 層「結束」訊號的 type 名稱（aiohttp WSMsgType 或測試樁字串）。
_END_TYPE_NAMES = frozenset({"CLOSE", "CLOSING", "CLOSED", "ERROR"})


class ExecClientConfigError(RuntimeError):
    """exec client 無法設定（kubeconfig 缺失／kubernetes 套件未安裝）。

    Router 映射為 503。
    """


class PodNotFoundError(RuntimeError):
    """tenant namespace 內沒有可用的 Running Pod。Router 映射為 404。"""


class PodNotReadyError(RuntimeError):
    """WORKPKG-CW1：應用有 pod、但沒有 Running 的（Pending／CrashLoopBackOff／
    Failed 等）——terminal／attach 無法建立。與「根本沒有 pod」的
    ``PodNotFoundError`` 區分；Router 映射為 409，訊息帶各 pod 的 phase 與
    waiting reason。"""


class ExecError(RuntimeError):
    """session 層錯誤（對已關閉 session 操作等）。"""


@dataclass(frozen=True)
class PodInfo:
    """pod 解析所需的最小欄位（真実作自 V1Pod 映射；測試樁直接構造）。"""

    name: str
    labels: dict[str, str] = field(default_factory=dict)
    phase: str = ""
    # WORKPKG-CW1：容器 waiting reason（如 Pending 的 ContainerCreating、
    # CrashLoopBackOff）——terminal 報「pod 存在但非 Running」時帶给用户。
    waiting_reason: str = ""


def resolve_kubeconfig(explicit: Optional[str] = None) -> Optional[str]:
    """解析 kubeconfig 路徑；回傳 None 表示需走 in-cluster。

    順序：explicit → ``K8S_EXEC_KUBECONFIG`` → ``KUBECONFIG``（可為
    ``os.pathsep`` 多路徑，取第一個存在者）→ ``~/.kube/config``。
    """
    candidates: list[str] = []
    if explicit:
        candidates.append(os.path.expanduser(explicit))
    for env_name in ("K8S_EXEC_KUBECONFIG", "KUBECONFIG"):
        value = os.environ.get(env_name, "")
        for part in value.split(os.pathsep):
            part = part.strip()
            if part:
                candidates.append(os.path.expanduser(part))
    candidates.append(os.path.expanduser("~/.kube/config"))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def resolve_namespace(app: App) -> str:
    """App → k8s namespace。

    優先 ``app.tenant.namespace``（create_tenant 落地 ``t-<username>``，
    DB 為 source of truth）；lazy-load 失敗或無 tenant 時 fallback
    ``pod_selector_for(app)`` 的 ``tenant-<tenant_id>`` 約定（設計文件 §4）。
    """
    selector_namespace = pod_selector_for(app).namespace
    try:
        tenant = getattr(app, "tenant", None)
        namespace = getattr(tenant, "namespace", None) if tenant is not None else None
    except Exception:  # pragma: no cover - session 關閉等 lazy-load 異常
        namespace = None
    return namespace or selector_namespace


def select_pod(pods: list[PodInfo], app: App) -> Optional[PodInfo]:
    """從候選 pods 選出 attach 目標（純函數、確定性）。

    規則：只取 ``phase == "Running"``；先 label 約定
    （``hwyuan.uk/app-id == app.id``，設計文件 §4），再 fallback 名稱
    ``== app.name``（現行 Argo 部署現實），最後工作包 BR1 fallback
    ArgoCD／Helm instance label（``app.kubernetes.io/instance ==
    <tenant.username>--<app.name>``，reconciler 命名約定；generic-app
    chart 没有 app-id label）；同組多pod時依名稱排序取第一。
    """
    running = [pod for pod in match_app_pods(pods, app) if pod.phase == "Running"]
    if not running:
        return None
    return sorted(running, key=lambda pod: pod.name)[0]


def match_app_pods(pods: list[PodInfo], app: App) -> list[PodInfo]:
    """WORKPKG-CW1：與 ``select_pod`` 同規則筛出應用的候選 pod（**不限 phase**）。

    用途：區分「此應用根本沒有 pod」（→ ``PodNotFoundError``）與「pod 存在但
    非 Running」（→ ``PodNotReadyError``，Pending／CrashLoopBackOff 等）。
    匹配順序：label 約定 → name → instance label；同組照原樣返回。
    """
    labels = pod_selector_for(app).labels
    if labels:
        labeled = [
            pod
            for pod in pods
            if all(pod.labels.get(key) == value for key, value in labels.items())
        ]
        if labeled:
            return labeled
    by_name = [pod for pod in pods if pod.name == app.name]
    if by_name:
        return by_name
    instance = instance_label_value(app)
    if instance:
        return [pod for pod in pods if pod.labels.get(INSTANCE_LABEL) == instance]
    return []


def parse_exit_status(payload: bytes) -> Optional[int]:
    """解析 error channel（通道 3）的 metav1.Status JSON → 結束碼。

    ``{"status": "Success"}`` → 0；``Failure`` 且
    ``details.causes[0].message`` 為數字 → 該結束碼；無法解析 → None
    （語意對齊 ``kubernetes.aio.stream.WsApiClient.parse_error_data``，
    但 Defensive：不拋例外）。
    """
    try:
        data = json.loads(payload.decode("utf-8", "replace"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("status") == "Success":
        return 0
    try:
        return int(data["details"]["causes"][0]["message"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _type_name(msg_type: Any) -> str:
    """WSMsgType（enum，有 .name）或測試樁字串 → 大寫名稱。"""
    name = getattr(msg_type, "name", None)
    if name:
        return str(name)
    return str(msg_type).upper()


class KubernetesExecSession:
    """``ExecSession`` 真實實作：wrap 一個 WebSocket 物件（duck-type）。

    需求的 ws 介面（aiohttp ``ClientWebSocketResponse`` 或測試樁）：
    ``send_bytes(bytes)``、``receive()``（回傳 ``.type``/``.data`` 訊息）、
    ``close()``、``.closed`` 屬性。

    協定語義（``k8s_exec.ExecSession``）：
    - ``send_input``：通道 0（stdin）。
    - ``receive_output``：回傳下一塊輸出文字（stdout/stderr 合並視圖，
      分別緩衝供 ``stdout_text()``/``stderr_text()``）；串流結束
      （error channel、close 幀）回傳 None。
    - ``resize``：通道 4，JSON ``{"Width": cols, "Height": rows}``
      （live 實測：Width=100/Height=50 → ``stty size`` = ``50 100``）。
    - ``close``：冪等、best-effort。

    附加（超出 Protocol 的具體類方法，供 attach 端點使用）：
    - ``wait_complete(timeout)``：指令模式讀到結束碼/串流結束/逾時；
      回傳結束碼（None = 逾時或異常結束、無 status）。
    - ``is_open``／``exit_code``／``stdout_text``／``stderr_text``。
    """

    def __init__(
        self,
        ws: Any,
        *,
        pod_name: str,
        namespace: str,
        container: Optional[str] = None,
        tty: bool = True,
        command: Optional[list[str]] = None,
        mode: str = "exec",
    ) -> None:
        self._ws = ws
        self.pod_name = pod_name
        self.namespace = namespace
        self.container = container
        self.tty = tty
        self.command = list(command) if command else []
        self.mode = mode
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._exit_code: Optional[int] = None
        self._ended = False
        self._closed = False
        self._timed_out = False

    # -- ExecSession protocol -------------------------------------------

    async def send_input(self, data: str) -> None:
        self._require_open("send_input")
        await self._ws.send_bytes(bytes([STDIN_CHANNEL]) + data.encode("utf-8"))

    async def receive_output(self) -> Optional[str]:
        """下一塊輸出；None = 串流結束（close/error 通道）。"""
        if self._closed or self._ended:
            return None
        msg = await self._ws.receive()
        if _type_name(getattr(msg, "type", "")) in _END_TYPE_NAMES:
            self._ended = True
            return None
        data = getattr(msg, "data", b"")
        if isinstance(data, str):
            data = data.encode("utf-8")
        data = bytes(data or b"")
        if not data:
            return ""  # 空幀（live probe 見過通道 1 空幀）→ 繼續讀
        channel = data[0]
        payload = data[1:]
        if channel == STDOUT_CHANNEL:
            self._stdout += payload
            return payload.decode("utf-8", "replace")
        if channel == STDERR_CHANNEL:
            self._stderr += payload
            return payload.decode("utf-8", "replace")
        if channel == ERROR_CHANNEL:
            self._exit_code = parse_exit_status(payload)
            self._ended = True
            return None
        # 其他通道（如 resize echo）：忽略該幀、不視為結束
        return ""

    async def resize(self, cols: int, rows: int) -> None:
        self._require_open("resize")
        payload = json.dumps({"Width": int(cols), "Height": int(rows)})
        await self._ws.send_bytes(bytes([RESIZE_CHANNEL]) + payload.encode("utf-8"))

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self._ws.close()
        except Exception:  # pragma: no cover - best-effort cleanup
            pass

    # -- 具體類附加（attach 端點使用） ------------------------------------

    @property
    def exit_code(self) -> Optional[int]:
        return self._exit_code

    @property
    def timed_out(self) -> bool:
        """``wait_complete`` 是否因逾時結束（區別於串流正常結束）。"""
        return self._timed_out

    @property
    def is_open(self) -> bool:
        if self._closed or self._ended:
            return False
        return not getattr(self._ws, "closed", False)

    def stdout_text(self, limit: int = 65536) -> str:
        return self._render(self._stdout, limit)

    def stderr_text(self, limit: int = 65536) -> str:
        return self._render(self._stderr, limit)

    async def wait_complete(self, timeout: float) -> Optional[int]:
        """指令模式：讀到結束碼（error channel）或串流結束；逾時回 None。

        逾時時 ``timed_out`` 屬性為 True（與「串流結束但無 status」區分）。
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(0.0, timeout)
        while self._exit_code is None and not self._ended:
            remaining = deadline - loop.time()
            if remaining <= 0:
                self._timed_out = True
                return None
            try:
                chunk = await asyncio.wait_for(self.receive_output(), timeout=remaining)
            except asyncio.TimeoutError:
                self._timed_out = True
                return None
            if chunk is None:
                break
        return self._exit_code

    # -- internals --------------------------------------------------------

    def _render(self, buffer: bytearray, limit: int) -> str:
        data = bytes(buffer)
        if len(data) <= limit:
            return data.decode("utf-8", "replace")
        return data[:limit].decode("utf-8", "replace") + "\n...[truncated]"

    def _require_open(self, operation: str) -> None:
        if self._closed:
            raise ExecError(f"session 已關閉（{operation}）")


class KubernetesExecClient:
    """``ExecClient`` 真實實作：kubernetes.aio WebSocket exec/attach。

    ``implements_real_exec = True``：router 據此在 audit 記錄
    ``implemented: True``（mock backend 為 False）。

    - 預設（無 seam）：lazy 載入 kubeconfig/in-cluster 設定，建立
      ``CoreV1Api``（pod list）與 ``WsApiClient`` backed ``CoreV1Api``
      （exec/attach WebSocket，heartbeat 保活）。
    - 測試 seam：``pod_lister(namespace) -> list[PodInfo]`` 與
      ``ws_opener(pod_name, namespace, *, command, container, tty, mode)
      -> ws`` 必須成對注入；注入時不載入任何 kubernetes 設定。
    - ``close()``：釋放自建 api client 的連線池（singleton 關閉時使用；
      未載入時 no-op）。
    """

    implements_real_exec = True

    def __init__(
        self,
        *,
        config_file: Optional[str] = None,
        context: Optional[str] = None,
        heartbeat: float = 30.0,
        pod_lister: Optional[Callable[[str], Awaitable[list[PodInfo]]]] = None,
        ws_opener: Optional[
            Callable[..., Awaitable[Any]]
        ] = None,
    ) -> None:
        if (pod_lister is None) != (ws_opener is None):
            raise ValueError(
                "pod_lister 與 ws_opener 必須成對注入（測試 seam）；"
                "要麼都不給（真實 kubernetes.aio 路徑）、要麼都給。"
            )
        self._config_file = config_file
        self._context = context
        self._heartbeat = heartbeat
        self._pod_lister = pod_lister
        self._ws_opener = ws_opener
        self._loaded = pod_lister is not None
        self._core: Any = None
        self._ws_core: Any = None
        self._owned_clients: list[Any] = []

    # -- ExecClient protocol ---------------------------------------------

    async def open_session(
        self,
        app: App,
        *,
        command: list[str],
        container: Optional[str] = None,
        tty: bool = True,
    ) -> KubernetesExecSession:
        await self._ensure_loaded()
        namespace = resolve_namespace(app)
        pods = await self._list_pods(namespace)
        pod = select_pod(pods, app)
        if pod is None:
            candidates = match_app_pods(pods, app)
            if not candidates:
                # WORKPKG-DD1：舊訊息「候選 {len(pods)}」算的是 namespace 全部 pod
                # （實測：其他應用的 nginx pod 被算進去，使用者誤讀成「應用的 pod
                # 存在但非 Running」）。此分支 candidates 必為空——明說「符合本應用
                # 0 個」，namespace 內其餘 pod 均不符 selector。
                others = (
                    f"namespace 內另外的 {len(pods)} 個 pod 均不符本應用"
                    if pods
                    else "namespace 內沒有任何 pod"
                )
                raise PodNotFoundError(
                    f"namespace {namespace} 內沒有本應用的可用 Running Pod"
                    f"（label {pod_selector_for(app).labels} / name {app.name} /"
                    f" instance {instance_label_value(app)}；符合本應用的候選 0 個；{others}）"
                )
            # WORKPKG-CW1：pod 存在但非 Running → 清楚訊息（非 PodNotFound）。
            summary = "；".join(
                f"{p.name}：{p.phase}" + (f"（{p.waiting_reason}）" if p.waiting_reason else "")
                for p in sorted(candidates, key=lambda x: x.name)
            )
            raise PodNotReadyError(
                f"應用「{app.name}」的 Pod 存在但尚未 Running，無法開啟終端機：{summary}。"
                "Pending 通常在等排程或節點資源；CrashLoopBackOff 是容器反复 crashes。"
                "請先查看應用狀態與事件，待容器正常運行後再連終端機。"
            )
        mode = "exec" if command else "attach"
        ws = await self._ws_connect(
            pod.name,
            namespace,
            command=list(command),
            container=container,
            tty=tty,
            mode=mode,
        )
        return KubernetesExecSession(
            ws,
            pod_name=pod.name,
            namespace=namespace,
            container=container,
            tty=tty,
            command=command,
            mode=mode,
        )

    async def close(self) -> None:
        for client in self._owned_clients:
            try:
                await client.close()
            except Exception:  # pragma: no cover - best-effort cleanup
                pass
        self._owned_clients = []
        self._core = None
        self._ws_core = None
        if self._pod_lister is None:
            self._loaded = False

    async def resolve_app_pod(self, app: App) -> Optional[str]:
        """工作包 BR1：App → 目標 pod 名稱（與 terminal／attach 同規則）。

        供日誌串流以 pod 名稱直接定位（``kubectl logs <pod>``）；找不到
        符合的 pod 時回傳 None（呼叫端退化為 label selector 舊行為）。
        """
        await self._ensure_loaded()
        pods = await self._list_pods(resolve_namespace(app))
        pod = select_pod(pods, app)
        return pod.name if pod is not None else None

    # -- seams / real backends --------------------------------------------

    async def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        try:
            from kubernetes.aio.client import ApiClient, Configuration, CoreV1Api
            from kubernetes.aio.config import (
                load_incluster_config,
                load_kube_config,
            )
            from kubernetes.aio.stream import WsApiClient
        except ImportError as exc:  # pragma: no cover - CI 無 kubernetes 時不觸發
            raise ExecClientConfigError(
                "kubernetes 套件未安裝；K8S_EXEC_BACKEND=kubernetes 需要 "
                "pip install 'kubernetes>=37.0.0'（含 kubernetes.aio）"
            ) from exc

        configuration = Configuration()
        path = resolve_kubeconfig(self._config_file)
        if path:
            await load_kube_config(
                config_file=path,
                context=self._context,
                client_configuration=configuration,
                persist_config=False,  # 不寫回 kubeconfig（不落地/不改動任何憑証）
            )
        elif os.environ.get("KUBERNETES_SERVICE_HOST"):
            load_incluster_config(client_configuration=configuration)
        else:
            raise ExecClientConfigError(
                "找不到 kubeconfig（K8S_EXEC_KUBECONFIG / KUBECONFIG / "
                "~/.kube/config），且不在 cluster 內"
                "（KUBERNETES_SERVICE_HOST 未設置）"
            )

        api_client = ApiClient(configuration=configuration)
        ws_api_client = WsApiClient(configuration=configuration, heartbeat=self._heartbeat)
        self._core = CoreV1Api(api_client=api_client)
        self._ws_core = CoreV1Api(api_client=ws_api_client)
        self._owned_clients = [api_client, ws_api_client]
        self._loaded = True

    async def _list_pods(self, namespace: str) -> list[PodInfo]:
        if self._pod_lister is not None:
            return await self._pod_lister(namespace)
        response = await self._core.list_namespaced_pod(namespace)
        result: list[PodInfo] = []
        for pod in response.items or []:
            # WORKPKG-CW1：抽第一個有 waiting reason 的容器狀態（Pending／
            # CrashLoopBackOff 的具體原因），供 terminal 錯誤訊息使用。
            waiting_reason = ""
            for cs in pod.status.container_statuses or []:
                state = getattr(cs, "state", None)
                waiting = getattr(state, "waiting", None) if state is not None else None
                reason = getattr(waiting, "reason", None) if waiting is not None else None
                if reason:
                    waiting_reason = str(reason)
                    break
            result.append(
                PodInfo(
                    name=pod.metadata.name,
                    labels=dict(pod.metadata.labels or {}),
                    phase=pod.status.phase or "",
                    waiting_reason=waiting_reason,
                )
            )
        return result

    async def _ws_connect(
        self,
        pod_name: str,
        namespace: str,
        *,
        command: list[str],
        container: Optional[str],
        tty: bool,
        mode: str,
    ) -> Any:
        if self._ws_opener is not None:
            return await self._ws_opener(
                pod_name,
                namespace,
                command=command,
                container=container,
                tty=tty,
                mode=mode,
            )
        common = {
            "name": pod_name,
            "namespace": namespace,
            "container": container,
            "stdin": True,
            "stdout": True,
            "stderr": True,
            "tty": tty,
        }
        if mode == "exec":
            context_manager = await self._ws_core.connect_get_namespaced_pod_exec_without_preload_content(
                command=command, **common
            )
        else:
            context_manager = await self._ws_core.connect_get_namespaced_pod_attach_without_preload_content(
                **common
            )
        return await context_manager