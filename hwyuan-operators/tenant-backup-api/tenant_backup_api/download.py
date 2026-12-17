"""備份下載：S3 presigned URL hook（設計文件 §7）。

Velero 將備份对象存於 BSL bucket（Lab：``hwyuan-velero-175827184138``）
``backups/<backup-name>/`` 前缀下。下載路徑：

1. 列擧該 backup 的 S3 对象鍵（平台憑證，唯讀）。
2. 對每鍵簽發短效 presigned URL（預設 1h【推定】）。
3. 下載事件寫稽核（含 IP／UA 由 HTTP 层补）。

本骨架**不连 AWS**：``PresignIssuer`` 为可注入协议；
正式実作以 boto3 ``generate_presigned_url``（或 STS 临时凭証）实作。
不含金鑰；凭証经环境变量／Secrets Manager 注入。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

DEFAULT_TTL_SECONDS = 3600  # 1h【推定】


class PresignIssuer(Protocol):
    """對单一 S3 物件鍵簽發時效 URL。"""

    def presign(self, *, bucket: str, key: str, ttl_seconds: int) -> str: ...


class FakePresignIssuer:
    """测试用：产生确定性伪 URL（不触网、不含真实凭証）。"""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def presign(self, *, bucket: str, key: str, ttl_seconds: int) -> str:
        self.calls.append({"bucket": bucket, "key": key, "ttl_seconds": ttl_seconds})
        return f"https://{bucket}.s3.amazonaws.com/{key}?XFakeSig=1&XFakeExp={ttl_seconds}"


@dataclass
class DownloadGrant:
    backup_name: str
    url: str
    expires_at: datetime
    one_time: bool = True


def issue_download(
    *,
    backup_name: str,
    object_keys: list[str],
    bucket: str,
    issuer: PresignIssuer,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> list[DownloadGrant]:
    """为 backup 的所有对象鍵簽發下載 URL。

    - ``object_keys`` 必须由呼叫端（S3 list hook）提供且前缀限定
      ``backups/<backup_name>/``；本函数拒绝任何越prefix 鍵（防目录穿越／越权下载）。
    - 空鍵列表回空列表（backup 尚无产物）。
    """
    prefix = f"backups/{backup_name}/"
    grants: list[DownloadGrant] = []
    expires = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
    for key in object_keys:
        if not key.startswith(prefix):
            raise ValueError(f"S3 鍵不在 backup 前缀内，拒绝签发：{key!r}")
        grants.append(
            DownloadGrant(
                backup_name=backup_name,
                url=issuer.presign(bucket=bucket, key=key, ttl_seconds=ttl_seconds),
                expires_at=expires,
            )
        )
    return grants
