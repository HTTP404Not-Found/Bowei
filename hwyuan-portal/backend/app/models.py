"""Data models (task 1.32).

Tables: tenants (with trust_level), apps (os, mode, run_options),
subdomains (unique + reserved words + release time), registries,
image_imports, plans, usage_records, wallet, audit_logs, abuse_reports.
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TrustLevel(str, enum.Enum):
    """Tenant trust level; gates outbound network policy and plans."""

    NEW = "new"          # just created, restricted
    STANDARD = "standard"
    TRUSTED = "trusted"


class AppOS(str, enum.Enum):
    LINUX = "linux"
    WINDOWS = "windows"


class AppMode(str, enum.Enum):
    """Deployment mode of the app."""

    SERVICE = "service"   # long-running service
    JOB = "job"           # run to completion
    INTERACTIVE = "interactive"


class AppStatus(str, enum.Enum):
    CREATING = "creating"
    RUNNING = "running"
    STOPPED = "stopped"
    ERROR = "error"
    DELETING = "deleting"


class SubdomainStatus(str, enum.Enum):
    ACTIVE = "active"
    IN_RECOVERY = "in_recovery"  # released, waiting out the retention window
    RECLAIMED = "reclaimed"


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    namespace: Mapped[str] = mapped_column(String(63), unique=True)
    trust_level: Mapped[TrustLevel] = mapped_column(
        Enum(TrustLevel, native_enum=False), default=TrustLevel.NEW
    )
    cognito_sub: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    plan_id: Mapped[str | None] = mapped_column(ForeignKey("plans.id"), nullable=True)
    quota_apps: Mapped[int] = mapped_column(Integer, default=5)
    quota_cpu: Mapped[int] = mapped_column(Integer, default=2000)   # millicores
    quota_memory_mb: Mapped[int] = mapped_column(Integer, default=2048)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    apps: Mapped[list["App"]] = relationship(back_populates="tenant")
    wallet: Mapped["Wallet | None"] = relationship(
        back_populates="tenant", uselist=False, cascade="all, delete-orphan"
    )


class Plan(Base):
    __tablename__ = "plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    price_cents: Mapped[int] = mapped_column(Integer, default=0)  # monthly base price
    quota_apps: Mapped[int] = mapped_column(Integer, default=5)
    quota_cpu: Mapped[int] = mapped_column(Integer, default=2000)
    quota_memory_mb: Mapped[int] = mapped_column(Integer, default=2048)
    min_trust_level: Mapped[TrustLevel] = mapped_column(
        Enum(TrustLevel, native_enum=False), default=TrustLevel.STANDARD
    )
    windows_supported: Mapped[bool] = mapped_column(Boolean, default=False)


class App(Base):
    __tablename__ = "apps"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(63))
    image: Mapped[str] = mapped_column(String(512))
    image_digest: Mapped[str | None] = mapped_column(String(128), nullable=True)
    os: Mapped[AppOS] = mapped_column(Enum(AppOS, native_enum=False), default=AppOS.LINUX)
    mode: Mapped[AppMode] = mapped_column(
        Enum(AppMode, native_enum=False), default=AppMode.SERVICE
    )
    status: Mapped[AppStatus] = mapped_column(
        Enum(AppStatus, native_enum=False), default=AppStatus.CREATING
    )
    run_options: Mapped[dict] = mapped_column(JSON, default=dict)
    # run_options: ports, env, volumes, resources, replicas, autoscaling, ...
    replicas: Mapped[int] = mapped_column(Integer, default=1)
    cpu_millicores: Mapped[int] = mapped_column(Integer, default=250)
    memory_mb: Mapped[int] = mapped_column(Integer, default=256)
    persistent: Mapped[bool] = mapped_column(Boolean, default=False)
    subdomain: Mapped[str | None] = mapped_column(String(63), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="apps")


class Subdomain(Base):
    """Subdomain registry (task 1.39).

    label is unique; reserved labels are refused at allocation time;
    after an app is deleted the row moves to IN_RECOVERY with a
    recoverable_at timestamp and may only be reused after that.
    """

    __tablename__ = "subdomains"
    __table_args__ = (UniqueConstraint("label", name="uq_subdomains_label"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    label: Mapped[str] = mapped_column(String(63), unique=True, index=True)
    fqdn: Mapped[str] = mapped_column(String(253))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    app_id: Mapped[str | None] = mapped_column(ForeignKey("apps.id"), nullable=True)
    status: Mapped[SubdomainStatus] = mapped_column(
        Enum(SubdomainStatus, native_enum=False), default=SubdomainStatus.ACTIVE
    )
    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    recoverable_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Registry(Base):
    """Tenant registry credential. Secret material lives in AWS Secrets
    Manager; only the reference is stored here (task 1.36b)."""

    __tablename__ = "registries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    registry_host: Mapped[str] = mapped_column(String(253))
    secret_ref: Mapped[str] = mapped_column(String(253))  # Secrets Manager ARN/name
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ImageImport(Base):
    __tablename__ = "image_imports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    source_image: Mapped[str] = mapped_column(String(512))
    digest: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class UsageRecord(Base):
    __tablename__ = "usage_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    app_id: Mapped[str | None] = mapped_column(ForeignKey("apps.id"), nullable=True)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cpu_core_hours: Mapped[float] = mapped_column(default=0.0)
    memory_gb_hours: Mapped[float] = mapped_column(default=0.0)
    storage_gb_hours: Mapped[float] = mapped_column(default=0.0)
    network_gb: Mapped[float] = mapped_column(default=0.0)
    cost_cents: Mapped[int] = mapped_column(Integer, default=0)


class Wallet(Base):
    __tablename__ = "wallet"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), unique=True, index=True
    )
    balance_cents: Mapped[int] = mapped_column(Integer, default=0)
    low_balance_alert_cents: Mapped[int] = mapped_column(Integer, default=1000)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="wallet")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str | None] = mapped_column(
        ForeignKey("tenants.id"), nullable=True, index=True
    )
    actor: Mapped[str] = mapped_column(String(128))  # cognito sub or "system"
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str | None] = mapped_column(String(253), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now(), index=True
    )  # 2.23：purge 批次刪除依據（retention-policy.md §3.6.2）


class AbuseReport(Base):
    __tablename__ = "abuse_reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    reporter: Mapped[str | None] = mapped_column(String(253), nullable=True)
    target_tenant_id: Mapped[str | None] = mapped_column(
        ForeignKey("tenants.id"), nullable=True
    )
    target_app_id: Mapped[str | None] = mapped_column(
        ForeignKey("apps.id"), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # 工作包 NZ（1.49 處理紀錄收尾）：營運結案欄位（admin :resolve 端點寫入）。
    handled_by: Mapped[str | None] = mapped_column(String(253), nullable=True, default=None)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)


class PhoneVerification(Base):
    """手機驗證（OTP skeleton，工作包 Z／任務 2.3）。

    驗證碼只存 SHA-256 雜湊；``verified_at`` 為 None 即 pending。
    同一租戶重新 start 時舊記錄立即過期（只有一筆有效）。
    """

    __tablename__ = "phone_verifications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True
    )
    phone_number: Mapped[str] = mapped_column(String(32))
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class Node(Base):
    """Cluster node inventory for the operator API (task 1.54).

    In production this is synced from the cluster / ASG; the portal keeps
    its own record so the admin API and rebalance planning have a source.
    """

    __tablename__ = "nodes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    instance_type: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(32), default="active")
    # active | cordoned | draining | removed（1.54：cordon/drain 端點）
    cpu_capacity_millicores: Mapped[int] = mapped_column(Integer, default=8000)
    memory_capacity_mb: Mapped[int] = mapped_column(Integer, default=32768)
    # 1.54 DoD：要求與實際用量、Pod 分佈（production 由 cluster 同步）
    cpu_used_millicores: Mapped[int] = mapped_column(Integer, default=0)
    memory_used_mb: Mapped[int] = mapped_column(Integer, default=0)
    pod_count: Mapped[int] = mapped_column(Integer, default=0)
    # WORKPKG-QJ1：pod 計數分流——用戶 pod（租戶 ns ``t-`` 開頭）與系統 pod
    # （其余）；總數＝pod_count（向後相容，default 0＝尚未同步）
    pod_count_user: Mapped[int] = mapped_column(Integer, default=0)
    pod_count_system: Mapped[int] = mapped_column(Integer, default=0)
    # WORKPKG-W3（UA10-B1）：pod requests 加總（node_sync 聚合各 pod
    # resources.requests；0＝無資料／尚未同步，向後相容）
    cpu_requested_millicores: Mapped[int] = mapped_column(Integer, default=0)
    memory_requested_mb: Mapped[int] = mapped_column(Integer, default=0)
    # 節點是否支援 KVM（Kata 虛擬機隔離）：只有這類節點能跑租戶容器。
    # node_sync 由 label node-restriction.kubernetes.io/kvm=true 判定。
    kvm: Mapped[bool] = mapped_column(Boolean, default=False)
    zone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AutoscalingGroup(Base):
    """Auto Scaling group record (task 1.54)."""

    __tablename__ = "autoscaling_groups"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    asg_name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    min_size: Mapped[int] = mapped_column(Integer, default=1)
    max_size: Mapped[int] = mapped_column(Integer, default=10)
    desired_size: Mapped[int] = mapped_column(Integer, default=1)
    instance_type: Mapped[str] = mapped_column(String(64), default="")
    node_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class Stack(Base):
    """Multi-service stack owned by a tenant (task 1.62).

    definition: {"services": [...], "volumes": [...]}; see schemas.py.
    """

    __tablename__ = "stacks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(63))
    definition: Mapped[dict] = mapped_column(JSON, default=dict)
    # WORKPKG-BZ7：狀態機 pending → running／error（舊預設 "active" 從未部署；
    # 現在 POST /v1/stacks 先寫 pending，背景部署 worker 推進到 running／error）。
    status: Mapped[str] = mapped_column(String(32), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class StackDeployment(Base):
    """Stack 部署任務（WORKPKG-BZ7）：``POST /v1/stacks`` 202 後面的非同步實體。

    status：``pending`` → ``deploying`` → ``succeeded`` | ``failed``；
    ``phase`` 記錄當前階段（mirror:<svc>／apply:<svc>／waiting-health）；
    ``services`` 為每個服務的結果摘要（name／image／application／ports／status）。
    前端輪詢 ``GET /v1/stacks/{id}/deployments`` 或 stack 本身 status。
    """

    __tablename__ = "stack_deployments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    stack_id: Mapped[str] = mapped_column(ForeignKey("stacks.id"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    phase: Mapped[str] = mapped_column(String(128), default="")
    error: Mapped[str] = mapped_column(String(512), default="")
    services: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# ---------- 2.4 custom domains ----------
class DomainStatus(str, enum.Enum):
    """Custom domain state machine (task 2.4).

    pending_verification -> verified (TXT ownership OK)
                        -> active (CNAME points at the platform ingress
                                   and the certificate step is done)
    failed is terminal for a given attempt; the tenant may delete and
    re-add the domain to retry.
    """

    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    ACTIVE = "active"
    FAILED = "failed"


class CustomDomain(Base):
    """Tenant-owned custom domain bound to an app (task 2.4).

    Verification flow: TXT record ``_hwyuan-verify.<domain>`` must equal
    ``verification_token``; afterwards a CNAME for ``<domain>`` must point
    at the configured platform ingress target. Certificate issuance
    (ACM + NLB SNI, or an approved Let's Encrypt flow) is a pluggable hook
    (``services.domains.set_certificate_provisioner``); the skeleton does
    not call AWS (offline environment).
    """

    __tablename__ = "custom_domains"
    __table_args__ = (UniqueConstraint("domain", name="uq_custom_domains_domain"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    app_id: Mapped[str] = mapped_column(ForeignKey("apps.id"), index=True)
    domain: Mapped[str] = mapped_column(String(253), unique=True, index=True)
    verification_token: Mapped[str] = mapped_column(String(64))
    status: Mapped[DomainStatus] = mapped_column(
        Enum(DomainStatus, native_enum=False),
        default=DomainStatus.PENDING_VERIFICATION,
    )
    txt_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cname_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    certificate_ref: Mapped[str | None] = mapped_column(String(253), nullable=True)
    # WORKPKG-PR6 P1-3：ACM 憑證真實狀態與 DNS validation CNAME（DomainOut
    # 曝光；ISSUED 才標 active，名實相符）。
    cert_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cert_validation_name: Mapped[str | None] = mapped_column(String(253), nullable=True)
    cert_validation_value: Mapped[str | None] = mapped_column(String(253), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    @property
    def cname_target(self) -> str:
        """WORKPKG-PR6 P1-2：用戶應指向的 CNAME 目標（DomainOut 曝光；不入庫）。"""
        from app.config import settings

        return settings.custom_domain_cname_target


# ---------- 1.34 catalog Docker Hub 搜尋快取（PostgreSQL） ----------
class CatalogCacheEntry(Base):
    """Docker Hub search results cache (task 1.34 DoD：快取於 PostgreSQL).

    Rows survive process restarts and are shared across portal-api replicas,
    replacing the previous in-memory ``dict`` cache. ``cache_key`` is
    ``"<query>|<limit>"`` and unique; ``expires_at`` drives the TTL.
    """

    __tablename__ = "catalog_cache_entries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    cache_key: Mapped[str] = mapped_column(String(253), unique=True, index=True)
    query: Mapped[str] = mapped_column(String(200))
    result_limit: Mapped[int] = mapped_column(Integer)
    results: Mapped[list] = mapped_column(JSON, default=list)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


# ---------- 2.7 git repo builds ----------
class BuildStatus(str, enum.Enum):
    """Build job state machine (task 2.7).

    queued -> building -> pushing -> succeeded | failed
    queued -> cancelled (only before the builder picks the job up)
    """

    QUEUED = "queued"
    BUILDING = "building"
    PUSHING = "pushing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BuildJob(Base):
    """Register a public Git repository and build it (task 2.7).

    Production runs BuildKit inside Kata and pushes to
    ``tenants/<namespace>/`` deploying by digest; the portal skeleton
    records the job and delegates execution to an injectable runner
    (``services.builds.set_build_runner``). No network access happens in
    the portal process itself.
    """

    __tablename__ = "build_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    repo_url: Mapped[str] = mapped_column(String(512))
    repo_ref: Mapped[str] = mapped_column(String(253), default="main")
    context: Mapped[str] = mapped_column(String(253), default=".")
    dockerfile: Mapped[str | None] = mapped_column(String(253), nullable=True)
    image_name: Mapped[str] = mapped_column(String(253), default="app")
    status: Mapped[BuildStatus] = mapped_column(
        Enum(BuildStatus, native_enum=False), default=BuildStatus.QUEUED
    )
    image_digest: Mapped[str | None] = mapped_column(String(253), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


# ---------- 1.54 rebalance 控制狀態（工作包 CO） ----------
class RebalanceState(Base):
    """Rebalance pause/threshold state (task 1.54 DoD：改門檻、暫停與恢復).

    ``scope`` is ``"global"`` or an ASG name; one row per scope.
    """

    __tablename__ = "rebalance_states"
    __table_args__ = (UniqueConstraint("scope", name="uq_rebalance_states_scope"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    scope: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    threshold_percent: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


# ---------- 2.23 日誌與稽核保留（工作包 IN；retention-policy.md §3.6.2） ----------
class RetentionPolicy(Base):
    """一類別（Loki／Flow Logs／CloudTrail／audit_logs…）之保留政策。

    ``retention_days`` 為 null 表示不自動刪除（如帳務）；``delete_method``
    標示由誰執行刪除（compactor／lifecycle／log_retention／purge_job／manual）。
    預設值皆為【推定】，法規需求待確認（retention-policy.md §7）。
    """

    __tablename__ = "retention_policies"
    __table_args__ = (
        UniqueConstraint("category", name="uq_retention_policies_category"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    category: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    retention_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    delete_method: Mapped[str] = mapped_column(String(32))
    legal_hold: Mapped[bool] = mapped_column(Boolean, default=False)
    hold_case: Mapped[str | None] = mapped_column(String(128), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class PurgeRun(Base):
    """一次 purge 執行記錄（dry-run 也算一筆；deleted_rows 為符合條件筆數）。"""

    __tablename__ = "purge_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    category: Mapped[str] = mapped_column(String(64), index=True)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class LegalHold(Base):
    """法律保留（retention-policy.md §5）：生效中暫停自動刪除。

    ``scope_type`` 為 ``tenant``（须附 tenant_id）或 ``platform``（全平台）；
    ``released_at`` 為 null 表示生效中。僅營運者得設定與解除。
    """

    __tablename__ = "legal_holds"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    case_number: Mapped[str] = mapped_column(String(128), index=True)
    scope_type: Mapped[str] = mapped_column(String(16), default="tenant")
    tenant_id: Mapped[str | None] = mapped_column(
        ForeignKey("tenants.id"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# ---------- 1.43（工作包 MJ）：应用 job 执行记录 ----------
class JobRunStatus(str, enum.Enum):
    """Job 執行狀態機（骨架：queued 由 operator 端接手執行）。

    queued -> running -> succeeded | failed
    """

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class JobRun(Base):
    """一次 ``POST /v1/apps/{id}:run-job`` 的執行記錄（task 1.43／工作包 MJ）。

    Portal 只記錄意圖與狀態（DB 為 source of truth）；實際執行由
    operator／reconciler 端接手（與 app_reconciler 相同的委派邊界）。
    ``detail`` 記錄派送時的应用快照（mode、image 等）。
    """

    __tablename__ = "job_runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    app_id: Mapped[str] = mapped_column(ForeignKey("apps.id"), index=True)
    status: Mapped[JobRunStatus] = mapped_column(
        Enum(JobRunStatus, native_enum=False), default=JobRunStatus.QUEUED
    )
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
