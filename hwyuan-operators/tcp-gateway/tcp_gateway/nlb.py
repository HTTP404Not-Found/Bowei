"""Mock NLB client 介面與目標群組規劃。

MockNLBClient 模擬 AWS NLB 的 listener / target group / target 註冊操作，
全部保存在記憶體，不發任何真實網路呼叫。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class ListenerSpec:
    """一個 listener：同號 listener + 對應 target group。"""

    port: int
    protocol: str = "TCP"
    target_group_arn: str = ""


@dataclass(frozen=True)
class TargetGroupSpec:
    """一個 target group，註冊所有工作節點實例。"""

    name: str
    port: int
    instances: tuple[str, ...] = ()
    arn: str = ""


@runtime_checkable
class NLBClient(Protocol):
    """NLB client 介面。

    MockNLBClient（離線規劃）、BotoNLBClient（boto3）、SubprocessNLBClient
    （aws CLI subprocess）都實作此介面，plan_sync／TcpGateway  interchangeable。
    """

    arn: str

    def create_listener(self, port: int, protocol: str = "TCP",
                        target_group_arn: str = "") -> ListenerSpec: ...

    def delete_listener(self, port: int) -> None: ...

    def list_listeners(self) -> list[ListenerSpec]: ...

    def create_target_group(self, name: str, port: int) -> TargetGroupSpec: ...

    def delete_target_group(self, name: str) -> None: ...

    def list_target_groups(self) -> list[TargetGroupSpec]: ...

    def register_targets(self, tg_name: str, instance_ids: list[str]) -> None: ...

    def deregister_targets(self, tg_name: str, instance_ids: list[str]) -> None: ...

    def list_targets(self, tg_name: str) -> list[str]: ...


class MockNLBClient:
    """mock NLB client：listener、target group、target 註冊（纯記憶體）。"""

    def __init__(self, arn: str = "arn:aws:elasticloadbalancing:mock:nlb/tcp-gateway") -> None:
        self.arn = arn
        self._listeners: dict[int, ListenerSpec] = {}
        self._target_groups: dict[str, TargetGroupSpec] = {}
        self._targets: dict[str, set[str]] = {}  # tg name -> instance ids

    # --- listener ---
    def create_listener(self, port: int, protocol: str = "TCP",
                        target_group_arn: str = "") -> ListenerSpec:
        if port in self._listeners:
            raise ValueError(f"listener {port} already exists")
        spec = ListenerSpec(port=port, protocol=protocol,
                            target_group_arn=target_group_arn)
        self._listeners[port] = spec
        return spec

    def delete_listener(self, port: int) -> None:
        if port not in self._listeners:
            raise KeyError(f"no listener {port}")
        del self._listeners[port]

    def list_listeners(self) -> list[ListenerSpec]:
        return sorted(self._listeners.values(), key=lambda s: s.port)

    # --- target group ---
    def create_target_group(self, name: str, port: int) -> TargetGroupSpec:
        if name in self._target_groups:
            raise ValueError(f"target group {name} already exists")
        spec = TargetGroupSpec(
            name=name, port=port,
            arn=f"arn:aws:elasticloadbalancing:mock:tg/{name}",
        )
        self._target_groups[name] = spec
        self._targets[name] = set()
        return spec

    def delete_target_group(self, name: str) -> None:
        if name not in self._target_groups:
            raise KeyError(f"no target group {name}")
        del self._target_groups[name]
        self._targets.pop(name, None)

    def list_target_groups(self) -> list[TargetGroupSpec]:
        return sorted(self._target_groups.values(), key=lambda s: s.name)

    # --- targets ---
    def register_targets(self, tg_name: str, instance_ids: list[str]) -> None:
        if tg_name not in self._target_groups:
            raise KeyError(f"no target group {tg_name}")
        self._targets[tg_name].update(instance_ids)

    def deregister_targets(self, tg_name: str, instance_ids: list[str]) -> None:
        if tg_name not in self._target_groups:
            raise KeyError(f"no target group {tg_name}")
        self._targets[tg_name].difference_update(instance_ids)

    def list_targets(self, tg_name: str) -> list[str]:
        return sorted(self._targets.get(tg_name, set()))

    def target_count(self) -> int:
        return sum(len(v) for v in self._targets.values())


def plan_sync(
    client: NLBClient,
    desired_port: int,
    desired_instances: list[str],
    tg_name: str,
) -> dict[str, list[str]]:
    """依期望狀態同步 listener / target group / targets。

    回傳 action 摘要：created_listeners、created_target_groups、
    registered、deregistered。工作節點隨 CA 增減時以此自動同步。

    只使用 NLBClient 介面的公開方法（Mock／boto3／aws CLI 均可）。
    順序：先 target group（真實 NLB 的 listener default action 需要 TG ARN），
    再建同號 listener。
    """
    action = {"created_listeners": [], "created_target_groups": [], "registered": [], "deregistered": []}

    # target group（先建，.listener 的 default action 需要其 ARN）
    existing_tgs = {s.name: s for s in client.list_target_groups()}
    if tg_name in existing_tgs:
        tg_arn = existing_tgs[tg_name].arn
    else:
        tg_arn = client.create_target_group(tg_name, desired_port).arn
        action["created_target_groups"].append(tg_name)

    # listener（同號）
    existing_ports = {s.port for s in client.list_listeners()}
    if desired_port not in existing_ports:
        client.create_listener(desired_port, target_group_arn=tg_arn)
        action["created_listeners"].append(str(desired_port))

    # targets：直接註冊所有工作節點實例；節點移除時 deregister
    current = set(client.list_targets(tg_name))
    desired = set(desired_instances)
    to_register = sorted(desired - current)
    to_deregister = sorted(current - desired)
    if to_register:
        client.register_targets(tg_name, to_register)
    if to_deregister:
        client.deregister_targets(tg_name, to_deregister)
    action["registered"] = to_register
    action["deregistered"] = to_deregister
    return action