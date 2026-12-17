"""真實 AWS SSM client 介面（可注入、可測；本輪不呼叫真實 AWS API）。

DoD 對照（1.27）：token 經 SSM Run Command 交付。此模組提供：

- `SSMClient`：結構性 Protocol，`MockSSMClient` 與兩種真實 client 都滿足，
  broker／TokenService 只依賴此介面（依賴反轉，mock 與真實實作可互換）。
- `BotoSSMClient`：boto3 `ssm.send_command` 的薄封裝。boto3 import 失敗
  （未安裝）時拋 `SsmUnavailableError`，**模組 import 本身不炸**。
- `AwsCliSSMClient`：環境無 boto3 時的替代路徑——以 subprocess 呼叫
  `aws ssm send-command`；runner 可注入（測試用 fake，不實際執行）。

真實環境中 `ssm:SendCommand` 的租戶 tag 條件由 IAM 在伺服器端強制；
兩種 client 仍先做本地預檢（與 mock 一致），目標沒有租戶節點 tag 即拒，
避免送出後才被伺服器端否決。
"""

from __future__ import annotations

import json
import shutil
import subprocess  # noqa: F401  （保留：子行程路径之型別引用）
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .errors import NodeBrokerError, SsmUnavailableError
from .ssm import SentCommand, SsmSendDenied


@runtime_checkable
class SSMClient(Protocol):
    """node-broker 對 SSM 的最小介面需求（與 `MockSSMClient` 簽名對齊）。"""

    def send_command(
        self,
        *,
        instance_ids: tuple[str, ...],
        instance_tags: dict[str, tuple[dict[str, str], ...]],
        document: str = "AWS-RunShellScript",
        parameters: dict[str, str] | None = None,
    ) -> SentCommand: ...


def _check_tenant_tags(
    instance_ids: tuple[str, ...],
    instance_tags: dict[str, tuple[dict[str, str], ...]],
) -> None:
    """本地預檢：每個目標實例都要有租戶節點 tag（否則伺服器端 IAM 必拒）。"""
    for iid in instance_ids:
        tags = instance_tags.get(iid, ())
        if "tenant" not in {t.get("Key") for t in tags}:
            raise SsmSendDenied(
                f"ssm:SendCommand 被拒：instance {iid} 沒有租戶節點 tag"
            )


def _import_boto3():
    """延遲 import boto3；未安裝時回傳 None（import 失敗不炸）。"""
    try:
        import boto3  # type: ignore

        return boto3
    except ImportError:
        return None


def _boto_parameters(parameters: dict[str, str] | None) -> dict[str, list[str]]:
    """boto3 `Parameters` 格式：值必須是字串清單。"""
    if not parameters:
        return {}
    out: dict[str, list[str]] = {}
    for key, value in parameters.items():
        out[key] = value if isinstance(value, list) else [value]
    return out


@dataclass
class BotoSSMClient:
    """boto3 路徑的真實 SSM client。

    `client` 可注入（測試用 fake boto3 client）；未注入且在無 boto3 的環境
    建立時拋 `SsmUnavailableError`。
    """

    client: object | None = None
    profile_name: str | None = None
    region_name: str | None = None

    def __post_init__(self) -> None:
        if self.client is None:
            boto3 = _import_boto3()
            if boto3 is None:
                raise SsmUnavailableError(
                    "boto3 未安裝且未注入 client：無法建立真實 SSM client"
                    "（可改用 AwsCliSSMClient 或注入 fake client 測試）"
                )
            # 修正（WORKPKG-LZ）：`boto3.client()` 不接受 `profile_name`
            # （那是 `boto3.Session()` 的參數），舊寫法對任何真實 boto3
            # 必炸 TypeError。正確路徑：先建 Session（帶 profile），
            # 再從 Session 取 ssm client（帶 region）。
            session = boto3.Session(profile_name=self.profile_name)
            self.client = session.client("ssm", region_name=self.region_name)

    def send_command(
        self,
        *,
        instance_ids: tuple[str, ...],
        instance_tags: dict[str, tuple[dict[str, str], ...]],
        document: str = "AWS-RunShellScript",
        parameters: dict[str, str] | None = None,
    ) -> SentCommand:
        _check_tenant_tags(instance_ids, instance_tags)
        resp = self.client.send_command(  # type: ignore[attr-defined]
            InstanceIds=list(instance_ids),
            DocumentName=document,
            Parameters=_boto_parameters(parameters),
        )
        return SentCommand(
            command_id=resp["Command"]["CommandId"],
            instance_ids=tuple(instance_ids),
            document=document,
            parameters=dict(parameters or {}),
        )


@dataclass
class AwsCliSSMClient:
    """subprocess 路徑：`aws ssm send-command`（無 boto3 環境的替代）。

    `runner` 可注入：`(argv: list[str]) -> str`，回傳 CLI 的 stdout JSON。
    未注入時用 `subprocess.run`；找不到 `aws` (executable) 拋
    `SsmUnavailableError`——模組 import 與建立過程皆不炸。
    """

    runner: object | None = None
    profile_name: str | None = None
    region_name: str | None = None

    def __post_init__(self) -> None:
        if self.runner is None:
            if shutil.which("aws") is None:
                raise SsmUnavailableError(
                    "找不到 aws CLI 且未注入 runner：無法建立 subprocess SSM client"
                )
            self.runner = self._subprocess_runner

    def _subprocess_runner(self, argv: list[str]) -> str:
        proc = subprocess.run(  # noqa: S603
            argv, capture_output=True, text=True, check=False
        )
        if proc.returncode != 0:
            raise NodeBrokerError(f"aws CLI 失敗（rc={proc.returncode}）：{proc.stderr}")
        return proc.stdout

    def send_command(
        self,
        *,
        instance_ids: tuple[str, ...],
        instance_tags: dict[str, tuple[dict[str, str], ...]],
        document: str = "AWS-RunShellScript",
        parameters: dict[str, str] | None = None,
    ) -> SentCommand:
        _check_tenant_tags(instance_ids, instance_tags)
        argv = ["aws", "ssm", "send-command", "--document-name", document]
        for iid in instance_ids:
            argv += ["--instance-ids", iid]
        if self.profile_name:
            argv += ["--profile", self.profile_name]
        if self.region_name:
            argv += ["--region", self.region_name]
        for key, value in (parameters or {}).items():
            items = value if isinstance(value, list) else [value]
            argv += ["--parameters", f"{key}={json.dumps(items)}"]
        stdout = self.runner(argv)  # type: ignore[operator]
        payload = json.loads(stdout)
        return SentCommand(
            command_id=payload["Command"]["CommandId"],
            instance_ids=tuple(instance_ids),
            document=document,
            parameters=dict(parameters or {}),
        )
