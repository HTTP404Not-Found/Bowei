"""tcp-gateway (task 1.30): NLB listener/port capacity planning for TCP apps.

核心邏輯（純記憶體，不連 AWS）：
- 容量：每台 NLB 可用 listener 數 = min(50, floor(500 / 工作節點數))（R6）
- 埠分配表：登記 / 釋放 / 重用
- 目標群組規劃：工作節點增減時計算要建立的 listener / target group 與註冊目標
- MockNLBClient：mock 的 NLB client 介面，供規劃器同步使用
"""

from .capacity import (
    NLB_MAX_LISTENERS,
    TOTAL_TARGET_BUDGET,
    available_listeners,
    max_workers_for_listeners,
)
from .ports import PortRegistry, PortAllocation
from .nlb import (
    MockNLBClient,
    ListenerSpec,
    TargetGroupSpec,
    NLBClient,
    plan_sync,
)
from .nlb_real import (
    NLBCommandError,
    BotoNLBClient,
    SubprocessNLBClient,
    make_boto_nlb_client,
    make_cli_nlb_client,
)
from .gateway import (
    TcpGateway,
    PoolFullError,
    PortConflictError,
)
from .dns import tcp_hostname

__all__ = [
    "NLB_MAX_LISTENERS",
    "TOTAL_TARGET_BUDGET",
    "available_listeners",
    "max_workers_for_listeners",
    "PortRegistry",
    "PortAllocation",
    "MockNLBClient",
    "ListenerSpec",
    "TargetGroupSpec",
    "NLBClient",
    "plan_sync",
    "NLBCommandError",
    "BotoNLBClient",
    "SubprocessNLBClient",
    "make_boto_nlb_client",
    "make_cli_nlb_client",
    "TcpGateway",
    "PoolFullError",
    "PortConflictError",
    "tcp_hostname",
]