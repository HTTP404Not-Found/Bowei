"""登錄表（DoD 1.27a 介面）：node-broker 在啟動前登錄預期的實例 ID 與租戶，

node-attestor 比對後設定 `pool=dedicated` 與 `tenant=<租戶>`。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Registration:
    instance_id: str
    tenant: str


@dataclass
class RegistrationRegistry:
    entries: dict[str, Registration] = field(default_factory=dict)

    def register(self, instance_id: str, tenant: str) -> None:
        self.entries[instance_id] = Registration(instance_id=instance_id, tenant=tenant)

    def unregister(self, instance_id: str) -> None:
        self.entries.pop(instance_id, None)

    def lookup(self, instance_id: str) -> Registration | None:
        return self.entries.get(instance_id)

    def tenant_of(self, instance_id: str) -> str | None:
        reg = self.entries.get(instance_id)
        return reg.tenant if reg else None