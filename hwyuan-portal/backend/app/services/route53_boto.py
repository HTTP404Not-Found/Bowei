"""Real Route 53 client (task 1.39, 工作包 JL).

工作包 CO 建立了可插拔的 ``Route53Client`` 介面（``services/route53.py``），
預設為 in-memory skeleton。本模組提供 boto3 實作：

- :class:`BotoRoute53Client` — 三個委派 zona（apps／tcp／node）的真
  Route 53 讀寫；zone 名稱→hosted zone id 以 ``list_hosted_zones``
  惰性解析並快取。
- :func:`create_boto_route53_client` — 以 default credential chain
  （IAM role / ``AWS_PROFILE``）建立 client；**不寫入任何金鑰**。
- :func:`apply_route53_backend` — 依 ``ROUTE53_BACKEND`` 環境變數決定
  注入 boto3 client 或維持 in-memory（``main.py`` lifespan 呼叫）。

Record 值正規化（Route 53 API 要求）：
- TXT：值以雙引號包裹（已含引號則不重覆）。
- CNAME：結尾補「.」（FQDN 語義）。
- A／AAAA：原樣。
"""
from __future__ import annotations

import os

from app.services.route53 import (
    DNSRecord,
    Route53Client,
    Route53Error,
    _validate_zone,
    set_route53_client,
)

# list_resource_record_sets 只轉出這些型別（與 DNSRecord.type 注釋一致）。
# WORKPKG-QS1：admin/dns 要顯示「現在的 DNS」——NS／SOA 等系統記錄一併
# 列出（唯讀資訊；前端表單型別 MX／NS／SRV／CAA 亦涵蓋），不再只限
# A／AAAA／CNAME／TXT。
_SUPPORTED_TYPES = ("A", "AAAA", "CNAME", "TXT", "MX", "NS", "SRV", "CAA", "SOA")


def _unescape_name(name: str) -> str:
    """Route 53 API 將 wildcard「*」escape 成「\\052」；轉回應用層格式。"""
    return name.replace("\\052", "*")


def _route53_error_from(exc: Exception):
    """botocore ClientError → Route53Error（router 回 400 而非 500）。

    其他例外回 None（原樣 re-raise）。botocore 未安裝時（離線測試）回 None。
    """
    try:
        from botocore.exceptions import ClientError
    except ImportError:
        return None
    if isinstance(exc, ClientError):
        error = exc.response.get("Error", {}) if isinstance(exc.response, dict) else {}
        code = error.get("Code", "?")
        message = error.get("Message", str(exc))
        return Route53Error(f"Route 53 API 錯誤（{code}）：{message}")
    return None


def _normalize_values(record_type: str, values: list[str]) -> list[str]:
    """Route 53 API 的 ResourceRecords.Value 格式要求。"""
    out = []
    for v in values:
        if record_type == "TXT":
            if not (v.startswith('"') and v.endswith('"')):
                v = f'"{v}"'
        elif record_type == "CNAME":
            if not v.endswith("."):
                v = f"{v}."
        out.append(v)
    return out


def _unquote_values(record_type: str, values: list[str]) -> list[str]:
    """list 結果轉回應用層格式（去引號／去尾點）。"""
    out = []
    for v in values:
        if record_type == "TXT" and len(v) >= 2 and v.startswith('"') and v.endswith('"'):
            v = v[1:-1]
        elif record_type == "CNAME" and v.endswith("."):
            v = v[:-1]
        out.append(v)
    return out


