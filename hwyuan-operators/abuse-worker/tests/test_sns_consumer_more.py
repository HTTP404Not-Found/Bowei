"""1.48 补充测试：SnsConsumer 接线层（累犯升级、批次混合、坏訊息隔离、hook 传递）。

与 test_sns_consumer.py 互补：那边覆盖基本批次／坏訊息／run_forever，
这边覆盖 escalations、stateful receive、hook 侧效果与信任分级联动。
"""

from __future__ import annotations

from abuse_worker import Action, TrustLevel
from abuse_worker.sns_consumer import SnsConsumer, build_wired_worker

from tests import fixtures as F


def test_repeat_offender_escalates_to_disable_tenant():
    """同一 tenant 两封高严重度恶意 finding：第一次 disable_app、第二次 disable_tenant。"""
    disabled_tenants: list = []
    w = build_wired_worker(disable_tenant=lambda t: disabled_tenants.append(t))
    consumer = SnsConsumer(
        worker=w,
        receive=lambda n: [
            F.sns_envelope(F.FINDING_CRYPTOMINING),
            F.sns_envelope(F.FINDING_CRYPTOMINING),
        ],
    )
    ok = consumer.poll_once()
    assert ok == 2
    records = w.records
    assert records[0].action == Action.DISABLE_APP
    assert records[1].action == Action.DISABLE_TENANT
    assert disabled_tenants and disabled_tenants[0].tenant_id == F.TENANT_A
    # 停用 tenant 同时永久下调信任分级
    assert w.trust.level(F.TENANT_A) == TrustLevel.NEW
    assert w.trust.state(F.TENANT_A).demoted_permanently


def test_mixed_batch_actions_per_severity():
    """混合批次：恶意高严重度→disable_app、PenTest→notify、低严重度→notify。"""
    consumer = SnsConsumer(
        worker=build_wired_worker(),
        receive=lambda n: [
            F.sns_envelope(F.FINDING_CRYPTOMINING),
            F.sns_envelope(F.FINDING_PENTEST),
            F.sns_envelope(F.FINDING_LOW),
        ],
    )
    assert consumer.poll_once() == 3
    actions = [r.action for r in consumer.worker.records]
    assert actions == [Action.DISABLE_APP, Action.NOTIFY, Action.NOTIFY]
    assert len(consumer.processed) == 3
    assert consumer.errors == []


def test_stateful_receive_drains_queue_across_polls():
    """stateful receive（队列）＋run_forever：跨多轮 poll 抽干队列。"""
    queue = [F.sns_envelope(F.FINDING_PENTEST) for _ in range(3)]

    def receive(n):
        batch = queue[:n]
        del queue[:n]
        return batch

    consumer = SnsConsumer(worker=build_wired_worker(), receive=receive, batch_size=2)
    total = consumer.run_forever(max_polls=5)
    assert total == 3
    assert queue == []
    assert len(consumer.processed) == 3


def test_error_record_truncates_raw_message():
    """坏訊息隔离：errors 记录原始讯息前 200 字元＋错误类型。"""
    long_bad = "x" * 300
    consumer = SnsConsumer(worker=build_wired_worker(), receive=lambda n: [long_bad])
    assert consumer.poll_once() == 0
    assert len(consumer.errors) == 1
    raw, err = consumer.errors[0]
    assert len(raw) == 200
    assert "Error" in err


def test_block_hook_receives_target_and_bumps_violations():
    """中严重度 finding → block hook 收到 FindingTarget，违规累计 +1。"""
    blocked: list = []
    w = build_wired_worker(block=lambda t: blocked.append(t))
    consumer = SnsConsumer(worker=w, receive=lambda n: [F.sns_envelope(F.FINDING_PORT_SCAN)])
    assert consumer.poll_once() == 1
    assert blocked and blocked[0].tenant_id == F.TENANT_B
    assert w._violations[F.TENANT_B] == 1


def test_untagged_finding_notifies_without_side_effects():
    """无租户标记的 finding → notify（人工定位），不累计违规、不停用。"""
    notified: list[str] = []
    w = build_wired_worker(notify=notified.append)
    consumer = SnsConsumer(worker=w, receive=lambda n: [F.sns_envelope(F.FINDING_UNTAGGED)])
    assert consumer.poll_once() == 1
    record = w.records[-1]
    assert record.action == Action.NOTIFY
    assert notified and "finding-untagged-1" in notified[0]
    assert w._violations == {}


def test_batch_size_passed_to_receive():
    """consumer 把 batch_size 传给 receive（真实 SQS MaxNumberOfMessages 对应）。"""
    seen: list[int] = []

    def receive(n):
        seen.append(n)
        return []

    consumer = SnsConsumer(worker=build_wired_worker(), receive=receive, batch_size=25)
    consumer.poll_once()
    assert seen == [25]