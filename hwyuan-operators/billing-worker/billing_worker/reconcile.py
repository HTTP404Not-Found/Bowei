"""OpenCost 對帳：每小時以 OpenCost 實際成本補差額。

MockOpenCostClient 回傳 mock 的 OpenCost /allocation 回應形状：
{"data": [{"properties": {"namespace": ...}, "costs": {...}}]}
不發真實網路呼叫。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

D = Decimal


class OpenCostClient(Protocol):
    """OpenCost client 介面（真实實作走 HTTP，此處只有 mock）。"""

    def namespace_cost(self, namespace: str, hour: str) -> Decimal:
        """回傳某 namespace 在該小時的 OpenCost 實際成本。"""


@dataclass
class MockOpenCostClient:
    """mock OpenCost：預先注入每 (namespace, hour) 的成本。"""

    costs: dict[tuple[str, str], Decimal] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)

    def namespace_cost(self, namespace: str, hour: str) -> Decimal:
        self.calls.append((namespace, hour))
        return self.costs.get((namespace, hour), D("0"))


@dataclass
class ReconcileResult:
    """一小時對帳結果。"""

    namespace: str
    hour: str
    estimated: Decimal
    actual: Decimal
    adjustment: Decimal  # actual - estimated；正數＝補扣、負數＝退費
    balance_after: Decimal


def reconcile_hour(
    client: OpenCostClient,
    namespace: str,
    hour: str,
    estimated: Decimal,
    balance: Decimal,
) -> ReconcileResult:
    """以 OpenCost 實際成本對帳，補差額（多退少補）。

    預估扣款已先自餘額扣除；對帳時：
    - actual > estimated：補扣（餘額再減 adjustment）
    - actual < estimated：退費（餘額加回差額）
    """
    actual = client.namespace_cost(namespace, hour)
    adjustment = actual - estimated
    balance_after = balance - adjustment
    return ReconcileResult(
        namespace=namespace,
        hour=hour,
        estimated=estimated,
        actual=actual,
        adjustment=adjustment,
        balance_after=balance_after,
    )