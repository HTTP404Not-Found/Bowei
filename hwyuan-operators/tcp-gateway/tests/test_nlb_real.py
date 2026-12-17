"""真實 NLB client（boto3 / aws CLI subprocess）的 mock 測試（任務 1.30）。

不呼叫真實 AWS：boto3 client 與 subprocess runner 皆注入 fake。
"""

from __future__ import annotations

import json
import subprocess

import pytest

from tcp_gateway import (
    BotoNLBClient,
    ListenerSpec,
    NLBClient,
    NLBCommandError,
    SubprocessNLBClient,
    TargetGroupSpec,
    plan_sync,
)

LB_ARN = "arn:aws:elasticloadbalancing:us-east-1:123456789012:loadbalancer/net/tcp-gw/abc123"
TG_ARN = "arn:aws:elasticloadbalancing:us-east-1:123456789012:targetgroup/tg-a/def456"


# ---------------------------------------------------------------------------
# fake boto3 elbv2 client
# ---------------------------------------------------------------------------


class FakeELBv2:
    """模拟 boto3 elbv2 client 的最小行為（記憶體狀態）。"""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.listeners: dict[int, dict] = {}
        self.tgs: dict[str, dict] = {}
        self.targets: dict[str, list[str]] = {}

    def _record(self, name: str, **kwargs):
        self.calls.append((name, kwargs))

    def create_listener(self, **kw):
        self._record("create_listener", **kw)
        port = kw["Port"]
        if port in self.listeners:
            raise ValueError(f"DuplicateListenerError: {port}")
        self.listeners[port] = {
            "ListenerArn": f"arn:aws:elbv2:listener/{port}",
            "Port": port,
            "Protocol": kw.get("Protocol", "TCP"),
            "DefaultActions": kw.get("DefaultActions", []),
        }
        return {"Listeners": [self.listeners[port]]}

    def describe_listeners(self, **kw):
        self._record("describe_listeners", **kw)
        return {"Listeners": list(self.listeners.values())}

    def delete_listener(self, **kw):
        self._record("delete_listener", **kw)
        for port, spec in list(self.listeners.items()):
            if spec["ListenerArn"] == kw["ListenerArn"]:
                del self.listeners[port]
                return {}
        raise KeyError(kw["ListenerArn"])

    def describe_load_balancers(self, **kw):
        self._record("describe_load_balancers", **kw)
        return {"LoadBalancers": [{"LoadBalancerArn": LB_ARN,
                                    "VpcId": "vpc-fake001"}]}

    def create_target_group(self, **kw):
        self._record("create_target_group", **kw)
        name = kw["Name"]
        if name in self.tgs:
            raise ValueError(f"DuplicateTargetGroupError: {name}")
        self.tgs[name] = {
            "TargetGroupArn": TG_ARN if name == "tg-a" else f"arn:aws:elbv2:tg/{name}",
            "TargetName": name,
            "Port": kw["Port"],
        }
        self.targets[name] = []
        return {"TargetGroups": [self.tgs[name]]}

    def describe_target_groups(self, **kw):
        self._record("describe_target_groups", **kw)
        names = kw.get("Names", [])
        return {"TargetGroups": [self.tgs[n] for n in names if n in self.tgs]}

    def delete_target_group(self, **kw):
        self._record("delete_target_group", **kw)
        for name, spec in list(self.tgs.items()):
            if spec["TargetGroupArn"] == kw["TargetGroupArn"]:
                del self.tgs[name]
                self.targets.pop(name, None)
                return {}
        raise KeyError(kw["TargetGroupArn"])

    def register_targets(self, **kw):
        self._record("register_targets", **kw)
        arn = kw["TargetGroupArn"]
        name = next(n for n, s in self.tgs.items() if s["TargetGroupArn"] == arn)
        for t in kw["Targets"]:
            if t["Id"] not in self.targets[name]:
                self.targets[name].append(t["Id"])
        return {}

    def deregister_targets(self, **kw):
        self._record("deregister_targets", **kw)
        arn = kw["TargetGroupArn"]
        name = next(n for n, s in self.tgs.items() if s["TargetGroupArn"] == arn)
        drop = {t["Id"] for t in kw["Targets"]}
        self.targets[name] = [i for i in self.targets[name] if i not in drop]
        return {}

    def describe_target_health(self, **kw):
        self._record("describe_target_health", **kw)
        arn = kw["TargetGroupArn"]
        name = next((n for n, s in self.tgs.items() if s["TargetGroupArn"] == arn), None)
        ids = self.targets.get(name, [])
        return {"TargetHealthDescriptions": [{"Target": {"Id": i}} for i in ids]}


# ---------------------------------------------------------------------------
# fake subprocess runner
# ---------------------------------------------------------------------------


