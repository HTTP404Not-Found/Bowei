"""Application configuration.

All secrets (Cognito client id/secret, DB credentials, ...) come from
environment variables or AWS Secrets Manager at deploy time.
Nothing is hardcoded here.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return int(raw)


@dataclass(frozen=True)
class Settings:
    app_name: str = "hwyuan-portal-api"
    # Database: production uses RDS PostgreSQL; sqlite is allowed for local
    # development and tests only.
    database_url: str = field(
        default_factory=lambda: os.environ.get("DATABASE_URL", "sqlite:///./dev.db")
    )

    # Cognito (user pool for tenants, operator pool for admin).
    # No secret material is stored in this file.
    cognito_region: str = field(default_factory=lambda: os.environ.get("COGNITO_REGION", ""))
    cognito_user_pool_id: str = field(default_factory=lambda: os.environ.get("COGNITO_USER_POOL_ID", ""))
    cognito_audience: str = field(default_factory=lambda: os.environ.get("COGNITO_AUDIENCE", ""))
    operator_group: str = field(default_factory=lambda: os.environ.get("OPERATOR_GROUP", "operators"))

    # Rate limiting (per IP / per tenant, sliding one-minute window).
    rate_limit_per_ip_per_minute: int = field(
        default_factory=lambda: _int_env("RATE_LIMIT_PER_IP_PER_MINUTE", 120)
    )
    rate_limit_per_tenant_per_minute: int = field(
        default_factory=lambda: _int_env("RATE_LIMIT_PER_TENANT_PER_MINUTE", 600)
    )
    # A9 fix (WORKPKG-HW / docs/WORKPKG-DO.md §4): number of trusted
    # reverse proxies in front of the API. 0 (default) = trust nothing,
    # key per-IP limiting on request.client.host (TCP peer, unspoofable)
    # and ignore X-Forwarded-For entirely. N > 0 = take the Nth value
    # from the RIGHT of XFF (the entry appended by the last trusted
    # proxy) instead of the client-controlled leftmost value.
    rate_limit_trusted_proxy_count: int = field(
        default_factory=lambda: _int_env("RATE_LIMIT_TRUSTED_PROXY_COUNT", 0)
    )

    # 新用戶註冊贈送額度（美分）：預設 2000 = 20 美金。
    signup_credit_cents: int = field(
        default_factory=lambda: _int_env("SIGNUP_CREDIT_CENTS", 2000)
    )

    # Subdomain rules (architecture.md <Interface Definition 1>).
    subdomain_base_domain: str = field(
        default_factory=lambda: os.environ.get("SUBDOMAIN_BASE_DOMAIN", "apps.hwyuan.uk")
    )
    # WORKPKG-QS1（2026-12-18）：刪 app 後 subdomain 即刻釋放——default 30→0
    # （recoverable_at = now，IN_RECOVERY 即刻可重用；released_at／
    # recoverable_at 欄位保留供審計）。要恢復回收期請設 SUBDOMAIN_RELEASE_DAYS。
    subdomain_release_days: int = field(
        default_factory=lambda: _int_env("SUBDOMAIN_RELEASE_DAYS", 0)
    )
    # Custom domain (task 2.4): CNAME target that tenant records must point
    # at (platform ingress / NLB DNS name). No default — unset means CNAME
    # verification fails with an explicit error.
    custom_domain_cname_target: str = field(
        default_factory=lambda: os.environ.get(
            "CUSTOM_DOMAIN_CNAME_TARGET", ""
        )
    )
    max_label_length: int = 63

    # Catalog Docker Hub search cache (task 1.34): TTL seconds for the
    # PostgreSQL-backed cache table (catalog_cache_entries).
    catalog_cache_ttl_s: float = field(
        default_factory=lambda: float(os.environ.get("CATALOG_CACHE_TTL_S", "300"))
    )

    # SSE heartbeat (task 1.43d DoD: 20 seconds).
    sse_heartbeat_seconds: int = field(
        default_factory=lambda: _int_env("SSE_HEARTBEAT_SECONDS", 20)
    )

    # Placeholder pricing for the 1.53 cost preview. Real rates come from
    # the billing service; these are 【推定】 defaults, env-overridable.
    price_cpu_core_hour_cents: int = field(
        default_factory=lambda: _int_env("PRICE_CPU_CORE_HOUR_CENTS", 2)
    )
    price_memory_gb_hour_cents: int = field(
        default_factory=lambda: _int_env("PRICE_MEMORY_GB_HOUR_CENTS", 1)
    )
    hours_per_month: int = field(
        default_factory=lambda: _int_env("HOURS_PER_MONTH", 730)
    )


settings = Settings()
