"""真實 SSM client 介面測試（工作包 AE；DoD 1.27 缺口縮小）。

全部注入 fake（fake boto3 client／fake subprocess runner），**不呼叫真實 AWS API**。
涵蓋：
- Protocol 對齊：MockSSMClient、BotoSSMClient、AwsCliSSMClient 都滿足 `SSMClientProtocol`；
- 三流程真實 client 串接：token TTL 900s、SSM Run Command 交付、Node 出現即撤銷；
- 錯誤路徑：缺租戶 tag 拒送、boto3 未安裝不炸（拋 SsmUnavailableError）、
  aws CLI 不存在不炸、CLI 回傳失敗、參數格式（boto3 Parameters 值為清單）。
"""

from __future__ import annotations

import json

import pytest

from node_broker import (
    AwsCliSSMClient,
    BotoSSMClient,
    NodeBroker,
    NodeRequest,
    SsmUnavailableError,
    TokenService,
    TOKEN_TTL_SECONDS,
)
from node_broker.aws_ssm import SSMClient
from node_broker.errors import TokenExpiredError
from node_broker.ssm import MockSSMClient, SSMClientProtocol, SsmSendDenied
from node_broker.token import BootstrapToken

TENANT_TAGS = {"i-1111": ({"Key": "tenant", "Value": "alice"},)}


# ----------------------------------------------------------------------
# fakes（注入用，不連 AWS）
# ----------------------------------------------------------------------


class FakeBotoSSM:
    """fake boto3 ssm client：記錄 send_command 呼叫參數。"""

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict] = []
        self.fail = fail
        self._seq = 0

    def send_command(self, **kwargs) -> dict:
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("InvalidInstanceID: 模擬 AWS 拒絕")
        self._seq += 1
        return {"Command": {"CommandId": f"boto-cmd-{self._seq:04d}"}}


class FakeRunner:
    """fake subprocess runner：記錄 argv、回傳偽造的 aws CLI JSON stdout。"""

    def __init__(self, *, rc_fail: bool = False) -> None:
        self.argvs: list[list[str]] = []
        self.rc_fail = rc_fail

    def __call__(self, argv: list[str]) -> str:
        self.argvs.append(argv)
        if self.rc_fail:
            raise RuntimeError("aws CLI 失敗（rc=255）：boom")
        self._seq = getattr(self, "_seq", 0) + 1
        return json.dumps({"Command": {"CommandId": f"cli-cmd-{self._seq:04d}"}})


# ----------------------------------------------------------------------
# Protocol 對齊
# ----------------------------------------------------------------------


def test_mock_satisfies_protocol() -> None:
    assert isinstance(MockSSMClient(), SSMClientProtocol)
    assert isinstance(MockSSMClient(), SSMClient)


def test_boto_client_satisfies_protocol() -> None:
    client = BotoSSMClient(client=FakeBotoSSM())
    assert isinstance(client, SSMClientProtocol)
    assert isinstance(client, SSMClient)


def test_cli_client_satisfies_protocol() -> None:
    client = AwsCliSSMClient(runner=FakeRunner())
    assert isinstance(client, SSMClientProtocol)
    assert isinstance(client, SSMClient)


# ----------------------------------------------------------------------
# BotoSSMClient（fake boto3）
# ----------------------------------------------------------------------


def test_boto_send_command_maps_parameters_to_list() -> None:
    fake = FakeBotoSSM()
    client = BotoSSMClient(client=fake)
    cmd = client.send_command(
        instance_ids=("i-1111",),
        instance_tags=TENANT_TAGS,
        parameters={"commands": ["echo hi", "systemctl restart rke2-agent"]},
    )
    assert cmd.command_id == "boto-cmd-0001"
    assert cmd.document == "AWS-RunShellScript"
    sent = fake.calls[0]
    assert sent["InstanceIds"] == ["i-1111"]
    assert sent["DocumentName"] == "AWS-RunShellScript"
    # boto3 Parameters 值必須是字串清單
    assert sent["Parameters"] == {"commands": ["echo hi", "systemctl restart rke2-agent"]}


def test_boto_rejects_instance_without_tenant_tag() -> None:
    fake = FakeBotoSSM()
    client = BotoSSMClient(client=fake)
    with pytest.raises(SsmSendDenied):
        client.send_command(
            instance_ids=("i-9999",),
            instance_tags={"i-9999": ({"Key": "Name", "Value": "x"},)},
        )
    assert fake.calls == []  # 本地預檢即拒，未送 AWS


def test_boto_missing_boto3_raises_unavailable_not_import_error() -> None:
    # boto3 已安裝時注入 None client 會走真實 boto3.client(...)；
    # 此處直接驗證「未安裝路徑」的行為：模擬 _import_boto3 回傳 None。
    import node_broker.aws_ssm as aws_ssm_mod

    original = aws_ssm_mod._import_boto3
    aws_ssm_mod._import_boto3 = lambda: None
    try:
        with pytest.raises(SsmUnavailableError):
            BotoSSMClient()
    finally:
        aws_ssm_mod._import_boto3 = original


