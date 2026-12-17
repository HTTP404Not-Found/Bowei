"""1.27 TTL 双層守（client-side 上限验証）測試。

背景（WORKPKG-KU.md 未解決事項 4）：rke2 server **不**強制 900s 上限
（`--ttl` 接受任意時長、default 24h），因此 900s 上限必须由 node-broker
client-side 政策強制。本檔覆盖：

- 第一層守：`TokenService.create()`／`validate_ttl_seconds()` 建立驗証；
- 第二層守：`TokenService.deliver()` 交付前對 token 中繼資料再验証
  （绕过 create() 注入的 token 也 fail-closed）；
- 部署層模拟：`IamPolicy.assert_token_ttl()` 與 `NodeBroker.deliver_token()`
  的政策層验証；
- 既有行為不回退：900s 建立成功、過期拒绝交付、撤銷後拒绝。

全部使用記憶體 mock，不連 AWS、無真實網路呼叫。
"""

from __future__ import annotations

import pytest

from node_broker import (
    NodeBroker,
    NodeRequest,
    TOKEN_TTL_SECONDS,
    TokenService,
    validate_ttl_seconds,
)
from node_broker.errors import TokenExpiredError, TokenTTLExceededError
from node_broker.policy import IamPolicy
from node_broker.token import BootstrapToken


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def broker() -> NodeBroker:
    return NodeBroker()


# ----------------------------------------------------------------------
# validate_ttl_seconds：核心验証函式
# ----------------------------------------------------------------------


def test_validate_ttl_accepts_bounds() -> None:
    assert validate_ttl_seconds(1) == 1
    assert validate_ttl_seconds(900) == 900  # 上限本身允許
    assert validate_ttl_seconds(TOKEN_TTL_SECONDS) == TOKEN_TTL_SECONDS


def test_validate_ttl_rejects_over_cap() -> None:
    with pytest.raises(TokenTTLExceededError):
        validate_ttl_seconds(901)
    with pytest.raises(TokenTTLExceededError):
        validate_ttl_seconds(86400)  # rke2 default 24h——server 不擋，client 擋


def test_validate_ttl_rejects_non_positive() -> None:
    with pytest.raises(TokenTTLExceededError):
        validate_ttl_seconds(0)
    with pytest.raises(TokenTTLExceededError):
        validate_ttl_seconds(-15)


def test_validate_ttl_rejects_non_int() -> None:
    for bad in (900.0, "900", True, False, None, [900]):
        with pytest.raises(TokenTTLExceededError):
            validate_ttl_seconds(bad)


def test_ttl_error_is_value_error_compatible() -> None:
    # 相容既有呼叫端（舊版以 ValueError 攔截）
    with pytest.raises(ValueError):
        validate_ttl_seconds(3600)


# ----------------------------------------------------------------------
# 第一層守：TokenService.create()
# ----------------------------------------------------------------------


def test_create_rejects_ttl_over_cap(broker: NodeBroker) -> None:
    with pytest.raises(TokenTTLExceededError):
        broker.tokens.create(ttl_seconds=3600)
    assert broker.tokens.create_commands == []  # 拒绝時不留命令軌跡


def test_create_accepts_cap_and_default(broker: NodeBroker) -> None:
    tok_default = broker.tokens.create()
    assert tok_default.ttl_seconds == 900
    tok_cap = broker.tokens.create(ttl_seconds=900)
    assert tok_cap.ttl_seconds == 900
    assert broker.tokens.create_commands[-1] == "rke2 token create --ttl 15m"


def test_create_rejects_zero_ttl(broker: NodeBroker) -> None:
    with pytest.raises(TokenTTLExceededError):
        broker.tokens.create(ttl_seconds=0)


# ----------------------------------------------------------------------
# 第二層守：deliver() 交付前對 token 中繼資料再验証
# ----------------------------------------------------------------------


def _ready_node(broker: NodeBroker) -> object:
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.mark_running(node)
    return node


def test_deliver_rejects_injected_over_cap_token(broker: NodeBroker) -> None:
    """绕过 create() 直接注入的 over-cap token：交付仍被拒（fail-closed）。"""
    node = _ready_node(broker)
    forged = BootstrapToken(
        token_id="tok-forged",
        secret="***",  # mock；真实環境不落盤
        ttl_seconds=86400,  # rke2 default 24h
        created_at=broker.tokens.clock.time(),
    )
    with pytest.raises(TokenTTLExceededError):
        broker.tokens.deliver(
            forged,
            node.instance_id,
            instance_tags={node.instance_id: [{"Key": "tenant", "Value": "alice"}]},
        )
    # 拒绝後未送出任何 SSM 命令
    assert broker.ssm.commands_for(node.instance_id) == []


def test_deliver_rejects_injected_zero_ttl_token(broker: NodeBroker) -> None:
    node = _ready_node(broker)
    forged = BootstrapToken(
        token_id="tok-zero",
        secret="***",
        ttl_seconds=0,
        created_at=broker.tokens.clock.time(),
    )
    with pytest.raises(TokenTTLExceededError):
        broker.tokens.deliver(
            forged,
            node.instance_id,
            instance_tags={node.instance_id: [{"Key": "tenant", "Value": "alice"}]},
        )


def test_deliver_still_rejects_expired_within_cap(
    broker: NodeBroker, clock: FakeClock
) -> None:
    """上限内但已过期的 token 仍被拒（既有行为不回退）。"""
    broker.tokens = TokenService(ssm=broker.ssm, clock=clock)
    node = _ready_node(broker)
    tok = broker.tokens.create(ttl_seconds=600)
    clock.advance(600)
    with pytest.raises(TokenExpiredError):
        broker.tokens.deliver(
            tok,
            node.instance_id,
            instance_tags={node.instance_id: [{"Key": "tenant", "Value": "alice"}]},
        )


def test_deliver_accepts_valid_token(broker: NodeBroker) -> None:
    node = _ready_node(broker)
    tok = broker.tokens.create()
    cmd_id = broker.tokens.deliver(
        tok,
        node.instance_id,
        instance_tags={node.instance_id: [{"Key": "tenant", "Value": "alice"}]},
    )
    assert cmd_id.startswith("cmd-")
    assert tok.delivered_via == cmd_id


# ----------------------------------------------------------------------
# 部署層模拟：IamPolicy.assert_token_ttl() 與 broker.deliver_token()
# ----------------------------------------------------------------------


def test_policy_assert_token_ttl() -> None:
    policy = IamPolicy()
    assert policy.assert_token_ttl(900) == 900
    with pytest.raises(TokenTTLExceededError):
        policy.assert_token_ttl(901)
    with pytest.raises(TokenTTLExceededError):
        policy.assert_token_ttl(0)


def test_broker_deliver_token_enforces_policy_layer(broker: NodeBroker) -> None:
    """broker.deliver_token 走政策層 + TokenService 兩層；正常路徑仍成功。"""
    node = _ready_node(broker)
    broker.deliver_token(node)
    assert node.state == "token-delivered"
    assert broker.tokens.tokens[node.token_id].ttl_seconds == 900


def test_broker_deliver_token_blocks_tampered_policy(
    broker: NodeBroker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """政策層被 tamper 成 over-cap 時，deliver_token 在建立 token 前即拒。"""
    node = _ready_node(broker)
    monkeypatch.setattr(
        IamPolicy, "assert_token_ttl", staticmethod(lambda ttl: validate_ttl_seconds(3600))
    )
    with pytest.raises(TokenTTLExceededError):
        broker.deliver_token(node)
    assert node.state == "running"  # 未進入 token-delivered
    assert broker.tokens.create_commands == []