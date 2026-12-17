"""billing-worker (task 1.45): 預估扣款、OpenCost 對帳、欠費狀態機。

- 每 5 分鐘依 requests 預估扣款（CPU/記憶體/副本數 → 小時費率）
- 每小時以 OpenCost 對帳補差額（mock OpenCost 回應）
- 專屬節點依實例小時計
- 餘額不足 → 寬限期 → 停機 狀態機

全部純記憶體 / mock，不發真實網路呼叫、不連 AWS。
"""

from .rates import RateCard, estimate_hourly_rate, estimate_for_period
from .reconcile import MockOpenCostClient, reconcile_hour
from .state import BillingState, BillingStateMachine
from .worker import BillingWorker, LedgerEntry, TenantBilling

__all__ = [
    "RateCard",
    "estimate_hourly_rate",
    "estimate_for_period",
    "MockOpenCostClient",
    "reconcile_hour",
    "BillingState",
    "BillingStateMachine",
    "BillingWorker",
    "LedgerEntry",
    "TenantBilling",
]