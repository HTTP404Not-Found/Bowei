"""abuse-worker（任務 1.48 / 1.49）：GuardDuty finding 自動處理與信任分級。

 consumes EventBridge → SNS（hwyuan-guardduty-to-sns → hwyuan-platform-alerts）
的 GuardDuty finding，判定要停用哪個 app／tenant 並執行處置；同時實作
TrustLevel（new→standard→trusted）狀態機與 new 租戶限制審查。
純邏輯＋mock，不連真實 AWS。
"""

from .findings import (
    Action,
    FindingTarget,
    GuardDutyFinding,
    classify_finding,
    parse_sns_envelope,
    parse_finding,
)
from .trust import (
    TRUST_LABEL_KEY,
    RestrictionDecision,
    TrustLevel,
    TrustStateMachine,
    TrustTransitionError,
    namespace_trust_labels,
)
from .worker import AbuseWorker

__all__ = [
    "AbuseWorker",
    "Action",
    "FindingTarget",
    "GuardDutyFinding",
    "RestrictionDecision",
    "TRUST_LABEL_KEY",
    "TrustLevel",
    "TrustStateMachine",
    "TrustTransitionError",
    "classify_finding",
    "namespace_trust_labels",
    "parse_finding",
    "parse_sns_envelope",
]
