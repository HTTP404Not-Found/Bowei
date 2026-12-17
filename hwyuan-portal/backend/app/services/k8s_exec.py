"""K8s exec / logs / attach 服務層（task 1.40 骨架）。

本檔案只定義**介面**與 mock 實作；真正接 Kubernetes API（pod 選取、
exec/attach、log follow）是後續工作，設計見 ``docs/design-logs-terminal.md``。

router 層（``app/routers/streams.py``）只依賴本檔案的介面，之後把
``get_log_streamer()`` / ``get_exec_client()`` 換成真實實作即可，
router 與前端協定不用動。
"""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from typing import AsyncIterator, Protocol

from app.models import App


@dataclass(frozen=True)
class PodSelector:
    """如何從 App 找到目標 pod。

    約定（WORKPKG-BZ8 統一）：
    - namespace：**一律以 DB 的 ``tenant.namespace`` 為準**（source of
      truth；``create_tenant`` 落地 ``t-<username>``）。僅當 App 身上
      拿不到 tenant（未加载／detached）时，才退回旧式
      ``tenant-<tenant_id>`` 推导值作为 legacy fallback。
    - labels：``hwyuan.uk/app-id: <app.id>``
    """

    namespace: str
    labels: dict[str, str]


def _tenant_namespace(app: App) -> str | None:
    """安全读取 ``app.tenant.namespace``；拿不到时回 None（不抛错）。"""
    try:
        tenant = getattr(app, "tenant", None)
        namespace = getattr(tenant, "namespace", None) if tenant is not None else None
    except Exception:  # pragma: no cover - detached instance lazy-load 異常
        return None
    return namespace or None


def pod_selector_for(app: App) -> PodSelector:
    namespace = _tenant_namespace(app) or f"tenant-{app.tenant_id}"
    return PodSelector(
        namespace=namespace,
        labels={"hwyuan.uk/app-id": app.id},
    )


#: ArgoCD／Helm 標準 instance label（工作包 BR1：通用 fallback 比對鍵）。
INSTANCE_LABEL = "app.kubernetes.io/instance"


def instance_label_value(app: App) -> str | None:
    """工作包 BR1：App 應有的 ``app.kubernetes.io/instance`` label 值。

    ArgoCD／Helm release 命名約定為 ``<tenant.username>--<app.name>``（與
    ``app_reconciler.application_name()`` 一致）。ArgoCD 部署的
    generic-app chart 沒有 ``hwyuan.uk/app-id`` label，但 Helm 一定带
    instance label，因此這個值可作為 pod／deployment 比對的通用 fallback
    鍵（不依赖任何特定應用）。缺 tenant 或 name 時回傳 None（呼叫端
    保持舊行為）。
    """
    try:
        tenant = getattr(app, "tenant", None)
        username = getattr(tenant, "username", None) if tenant is not None else None
    except Exception:  # pragma: no cover - detached instance lazy-load 異常
        username = None
    name = getattr(app, "name", None)
    if username and name:
        return f"{username}--{name}"
    return None


@dataclass
class LogFrame:
    """單一日誌幀（送給前端的最小資料）。"""

    timestamp: str
    line: str
    stream: str = "stdout"  # stdout | stderr


@dataclass
class LogStreamRequest:
    """日誌串流參數（對應 k8s log API 的 tailLines / follow / sinceSeconds）。"""

    tail: int = 100
    follow: bool = True
    since: str | None = None
    container: str | None = None


class LogStreamer(Protocol):
    """日誌串流介面。實作需非阻塞地逐幀 yield。"""

    async def stream(
        self, app: App, request: LogStreamRequest
    ) -> AsyncIterator[LogFrame]: ...


class ExecSession(Protocol):
    """互動式 exec/attach session（網頁終端）。

    真實實作會對應 k8s ``pods/exec`` 的四個 channel
    （stdin/stdout/stderr/resize），見設計文件 §5。
    """

    async def send_input(self, data: str) -> None: ...

    async def receive_output(self) -> str | None: ...

    async def resize(self, cols: int, rows: int) -> None: ...

    async def close(self) -> None: ...


class ExecClient(Protocol):
    """exec client 介面（工作包 MK：``open_session`` 改為 async）。

    真實實作需要在回傳可用 session 之前完成 pod 解析與 WebSocket
    handshake，因此介面約定位 async；mock／未接線實作同樣以 async
    方法拋 ``NotImplementedError``，router 端呼叫路徑一致。
    """

    async def open_session(
        self,
        app: App,
        *,
        command: list[str],
        container: str | None = None,
        tty: bool = True,
    ) -> ExecSession: ...


