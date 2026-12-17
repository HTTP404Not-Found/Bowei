"""真實 NLB client 轉接層（任務 1.30）。

提供兩種與 MockNLBClient 相同 NLBClient 介面的Real client：

- ``BotoNLBClient``：包装 boto3 的 ``elbv2`` client 物件（注入式，
  測試时注入 fake，不呼叫真實 AWS）。
- ``SubprocessNLBClient``：通过 ``aws elbv2`` CLI（subprocess）操作，
  runner 可注入（默認 ``subprocess.run``）。

設計要點：
- 真實 NLB 的 listener 建立需要 default action 指向 target group，
  因此 ``create_listener`` 必須給定 ``target_group_arn``；未給定時
  抛 ``ValueError``（與 MockNLBClient 行為區分，避免静默建出無動作的 listener）。
- ``create_target_group`` 在真實環境需要 ``VpcId``（缺陷 IS-1，WORKPKG-IS
   unresolved item 1；修正見 WORKPKG-ND）：建構子 ``vpc_id`` 顯式注入優先；
  未注入時以 ``describe_load_balancers`` 由 NLB ARN 反查 NLB 所在 VPC 並
  記憶體快取（兩種 client 相同語義）。
- ``BotoNLBClient`` 以記憶體快取記錄本 instance 建立過的 target group
  名稱（``describe_target_groups`` 需要 Names/Arns，無法只憑 LB ARN 列全部）；
  生產上 TG 名稱應由呼叫端（gateway 路由狀態）持久化，或用
  ``seed_target_groups()`` 回填。
- 本模組不含任何金鑰；boto3 採延遲 import（``make_boto_nlb_client``），
  單元測試不需要 boto3 即可導入本模組。
"""

from __future__ import annotations

import json
import subprocess
from typing import Callable

from .nlb import ListenerSpec, NLBClient, TargetGroupSpec

__all__ = [
    "NLBCommandError",
    "BotoNLBClient",
    "SubprocessNLBClient",
    "make_boto_nlb_client",
    "make_cli_nlb_client",
]


class NLBCommandError(RuntimeError):
    """aws CLI 指令失敗（非零內容）或輸出無法解析。"""


# ---------------------------------------------------------------------------
# boto3 client
# ---------------------------------------------------------------------------