class FakeRunner:
    """模拟 subprocess.run：依 argv 子命令回預設 JSON，並記錄所有呼叫。"""

    def __init__(self, fail_subcommand: str | None = None):
        self.commands: list[list[str]] = []
        self.fail_subcommand = fail_subcommand

    def __call__(self, argv: list[str]) -> subprocess.CompletedProcess:
        self.commands.append(argv)
        sub = argv[argv.index("elbv2") + 1]
        if sub == self.fail_subcommand:
            return subprocess.CompletedProcess(argv, 1, "", "boom")
        if sub == "create-listener":
            port = int(argv[argv.index("--port") + 1])
            out = {"Listeners": [{"ListenerArn": f"arn:aws:elbv2:listener/{port}",
                                  "Port": port, "Protocol": "TCP",
                                  "DefaultActions": [{"Type": "forward",
                                                      "TargetGroupArn": TG_ARN}]}]}
        elif sub == "describe-listeners":
            out = {"Listeners": []}
        elif sub == "describe-load-balancers":
            out = {"LoadBalancers": [{"LoadBalancerArn": LB_ARN,
                                       "VpcId": "vpc-fake001"}]}
        elif sub == "create-target-group":
            out = {"TargetGroups": [{"TargetGroupArn": TG_ARN,
                                     "TargetName": argv[argv.index("--name") + 1],
                                     "Port": int(argv[argv.index("--port") + 1])}]}
        elif sub == "describe-target-groups":
            name = argv[argv.index("--names") + 1]
            out = {"TargetGroups": [{"TargetGroupArn": TG_ARN, "TargetName": name,
                                     "Port": 30080}]}
        elif sub == "register-targets" or sub == "deregister-targets":
            out = {}
        elif sub == "describe-target-health":
            out = {"TargetHealthDescriptions": [{"Target": {"Id": "i-1"}}]}
        else:
            out = {}
        return subprocess.CompletedProcess(argv, 0, json.dumps(out), "")


# ---------------------------------------------------------------------------
# 協議與構造
# ---------------------------------------------------------------------------


def test_clients_satisfy_nlb_protocol():
    assert isinstance(BotoNLBClient(FakeELBv2(), LB_ARN), NLBClient)
    assert isinstance(SubprocessNLBClient(LB_ARN, runner=FakeRunner()), NLBClient)


def test_boto_create_listener_requires_tg_arn():
    client = BotoNLBClient(FakeELBv2(), LB_ARN)
    with pytest.raises(ValueError):
        client.create_listener(30080)


def test_boto_create_listener_includes_default_action():
    fake = FakeELBv2()
    client = BotoNLBClient(fake, LB_ARN)
    spec = client.create_listener(30080, target_group_arn=TG_ARN)
    assert isinstance(spec, ListenerSpec)
    assert spec.port == 30080 and spec.target_group_arn == TG_ARN
    name, kw = fake.calls[-1]
    assert name == "create_listener"
    assert kw["LoadBalancerArn"] == LB_ARN
    assert kw["DefaultActions"] == [{"Type": "forward", "TargetGroupArn": TG_ARN}]


def test_boto_delete_listener_by_port_and_missing_raises():
    fake = FakeELBv2()
    client = BotoNLBClient(fake, LB_ARN)
    client.create_listener(30080, target_group_arn=TG_ARN)
    client.delete_listener(30080)
    assert fake.listeners == {}
    with pytest.raises(KeyError):
        client.delete_listener(30080)


def test_boto_target_group_crud():
    fake = FakeELBv2()
    client = BotoNLBClient(fake, LB_ARN)
    spec = client.create_target_group("tg-a", 30080)
    assert isinstance(spec, TargetGroupSpec) and spec.arn == TG_ARN
    assert [s.name for s in client.list_target_groups()] == ["tg-a"]
    client.delete_target_group("tg-a")
    assert client.list_target_groups() == []
    with pytest.raises(KeyError):
        client.delete_target_group("tg-a")


def test_boto_register_deregister_list_targets():
    fake = FakeELBv2()
    client = BotoNLBClient(fake, LB_ARN)
    client.create_target_group("tg-a", 30080)
    client.register_targets("tg-a", ["i-1", "i-2"])
    assert client.list_targets("tg-a") == ["i-1", "i-2"]
    client.deregister_targets("tg-a", ["i-2"])
    assert client.list_targets("tg-a") == ["i-1"]
    with pytest.raises(KeyError):
        client.list_targets("missing")


# ---------------------------------------------------------------------------
# plan_sync 端到端（协议相容性）
# ---------------------------------------------------------------------------


def test_plan_sync_with_boto_client():
    client = BotoNLBClient(FakeELBv2(), LB_ARN)
    action = plan_sync(client, 30080, ["i-1", "i-2"], "tg-a")
    assert action["created_target_groups"] == ["tg-a"]
    assert action["created_listeners"] == ["30080"]
    assert action["registered"] == ["i-1", "i-2"]
    # 第二次同步：無新建、無變動
    again = plan_sync(client, 30080, ["i-1", "i-2"], "tg-a")
    assert again["created_listeners"] == []
    assert again["created_target_groups"] == []
    assert again["registered"] == [] and again["deregistered"] == []


def test_plan_sync_scale_with_boto_client():
    client = BotoNLBClient(FakeELBv2(), LB_ARN)
    plan_sync(client, 30080, ["i-1"], "tg-a")
    up = plan_sync(client, 30080, ["i-1", "i-2"], "tg-a")
    assert up["registered"] == ["i-2"]
    down = plan_sync(client, 30080, ["i-1"], "tg-a")
    assert down["deregistered"] == ["i-2"]


