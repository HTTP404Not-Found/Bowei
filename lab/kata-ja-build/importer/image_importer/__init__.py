"""image-importer — hwyuan 任務 1.36a 核心邏輯。

Public API：
- ImportRequest / ImportPlan / ImportPlanner：匯入規劃與 digest 去重
- target_path：目標路徑規則（公開 → mirror-public/<digest>；
  私有 → tenants/<tenant>/mirror/<digest>）
- build_crane_command / crane_reference：crane 命令字串產生（可測試）
- CraneExecutor / parse_command：crane 命令的真實執行介面
  （subprocess，runner 可注入；本套件測試不真跑程序、不連 registry）
- validate_* / PathRuleError：格式驗證

本套件本身不發起網路請求；crane 命令由上層 Kata Job 透過
CraneExecutor 實際執行。
"""

from .crane import build_crane_command, crane_reference
from .egress_policy import build_egress_network_policy
from .executor import CraneExecutor, ExecutionResult, parse_command
from .models import ImportRequest
from .paths import (
    DIGEST_RE,
    PLATFORM_RE,
    SOURCE_RE,
    TENANT_RE,
    PathRuleError,
    target_path,
    validate_digest,
    validate_platform,
    validate_source,
    validate_tenant,
)
from .planner import ImportPlan, ImportPlanner, PlanError
from .ssrf import (
    EGRESS_BLOCKED_CIDRS,
    PrivateAddressError,
    UnsafeURLError,
    assert_public_host,
    extract_source_host,
    is_private_address,
    validate_source_public,
)

__all__ = [
    "ImportRequest",
    "ImportPlan",
    "ImportPlanner",
    "PlanError",
    "PathRuleError",
    "target_path",
    "build_crane_command",
    "crane_reference",
    "CraneExecutor",
    "ExecutionResult",
    "parse_command",
    "validate_digest",
    "validate_tenant",
    "validate_platform",
    "validate_source",
    "build_egress_network_policy",
    "PrivateAddressError",
    "UnsafeURLError",
    "assert_public_host",
    "extract_source_host",
    "is_private_address",
    "validate_source_public",
    "EGRESS_BLOCKED_CIDRS",
    "DIGEST_RE",
    "TENANT_RE",
    "PLATFORM_RE",
    "SOURCE_RE",
]