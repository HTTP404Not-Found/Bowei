"""1.48 接線測試：SnsConsumer 批次處理、坏訊息隔離、hook 接線。

fixture 沿用 tests/fixtures.py（與 test_abuse_worker.py 相同 import 方式）。
"""

from __future__ import annotations

from abuse_worker import AbuseWorker
from abuse_worker.sns_consumer import SnsConsumer, build_wired_worker

from tests import fixtures as F


def test_build_wired_worker_has_hooks():
    w = build_wired_worker()
    assert isinstance(w, AbuseWorker)
    notified: list[str] = []
    w2 = build_wired_worker(notify=notified.append)
    # bound method 每次取值是新对象，比较底层 list 与函数身份不可靠：
    # 直接确认 hook 会把消息送进 notified
    w2._notify("hello")
    assert notified == ["hello"]


def test_poll_once_processes_batch_disable_app():
    """高嚴重度惡意 finding → consumer 处理并執行 disable_app hook。"""
    msg = F.sns_envelope(F.FINDING_CRYPTOMINING)  # Severity 8.0, Trojan
    consumer = SnsConsumer(
        worker=build_wired_worker(),
        receive=lambda n: [msg][:n],
    )
    ok = consumer.poll_once()
    assert ok == 1
    assert consumer.processed == ["finding-crypto-1"]
    record = consumer.worker.records[-1]
    assert "disable_app" in record.executed


def test_bad_message_isolated_not_fatal():
    good = F.sns_envelope(F.FINDING_PENTEST)  # PenTest → notify（會成功）
    batch = ["not-a-dict", good, 42]
    consumer = SnsConsumer(worker=build_wired_worker(), receive=lambda n: batch)
    ok = consumer.poll_once()
    assert ok == 1  # 只有 good 成功
    assert len(consumer.errors) == 2
    assert consumer.processed == ["finding-pentest-1"]


def test_run_forever_max_polls():
    calls = {"n": 0}

    def receive(n):
        calls["n"] += 1
        return []

    consumer = SnsConsumer(worker=build_wired_worker(), receive=receive)
    total = consumer.run_forever(max_polls=3)
    assert total == 0
    assert calls["n"] == 3


def test_load_test_finding_through_consumer_is_ignored():
    """「壓測」測試 finding 走完整 consumer 路径 → IGNORE，不誤停。"""
    consumer = SnsConsumer(
        worker=build_wired_worker(),
        receive=lambda n: [F.sns_envelope(F.FINDING_LOAD_TEST)],
    )
    ok = consumer.poll_once()
    assert ok == 1
    record = consumer.worker.records[-1]
    assert record.action.value == "ignore"
    assert record.executed == ["record_only"]