class MockLogStreamer:
    """確定性 mock 日誌串流：骨架測試與本地 demo 用。

    ``delay`` 設 0 讓測試不等待；真實實作替換後此類別不再使用。
    """

    def __init__(self, line_count: int = 5, delay: float = 0.0) -> None:
        self.line_count = line_count
        self.delay = delay

    async def stream(
        self, app: App, request: LogStreamRequest
    ) -> AsyncIterator[LogFrame]:
        count = max(0, min(self.line_count, request.tail))
        for i in range(count):
            if self.delay:
                await asyncio.sleep(self.delay)
            yield LogFrame(
                timestamp=f"2026-01-01T00:00:{i:02d}Z",
                line=f"[mock] {app.name} 第 {i + 1}/{count} 行日誌",
            )
        # follow=True 時真實實作會保持 tail；mock 版直接結束迭代，
        # 由 router 送 stream_end 控制幀。


class NotImplementedExecClient:
    """預留：真實 k8s exec 尚未接線（1.40 範圍外）。

    工作包 MK：``K8S_EXEC_BACKEND=kubernetes`` 時 ``get_exec_client()``
    改回傳真實 ``KubernetesExecClient``（見 ``k8s_exec_real.py``）；
    預設仍為本類別，attach 端點據此回 501。
    """

    implements_real_exec = False

    async def open_session(self, app: App, **kwargs) -> ExecSession:
        raise NotImplementedError("真實 k8s exec 尚未接線（1.40 骨架）")


# ---------------------------------------------------------------------------
# 1.40 下一步：kubectl logs backend（stub 可執行、指令組裝完整）
# ---------------------------------------------------------------------------


class KubectlCommandError(RuntimeError):
    """kubectl 指令非零結束或不存在。"""


def build_kubectl_logs_command(
    app: App,
    request: LogStreamRequest,
    kubectl_bin: str = "kubectl",
    pod_name: str | None = None,
) -> list[str]:
    """組裝 ``kubectl logs`` 指令（設計文件 §3.3 的落地形式）。

    - namespace 来自 ``resolve_namespace(app)``（工作包 V1：優先租戶真实 ns
      ``t-<username>``，無 tenant 時 fallback ``tenant-<tenant_id>`` 協定）；
      label selector 来自 ``pod_selector_for(app)``（``hwyuan.uk/app-id``），
      確保只讀自己租戶的 pod。
    - ``--tail``、``-f``（follow）、``--since-time``、``-c``（container）。
    - ``--timestamps`` 讓每行帶 RFC3339 前綴，供 LogFrame.timestamp 使用。
    - 工作包 BR1：``pod_name`` 給定時直接以 pod 名稱定位（streamer 已用與
      terminal／attach 相同的 ``select_pod`` 規則解析出目標；ArgoCD 部署的
      pod 没有 ``hwyuan.uk/app-id`` label，label selector 会命中 0 個 pod
      导致日誌永遠为空）。未給定時保持舊行為（label selector）。
    """
    sel = pod_selector_for(app)
    # 工作包 V1：真部署建在租戶 ns（``t-<username>``；direct_deploy／tenants），
    # 日誌必须打同一個 ns。延遲 import：k8s_exec_real 模組層已 import 本檔，
    # 反向 import 会循环，故放在函式內。
    from app.services.k8s_exec_real import resolve_namespace

    namespace = resolve_namespace(app)
    if pod_name:
        # 工作包 BR1：pod 名稱直接定位（不用 label selector）。
        cmd = [
            kubectl_bin,
            "logs",
            pod_name,
            "-n",
            namespace,
            f"--tail={max(1, request.tail)}",
            "--timestamps",
        ]
    else:
        label_selector = ",".join(f"{k}={v}" for k, v in sel.labels.items())
        cmd = [
            kubectl_bin,
            "logs",
            "-n",
            namespace,
            "-l",
            label_selector,
            f"--tail={max(1, request.tail)}",
            "--timestamps",
        ]
    if request.follow:
        cmd.append("-f")
    if request.since:
        cmd.append(f"--since-time={request.since}")
    if request.container:
        cmd.extend(["-c", request.container])
    return cmd


