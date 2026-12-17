"""Real SNS alert notifier (task 2.3, 工作包 IZ).

工作包 Z 只把濫用告警寫進 AuditLog；本模組補上外部通知通道：

- :class:`BotoSnsNotifier` — 用 boto3 ``sns.publish`` 把告警送到
  SNS topic（訂閱端可接 email／Slack／PagerDuty 等）。
- :func:`create_boto_sns_notifier` — 以 default credential chain
  （IAM role／``AWS_PROFILE``）建立 client；**不寫入任何金鑰**。
- :func:`apply_alert_backend` — 依 ``ABUSE_ALERT_BACKEND`` 環境變數決定
  注入 SNS notifier 或維持 logging（``main.py`` lifespan 呼叫），
  與 ``apply_route53_backend``（工作包 JL）同一模式。

環境變數：
- ``ABUSE_ALERT_BACKEND``：``boto3`` 才启用真 SNS；其他（預設）＝logging。
- ``ABUSE_ALERT_SNS_TOPIC_ARN``：topic ARN（boto3 模式必填，缺省略擲错）。
- ``ABUSE_ALERT_AWS_PROFILE``／``ABUSE_ALERT_AWS_REGION``：可选，覆盖
  default chain。
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

from app.services.alerts import (
    AlertNotifier,
    LoggingAlertNotifier,
    set_alert_notifier,
)


class SnsPublishError(Exception):
    """SNS publish 失敗。"""


class BotoSnsNotifier:
    """boto3 SNS 告警 notifier。"""

    def __init__(self, sns_client: Any, topic_arn: str):
        self._sns = sns_client
        self._topic_arn = topic_arn

    @property
    def topic_arn(self) -> str:
        return self._topic_arn

    def notify(self, alert_type: str, tenant_id: str,
               detail: Dict[str, Any]) -> None:
        subject = f"[hwyuan abuse] {alert_type} tenant={tenant_id}"
        if len(subject) > 100:  # SNS subject 上限 100 字元
            subject = subject[:97] + "..."
        try:
            self._sns.publish(
                TopicArn=self._topic_arn,
                Subject=subject,
                Message=json.dumps(detail, ensure_ascii=False, default=str),
                MessageAttributes={
                    "alert_type": {
                        "DataType": "String",
                        "StringValue": alert_type,
                    },
                    "tenant_id": {
                        "DataType": "String",
                        "StringValue": str(tenant_id),
                    },
                },
            )
        except Exception as exc:  # boto3 exceptions vary; normalize
            raise SnsPublishError(f"SNS publish failed: {exc}") from exc


def create_boto_sns_notifier(
    topic_arn: Optional[str] = None,
    profile: Optional[str] = None,
    region: Optional[str] = None,
    sns_client: Any = None,
) -> BotoSnsNotifier:
    """建立真 SNS notifier。

    ``sns_client`` 可注入（測試用 fake）；否則用 boto3 default chain。
    topic ARN 由參數或 ``ABUSE_ALERT_SNS_TOPIC_ARN`` 提供。
    """
    topic_arn = topic_arn or os.environ.get("ABUSE_ALERT_SNS_TOPIC_ARN") or ""
    if not topic_arn.startswith("arn:aws:sns:"):
        raise SnsPublishError(
            "ABUSE_ALERT_SNS_TOPIC_ARN 必須是 arn:aws:sns:... 格式"
        )
    if sns_client is None:
        import boto3  # lazy import：memory 模式不需要 boto3

        session = boto3.Session(
            profile_name=profile or os.environ.get("ABUSE_ALERT_AWS_PROFILE") or None,
            region_name=region or os.environ.get("ABUSE_ALERT_AWS_REGION") or None,
        )
        sns_client = session.client("sns")
    return BotoSnsNotifier(sns_client, topic_arn)


def apply_alert_backend(
    backend: Optional[str] = None,
    topic_arn: Optional[str] = None,
    profile: Optional[str] = None,
    region: Optional[str] = None,
) -> str:
    """依後端設定注入告警 notifier，回傳實際使用後端名稱。

    - ``ABUSE_ALERT_BACKEND=boto3`` → 真 SNS notifier（缺 topic ARN 時
      降回 logging 並記 error，不讓 app 起不來）。
    - 其他（預設 ``logging``）→ LoggingAlertNotifier（測試／離線）。
    """
    backend = (backend or os.environ.get("ABUSE_ALERT_BACKEND", "logging")).strip().lower()
    if backend == "boto3":
        try:
            set_alert_notifier(
                create_boto_sns_notifier(topic_arn=topic_arn,
                                         profile=profile, region=region)
            )
        except Exception:
            import logging

            logging.getLogger("hwyuan.abuse.alerts").exception(
                "ABUSE_ALERT_BACKEND=boto3 但 SNS notifier 初始化失敗，"
                "降回 logging notifier"
            )
            set_alert_notifier(LoggingAlertNotifier())
            return "logging(fallback)"
    else:
        backend = "logging"
        set_alert_notifier(LoggingAlertNotifier())
    return backend


def alert_backend_from_env() -> str:
    """目前環境變數選擇的後端（不實際建立 client，供診斷／測試）。"""
    return (os.environ.get("ABUSE_ALERT_BACKEND", "logging")).strip().lower() or "logging"