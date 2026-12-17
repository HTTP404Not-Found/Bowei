"""S3 持久化登錄表（DoD 1.27a）：`S3RegistrationStore`。

`registry.py` 的 `RegistrationRegistry` 是纯記憶體版（程序重啟即失）；本模組
提供同介面的 S3 後端，讓登錄表跨程序、跨節點持久：

- 物件路径：`s3://<bucket>/registrations.json`（key 可注入，預設 `registrations.json`）
- 格式：`{"registrations": [{"instance_id": ..., "tenant": ...}, ...]}`
- 寫入採 read-modify-write（先 get 再 put）；同一 broker 程序內以 `_lock`
  序列化，避免同程序 races。跨程序樂觀併發（最后写覆盖）在 single-writer
  （node-broker operator）模型下可接受；如需強一致可換 DynamoDB（待處理）。
- `s3` client 可注入（結構性介面：`get_object`／`put_object`）；未注入時
  延迟建 boto3 client，boto3 未安裝拋 `S3UnavailableError`（import 不炸，
  與 `aws_ssm.py` 同一模式）。
- 物件不存在（NoSuchKey）視為空登錄表，不報錯。

**不改既有 `registry.py` 介面**：`S3RegistrationStore` 與
`RegistrationRegistry` 結構性同介（`register`／`unregister`／`lookup`／
`tenant_of`），`broker.py` 的 `registry` 注入插槽可直接接收。
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from .errors import S3UnavailableError
from .registry import Registration


@runtime_checkable
class S3ObjectStore(Protocol):
    """node-broker 對 S3 的最小介面需求（boto3 `s3` client 满足）。"""

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]: ...

    def put_object(self, Bucket: str, Key: str, Body: bytes) -> Any: ...


def _boto3_s3() -> S3ObjectStore:
    """延遲建 boto3 client；boto3 未安裝時拋 `S3UnavailableError`。"""
    try:
        import boto3  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - 環境無 boto3
        raise S3UnavailableError(f"boto3 不可用：{exc}") from exc
    return boto3.client("s3")


def _client_error(exc: BaseException) -> bool:
    """判斷 boto3 exception 是否為 NoSuchKey（物件不存在）。"""
    code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
    return code in ("NoSuchKey", "404") or type(exc).__name__ == "NoSuchKeyError"


@dataclass
class S3RegistrationStore:
    """S3 後端的登錄表（與 `RegistrationRegistry` 同介面、可互換注入）。

    Args:
        bucket: 登錄表 bucket（DoD：`hwyuan-node-broker`）。
        key: 物件 key（預設 `registrations.json`）。
        s3: 注入的 S3 client（測試用 fake；預設 None → 首次使用時建 boto3）。
    """

    bucket: str
    key: str = "registrations.json"
    s3: S3ObjectStore | None = None

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        if not self.bucket:
            raise ValueError("S3RegistrationStore 需要 bucket")

    # ------------------------------------------------------------------
    # 內部：read-modify-write
    # ------------------------------------------------------------------
    def _client(self) -> S3ObjectStore:
        if self.s3 is None:
            self.s3 = _boto3_s3()
        return self.s3

    def _load(self) -> dict[str, Registration]:
        """讀 S3 物件；不存在回空表。损坏 JSON 視為空表（單調失敗安全：
        登錄表遺失 → attestor 比對不到 → 節點不被標記，fail-closed）。"""
        try:
            body = self._client().get_object(Bucket=self.bucket, Key=self.key)["Body"].read()
        except Exception as exc:  # noqa: BLE001 - boto3 exception 型別多
            if _client_error(exc):
                return {}
            raise
        data = json.loads(body or b"{}")
        entries: dict[str, Registration] = {}
        for row in data.get("registrations", []):
            reg = Registration(instance_id=row["instance_id"], tenant=row["tenant"])
            entries[reg.instance_id] = reg
        return entries

    def _save(self, entries: dict[str, Registration]) -> None:
        payload = json.dumps(
            {
                "registrations": [
                    {"instance_id": r.instance_id, "tenant": r.tenant}
                    for r in sorted(entries.values(), key=lambda r: r.instance_id)
                ]
            },
            sort_keys=True,
        ).encode("utf-8")
        self._client().put_object(Bucket=self.bucket, Key=self.key, Body=payload)

    # ------------------------------------------------------------------
    # 公開介面（與 RegistrationRegistry 對齊）
    # ------------------------------------------------------------------
    def register(self, instance_id: str, tenant: str) -> None:
        with self._lock:
            entries = self._load()
            entries[instance_id] = Registration(instance_id=instance_id, tenant=tenant)
            self._save(entries)

    def unregister(self, instance_id: str) -> None:
        with self._lock:
            entries = self._load()
            entries.pop(instance_id, None)
            self._save(entries)

    def lookup(self, instance_id: str) -> Registration | None:
        with self._lock:
            return self._load().get(instance_id)

    def tenant_of(self, instance_id: str) -> str | None:
        reg = self.lookup(instance_id)
        return reg.tenant if reg else None

    # ------------------------------------------------------------------
    # 方便入口
    # ------------------------------------------------------------------
    def snapshot(self) -> dict[str, Registration]:
        """目前登錄表快照（供測試／觀測）。"""
        with self._lock:
            return self._load()
