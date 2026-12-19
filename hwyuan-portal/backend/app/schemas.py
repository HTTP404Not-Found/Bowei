"""Pydantic schemas for request/response bodies."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, model_serializer, model_validator

from app.models import AppMode, AppOS, AppStatus, JobRunStatus, TrustLevel


# ---------- auth ----------
class Principal(BaseModel):
    """Authenticated caller extracted from a Cognito JWT."""

    sub: str
    username: str | None = None
    email: str | None = None
    groups: list[str] = Field(default_factory=list)


# ---------- tenants ----------
class TenantCreate(BaseModel):
    username: str
    cognito_sub: str | None = None


class TenantOut(BaseModel):
    id: str
    username: str
    namespace: str
    trust_level: TrustLevel
    quota_apps: int
    quota_cpu: int
    quota_memory_mb: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- apps ----------
# WORKPKG-PA1: PortSpec——部署精靈「自訂埠」物件（階段 A：HTTP／叢集內多埠）。
# RunOptions.ports 同時接受 int（舊資料 [80]，部署端套通用規則：主埠 expose=http、
# 其餘 expose=tcp 僅集群內）與 PortSpec（显式 name／protocol／expose）。
# 序列化同时输出 containerPort 與 port 兩個 key：argocd_kubectl._helm_parameters
# 读 containerPort，template_ports.select_primary_port／resolve_primary_port 读
# port——兩側都必須讀得到，否則主埠判定會回落 80／None（PA1 教訓：pydantic union
# 的 smart-union 也會先試 int 再試 PortSpec，dict 輸入靠本模型的 alias 接住）。
class PortSpec(BaseModel):
    model_config = {"populate_by_name": True}

    name: str | None = None
    # 輸入鍵接受 container_port／containerPort／port 三種（相容舊 dict 資料）。
    # None＝未填（由 port_validation 升 422 附欄位路徑，錯誤格式統一）。
    container_port: int | None = Field(
        default=None,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("container_port", "containerPort", "port"),
    )
    # 大小寫不敏感：before-validator 正規化（"udp"→"UDP"、"HTTP"→"http"）；
    # 未知協定回落 TCP（與 argocd_kubectl 的 chart schema 寬容一致）。
    protocol: Literal["TCP", "UDP"] = "TCP"
    # WORKPKG-PA4：新增 "tls"——TLS SNI passthrough（Traefik 於 443 依 SNI 分流，
    # 憑證由應用自己提供；chart 渲染独立 ingressroute-tls.yaml）。
    # "only-cluster" 為前端詞彙（PA3 PortEditor），正規化為 "none"——後端
    # 歷史只收 none，前端送 only-cluster 會 422（PA4 整合修正）。
    expose: Literal["http", "tls", "tcp", "udp", "none"] = "none"

    @model_validator(mode="before")
    @classmethod
    def _normalize_case(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            proto = data.get("protocol")
            if isinstance(proto, str):
                proto = proto.strip().upper()
                data["protocol"] = proto if proto in ("TCP", "UDP") else "TCP"
            expose = data.get("expose")
            if isinstance(expose, str):
                expose = expose.strip().lower()
                if expose == "only-cluster":  # 前端詞彙 → 後端詞彙（PA4）
                    expose = "none"
                if expose in ("http", "tls", "tcp", "udp", "none"):
                    data["expose"] = expose
        return data

    @model_serializer
    def _dump_with_both_keys(self) -> dict:
        # containerPort（argocd_kubectl 讀）與 port（template_ports 讀）同時输出。
        return {
            "name": self.name,
            "containerPort": self.container_port,
            "port": self.container_port,
            "protocol": self.protocol,
            "expose": self.expose,
        }


class RunOptions(BaseModel):
    # WORKPKG-PA1: 接受 int（舊資料 [80]，舊精靈不動照舊可用）與 PortSpec。
    ports: list[int | PortSpec] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    volumes: list[str] = Field(default_factory=list)
    command: list[str] | None = None
    # WORKPKG-CW1: keep terminal（等同 docker run -it）。前端部署精靈的「保持終端」
    # 開關送出 stdin＋tty 兩值；後端 argocd_kubectl 映射為 chart 的 stdin／tty
    # （mode: interactive 等價），並使副本固定 1、停用自動擴縮、不自動補 80 埠。
    stdin: bool = False
    tty: bool = False
    args: list[str] | None = None
    # WORKPKG-BQ1: 部署精靈所選主 port（權威來源為 image config ExposedPorts；
    # 通用規則預選，使用者可改）。None＝由後端以通用規則計算（HTTP 候選優先、
    # 不取 SSH）；deploy 端只接受「在 ports 內且非 SSH」的值，否則忽略改走通用規則。
    primary_port: int | None = None
    # WORKPKG-QP1：CPU request 與 limit 拆分。request 只影響排程 reservation；
    # limit 維持舊公式 min(cpu_millicores*2,32000)m（不動）——應用要用 CPU 時
    # 照樣可以衝到 limit。未填（None）時 request=cpu_millicores（＝舊行為）。
    # tenant shared pool（2000m/node）用 250m request 可塞更多應用。
    cpu_request_millicores: int | None = Field(default=None, gt=0, le=65535)


class AppCreate(BaseModel):
    name: str
    image: str
    os: AppOS = AppOS.LINUX
    mode: AppMode = AppMode.SERVICE
    run_options: RunOptions = Field(default_factory=RunOptions)
    replicas: int = Field(default=1, ge=1, le=20)
    cpu_millicores: int = Field(default=250, ge=50, le=32000)
    memory_mb: int = Field(default=256, ge=64, le=131072)
    persistent: bool = False
    # 工作包 Z／1.11a：部署精靈可帶映像壓缩后大小（MB）；超過方案上限回 422
    image_size_mb: int | None = Field(default=None, ge=1)
    # 工作包 JE／1.37a：docker run 一行指令；後端權威解析＋派送決策
    # （host 層級參數自動改派專屬節點，決策寫入 run_options["dispatch"]）
    docker_run_command: str | None = None
    # 工作包 UC：部署精靈所選方案（plans.yaml id）。提供時後端驗証：
    # 方案存在、租戶資格（requires_verification × trust_level）、每副本資源
    # 上限（limits.container.max）；並存入 run_options["plan"]。
    plan: str | None = None


# ---------- 工作包 JE／1.37a：docker run 解析端點 ----------
class DockerRunParseRequest(BaseModel):
    """部署精靈步驟 4 的解析請求。image_info 省略時以 linux/amd64 假設。"""

    command: str
    image_info: dict | None = None


class DockerRunParseOut(BaseModel):
    run_options: dict
    dispatch: dict
    assumed_image: bool = False  # True＝未提供 image_info，以 linux/amd64 預設


class AppAutoscaling(BaseModel):
    """1.53：PATCH /v1/apps/{id} 接受的 HPA 設定（存入 run_options）.

    工作包 ML：新增 target_utilization（HPA CPU 目標利用率百分比，1–100）。
    未提供時由 router 以預設值 70 補齊（僅當 enabled=True）。
    """

    enabled: bool = False
    min_replicas: int | None = Field(default=None, ge=1, le=20)
    max_replicas: int | None = Field(default=None, ge=1, le=20)
    # 工作包 ML：CPU 目標利用率（%）。前端 AutoScalingPanel 原為唯讀顯示，
    # 後端補欄位後可隨 PATCH 一起送出／編輯。
    target_utilization: int | None = Field(default=None, ge=1, le=100)


# 工作包 ML：HPA 未指定 target_utilization 時的預設目標利用率（%）。
DEFAULT_TARGET_UTILIZATION = 70


class AppUpdate(BaseModel):
    run_options: RunOptions | None = None
    replicas: int | None = Field(default=None, ge=1, le=20)
    cpu_millicores: int | None = Field(default=None, ge=50, le=32000)
    memory_mb: int | None = Field(default=None, ge=64, le=131072)
    # 1.53 DoD：PATCH 亦支援 autoscaling 與 rebalance
    autoscaling: AppAutoscaling | None = None
    rebalance: bool | None = None


class AppOut(BaseModel):
    id: str
    tenant_id: str
    name: str
    image: str
    os: AppOS
    mode: AppMode
    status: AppStatus
    run_options: dict
    replicas: int
    cpu_millicores: int
    memory_mb: int
    persistent: bool
    subdomain: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------- subdomains ----------
class SubdomainCheckOut(BaseModel):
    label: str
    available: bool
    reason: str | None = None


# ---------- registries ----------
class RegistryCreate(BaseModel):
    name: str
    registry_host: str
    # Plaintext credential is forwarded to Secrets Manager by the caller
    # service; this API never stores or returns it.
    secret_ref: str


class RegistryOut(BaseModel):
    id: str
    tenant_id: str
    name: str
    registry_host: str
    secret_ref: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- billing ----------
class BalanceOut(BaseModel):
    tenant_id: str
    balance_cents: int
    low_balance_alert_cents: int


# WORKPKG-BZ2（P0）：TopupRequest 已随 POST /v1/billing/topup 路由一併删除
# （原仅限制 amount_cents ≥ 1、無上限——任何租戶可任意金額入帳）。
# 入帳路徑：checkout（CheckoutRequest）→ webhook（服務商驗章）。


# ---------- abuse ----------
class AbuseReportCreate(BaseModel):
    target_app_id: str | None = None
    reason: str = Field(min_length=1, max_length=4000)
    # 工作包 IM（1.49 檢舉收尾）：可選聯絡方式（email），僅供營運回覆；
    # 不驗證格式、不落 AuditLog 以外欄位。
    reporter_contact: str | None = Field(default=None, max_length=253)


class AbuseReportOut(BaseModel):
    id: str
    reason: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AbuseReportResolve(BaseModel):
    """工作包 NZ（1.49 處理紀錄）：營運結案檢舉。status 只接受 resolved／dismissed。"""

    status: str = Field(pattern="^(resolved|dismissed)$")
    note: str | None = Field(default=None, max_length=2000)


class AdminAbuseReportOut(BaseModel):
    """檢舉的營運視圖（含處理紀錄欄位，1.49 DoD「處理紀錄」）。"""

    id: str
    reporter: str | None = None
    target_tenant_id: str | None = None
    target_app_id: str | None = None
    reason: str
    status: str
    created_at: datetime
    handled_by: str | None = None
    resolved_at: datetime | None = None

    model_config = {"from_attributes": True}


# ---------- misc ----------
class HealthOut(BaseModel):
    # JG-08（WORKPKG-MD）：/health 不再回版本號（減少堆疊版本暴露面）；
    # k8s readiness／liveness probe 只依赖状态码，不受影响。
    status: str = "ok"


# ---------- 1.53 preview ----------
class PreviewRequest(BaseModel):
    """Candidate change for PATCH /v1/apps/{id}:preview. Mirrors AppUpdate."""

    replicas: int | None = Field(default=None, ge=1, le=20)
    cpu_millicores: int | None = Field(default=None, ge=50, le=32000)
    memory_mb: int | None = Field(default=None, ge=64, le=131072)


class QuotaCheck(BaseModel):
    """Per-resource quota check result for a preview."""

    resource: str  # apps | cpu | memory
    current_total: int
    proposed_total: int
    quota: int
    ok: bool
    over_by: int = 0


class CostDelta(BaseModel):
    """Monthly cost change in cents for a preview."""

    current_cents: int
    proposed_cents: int
    delta_cents: int


class PreviewOut(BaseModel):
    app_id: str
    quota_checks: list[QuotaCheck]
    cost: CostDelta
    quota_ok: bool
    hpa_enabled: bool = False
    rejected_reason: str | None = None


# ---------- 1.54 admin ----------
class NodeOut(BaseModel):
    id: str
    name: str
    instance_type: str
    status: str
    cpu_capacity_millicores: int
    memory_capacity_mb: int
    # 1.54 DoD：要求與實際用量、Pod 分佈
    cpu_used_millicores: int = 0
    memory_used_mb: int = 0
    pod_count: int = 0
    # WORKPKG-QJ1：pod 計數分流——用戶 pod（租戶 ns ``t-`` 開頭）／系統 pod
    # （其余）；optional、預設 0＝無資料，向後相容舊 client；總數＝pod_count
    pod_count_user: int = 0
    pod_count_system: int = 0
    # WORKPKG-W3（UA10-B1）：pod requests 加總（cluster 同步聚合；
    # optional、預設 0＝無資料，向後相容舊 client）
    cpu_requested_millicores: int = 0
    memory_requested_mb: int = 0
    # 支援 KVM（Kata 隔離）＝可跑租戶容器；舊資料預設 False
    kvm: bool = False
    zone: str | None = None

    model_config = {"from_attributes": True}


class NodePodOut(BaseModel):
    """WORKPKG-W3（UA10-B2）：GET /v1/admin/nodes/{node_id}/pods 的單筆 pod。

    ``cpu_millicores``／``memory_mb``＝該 pod 所有容器 ``resources.requests``
    加總（0＝未声明）。``app_id`` 取 pod label ``hwyuan.uk/app-id``；
    ``tenant_id`` 先以 app_id join apps 表、再以 namespace join tenants 表
    解析，無租戶屬性時為 None（平台／系統 pod 如實為 null，不猜測）。
    含 Succeeded／Failed pod（``phase`` 如實回報，前端自決顯示與否）。
    """

    name: str
    namespace: str
    phase: str
    cpu_millicores: int = 0
    memory_mb: int = 0
    app_id: str | None = None
    tenant_id: str | None = None
    # 人看得懂的歸屬：租戶帳號名與應用名（無法解析為 None）
    tenant_name: str | None = None
    app_name: str | None = None


class ControlPlaneNodeOut(BaseModel):
    """WORKPKG-W3（UA10-B5）：控制節點（control-plane 角色）即時狀態。

    欄位語意見 ``app/services/control_plane.py`` 模組說明；``None``＝
    無法判定（如實回報，不以示意值冒充）。``last_s3_snapshot``：K8s API
    無此資訊（AWS 侧），一律 None。
    """

    name: str
    zone: str | None = None
    ready: bool = False
    api_ok: bool | None = None
    etcd_ok: bool | None = None
    volume_gb: float | None = None
    last_s3_snapshot: str | None = None


class PlatformPodOut(BaseModel):
    """WORKPKG-W3（UA10-B5）：kube-system 平台 pod（控制面元件健康代理）。"""

    name: str
    namespace: str = "kube-system"
    phase: str = ""
    ready: bool = False
    restarts: int = 0


class ControlPlaneOut(BaseModel):
    """GET /v1/admin/control-plane 回應（即時查集群、不落 DB）。

    ``errors``＝各步失敗原因（graceful degradation：單步失敗不影響其他
    欄位，如實回報）。
    """

    nodes: list[ControlPlaneNodeOut] = []
    platform_pods: list[PlatformPodOut] = []
    errors: list[str] = []


class AsgOut(BaseModel):
    id: str
    asg_name: str
    min_size: int
    max_size: int
    desired_size: int
    instance_type: str
    node_ids: list

    model_config = {"from_attributes": True}


class AsgUpdate(BaseModel):
    min_size: int | None = Field(default=None, ge=0)
    max_size: int | None = Field(default=None, ge=0)
    desired_size: int | None = Field(default=None, ge=0)


class RebalanceRequest(BaseModel):
    """Rebalance request: optionally restrict to one ASG / node pool.

    1.54 DoD actions：plan（預設，僅建議）、execute（立即執行）、
    pause（暫停）、resume（恢復）；threshold_percent 改動觸發
    rebalance 建議的利用率門檻（持久化於 rebalance_states）。
    """

    asg_name: str | None = None
    reason: str = ""
    action: Literal["plan", "execute", "pause", "resume"] = "plan"
    threshold_percent: int | None = Field(default=None, ge=1, le=100)


class RebalanceOut(BaseModel):
    action: str
    candidates: list[dict]
    audit_log_id: str
    # 1.54：門檻與暫停狀態一併回報
    threshold_percent: int | None = None
    paused: bool = False
    # 工作包 MF：execute 的實際搬移結果（plan 時為空 list）
    moves: list[dict] = []
    moved_nodes: list[str] = []


# ---------- WORKPKG-PN1 殭屍／舊 Pod 清理 ----------
class CleanupRequest(BaseModel):
    """POST /v1/admin/cleanup request body。

    ``dry_run`` 預設 true：只列候選不刪；explicit false 才實際刪除。
    """

    dry_run: bool = True


class CleanupCandidateOut(BaseModel):
    """清理候選項（reason ∈ failed_pod／succeeded_pod／orphan_pod／
    stuck_terminating／failed_job；age 為秒）。"""

    ns: str
    name: str
    reason: str
    age: int
    kind: str = "pod"


class CleanupDeletedOut(BaseModel):
    """實際刪除結果項（status ∈ deleted／failed；dry_run 時deleted 為空）。"""

    ns: str
    name: str
    reason: str
    kind: str = "pod"
    status: str
    error: str | None = None


class CleanupOut(BaseModel):
    dry_run: bool
    candidates: list[CleanupCandidateOut]
    deleted: list[CleanupDeletedOut]
    errors: list[str] = []
    audit_log_id: str


# ---------- 1.62 stacks ----------
class StackServiceVolumeIn(BaseModel):
    """WORKPKG-PR5：服務層 volume 挂载（compose volumes → chart values）。

    ``type``：``persistent``（named volume → PVC，服務渲染為 StatefulSet＋
    volumeClaimTemplates）或 ``emptyDir``（host path／anonymous volume →
    暫時性空目錄）。``source`` 保留供 compose.yaml 匯出 round-trip
    （host path／volume 名）。
    """

    name: str = ""
    path: str = Field(pattern=r"^/")
    type: str = Field(default="emptyDir", pattern="^(emptyDir|persistent)$")
    size_mb: int = Field(default=1024, ge=0)
    read_only: bool = False
    source: str = ""


class StackServiceIn(BaseModel):
    name: str
    image: str
    replicas: int = Field(default=1, ge=1, le=20)
    # WORKPKG-QD1：stack 服務預設預留 250m→100m（limit 仍由公式 min(cpu*2,32000) 計算）。
    cpu_millicores: int = Field(default=100, ge=50, le=32000)
    memory_mb: int = Field(default=256, ge=64, le=131072)
    # WORKPKG-BZ7：compose 的 command 可為字串或串列（definition 原樣保留）。
    command: list[str] | str | None = None
    env: dict[str, str] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    # WORKPKG-BZ7：容器埠（compose ports 尾段），部署 worker 據此渲染
    # Service／IngressRoute（空時以映像 EXPOSE 補）。
    container_ports: list[int] = Field(default_factory=list)
    # WORKPKG-PR5：compose 服務層 volumes 挂载（此前在 schema 層被靜默
    # 丢棄——USER-JOURNEY-4 P1-2）。
    volumes: list[StackServiceVolumeIn] = Field(default_factory=list)


class StackVolumeIn(BaseModel):
    name: str
    size_mb: int = Field(default=1024, ge=1)
    persistent: bool = True


class StackCreate(BaseModel):
    name: str
    # WORKPKG-BZ7：兩種輸入——services（商店式）或 compose（docker-compose
    # JSON，走 compose_convert 轉換）；至少一種非空（router 驗證，空→400）。
    services: list[StackServiceIn] = Field(default_factory=list)
    volumes: list[StackVolumeIn] = Field(default_factory=list)
    compose: dict | None = None


class StackUpdate(BaseModel):
    services: list[StackServiceIn] | None = Field(default=None, min_length=1)
    volumes: list[StackVolumeIn] | None = None


class StackOut(BaseModel):
    id: str
    tenant_id: str
    name: str
    definition: dict
    status: str
    created_at: datetime
    updated_at: datetime
    # 服務名 → 公開網址主機名；內部服務（資料庫等）不在其中
    service_urls: dict[str, str] = Field(default_factory=dict)
    # 服務名 → 對應的應用 id（可開 /apps/{id} 詳情頁、終端、日誌）
    service_app_ids: dict[str, str] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class StackDeploymentOut(BaseModel):
    """部署任務（WORKPKG-BZ7）：202 回任務實體，供前端輪詢。"""

    id: str
    stack_id: str
    status: str
    phase: str
    error: str
    services: list = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None = None

    model_config = {"from_attributes": True}


class StackCreateAccepted(StackOut):
    """POST /v1/stacks（及 :deploy）202 回應：stack＋部署任務 id。"""

    deployment_id: str


class StackDiffOut(BaseModel):
    stack_id: str
    added: list[str]
    removed: list[str]
    changed: list[dict]
    volume_added: list[str]
    volume_removed: list[str]


class StackConvertRequest(BaseModel):
    """docker-compose style input for /v1/stacks:convert."""

    compose: dict  # {"services": {...}, "volumes": {...}}


class StackDeleteOut(BaseModel):
    stack_id: str
    deleted: bool
    persistent_volumes: list[str]


# ---------- 2.4 custom domains ----------
class DomainCreate(BaseModel):
    domain: str


class DomainOut(BaseModel):
    id: str
    tenant_id: str
    app_id: str
    domain: str
    verification_token: str
    status: str
    txt_verified_at: datetime | None = None
    cname_verified_at: datetime | None = None
    certificate_ref: str | None = None
    # WORKPKG-PR6：ACM 憑證真實狀態與 validation CNAME（P1-3）、
    # CNAME 目標（P1-2，model property）。
    cert_status: str | None = None
    cert_validation_name: str | None = None
    cert_validation_value: str | None = None
    cname_target: str = ""
    last_error: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class DomainVerifyOut(BaseModel):
    domain_id: str
    domain: str
    status: str
    detail: str


# ---------- 2.5 usage summary ----------
class UsageTotalsOut(BaseModel):
    cpu_core_hours: float
    memory_gb_hours: float
    storage_gb_hours: float
    network_gb: float
    cost_cents: int


class UsageAppOut(BaseModel):
    app_id: str
    app_name: str
    cpu_core_hours: float
    memory_gb_hours: float
    storage_gb_hours: float
    network_gb: float
    cost_cents: int


class UsageSummaryOut(BaseModel):
    tenant_id: str
    period_start: datetime
    period_end: datetime
    totals: UsageTotalsOut
    apps: list[UsageAppOut]
    plan_code: str | None = None
    plan_base_price_cents: int = 0
    estimated_total_cents: int = 0


# ---------- 2.6 compose advanced ----------
class ComposeValidateRequest(BaseModel):
    """docker-compose style input for /v1/compose/validate."""

    compose: dict


class ComposeEntryOut(BaseModel):
    service: str
    field: str
    status: str  # mapped | adjusted | noted | blocked
    detail: str


class ComposeValidateOut(BaseModel):
    services: list[ComposeEntryOut]
    blocked: list[ComposeEntryOut]
    ok: bool


class ComposeConvertOut(BaseModel):
    definition: dict
    entries: list[ComposeEntryOut]


# ---------- 2.7 git builds ----------
class BuildCreate(BaseModel):
    repo_url: str
    # 工作包 CQ1：repo_ref／context 改可空——None＝「未指定」，由
    # services.builds.register_build 從 repo_url 的 /tree/<ref>/<path>
    # 推導（ref＝URL 分支；context／dockerfile 依子目錄慣例）；明確給值優先。
    repo_ref: str | None = None
    context: str | None = None
    dockerfile: str | None = None
    image_name: str = "app"


class BuildOut(BaseModel):
    id: str
    tenant_id: str
    repo_url: str
    repo_ref: str
    context: str
    dockerfile: str | None
    image_name: str
    status: str
    image_digest: str | None = None
    # 工作包 CU1：成功建置的完整 ECR 映像引用（``<registry>/tenants/<ns>/<image>@<digest>``），
    # 前端「以此映像部署」直接带此值连到 /deploy?image=…（digest 已锁定）。
    image_uri: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- 工作包 Z：2.3 濫用防護進階 ----------
class HighRiskImageOut(BaseModel):
    pattern: str
    reason: str
    severity: str


class CheckImageRequest(BaseModel):
    image: str = Field(min_length=1, max_length=512)


class CheckImageOut(BaseModel):
    image: str
    high_risk: bool
    matched: HighRiskImageOut | None = None


class AlertCheckRequest(BaseModel):
    metric: str  # egress | cpu
    value: float
    duration_minutes: float | None = None


class AlertCheckOut(BaseModel):
    alerted: bool
    alert_type: str | None = None
    threshold: float | None = None
    value: float
    detail: str


class PhoneStartRequest(BaseModel):
    phone: str = Field(min_length=8, max_length=20)


class PhoneStartOut(BaseModel):
    verification_id: str
    phone: str
    expires_in_seconds: int
    delivery: str = "mock"  # skeleton：不真送 SMS


class PhoneVerifyRequest(BaseModel):
    code: str = Field(min_length=4, max_length=8)


class PhoneVerifyOut(BaseModel):
    verified: bool
    trust_level: str
    verified_at: datetime


# ---------- 工作包 Z：1.11a 儲存與映像大小上限 ----------
class PlanLimitsOut(BaseModel):
    plan_id: str
    image_max_size_mb: int | None = None
    volume_max_size_gib: int | None = None
    requests_storage_gib: int | None = None


# ---------- 工作包 UC：方案清單（GET /v1/plans，資料源 data/plans.yaml） ----------
class PlanOut(BaseModel):
    """單個方案（plans.yaml 一笔）的對外视图。

    ``price_cents`` 為月基本價（分）；``null``＝價格待確认（任務 3.10，
    plans.yaml 現况全部為 null）——前端據此顯示空狀態，不得自造數字。
    ``max_cpu_millicores``／``max_memory_mb`` 為單一副本資源上限
    （limits.container.max 換算），供部署精灵滑杆與後端驗証共用同一數據源。
    """

    id: str
    name: str
    tier: str
    requires_verification: bool
    price_cents: int | None = None
    max_external_ports: int
    image_max_size_mb: int
    volume_max_size_gib: int | None = None
    max_custom_domains: int | None = None
    max_cpu_millicores: int
    max_memory_mb: int
    quota: dict = Field(default_factory=dict)


class PlanListOut(BaseModel):
    count: int
    plans: list[PlanOut]


class QuotaCheckRequest(BaseModel):
    kind: str  # image | volume
    size: int = Field(ge=1)


class QuotaCheckOut(BaseModel):
    ok: bool
    kind: str
    size: int
    limit: int
    unit: str


# ---------- 工作包 Z：1.47 金流路由 ----------
class CheckoutRequest(BaseModel):
    amount_cents: int = Field(ge=1)


class CheckoutOut(BaseModel):
    order_id: str
    checkout_url: str
    amount_cents: int
    status: str


class WebhookRequest(BaseModel):
    payload: dict
    signature: str


class WebhookOut(BaseModel):
    credited: bool
    order_id: str | None = None
    balance_cents: int | None = None


class RefundRequest(BaseModel):
    order_id: str = Field(min_length=1, max_length=128)
    amount_cents: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=500)


class RefundOut(BaseModel):
    refunded: bool
    order_id: str
    amount_cents: int
    balance_cents: int


# ---------- 1.43（工作包 MJ）：restart / run-job / metrics ----------
class AppRestartOut(BaseModel):
    """``POST /v1/apps/{id}:restart`` 的回應。

    ``synced`` 為 best-effort Argo CD（memory backend 預設）同步結果；
    ``restart_count`` 為累計重啟次數（存於 run_options）。
    ``cluster``（工作包 V4）為真集群重啟結果：``K8S_APP_OPS_BACKEND=kubectl``
    時含 ``method``（rollout-restart／delete-pod）、``deployment``、
    ``pods_before``／``pods_after``（name＋uid＋phase，UID 換新即真重建的
    證據）；mock backend 時為 ``None``（骨架行為，只計數）。
    """

    app_id: str
    status: AppStatus
    restart_count: int
    restarted_at: datetime
    synced: bool
    cluster: dict | None = None
    pending: bool = False  # CH1：真集群重啟改 202 快速返回；背景 worker 完成後寫結果



class AppEventOut(BaseModel):
    """CH1：應用事件 history 列（AuditLog 映射；前端事件區 seeding 用）。"""

    id: str
    time: str
    type: str
    detail: str = ""

class RunJobRequest(BaseModel):
    """``POST /v1/apps/{id}:run-job`` 的可選请求_body（工作包 V4）。

    ``command``：覆寫 Job 容器 command（例如 ``["/bin/sh","-c","echo ok"]``）；
    不填则用映像預設 entrypoint。``timeout_s``：同步等待 Job 終態的上限
    （逾時回 ``running``＋``detail.result.timeout=true``，Job 续於集群跑）。
    """

    command: list[str] | None = None
    timeout_s: int = Field(default=90, ge=5, le=300)


class JobRunOut(BaseModel):
    """``POST /v1/apps/{id}:run-job`` 建立的 job 執行記錄。"""

    id: str
    tenant_id: str
    app_id: str
    status: JobRunStatus
    detail: dict
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None

    model_config = {"from_attributes": True}


class MetricsPoint(BaseModel):
    """metrics 時間序列上的單一計費週期聚合點（源自 usage_records）。"""

    period_start: datetime
    period_end: datetime
    cpu_core_hours: float
    memory_gb_hours: float
    storage_gb_hours: float
    network_gb: float
    cost_cents: int


class AppMetricsOut(BaseModel):
    """``GET /v1/apps/{id}/metrics``：從 DB（usage_records＋App 配置）聚合。

    骨架階段无即時叢集指標（portal reads its own DB only，與 usage 服務一致）；
    ``series`` 為時間序列（供前端 CPU／用量曲線），``allocation`` 為当前配置。
    """

    app_id: str
    app_name: str
    status: AppStatus
    window_start: datetime
    window_end: datetime
    days: int
    allocation: dict
    totals: UsageTotalsOut
    series: list[MetricsPoint]


# ---------- 工作包 RP（限定 email 註冊）：admin 邀請端點 ----------
class InviteCreate(BaseModel):
    """POST /v1/admin/invites 請求體。"""

    email: str


class InviteOut(BaseModel):
    """邀请结果（临时密码经 Cognito 邀请流程交付；此响应不含金鑰明文）。"""

    email: str
    username: str
    sub: str
    status: str
    created_at: str
    backend: str
    audit_log_id: str | None = None