# ---------------------------------------------------------------------------
# subprocess client
# ---------------------------------------------------------------------------


def test_subprocess_builds_aws_cli_argv():
    runner = FakeRunner()
    client = SubprocessNLBClient(LB_ARN, runner=runner, region_name="us-east-1")
    client.create_listener(30080, target_group_arn=TG_ARN)
    argv = runner.commands[-1]
    assert argv[:3] == ["aws", "--region", "us-east-1"]
    assert "elbv2" in argv and "create-listener" in argv
    assert f"Type=forward,TargetGroupArn={TG_ARN}" in argv
    assert argv[-2:] == ["--output", "json"]


def test_subprocess_create_listener_requires_tg_arn():
    client = SubprocessNLBClient(LB_ARN, runner=FakeRunner())
    with pytest.raises(ValueError):
        client.create_listener(30080)


def test_subprocess_failure_raises_nlb_command_error():
    runner = FakeRunner(fail_subcommand="create-listener")
    client = SubprocessNLBClient(LB_ARN, runner=runner)
    with pytest.raises(NLBCommandError):
        client.create_listener(30080, target_group_arn=TG_ARN)


def test_subprocess_default_runner_uses_subprocess_run(monkeypatch):
    captured: list[list[str]] = []

    def fake_run(argv, capture_output, text):
        captured.append(argv)
        return subprocess.CompletedProcess(argv, 0, json.dumps({"Listeners": []}), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    from tcp_gateway.nlb_real import _default_runner
    proc = _default_runner(["aws", "elbv2", "describe-listeners", "--output", "json"])
    assert proc.returncode == 0
    assert captured[0][:2] == ["aws", "elbv2"]


def test_plan_sync_with_subprocess_client():
    runner = FakeRunner()
    client = SubprocessNLBClient(LB_ARN, runner=runner)
    action = plan_sync(client, 30080, ["i-1"], "tg-a")
    assert action["created_target_groups"] == ["tg-a"]
    assert action["created_listeners"] == ["30080"]
    # 所有呼叫都透過注入 runner，未觸及真實 subprocess
    assert len(runner.commands) >= 4
    assert all(c[0] == "aws" for c in runner.commands)


# ---------------------------------------------------------------------------
# IS-1 修正（WORKPKG-ND）：create_target_group 必須帶 VpcId
# ---------------------------------------------------------------------------


def test_boto_create_target_group_includes_resolved_vpc_id():
    fake = FakeELBv2()
    client = BotoNLBClient(fake, LB_ARN)
    client.create_target_group("tg-a", 30080)
    ctg = [kw for name, kw in fake.calls if name == "create_target_group"]
    assert ctg and ctg[0]["VpcId"] == "vpc-fake001"
    # 反查路徑：describe_load_balancers 帶 NLB ARN
    dlb = [kw for name, kw in fake.calls if name == "describe_load_balancers"]
    assert dlb and dlb[0]["LoadBalancerArns"] == [LB_ARN]


def test_boto_explicit_vpc_id_skips_describe_and_is_used():
    fake = FakeELBv2()
    client = BotoNLBClient(fake, LB_ARN, vpc_id="vpc-explicit")
    client.create_target_group("tg-a", 30080)
    client.create_target_group("tg-b", 30081)
    assert not any(name == "describe_load_balancers" for name, _ in fake.calls)
    ctg = [kw for name, kw in fake.calls if name == "create_target_group"]
    assert len(ctg) == 2
    assert all(kw["VpcId"] == "vpc-explicit" for kw in ctg)


def test_boto_resolved_vpc_id_cached_single_describe():
    fake = FakeELBv2()
    client = BotoNLBClient(fake, LB_ARN)
    client.create_target_group("tg-a", 30080)
    client.create_target_group("tg-b", 30081)
    dlb = [name for name, _ in fake.calls if name == "describe_load_balancers"]
    assert len(dlb) == 1  # 只反查一次，後續用快取


def test_subprocess_create_target_group_includes_vpc_id():
    runner = FakeRunner()
    client = SubprocessNLBClient(LB_ARN, runner=runner)
    client.create_target_group("tg-a", 30080)
    ctg = [c for c in runner.commands if "create-target-group" in c][-1]
    assert ctg[ctg.index("--vpc-id") + 1] == "vpc-fake001"
    dlb = [c for c in runner.commands if "describe-load-balancers" in c]
    assert dlb
    assert dlb[0][dlb[0].index("--load-balancer-arns") + 1] == LB_ARN


def test_subprocess_explicit_vpc_id_skips_describe():
    runner = FakeRunner()
    client = SubprocessNLBClient(LB_ARN, runner=runner, vpc_id="vpc-explicit")
    client.create_target_group("tg-a", 30080)
    assert not any("describe-load-balancers" in c for c in runner.commands)
    ctg = [c for c in runner.commands if "create-target-group" in c][-1]
    assert ctg[ctg.index("--vpc-id") + 1] == "vpc-explicit"