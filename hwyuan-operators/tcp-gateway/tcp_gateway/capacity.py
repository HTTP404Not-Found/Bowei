"""容量計算（依 R6）。

每台 NLB 可用 listener 數 = min(50, floor(500 / 工作節點數))。

含義：每個 listener 對應一個 target group，target group 會註冊所有工作節點；
500 是 NLB target 的總預算，50 是單台 NLB 的 listener 上限。
"""

from __future__ import annotations

NLB_MAX_LISTENERS = 50
TOTAL_TARGET_BUDGET = 500


def available_listeners(node_count: int) -> int:
    """回傳在給定工作節點數下，每台 NLB 還可建立的 listener 數。"""
    if node_count <= 0:
        # 沒有工作節點時不受 target 預算限制，只受 listener 上限限制
        return NLB_MAX_LISTENERS
    return min(NLB_MAX_LISTENERS, TOTAL_TARGET_BUDGET // node_count)


def max_workers_for_listeners(listener_count: int) -> int:
    """反向計算：要支撐 listener_count 個 listener，最多可有多少工作節點。"""
    if listener_count <= 0:
        return 0
    return TOTAL_TARGET_BUDGET // listener_count