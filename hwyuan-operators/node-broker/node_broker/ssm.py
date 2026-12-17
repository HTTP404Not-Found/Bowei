"""SSM：Run Command 交付 token（`ssm:SendCommand` 限租戶節點 tag）。

- `SSMClientProtocol`：結構性介面（broker／TokenService 只依賴它）。
- `MockSSMClient`：純記憶體 mock（不連 AWS）。
- 真實 client（boto3／aws CLI）見 `aws_ssm.py`，同樣滿足此介面。
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from .errors import NodeBrokerError

_CMD_SEQ = itertools.count(1)


class SsmSendDenied(NodeBrokerError):
    """`ssm:SendCommand` 條件不符（目標沒有租戶節點 tag）。"""


@dataclass(frozen=True)
class SentCommand:
    command_id: str
    instance_ids: tuple[str, ...]
    document: str
    parameters: dict[str, str]


@runtime_checkable
class SSMClientProtocol(Protocol):
    """node-broker 對 SSM client 的最小需求（與真實 client 簽名對齊）。"""

    def send_command(
        self,
        *,
        instance_ids: tuple[str, ...],
        instance_tags: dict[str, tuple[dict[str, str], ...]],
        document: str = "AWS-RunShellScript",
        parameters: dict[str, str] | None = None,
    ) -> SentCommand: ...


@dataclass
class MockSSMClient:
    commands: list[SentCommand] = field(default_factory=list)

    def send_command(
        self,
        *,
        instance_ids: tuple[str, ...],
        instance_tags: dict[str, tuple[dict[str, str], ...]],
        document: str = "AWS-RunShellScript",
        parameters: dict[str, str] | None = None,
    ) -> SentCommand:
        """對一組 instance 送 Run Command；instance_tags 是 instance_id → tags 清單。"""
        for iid in instance_ids:
            tags = instance_tags.get(iid, ())
            if "tenant" not in {t.get("Key") for t in tags}:
                raise SsmSendDenied(
                    f"ssm:SendCommand 被拒：instance {iid} 沒有租戶節點 tag"
                )
        cmd = SentCommand(
            command_id=f"cmd-{next(_CMD_SEQ):04d}",
            instance_ids=tuple(instance_ids),
            document=document,
            parameters=dict(parameters or {}),
        )
        self.commands.append(cmd)
        return cmd

    def commands_for(self, instance_id: str) -> list[SentCommand]:
        return [c for c in self.commands if instance_id in c.instance_ids]