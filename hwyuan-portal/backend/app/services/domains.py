"""Custom domain service (task 2.4).

State machine:
    pending_verification -> verified   (TXT ``_hwyuan-verify.<domain>``
                                         matches the token)
    verified             -> active     (CNAME points at the platform
                                         ingress target AND certificate
                                         provisioning succeeded)
    any                  -> failed     (verification error; terminal for
                                         this attempt — delete & re-add to
                                         retry)

DNS resolution and certificate issuance are injected hooks so the portal
process itself never talks to the network (offline / Lab constraints):
- ``set_dns_resolver(callable)``: resolver(domain, record_type) -> list[str]
- ``set_certificate_provisioner(callable)``: provisioner(domain) -> str|None
  returning a certificate reference (e.g. ACM ARN) or None.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy.orm import Session

from app.models import App, CustomDomain, DomainStatus, Tenant
from app.services import quotas as quota_svc

# Minimal hostname validation (RFC 1123-ish); no IDN, no underscore labels.
_DOMAIN_RE = re.compile(
    r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"
)

TXT_RECORD_PREFIX = "_hwyuan-verify"

# Injectable hooks (None = not configured; verification then fails loudly).
_dns_resolver: Callable[[str, str], list[str]] | None = None
_certificate_provisioner: Callable[[str], str | None] | None = None


def set_dns_resolver(resolver: Callable[[str, str], list[str]] | None) -> None:
    global _dns_resolver
    _dns_resolver = resolver


def set_certificate_provisioner(provisioner) -> None:
    global _certificate_provisioner
    _certificate_provisioner = provisioner


def validate_domain_format(domain: str) -> str | None:
    """Return an error message, or None when the format is acceptable."""
    domain = (domain or "").strip().lower().rstrip(".")
    if not domain:
        return "網域不可為空"
    if not _DOMAIN_RE.match(domain):
        return f"網域格式不合法：{domain}"
    if domain.endswith((".local", ".localhost", ".internal", ".lan")):
        return "保留內部網域不可使用"
    return None


def generate_verification_token() -> str:
    import secrets

    return secrets.token_hex(16)


def create_domain(
    db: Session,
    *,
    tenant_id: str,
    app_id: str,
    domain: str,
) -> CustomDomain:
    domain = (domain or "").strip().lower().rstrip(".")
    err = validate_domain_format(domain)
    if err:
        raise ValueError(err)
    existing = db.query(CustomDomain).filter(CustomDomain.domain == domain).one_or_none()
    if existing is not None:
        # WORKPKG-PR6 P1-5：孤兒回收——網域被已刪除（或不存在）的 app 佔用時，
        # 自動釋放舊綁定，不让網域永久封鎖（uq_custom_domains_domain 全域唯一）。
        holder = db.get(App, existing.app_id)
        if holder is None or holder.deleted_at is not None:
            db.delete(existing)
            db.flush()
        else:
            raise ValueError(f"網域已被綁定：{domain}")
    # 工作包 NZ（2.4）：自訂網域數量配額（plans.yaml max_custom_domains，【推定】值）。
    # WORKPKG-PR6 P1-5：配額只計「未刪除 app」的綁定（孤兒列不佔配額）。
    tenant = db.get(Tenant, tenant_id)
    if tenant is not None:
        current = (
            db.query(CustomDomain)
            .join(App, App.id == CustomDomain.app_id)
            .filter(CustomDomain.tenant_id == tenant_id, App.deleted_at.is_(None))
            .count()
        )
        quota_svc.check_domain_count(tenant, current + 1)
    row = CustomDomain(
        tenant_id=tenant_id,
        app_id=app_id,
        domain=domain,
        verification_token=generate_verification_token(),
        status=DomainStatus.PENDING_VERIFICATION,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _now() -> datetime:
    return datetime.now(timezone.utc)


def verify_domain(db: Session, row: CustomDomain) -> CustomDomain:
    """Run TXT + CNAME verification; advance the state machine.

    Never raises for verification outcomes — failures are recorded in
    ``last_error`` and move the row to ``failed``.
    """
    if row.status in (DomainStatus.ACTIVE,):
        return row
    try:
        if _dns_resolver is None:
            raise RuntimeError("DNS resolver 未設定（離線環境）")

        # Step 1: TXT ownership check.
        txt_values = _dns_resolver(f"{TXT_RECORD_PREFIX}.{row.domain}", "TXT")
        if row.verification_token not in [v.strip('"') for v in txt_values]:
            row.status = DomainStatus.FAILED
            row.last_error = (
                f"TXT 驗證失敗：_hwyuan-verify.{row.domain} 未包含正確 token"
            )
            db.commit()
            db.refresh(row)
            return row
        row.status = DomainStatus.VERIFIED
        row.txt_verified_at = _now()
        row.last_error = None

        # Step 2: CNAME must point at the platform ingress target.
        from app.config import settings

        target = settings.custom_domain_cname_target
        cname_values = _dns_resolver(row.domain, "CNAME")
        if target.lower() not in [v.strip(".").lower() for v in cname_values]:
            row.status = DomainStatus.FAILED
            row.last_error = (
                f"CNAME 驗證失敗：{row.domain} 未指向 {target}"
            )
            db.commit()
            db.refresh(row)
            return row
        row.cname_verified_at = _now()

        # Step 3: certificate (pluggable). WORKPKG-PR6 P1-3：ACM provisioner
        # 回 dict {certificate_arn,status,validation_records}（真實狀態），
        # ISSUED 才標 active——不再「拿到 ARN 就標 active」（名實不符）。
        # 舊版字串回傳（測試／fake provisioner）視為已簽發（向後相容）。
        cert_result = None
        if _certificate_provisioner is not None:
            cert_result = _certificate_provisioner(row.domain)
        if isinstance(cert_result, dict):
            row.certificate_ref = cert_result.get("certificate_arn")
            row.cert_status = (cert_result.get("status") or "").upper() or None
            records = cert_result.get("validation_records") or []
            first = records[0] if records else None
            row.cert_validation_name = (first or {}).get("name")
            row.cert_validation_value = (first or {}).get("value")
            if row.cert_status == "ISSUED":
                row.status = DomainStatus.ACTIVE
                row.last_error = None
            elif row.cert_status == "FAILED":
                row.status = DomainStatus.FAILED
                row.last_error = "憑證簽發失敗（ACM FAILED）：請移除網域後重新新增"
            else:
                # 驗證進行中：停在 verified，並把要加的 CNAME 告訴用戶。
                row.status = DomainStatus.VERIFIED
                if first:
                    row.last_error = (
                        f"憑證驗證進行中：請在 DNS 新增 CNAME {first['name']} → "
                        f"{first['value']}，生效後再按「驗證」"
                    )
                else:
                    row.last_error = "憑證驗證進行中（ACM 尚未完成驗證），請稍後再按「驗證」"
        elif cert_result:
            row.certificate_ref = cert_result
            row.cert_status = "ISSUED"
            row.status = DomainStatus.ACTIVE
        else:
            # CNAME OK but no certificate yet: stay verified, report why.
            row.status = DomainStatus.VERIFIED
            row.last_error = "憑證尚未簽發（provisioner 未設定或失敗）"
        db.commit()
        db.refresh(row)
        return row
    except Exception as exc:  # resolver errors etc.
        row.status = DomainStatus.FAILED
        row.last_error = f"驗證過程錯誤：{exc}"
        db.commit()
        db.refresh(row)
        return row


def delete_domain(db: Session, row: CustomDomain) -> None:
    db.delete(row)
    db.commit()