class BotoRoute53Client:
    """``Route53Client`` Protocol 的 boto3 實作。

    ``boto_client`` 可注入（測試用 fake）；預設由
    :func:`create_boto_route53_client` 建立。
    """

    def __init__(self, boto_client=None, zone_ids: dict[str, str] | None = None):
        self._r53 = boto_client
        self._zone_ids: dict[str, str] = dict(zone_ids or {})

    # -- zone 解析 ---------------------------------------------------------
    def _hosted_zone_id(self, zone: str) -> str:
        _validate_zone(zone)
        if zone in self._zone_ids:
            return self._zone_ids[zone]
        if self._r53 is None:
            raise Route53Error("Route 53 boto3 client 未初始化")
        paginator = self._r53.get_paginator("list_hosted_zones")
        for page in paginator.paginate():
            for z in page["HostedZones"]:
                name = z["Name"].rstrip(".")
                if name == zone:
                    # Id 形如 "/hostedzone/Z123..."
                    self._zone_ids[zone] = z["Id"].split("/")[-1]
                    return self._zone_ids[zone]
        raise Route53Error(f"找不到委派網域的 hosted zone：{zone}")

    # -- Protocol 實作 ------------------------------------------------------
    def upsert_record(self, zone: str, record: DNSRecord) -> None:
        _validate_zone(zone)
        try:
            zone_id = self._hosted_zone_id(zone)
            self._r53.change_resource_record_sets(
                HostedZoneId=zone_id,
                ChangeBatch={
                    "Changes": [
                        {
                            "Action": "UPSERT",
                            "ResourceRecordSet": {
                                "Name": record.name,
                                "Type": record.type,
                                "TTL": record.ttl,
                                "ResourceRecords": [
                                    {"Value": v}
                                    for v in _normalize_values(record.type, record.values)
                                ],
                            },
                        }
                    ]
                },
            )
        except Exception as exc:
            err = _route53_error_from(exc)
            if err is not None:
                raise err from exc
            raise

    def delete_record(self, zone: str, name: str, record_type: str) -> None:
        _validate_zone(zone)
        # Route 53 的 DELETE 需要完整 ResourceRecords；先查出既有值。
        # 記錄不存在時為 no-op（與 in-memory 實作的冪等語義一致）。
        try:
            zone_id = self._hosted_zone_id(zone)
            existing = self._r53.list_resource_record_sets(
                HostedZoneId=zone_id, StartRecordName=name, StartRecordType=record_type
            )
            for rrs in existing.get("ResourceRecordSets", []):
                if rrs["Name"].rstrip(".") != name.rstrip(".") or rrs["Type"] != record_type:
                    continue
                self._r53.change_resource_record_sets(
                    HostedZoneId=zone_id,
                    ChangeBatch={
                        "Changes": [
                            {
                                "Action": "DELETE",
                                "ResourceRecordSet": {
                                    "Name": rrs["Name"],
                                    "Type": rrs["Type"],
                                    "TTL": rrs.get("TTL", 300),
                                    "ResourceRecords": rrs.get("ResourceRecords", []),
                                },
                            }
                        ]
                    },
                )
                return
        except Exception as exc:
            err = _route53_error_from(exc)
            if err is not None:
                raise err from exc
            raise

    def list_records(self, zone: str) -> list[DNSRecord]:
        _validate_zone(zone)
        records: list[DNSRecord] = []
        try:
            zone_id = self._hosted_zone_id(zone)
            paginator = self._r53.get_paginator("list_resource_record_sets")
            for page in paginator.paginate(HostedZoneId=zone_id):
                for rrs in page.get("ResourceRecordSets", []):
                    if rrs["Type"] not in _SUPPORTED_TYPES:
                        continue
                    # WORKPKG-QS1：wildcard「*」在 API 回傳被 escape 成
                    #「\052」→ 轉回「*」；alias 記錄（如 *.apps.hwyuan.uk
                    # → NLB）無 ResourceRecords，以 AliasTarget.DNSName 顯示。
                    name = _unescape_name(rrs["Name"].rstrip("."))
                    alias = rrs.get("AliasTarget")
                    if alias:
                        values = [alias.get("DNSName", "").rstrip(".")]
                        ttl = rrs.get("TTL") or 0  # alias 記錄無 TTL
                    else:
                        values = _unquote_values(
                            rrs["Type"],
                            [rv["Value"] for rv in rrs.get("ResourceRecords", [])],
                        )
                        ttl = rrs.get("TTL", 300)
                    records.append(
                        DNSRecord(name=name, type=rrs["Type"], values=values, ttl=ttl)
                    )
        except Exception as exc:
            err = _route53_error_from(exc)
            if err is not None:
                raise err from exc
            raise
        return records


def create_boto_route53_client(profile: str | None = None, region: str | None = None):
    """以 default credential chain 建立 boto3 Route 53 client。

    憑據來源：IAM role（EC2/EKS instance role）或 ``AWS_PROFILE``；
    本函式不讀取、不寫入任何金鑰檔案。``boto3`` 延遲 import，
    未安裝 boto3 的環境（測試）不受影響。
    """
    import boto3  # noqa: PLC0415 — 延遲 import，保持骨架可離線執行

    session = boto3.Session(profile_name=profile, region_name=region)
    return BotoRoute53Client(boto_client=session.client("route53"))


def apply_route53_backend(
    backend: str | None = None,
    profile: str | None = None,
    region: str | None = None,
) -> str:
    """依後端設定注入 Route 53 client，回傳實際使用後端名稱。

    - ``ROUTE53_BACKEND=boto3`` → 真 AWS client（IAM role / profile）。
    - 其他（預設 ``memory``）→ 維持 in-memory skeleton（測試／離線）。
    """
    backend = (backend or os.environ.get("ROUTE53_BACKEND", "memory")).strip().lower()
    if backend == "boto3":
        profile = profile or os.environ.get("ROUTE53_AWS_PROFILE") or None
        region = region or os.environ.get("ROUTE53_AWS_REGION") or None
        set_route53_client(create_boto_route53_client(profile=profile, region=region))
    else:
        backend = "memory"
    return backend


def route53_backend_from_env() -> str:
    """目前環境變數選擇的後端（不實際建立 client，供診斷／測試）。"""
    return (os.environ.get("ROUTE53_BACKEND", "memory")).strip().lower() or "memory"
