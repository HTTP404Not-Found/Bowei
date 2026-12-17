"""費率與預估扣款計算。

每 5 分鐘依 requests 預估扣款：
小時費率 = CPU 核心數 × cpu_rate + 記憶體 GB × mem_rate + GPU × gpu_rate，
再乘副本數。每 5 分鐘扣款 = 小時費率 × (5/60)。
專屬節點另依實例小時計（instance_rate × 節點數）。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

D = Decimal


@dataclass(frozen=True)
class RateCard:
    """費率表（每小時單價，单位：货币/小時）。"""

    cpu_per_core_hour: Decimal = D("0.05")
    mem_per_gb_hour: Decimal = D("0.01")
    gpu_per_hour: Decimal = D("0.80")
    dedicated_instance_hour: Decimal = D("0.10")


def estimate_hourly_rate(
    cpu_cores: Decimal | str | float,
    mem_gb: Decimal | str | float,
    replicas: int,
    gpu: Decimal | str | float = 0,
    card: RateCard | None = None,
) -> Decimal:
    """單副本資源 requests → 小時費率（含副本數）。"""
    card = card or RateCard()
    cpu = D(str(cpu_cores))
    mem = D(str(mem_gb))
    g = D(str(gpu))
    per_replica = cpu * card.cpu_per_core_hour + mem * card.mem_per_gb_hour + g * card.gpu_per_hour
    return per_replica * D(replicas)


def estimate_for_period(
    hourly_rate: Decimal,
    minutes: int,
    dedicated_instances: int = 0,
    card: RateCard | None = None,
) -> Decimal:
    """依時長（分鐘）計算預估扣款；专属節點依實例小時計。"""
    card = card or RateCard()
    base = hourly_rate * D(minutes) / D(60)
    dedicated = D(dedicated_instances) * card.dedicated_instance_hour * D(minutes) / D(60)
    return base + dedicated


def dedicated_instance_hourly(instances: int, card: RateCard | None = None) -> Decimal:
    """专属節點的小時費率（實例數 × 單價）。"""
    card = card or RateCard()
    return D(instances) * card.dedicated_instance_hour