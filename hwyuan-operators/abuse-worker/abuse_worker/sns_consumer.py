"""1.48 接線：GuardDuty → EventBridge → SNS → AbuseWorker 的 consumer 端。

abuse-worker 核心（worker.py）已提供判定與處置流程；本模块补上「谁来喂
SNS 訊息」的接線層：

- ``SnsConsumer``：以可注入的 ``receive(max_messages) -> list[dict]``
  （真實實作走 SQS Long Polling / SNS subscription 确认）拉批次訊息，
  逐筆交 ``AbuseWorker.process_sns_message``；單筆解析失敗不中斷批次
  （記錄到 ``errors`` 供告警，符合 runbook「不讓一封坏訊息卡死 consumer」）。
- ``build_wired_worker(...)``：把四个副作用 hook（notify/block/disable_app/
  disable_tenant）預綁到記錄型 real hook 骨架（呼叫端可換成 SNS 通知、
  Calico GlobalNetworkPolicy 下發、portal app 停用 API）。

不連真實 AWS；測試用 fake receive。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .worker import AbuseWorker

ReceiveFn = Callable[[int], "list[dict[str, Any]]"]


def _log_hook(name: str) -> Callable[..., None]:
    """記錄型 hook 骨架（呼叫端替換為真实副作用）。"""
    def _hook(*args: Any, **kwargs: Any) -> None:
        return None
    _hook.__name__ = f"{name}_hook"
    return _hook


def build_wired_worker(
    *,
    notify: Callable[[str], None] | None = None,
    block: Callable[..., None] | None = None,
    disable_app: Callable[..., None] | None = None,
    disable_tenant: Callable[..., None] | None = None,
) -> AbuseWorker:
    """組一個 hook 已接線（可注入真实副作用）的 AbuseWorker。"""
    return AbuseWorker(
        notify=notify or _log_hook("notify"),
        block=block or _log_hook("block"),
        disable_app=disable_app or _log_hook("disable_app"),
        disable_tenant=disable_tenant or _log_hook("disable_tenant"),
    )


@dataclass
class SnsConsumer:
    """SNS/SQS 批次 consumer：receive → process_sns_message。"""

    worker: AbuseWorker
    receive: ReceiveFn
    batch_size: int = 10
    processed: list[str] = field(default_factory=list)  # finding_id 軌跡
    errors: list[tuple[str, str]] = field(default_factory=list)  # (raw, error)

    def poll_once(self) -> int:
        """拉一批、逐筆處理；回傳成功處理筆數。"""
        messages = self.receive(self.batch_size)
        ok = 0
        for msg in messages:
            try:
                record = self.worker.process_sns_message(msg)
                self.processed.append(record.finding_id)
                ok += 1
            except Exception as e:  # 坏訊息不中斷批次
                self.errors.append((str(msg)[:200], f"{type(e).__name__}: {e}"))
        return ok

    def run_forever(self, max_polls: int | None = None) -> int:
        """迴圈 polling（cron/長駐进程用）；``max_polls`` 供測試收斂。"""
        total = 0
        polls = 0
        while max_polls is None or polls < max_polls:
            total += self.poll_once()
            polls += 1
            if max_polls is not None and polls >= max_polls:
                break
        return total
