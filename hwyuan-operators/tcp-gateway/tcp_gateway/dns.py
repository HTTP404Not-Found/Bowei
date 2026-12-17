"""DNS 名稱規劃：<應用>-<用戶>.tcp.hwyuan.uk。"""

from __future__ import annotations

import re

BASE_DOMAIN = "tcp.hwyuan.uk"
_LABEL_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


def tcp_hostname(app: str, tenant: str) -> str:
    """產生 <應用>-<用戶>.tcp.hwyuan.uk；不合法字元拋 ValueError。"""
    for label in (app, tenant):
        if not _LABEL_RE.match(label):
            raise ValueError(f"invalid label: {label!r}")
    return f"{app}-{tenant}.{BASE_DOMAIN}"