def test_boto_default_path_builds_client_via_session(monkeypatch) -> None:
    """ WORKPKG-LZ 迴歸測試：未注入 client 的預設路徑走「真 boto3 構造」。

    Bug 重現（KU 4A-1a）：舊寫法 `boto3.client("ssm", profile_name=…)` 對任何
    真實 boto3 必炸 TypeError（`profile_name` 是 `boto3.Session()` 的參數，
    `boto3.client()` 不接受）。修法：`boto3.Session(profile_name=…)` →
    `session.client("ssm", region_name=…)`。

    離線做法：monkeypatch 真實 boto3 的 `Session`／`client`，記錄呼叫參數，
    不呼叫任何 AWS API。
    """
    import boto3

    calls: list[dict] = []

    class RecordingSession:
        def __init__(self, **kwargs) -> None:
            calls.append({"kind": "session", "kwargs": kwargs})
            self.kwargs = kwargs

        def client(self, name, **kwargs) -> FakeBotoSSM:
            calls.append({"kind": "client", "name": name, "kwargs": kwargs})
            return FakeBotoSSM()

    monkeypatch.setattr(boto3, "Session", RecordingSession)
    # 防呆：即使程式碼退回呼叫模組層 `boto3.client(...)` 也記錄下來（不實際連線）
    def _boom_client(*args, **kwargs):
        calls.append({"kind": "module-client", "args": args, "kwargs": kwargs})
        raise AssertionError("預設路徑不得使用 boto3.client()（不接受 profile_name）")

    monkeypatch.setattr(boto3, "client", _boom_client, raising=False)

    client = BotoSSMClient(profile_name="hwyuan", region_name="us-west-2")

    # 構造成功：先建 Session（profile_name 在 Session 層），再取 ssm client（region 在 client 層）
    assert calls[0] == {"kind": "session", "kwargs": {"profile_name": "hwyuan"}}
    assert calls[1] == {"kind": "client", "name": "ssm", "kwargs": {"region_name": "us-west-2"}}
    assert isinstance(client.client, FakeBotoSSM)

    # 預設路徑構造出的 client 可正常走 send_command（預檢＋參數映射）
    cmd = client.send_command(
        instance_ids=("i-1111",),
        instance_tags=TENANT_TAGS,
        parameters={"commands": ["echo hi"]},
    )
    assert cmd.command_id == "boto-cmd-0001"


def test_boto_default_path_without_profile_or_region(monkeypatch) -> None:
    """預設路徑不帶 profile／region 也要能構造（Session 接受 None）。"""
    import boto3

    seen: list[dict] = []

    class RecordingSession:
        def __init__(self, **kwargs) -> None:
            seen.append({"kind": "session", "kwargs": kwargs})

        def client(self, name, **kwargs) -> FakeBotoSSM:
            seen.append({"kind": "client", "name": name, "kwargs": kwargs})
            return FakeBotoSSM()

    monkeypatch.setattr(boto3, "Session", RecordingSession)
    client = BotoSSMClient()
    assert seen == [
        {"kind": "session", "kwargs": {"profile_name": None}},
        {"kind": "client", "name": "ssm", "kwargs": {"region_name": None}},
    ]
    assert isinstance(client.client, FakeBotoSSM)


def test_boto_aws_error_propagates() -> None:
    client = BotoSSMClient(client=FakeBotoSSM(fail=True))
    with pytest.raises(RuntimeError):
        client.send_command(instance_ids=("i-1111",), instance_tags=TENANT_TAGS)


# ----------------------------------------------------------------------
# AwsCliSSMClient（fake runner）
# ----------------------------------------------------------------------


def test_cli_send_command_builds_argv_and_parses_response() -> None:
    runner = FakeRunner()
    client = AwsCliSSMClient(runner=runner, profile_name="hwyuan", region_name="ap-southeast-1")
    cmd = client.send_command(
        instance_ids=("i-1111",),
        instance_tags=TENANT_TAGS,
        parameters={"commands": ["echo hi"]},
    )
    assert cmd.command_id == "cli-cmd-0001"
    argv = runner.argvs[0]
    assert argv[:4] == ["aws", "ssm", "send-command", "--document-name"]
    assert "AWS-RunShellScript" in argv
    assert "--instance-ids" in argv and "i-1111" in argv
    assert "--profile" in argv and "hwyuan" in argv
    assert "--region" in argv and "ap-southeast-1" in argv
    assert any(a.startswith("commands=") for a in argv)
    # --parameters 的值為合法 JSON 清單
    param_arg = next(a for a in argv if a.startswith("commands="))
    assert json.loads(param_arg.split("=", 1)[1]) == ["echo hi"]


def test_cli_rejects_instance_without_tenant_tag() -> None:
    runner = FakeRunner()
    client = AwsCliSSMClient(runner=runner)
    with pytest.raises(SsmSendDenied):
        client.send_command(instance_ids=("i-9999",), instance_tags={})
    assert runner.argvs == []


