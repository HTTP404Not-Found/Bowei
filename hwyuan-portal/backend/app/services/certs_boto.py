"""ACM 憑證簽發（task 2.4／工作包 NZ）。

``CERT_BACKEND=acm`` 時把真實 ACM provisioner 注入 domains 服務
（DNS 驗證方式請求憑證）；預設（未設定或其他值）**不注入**——域名
驗證通過後停在 ``verified``，與離線環境的骨架行為一致。

憑據來源：IAM role（EC2/EKS instance role）或 ``AWS_PROFILE``；
本模組**不讀取、不寫入任何金鑰檔案**，也不記錄憑據內容。
``boto3`` 延遲 import（``pyproject.toml`` 的 ``aws`` extra），
未安裝 boto3 的環境（測試）不受影響。
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger("hwyuan.certs")


def create_boto_acm_client(profile: str | None = None, region: str | None = None):
    """以 default credential chain 建立 boto3 ACM client（延遲 import）。"""
    import boto3  # noqa: PLC0415  # 僅 CERT_BACKEND=acm 且已裝 aws extra 時需要

    session = boto3.Session(profile_name=profile, region_name=region)
    return session.client("acm")


def _describe_existing(acm, domain: str):
    """找 domain 可重用的憑證（跳過 FAILED）；回 ``(arn, certificate)`` 或 None。

    重複驗證時重用既有憑證而非每次重新請求（ACM 對每網域憑證數有限制）；
    FAILED 憑證跳過、重新請求新的。
    """
    paginator = acm.get_paginator("list_certificates")
    candidates = []
    for page in paginator.paginate():
        for summary in page.get("CertificateSummaryList", []):
            if summary.get("DomainName") == domain:
                candidates.append(summary.get("CertificateArn"))
    for arn in candidates:
        try:
            cert = acm.describe_certificate(CertificateArn=arn)["Certificate"]
        except Exception:  # noqa: BLE001 - 單一憑證 describe 失敗不影響其他候选
            continue
        if cert.get("Status") != "FAILED":
            return arn, cert
    return None


def acm_dns_provisioner(domain: str, client=None) -> dict | None:
    """對 domain 請求／重用 DNS 驗證憑證，回傳真實狀態（WORKPKG-PR6 P1-3）。

    回傳 ``{"certificate_arn":…, "status":…, "validation_records":[{name,value,type}]}``：

    - ``status`` 来自 ``describe_certificate``（PENDING_VALIDATION／ISSUED／
      FAILED…）；domains 服務只在 ISSUED 時標 ``active``（名實相符，
      不再「拿到 ARN 就標 active」）。
    - ``validation_records`` 為尚未 SUCCESS 的 DNS validation CNAME——
      用戶需加到自己網域的 DNS（經 DomainOut 曝光給前端）。
    - 同網域已有憑證時重用（``_describe_existing``），不每次驗證都新請求。

    失敗回 ``None``（domains 維持 verified）。不記錄任何憑據／請求內容，
    只記錄失敗事實。
    """
    try:
        acm = client if client is not None else create_boto_acm_client()
        found = _describe_existing(acm, domain)
        if found is None:
            arn = acm.request_certificate(DomainName=domain, ValidationMethod="DNS")[
                "CertificateArn"
            ]
            cert = acm.describe_certificate(CertificateArn=arn)["Certificate"]
        else:
            arn, cert = found
        records = []
        for opt in cert.get("DomainValidationOptions", []):
            rr = opt.get("ResourceRecord") or {}
            if opt.get("ValidationStatus") != "SUCCESS" and rr.get("Name") and rr.get("Value"):
                records.append(
                    {"name": rr["Name"], "value": rr["Value"], "type": rr.get("Type", "CNAME")}
                )
        return {
            "certificate_arn": arn,
            "status": cert.get("Status", ""),
            "validation_records": records,
        }
    except Exception:
        # 不記錄任何憑據／請求內容，只記錄失敗事實。
        logger.exception("ACM 憑證請求失敗（domain 已省略）")
        return None


def apply_cert_backend(backend: str | None = None) -> str:
    """依 ``CERT_BACKEND`` 注入憑證 provisioner；回傳實際使用的 backend 名稱。

    - ``acm``：lazy import boto3 建立 ACM client，注入 DNS provisioner；
      初始化失敗（boto3 未裝／憑據缺失）→ 降級**不注入**，回
      ``logging(fallback)``（仿 ``sns_boto.apply_alert_backend`` 範式）。
    - 其他／未設定：不注入（域名驗證後停在 ``verified``），回 ``logging``。
    """
    backend = (backend or os.environ.get("CERT_BACKEND", "logging")).strip().lower()
    if backend == "acm":
        try:
            from app.services import domains as domains_svc  # noqa: PLC0415

            domains_svc.set_certificate_provisioner(
                lambda domain: acm_dns_provisioner(domain)
            )
            return "acm"
        except Exception:
            logger.exception(
                "CERT_BACKEND=acm 但 ACM provisioner 初始化失敗，"
                "降級不注入（域名驗證後停在 verified）"
            )
            return "logging(fallback)"
    return "logging"