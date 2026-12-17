"""Secrets Manager 整合（任務 1.36b）。

原則：
- registry 憑證**明文只寫入 Secrets Manager**；portal DB 與 API 回應
  只出現 secret reference（ARN／name），任何回應模型都不帶明文。
- 憑證刪除（revoke）＝從 Secrets Manager 刪除 secret 並清空 DB 的
  ``secret_ref``；之後 reference 解析失敗，**不能再用**（鏡像拉取路徑
  呼叫 ``resolve_credential()`` 會拋 ``CredentialUnavailable``）。

後端選擇（env ``SECRETS_MANAGER_BACKEND``）：
- ``memory``（預設）：程序內 ``InMemorySecretsManager``，供本地開發與測試。
- ``aws``：``AwsSecretsManager``（boto3 延遲 import，非硬相依）。

不寫入任何金鑰／密碼；全部執行期注入或來自環境變數。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Protocol


class SecretsManagerClient(Protocol):
    """portal 對 Secrets Manager 的最小需求介面。"""

    backend_name: str

    def put_secret(self, name: str, payload: dict) -> str:
        """寫入 secret，回傳 reference（name 或 ARN）。"""
        ...

    def get_secret(self, ref: str) -> dict | None:
        """讀回 payload；不存在回 None。"""
        ...

    def delete_secret(self, ref: str) -> None:
        """刪除 secret（revoke）。重複刪除不報錯（idempotent）。"""
        ...

    def secret_exists(self, ref: str) -> bool: ...


@dataclass
class InMemorySecretsManager:
    """本地開發／測試後端。secret 只在程序內，不會外洩到任何儲存。"""

    backend_name: str = "memory"
    _store: dict[str, dict] = field(default_factory=dict)

    def put_secret(self, name: str, payload: dict) -> str:
        self._store[name] = dict(payload)
        return name

    def get_secret(self, ref: str) -> dict | None:
        value = self._store.get(ref)
        return dict(value) if value is not None else None

    def delete_secret(self, ref: str) -> None:
        self._store.pop(ref, None)

    def secret_exists(self, ref: str) -> bool:
        return ref in self._store


class AwsSecretsManager:
    """production 後端（boto3 延遲 import；未安裝時使用即報錯）。"""

    backend_name: str = "aws"

    def __init__(self, region: str | None = None) -> None:
        try:
            import boto3  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover - 部署環境才有 boto3
            raise RuntimeError(
                "boto3 未安裝：production 需安裝 boto3，或改用 "
                "SECRETS_MANAGER_BACKEND=memory（僅限開發）"
            ) from exc
        self._client = boto3.client(
            "secretsmanager", region_name=region or os.environ.get("AWS_REGION", "")
        )

    def put_secret(self, name: str, payload: dict) -> str:
        secret_string = json.dumps(payload)
        try:
            resp = self._client.put_secret_value(
                SecretId=name, SecretString=secret_string
            )
        except Exception as exc:
            # UA7 真測發現：put_secret_value 對「不存在的密鑰」會拋
            # ResourceNotFoundException（AWS API 語意：_put_ 值需密鑰已存在）。
            # 先建立再寫值；併發建立碰撞（ResourceExistsException）時重試 put。
            if "ResourceNotFoundException" not in type(exc).__name__ and \
                    "ResourceNotFoundException" not in str(exc):
                raise
            try:
                resp = self._client.create_secret(
                    Name=name, SecretString=secret_string
                )
            except Exception as create_exc:
                if "ResourceExistsException" in type(create_exc).__name__ or \
                        "ResourceExistsException" in str(create_exc):
                    resp = self._client.put_secret_value(
                        SecretId=name, SecretString=secret_string
                    )
                else:
                    raise
        return resp["ARN"]

    def get_secret(self, ref: str) -> dict | None:
        try:
            resp = self._client.get_secret_value(SecretId=ref)
        except Exception:
            # ResourceNotFoundException／DecryptionError 等一律視為不存在，
            # 由呼叫端决定語意（resolve_credential 會拋 CredentialUnavailable）。
            return None
        return json.loads(resp["SecretString"])

    def delete_secret(self, ref: str) -> None:
        # revoke 語意：立即刪除、不保留 30 天回收窗（憑證外洩風險考量）。
        try:
            self._client.delete_secret(
                SecretId=ref, ForceDeleteWithoutRecovery=True
            )
        except Exception:
            # 已不存在時冪等返回。
            return

    def secret_exists(self, ref: str) -> bool:
        return self.get_secret(ref) is not None


# ---------------------------------------------------------------------------
# factory / injection
# ---------------------------------------------------------------------------

_client: SecretsManagerClient | None = None


def set_client(client: SecretsManagerClient | None) -> None:
    """注入自訂 client（測試用）；``None`` 重設為依環境變數建立。"""
    global _client
    _client = client


def get_client() -> SecretsManagerClient:
    global _client
    if _client is not None:
        return _client
    backend = os.environ.get("SECRETS_MANAGER_BACKEND", "memory").lower()
    if backend == "aws":
        _client = AwsSecretsManager()
    else:
        _client = InMemorySecretsManager()
    return _client


def secret_name_for(tenant_id: str, registry_id: str) -> str:
    """secret 命名約定（跨元件一致，reconciler／pull path 沿用）。"""
    return f"hwyuan/tenants/{tenant_id}/registries/{registry_id}"