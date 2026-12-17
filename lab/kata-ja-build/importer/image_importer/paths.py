"""目標路徑規則與格式驗證（任務 1.36a）。

目標路徑規則：
- 公開 registry → mirror-public/<digest>
- 租戶私有映像 → tenants/<tenant>/mirror/<digest>
"""

from __future__ import annotations

import re
from typing import Optional

# digest：sha256:<64 小寫 hex>
DIGEST_RE = re.compile(r"^sha256:[a-f0-9]{64}$")

# 租戶名：与任務 1.33 的 [a-z0-9]{3,20} 一致（不得含 '-'）
TENANT_RE = re.compile(r"^[a-z0-9]{3,20}$")

# 平台：os/arch 或 os/arch/variant，如 linux/amd64、linux/arm/v7、windows/amd64
PLATFORM_RE = re.compile(r"^[a-z0-9_.-]+/[a-z0-9_.-]+(?:/[a-z0-9_.-]+)?$")

# 源仓庫引用：registry[:port]/path/...，registry 之後至少两段
SOURCE_RE = re.compile(r"^[a-z0-9_.-]+(?::[0-9]+)?(?:/[a-z0-9_.-]+)+$")


class PathRuleError(Exception):
    """输入不符合路径/格式規则。"""


def validate_digest(digest: str) -> None:
    if not isinstance(digest, str) or not DIGEST_RE.match(digest):
        raise PathRuleError(f"digest 不合法（必須為 sha256:<64 小寫 hex>）: {digest!r}")


def validate_tenant(tenant: str) -> None:
    if not isinstance(tenant, str) or not TENANT_RE.match(tenant):
        raise PathRuleError(f"租戶名不合法（必須為 [a-z0-9]{{3,20}}）: {tenant!r}")


def validate_platform(platform: str) -> None:
    if not isinstance(platform, str) or not PLATFORM_RE.match(platform):
        raise PathRuleError(f"平台不合法（必須為 os/arch[/variant]）: {platform!r}")


def validate_source(source: str, *, resolver=None) -> None:
    if not isinstance(source, str) or not SOURCE_RE.match(source):
        raise PathRuleError(f"源仓庫引用不合法: {source!r}")
    # SSRF 守衛（工作包 DO，修 pentest S7-1）：格式合法但指向私網／metadata
    # 位址的 source（如 169.254.169.254:5000/metadata/latest）一并拒絕。
    # resolver 延遲 import 避免循環；None 時只做字面量／格式檢查（離線语义）。
    from .ssrf import validate_source_public

    validate_source_public(source, resolver=resolver)


def target_path(digest: str, tenant: Optional[str] = None) -> str:
    """依 digest 与租戶計算目標存儲路徑。

    - tenant 為 None → 公開鏡像：mirror-public/<digest>
    - tenant 有值   → 租戶鏡像：tenants/<tenant>/mirror/<digest>
    """
    validate_digest(digest)
    if tenant is None:
        return f"mirror-public/{digest}"
    validate_tenant(tenant)
    return f"tenants/{tenant}/mirror/{digest}"