"""BotoPresignIssuer —— 任務 2.1a DoD 第 3 項「備份下載真 E2E」的真实 presign 实作。

【WORKPKG-UA6】新增模組；未改動 download.py／既有測試（僅新增檔案）。

design notes
------------
- 實作 download.py 的 ``PresignIssuer`` 協定（``presign(*, bucket, key,
  ttl_seconds) -> str``），以 boto3 ``generate_presigned_url("get_object",
  ...)`` 簽出唯讀、可過期的一次性下載 URL。
- 凭証途徑：僅经 ``boto3.Session(profile_name=...)``（环境变量／~/.aws
  注入）或注入現成 client；**本模組不寫入、不打印任何金鑰**。
- region 显式傳入（Lab 実測 region 绑定时踩坑：token/签名的 region 必须与
  bucket 一致，见 WORKPKG-KH ECR region 绑定教训）。
- client 可注入（測試用 fake；真 E2E 用 boto3 預設链）。
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class BotoPresignIssuer:
    """以 boto3 S3 client 簽出 get_object presigned URL。

    Parameters
    ----------
    client:
        可注入的 boto3 S3 client（测试 fake 或正式 client）。为 None 时延迟
        以 ``profile_name``／``region_name`` 建立正式 Session client。
    profile_name:
        AWS profile（如 ``hwyuan``）；None 时走默认凭証链。
    region_name:
        bucket 所在 region（Lab：``us-west-2``）。
    """

    client: object | None = field(default=None, repr=False)
    profile_name: str | None = None
    region_name: str = "us-west-2"

    def _resolve_client(self):
        if self.client is not None:
            return self.client
        import boto3  # 延迟 import：离线单测不需要 boto3

        session = (
            boto3.Session(profile_name=self.profile_name)
            if self.profile_name
            else boto3.Session()
        )
        self.client = session.client("s3", region_name=self.region_name)
        return self.client

    def presign(self, *, bucket: str, key: str, ttl_seconds: int) -> str:
        """签出 ``get_object`` presigned URL（有效期 ``ttl_seconds`` 秒）。"""
        if ttl_seconds <= 0:
            raise ValueError(f"ttl_seconds 必须为正，收到 {ttl_seconds}")
        client = self._resolve_client()
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=int(ttl_seconds),
        )
