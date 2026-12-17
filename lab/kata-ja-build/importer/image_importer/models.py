"""資料模型（任務 1.36a）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ImportRequest:
    """單一笔映像匯入請求。

    属性：
        source:   registry 仓庫路徑引用（不含 @digest），例如
                  "docker.io/library/nginx"、"mcr.microsoft.com/dotnet/runtime"、
                  "nvcr.io/nvidia/pytorch"、"registry.corp.example/team/app"（私有）。
        digest:   manifest digest，必須為 "sha256:<64 小寫 hex>"。
        tenant:   None → 公開 registry，目標為 mirror-public/；
                  有值 → 租戶私有映像，目標為 tenants/<tenant>/mirror/。
        platform: 只複製該平台（如 "linux/amd64"）；None → 不限製平台。
        ca_bundle: 租戶提供的自簽 CA 憑證路徑（PEM），供私有 registry HTTPS 使用。
        note:     可選备注（僅供日志/稽核，不影響命令產生）。
    """

    source: str
    digest: str
    tenant: Optional[str] = None
    platform: Optional[str] = None
    ca_bundle: Optional[str] = None
    note: str = ""