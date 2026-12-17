"""濫用告警通知介面（task 2.3，工作包 IZ）。

告警評估（``services/abuse.py`` 的 ``evaluate_egress``／``evaluate_cpu``）
成立時除寫 AuditLog 外， additionally 透過可插拔的 notifier 發出外部通知：

- :class:`AlertNotifier` — 通知介面（Protocol）。
- :class:`LoggingAlertNotifier` — 預設：只印 log，不送任何外部請求
  （測試／離線／未設定 SNS 時的安全行為，與 ``MockSmsSender`` 同一原則）。
- ``services/sns_boto.py`` 提供 boto3 真 SNS 實作，依
  ``ABUSE_ALERT_BACKEND=boto3``＋``ABUSE_ALERT_SNS_TOPIC_ARN`` 注入。

**不寫入任何金鑰**：boto3 走 default credential chain（IAM role／
``AWS_PROFILE``），topic ARN 由環境變數提供。
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Protocol

logger = logging.getLogger("hwyuan.abuse.alerts")


class AlertNotifier(Protocol):
    """告警通知介面。真實供應商（SNS 等）實作同介面。"""

    def notify(self, alert_type: str, tenant_id: str,
               detail: Dict[str, Any]) -> None: ...


class LoggingAlertNotifier:
    """預設 notifier：只記 log，不做任何外部呼叫。"""

    def notify(self, alert_type: str, tenant_id: str,
               detail: Dict[str, Any]) -> None:
        logger.warning(
            "ABUSE ALERT [%s] tenant=%s detail=%s", alert_type, tenant_id, detail
        )


_notifier: AlertNotifier = LoggingAlertNotifier()


def set_alert_notifier(notifier: AlertNotifier) -> None:
    global _notifier
    _notifier = notifier


def get_alert_notifier() -> AlertNotifier:
    return _notifier


def reset_alert_notifier() -> None:
    """還原預設 notifier（測試 cleanup 用）。"""
    set_alert_notifier(LoggingAlertNotifier())


def notify_alert(alert_type: str, tenant_id: str,
                 detail: Dict[str, Any]) -> bool:
    """發出告警通知；notifier 失敗不得中斷主流程（回傳是否成功送達）。

    告警通知是 best-effort：外部通道（SNS）掛掉時只記 error log，
    AuditLog 已記錄的事實不受影響。
    """
    try:
        _notifier.notify(alert_type, tenant_id, detail)
        return True
    except Exception:
        logger.exception(
            "alert notification failed (type=%s tenant=%s)", alert_type, tenant_id
        )
        return False


def build_alert_payload(decision: Any) -> Dict[str, Any]:
    """把 ``AlertDecision`` 轉成 SNS message 屬性安全的 payload。"""
    return {
        "alert_type": decision.alert_type,
        "tenant_id": getattr(decision, "tenant_id", None),
        "threshold": decision.threshold,
        "value": decision.value,
        "detail": decision.detail,
    }