def test_cli_runner_failure_propagates() -> None:
    client = AwsCliSSMClient(runner=FakeRunner(rc_fail=True))
    with pytest.raises(RuntimeError):
        client.send_command(instance_ids=("i-1111",), instance_tags=TENANT_TAGS)


def test_cli_missing_aws_binary_raises_unavailable(monkeypatch) -> None:
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(SsmUnavailableError):
        AwsCliSSMClient()


# ----------------------------------------------------------------------
# 三流程真實 client 串接（DoD 1.27；注入 fake boto3，不呼叫 AWS）
# ----------------------------------------------------------------------


def _broker_with_boto(fake: FakeBotoSSM) -> NodeBroker:
    broker = NodeBroker(ssm=BotoSSMClient(client=fake))
    return broker


def test_flow_token_ttl_900s_via_boto_client() -> None:
    """流程一：token TTL 900s——真實 client 路徑下 TTL 上限仍為 15 分鐘。"""
    fake = FakeBotoSSM()
    broker = _broker_with_boto(fake)
    assert broker.tokens.ssm is broker.ssm  # TokenService 拿到的是真實 client
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.mark_running(node)
    broker.deliver_token(node)
    tok = broker.tokens.tokens[node.token_id]
    assert tok.ttl_seconds == TOKEN_TTL_SECONDS == 900
    assert broker.tokens.create_commands[-1] == "rke2 token create --ttl 15m"
    # 超過 TTL 的 token 在真實 client 路徑下也拒絕交付
    with pytest.raises(ValueError):
        broker.tokens.create(ttl_seconds=901)


def test_flow_ssm_delivery_via_boto_client() -> None:
    """流程二：SSM 交付——Run Command 送到正確 instance、文件與參數正確。"""
    fake = FakeBotoSSM()
    broker = _broker_with_boto(fake)
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.mark_running(node)
    cmd_id = broker.deliver_token(node)
    assert cmd_id == "boto-cmd-0001"
    assert len(fake.calls) == 1
    sent = fake.calls[0]
    assert sent["InstanceIds"] == [node.instance_id]
    assert sent["DocumentName"] == "AWS-RunShellScript"
    commands = sent["Parameters"]["commands"]
    assert any("token-file" in c for c in commands)
    assert any("systemctl restart rke2-agent" in c for c in commands)
    # token 記錄交付來源為該 SSM command
    tok = broker.tokens.tokens[node.token_id]
    assert tok.delivered_via == cmd_id
    assert node.state == "token-delivered"


def test_flow_node_appear_revokes_token_via_boto_client() -> None:
    """流程三：Node 出現即撤銷——真實 client 路徑下 token 立即刪除、再交付即拒。"""
    fake = FakeBotoSSM()
    broker = _broker_with_boto(fake)
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.mark_running(node)
    broker.deliver_token(node)
    tok_id = node.token_id
    broker.on_node_appear(node)
    assert node.state == "ready"
    assert broker.tokens.tokens[tok_id].revoked  # Node 出現後立即撤銷
    # 撤銷後的 token 不可再經真實 client 交付
    with pytest.raises(TokenExpiredError):
        broker.tokens.deliver(
            broker.tokens.tokens[tok_id],
            node.instance_id,
            instance_tags=TENANT_TAGS,
        )
    # 撤銷不產生新的 AWS 呼叫（仍只有交付時那一次）
    assert len(fake.calls) == 1


def test_flow_full_lifecycle_with_cli_client() -> None:
    """三流程改走 aws CLI 路徑（fake runner）：建立 → 交付 → Node 出現撤銷。"""
    runner = FakeRunner()
    broker = NodeBroker(ssm=AwsCliSSMClient(runner=runner))
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.mark_running(node)
    cmd_id = broker.deliver_token(node)
    assert cmd_id == "cli-cmd-0001"
    assert len(runner.argvs) == 1
    broker.on_node_appear(node)
    assert broker.tokens.tokens[node.token_id].revoked
    assert node.state == "ready"


def test_token_service_accepts_any_protocol_client() -> None:
    """TokenService 依賴反轉：mock 與真實 client 可互換，行為一致。"""
    tok_svc_mock = TokenService(ssm=MockSSMClient())
    fake = FakeBotoSSM()
    tok_svc_boto = TokenService(ssm=BotoSSMClient(client=fake))
    tok1 = tok_svc_mock.create()
    tok2 = tok_svc_boto.create()
    assert tok1.ttl_seconds == tok2.ttl_seconds == 900
    # 過期 token 兩條路徑都拒
    expired = BootstrapToken(token_id="x", secret="s", ttl_seconds=900, created_at=0.0)
    for svc in (tok_svc_mock, tok_svc_boto):
        with pytest.raises(TokenExpiredError):
            svc.deliver(expired, "i-1111", instance_tags=TENANT_TAGS)