class BotoNLBClient:
    """boto3 elbv2 轉接；``elbv2`` 物件注入（測試用 fake）。

    方法簽名與 :class:`~tcp_gateway.nlb.NLBClient` 協議一致，
    可直接交給 ``plan_sync`` / ``TcpGateway``。
    """

    def __init__(self, elbv2, load_balancer_arn: str,
                 vpc_id: str | None = None) -> None:
        self.elbv2 = elbv2
        self.arn = load_balancer_arn
        # IS-1 修正（WORKPKG-ND）：create_target_group 真實環境需要 VpcId；
        # 顯式注入優先，未注入時由 _resolve_vpc_id() 反查並快取。
        self._vpc_id = vpc_id
        # describe_target_groups 需要 Names/TargetGroupArns；快取本 instance
        # 建立過的名稱，list_target_groups 以此查詢。
        self._tg_names: set[str] = set()

    # --- target group 名稱回填（重啟後恢復快取） ---
    def seed_target_groups(self, names: list[str]) -> None:
        self._tg_names.update(names)

    # --- VPC 解析（IS-1 修正，WORKPKG-ND） ---
    def _resolve_vpc_id(self) -> str:
        """解析 NLB 所在 VPC（``create_target_group`` 真實環境必要參數）。

        顯式注入（建構子 ``vpc_id``）優先；否則以 ``describe_load_balancers``
        由 NLB ARN 反查，結果記憶體快取（每 instance 只查一次）。
        """
        if self._vpc_id:
            return self._vpc_id
        resp = self.elbv2.describe_load_balancers(LoadBalancerArns=[self.arn])
        lbs = resp.get("LoadBalancers", [])
        if not lbs:
            raise NLBCommandError(
                f"describe_load_balancers 查無結果：{self.arn}")
        self._vpc_id = lbs[0]["VpcId"]
        return self._vpc_id

    # --- listener ---
    def create_listener(self, port: int, protocol: str = "TCP",
                        target_group_arn: str = "") -> ListenerSpec:
        if not target_group_arn:
            raise ValueError(
                "真實 NLB listener 必須有 default action target group ARN")
        self.elbv2.create_listener(
            LoadBalancerArn=self.arn,
            Protocol=protocol,
            Port=port,
            DefaultActions=[{"Type": "forward", "TargetGroupArn": target_group_arn}],
        )
        return ListenerSpec(port=port, protocol=protocol,
                            target_group_arn=target_group_arn)

    def _listener_arn(self, port: int) -> str | None:
        resp = self.elbv2.describe_listeners(LoadBalancerArn=self.arn)
        for listener in resp.get("Listeners", []):
            if int(listener["Port"]) == port:
                return listener["ListenerArn"]
        return None

    def delete_listener(self, port: int) -> None:
        arn = self._listener_arn(port)
        if arn is None:
            raise KeyError(f"no listener {port}")
        self.elbv2.delete_listener(ListenerArn=arn)

    def list_listeners(self) -> list[ListenerSpec]:
        resp = self.elbv2.describe_listeners(LoadBalancerArn=self.arn)
        specs: list[ListenerSpec] = []
        for listener in resp.get("Listeners", []):
            actions = listener.get("DefaultActions") or [{}]
            tg_arn = actions[0].get("TargetGroupArn", "")
            specs.append(ListenerSpec(
                port=int(listener["Port"]),
                protocol=listener.get("Protocol", "TCP"),
                target_group_arn=tg_arn,
            ))
        return sorted(specs, key=lambda s: s.port)

    # --- target group ---
    def _tg_arn(self, name: str) -> str | None:
        resp = self.elbv2.describe_target_groups(Names=[name])
        groups = resp.get("TargetGroups", [])
        if not groups:
            return None
        return groups[0]["TargetGroupArn"]

    def create_target_group(self, name: str, port: int,
                            protocol: str = "TCP") -> TargetGroupSpec:
        resp = self.elbv2.create_target_group(
            Name=name, Port=port, Protocol=protocol, TargetType="instance",
            VpcId=self._resolve_vpc_id())  # IS-1 修正（WORKPKG-ND）
        group = resp["TargetGroups"][0]
        self._tg_names.add(name)
        return TargetGroupSpec(name=name, port=port, arn=group["TargetGroupArn"])

    def delete_target_group(self, name: str) -> None:
        arn = self._tg_arn(name)
        if arn is None:
            raise KeyError(f"no target group {name}")
        self.elbv2.delete_target_group(TargetGroupArn=arn)
        self._tg_names.discard(name)

    def list_target_groups(self) -> list[TargetGroupSpec]:
        if not self._tg_names:
            return []
        resp = self.elbv2.describe_target_groups(Names=sorted(self._tg_names))
        specs = [
            TargetGroupSpec(
                name=group["TargetName"],
                port=int(group["Port"]),
                arn=group["TargetGroupArn"],
            )
            for group in resp.get("TargetGroups", [])
        ]
        return sorted(specs, key=lambda s: s.name)

    # --- targets ---
    def register_targets(self, tg_name: str, instance_ids: list[str]) -> None:
        arn = self._tg_arn(tg_name)
        if arn is None:
            raise KeyError(f"no target group {tg_name}")
        self.elbv2.register_targets(
            TargetGroupArn=arn, Targets=[{"Id": i} for i in instance_ids])

    def deregister_targets(self, tg_name: str, instance_ids: list[str]) -> None:
        arn = self._tg_arn(tg_name)
        if arn is None:
            raise KeyError(f"no target group {tg_name}")
        self.elbv2.deregister_targets(
            TargetGroupArn=arn, Targets=[{"Id": i} for i in instance_ids])

    def list_targets(self, tg_name: str) -> list[str]:
        arn = self._tg_arn(tg_name)
        if arn is None:
            raise KeyError(f"no target group {tg_name}")
        resp = self.elbv2.describe_target_health(TargetGroupArn=arn)
        ids = [d["Target"]["Id"] for d in resp.get("TargetHealthDescriptions", [])]
        return sorted(ids)