class KubectlLogStreamer:
    """經 ``kubectl logs`` 子程序串流日誌（1.40 的下一步實作）。

    - 指令組裝見 ``build_kubectl_logs_command()``（可單獨測試）。
    - 執行器可注入（``runner(argv) -> AsyncIterator[bytes]``），測試用
      fake runner，不打真 kubectl；production 預設用 asyncio subprocess。
    - 解析 ``--timestamps`` 的 RFC3339 前綴為 ``LogFrame.timestamp``；
      無前綴時以空字串保留原文（不猜時間）。
    - stderr 收集後若指令失敗拋 ``KubectlCommandError``（router 層決定
      如何回報；骨架先不引入新 close code）。
    """

    def __init__(self, runner=None, kubectl_bin: str = "kubectl", pod_resolver=None) -> None:
        self._runner = runner or _subprocess_runner
        self._kubectl_bin = kubectl_bin
        # 工作包 BR1：可選 async resolver（app → pod 名稱）。給定時日誌以
        # pod 名稱直接定位（與 terminal／attach 的 select_pod 同規則，含
        # ArgoCD instance label fallback）；None 或解析失敗時退化為 label
        # selector（舊行為，向後相容）。
        self._pod_resolver = pod_resolver

    async def stream(
        self, app: App, request: LogStreamRequest
    ) -> AsyncIterator[LogFrame]:
        pod_name: str | None = None
        if self._pod_resolver is not None:
            try:
                pod_name = await self._pod_resolver(app)
            except Exception:  # pragma: no cover - 解析失敗退化 label selector
                pod_name = None
        cmd = build_kubectl_logs_command(
            app, request, self._kubectl_bin, pod_name=pod_name
        )
        async for raw_line in self._runner(cmd):
            line = raw_line.decode("utf-8", errors="replace").rstrip("\n")
            if not line:
                continue
            timestamp, _, content = line.partition(" ")
            # --timestamps 格式：2026-01-01T00:00:00.000000Z <content>
            if "T" in timestamp and timestamp.endswith("Z") and content:
                yield LogFrame(timestamp=timestamp, line=content)
            else:
                yield LogFrame(timestamp="", line=line)


async def _subprocess_runner(argv: list[str]):
    """預設執行器：asyncio subprocess 讀 kubectl stdout（逐行 yield bytes）。"""
    import asyncio

    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise KubectlCommandError(f"kubectl 不存在：{exc}") from exc
    assert proc.stdout is not None
    while True:
        line = await proc.stdout.readline()
        if not line:
            break
        yield line
    rc = await proc.wait()
    if rc != 0:
        stderr = b""
        if proc.stderr is not None:
            stderr = await proc.stderr.read()
        raise KubectlCommandError(
            f"kubectl logs 結束碼 {rc}：{stderr.decode('utf-8', errors='replace')[:500]}"
        )


def get_log_streamer() -> LogStreamer:
    """Factory：``K8S_LOG_BACKEND=kubectl`` 時回傳 KubectlLogStreamer，
    否則（預設）回傳 MockLogStreamer；router 協定不變。

    工作包 BR1：kubectl backend 同时接上 pod 名稱解析器（與 terminal／
    attach 共用 ``select_pod`` 規則），使 ArgoCD 部署（无 ``hwyuan.uk/
    app-id`` label）的日誌也能以 pod 名稱定位；``K8S_EXEC_BACKEND`` 為 mock
    時解析器回傳 None → 保持舊 label selector 行為。
    """
    backend = os.environ.get("K8S_LOG_BACKEND", "mock").lower()
    if backend == "kubectl":
        return KubectlLogStreamer(pod_resolver=_real_pod_name_resolver)
    return MockLogStreamer()


async def _real_pod_name_resolver(app: App) -> str | None:
    """工作包 BR1：用與 terminal／attach 相同的 ``select_pod`` 規則解析日誌目標 pod。

    ``K8S_EXEC_BACKEND`` 非 ``kubernetes``（mock／未接線）時回傳 None，
    ``build_kubectl_logs_command`` 据此退化為 label selector（舊行為）。
    """
    client = get_exec_client()
    resolve = getattr(client, "resolve_app_pod", None)
    if resolve is None:
        return None
    return await resolve(app)


# ---------------------------------------------------------------------------
# 工作包 MK：get_exec_client() factory（K8S_EXEC_BACKEND 切換＋singleton）
# ---------------------------------------------------------------------------

_EXEC_CLIENT: ExecClient | None = None


def get_exec_client() -> ExecClient:
    """Factory：``K8S_EXEC_BACKEND=kubernetes`` 時回傳真實
    ``KubernetesExecClient``（process 內 singleton、kubeconfig  lazily
    載入、kubeconfig 來源：``K8S_EXEC_KUBECONFIG`` → ``KUBECONFIG`` →
    ``~/.kube/config`` → in-cluster ServiceAccount）；否則（預設）回傳
    ``NotImplementedExecClient``（attach 端點回 501）。router 協定不變。
    """
    global _EXEC_CLIENT
    backend = os.environ.get("K8S_EXEC_BACKEND", "mock").lower()
    if backend != "kubernetes":
        return NotImplementedExecClient()
    if _EXEC_CLIENT is None:
        # lazy import：mock 部署不需要 kubernetes 套件在 import 期載入
        from app.services.k8s_exec_real import KubernetesExecClient

        _EXEC_CLIENT = KubernetesExecClient(
            config_file=os.environ.get("K8S_EXEC_KUBECONFIG")
        )
    return _EXEC_CLIENT


async def aclose_exec_client() -> None:
    """釋放 singleton 真實 exec client 的 aiohttp 連線（app shutdown 時
    呼叫；未初始化或 mock backend 時為 no-op）。"""
    global _EXEC_CLIENT
    if _EXEC_CLIENT is not None:
        client, _EXEC_CLIENT = _EXEC_CLIENT, None
        close = getattr(client, "close", None)
        if close is not None:
            await close()
