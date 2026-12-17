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


def acm_dns_provisioner(domain: str, client=None) -> str | None:
    """對 domain 請求 DNS 驗證憑證；成功回 ``CertificateArn``，失敗回 ``None``。

    provisioner 契約（``domains.set_certificate_provisioner``）：
    ``Callable[[str], str | None]``——回傳非空字串時 domains 服務把該
    值存入 ``certificate_ref`` 並升級為 ``active``；``None`` 則維持
    ``verified``（憑證尚未簽發）。
    """
    try:
        acm = client if client is not None else create_boto_acm_client()
        response = acm.request_certificate(DomainName=domain, ValidationMethod="DNS")
        arn = response.get("CertificateArn")
        return arn if arn else None
    except Exception:
        # 不記錄任何憑據／請求內容，只記錄失敗事實。
        logger.exception("ACM request_certificate 失敗（domain 已省略）")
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