def make_boto_nlb_client(load_balancer_arn: str, region_name: str,
                         elbv2=None,
                         vpc_id: str | None = None) -> BotoNLBClient:
    """建立 BotoNLBClient；``elbv2`` 未注入時延遲 import boto3 建立真實 client。

    ``vpc_id``（IS-1 修正，WORKPKG-ND）：顯式注入優先；未注入時由 client
    以 ``describe_load_balancers`` 反查。
    """
    if elbv2 is None:
        import boto3  # 延遲 import：單元測試不需要 boto3
        elbv2 = boto3.client("elbv2", region_name=region_name)
    return BotoNLBClient(elbv2, load_balancer_arn, vpc_id=vpc_id)


# ---------------------------------------------------------------------------
# aws CLI subprocess client
# ---------------------------------------------------------------------------


def _default_runner(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True)


class SubprocessNLBClient:
    """``aws elbv2`` CLI 轉接；``runner`` 注入式（測試用 fake，不真執行）。

    runner 簽名：``runner(argv: list[str]) -> CompletedProcess-like``，
    需有 ``returncode`` / ``stdout`` / ``stderr`` 屬性。
    """

    def __init__(self, load_balancer_arn: str, runner: Callable | None = None,
                 region_name: str | None = None,
                 vpc_id: str | None = None) -> None:
        self.arn = load_balancer_arn
        self._runner = runner or _default_runner
        self._region = region_name
        # IS-1 修正（WORKPKG-ND）：顯式注入優先，未注入時反查並快取。
        self._vpc_id = vpc_id
        self._tg_names: set[str] = set()

    def seed_target_groups(self, names: list[str]) -> None:
        self._tg_names.update(names)

    # --- VPC 解析（IS-1 修正，WORKPKG-ND） ---
    def _resolve_vpc_id(self) -> str:
        """解析 NLB 所在 VPC（``create-target-group`` 真實環境必要參數）。

        顯式注入（建構子 ``vpc_id``）優先；否則以 ``describe-load-balancers``
        由 NLB ARN 反查，結果記憶體快取（每 instance 只查一次）。
        """
        if self._vpc_id:
            return self._vpc_id
        resp = self._run("describe-load-balancers",
                         "--load-balancer-arns", self.arn)
        lbs = resp.get("LoadBalancers", [])
        if not lbs:
            raise NLBCommandError(
                f"describe-load-balancers 查無結果：{self.arn}")
        self._vpc_id = lbs[0]["VpcId"]
        return self._vpc_id

    def _run(self, *args: str) -> dict:
        argv = ["aws"]
        if self._region:
            argv += ["--region", self._region]
        argv += ["elbv2", *args, "--output", "json"]
        proc = self._runner(argv)
        if proc.returncode != 0:
            stderr = (proc.stderr or "").strip()
            raise NLBCommandError(
                f"aws elbv2 {' '.join(args[:2])} 失敗（rc={proc.returncode}）: {stderr}")
        text = (proc.stdout or "").strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise NLBCommandError(f"aws elbv2 輸出無法解析為 JSON: {exc}") from exc

    # --- listener ---
    def create_listener(self, port: int, protocol: str = "TCP",
                        target_group_arn: str = "") -> ListenerSpec:
        if not target_group_arn:
            raise ValueError(
                "真實 NLB listener 必須有 default action target group ARN")
        self._run(
            "create-listener",
            "--load-balancer-arn", self.arn,
            "--protocol", protocol,
            "--port", str(port),
            "--default-actions", f"Type=forward,TargetGroupArn={target_group_arn}",
        )
        return ListenerSpec(port=port, protocol=protocol,
                            target_group_arn=target_group_arn)

    def _listener_arn(self, port: int) -> str | None:
        resp = self._run("describe-listeners", "--load-balancer-arn", self.arn)
        for listener in resp.get("Listeners", []):
            if int(listener["Port"]) == port:
                return listener["ListenerArn"]
        return None

    def delete_listener(self, port: int) -> None:
        arn = self._listener_arn(port)
        if arn is None:
            raise KeyError(f"no listener {port}")
        self._run("delete-listener", "--listener-arn", arn)

    def list_listeners(self) -> list[ListenerSpec]:
        resp = self._run("describe-listeners", "--load-balancer-arn", self.arn)
        specs: list[ListenerSpec] = []
        for listener in resp.get("Listeners", []):
            actions = listener.get("DefaultActions") or [{}]
            tg_arn = actions[0].get("TargetGroupArn", "")
            specs.append(ListenerSpec(
                port=int(listener["Port"]),
                protocol=listener.get("Protocol", "TCP"),
                target_group_arn=tg_arn,
            ))
        return sorted(specs, key=lambda s: s.port)

    # --- target group ---
    def _tg_arn(self, name: str) -> str | None:
        resp = self._run("describe-target-groups", "--names", name)
        groups = resp.get("TargetGroups", [])
        if not groups:
            return None
        return groups[0]["TargetGroupArn"]

    def create_target_group(self, name: str, port: int,
                            protocol: str = "TCP") -> TargetGroupSpec:
        resp = self._run(
            "create-target-group",
            "--name", name,
            "--port", str(port),
            "--protocol", protocol,
            "--target-type", "instance",
            "--vpc-id", self._resolve_vpc_id(),  # IS-1 修正（WORKPKG-ND）
        )
        group = resp["TargetGroups"][0]
        self._tg_names.add(name)
        return TargetGroupSpec(name=name, port=port, arn=group["TargetGroupArn"])

    def delete_target_group(self, name: str) -> None:
        arn = self._tg_arn(name)
        if arn is None:
            raise KeyError(f"no target group {name}")
        self._run("delete-target-group", "--target-group-arn", arn)
        self._tg_names.discard(name)

    def list_target_groups(self) -> list[TargetGroupSpec]:
        if not self._tg_names:
            return []
        resp = self._run("describe-target-groups", "--names", *sorted(self._tg_names))
        specs = [
            TargetGroupSpec(
                name=group["TargetName"],
                port=int(group["Port"]),
                arn=group["TargetGroupArn"],
            )
            for group in resp.get("TargetGroups", [])
        ]
        return sorted(specs, key=lambda s: s.name)

    # --- targets ---
    def _targets_flag(self, instance_ids: list[str]) -> list[str]:
        flag: list[str] = []
        for i in instance_ids:
            flag += ["Id=" + i]
        return flag

    def register_targets(self, tg_name: str, instance_ids: list[str]) -> None:
        arn = self._tg_arn(tg_name)
        if arn is None:
            raise KeyError(f"no target group {tg_name}")
        self._run("register-targets", "--target-group-arn", arn,
                  "--targets", *self._targets_flag(instance_ids))

    def deregister_targets(self, tg_name: str, instance_ids: list[str]) -> None:
        arn = self._tg_arn(tg_name)
        if arn is None:
            raise KeyError(f"no target group {tg_name}")
        self._run("deregister-targets", "--target-group-arn", arn,
                  "--targets", *self._targets_flag(instance_ids))

    def list_targets(self, tg_name: str) -> list[str]:
        arn = self._tg_arn(tg_name)
        if arn is None:
            raise KeyError(f"no target group {tg_name}")
        resp = self._run("describe-target-health", "--target-group-arn", arn)
        ids = [d["Target"]["Id"] for d in resp.get("TargetHealthDescriptions", [])]
        return sorted(ids)


def make_cli_nlb_client(load_balancer_arn: str, region_name: str | None = None,
                        runner: Callable | None = None,
                        vpc_id: str | None = None) -> SubprocessNLBClient:
    """建 SubprocessNLBClient（runner 可注入；默認 subprocess.run）。

    ``vpc_id``（IS-1 修正，WORKPKG-ND）：顯式注入優先；未注入時由 client
    以 ``describe-load-balancers`` 反查。
    """
    return SubprocessNLBClient(load_balancer_arn, runner=runner,
                               region_name=region_name, vpc_id=vpc_id)


# 靜態確認：三種 client 都滿足 NLBClient 協議（runtime_checkable 只查方法）。
assert isinstance(BotoNLBClient(None, ""), NLBClient)
assert isinstance(SubprocessNLBClient(""), NLBClient)