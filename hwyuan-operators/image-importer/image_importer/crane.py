"""crane 命令產生（任務 1.36a）。

產生可測試的命令字串，由上層 Kata Job 實際執行：
- 複製到目標路徑（OCI layout 目錄）：crane pull [--platform P] <ref>@<digest> <target>
- 只複製需要的平台：给 ImportRequest.platform 即會带上 --platform。
- 租戶自簽 CA：前缀 SSL_CERT_FILE=<ca>（Go runtime 認可此環境變量；
  DoD 標 [待實測]，命令格式本身可單元測試）。
"""

from __future__ import annotations

import shlex

from .models import ImportRequest
from .ssrf import validate_source_public


def crane_reference(request: ImportRequest) -> str:
    """組合带 digest 的完整映像引用：<source>@<digest>。"""
    return f"{request.source}@{request.digest}"


def build_crane_command(request: ImportRequest, target: str, *, resolver=None) -> str:
    """產生單一笔 crane 命令字串（含 --platform 与 CA 環境前缀）。

    工作包 DO（修 pentest S7-1）：命令產生前對 ``request.source`` 主機套用
    SSRF 守衛（私網／metadata 位址拒絕）。``resolver`` 可注入（DNS rebinding
    檢查）；預設 None 時只做 IP 字面量與格式檢查，不發網路請求。
    """
    validate_source_public(request.source, resolver=resolver)
    parts = ["crane", "pull"]
    if request.platform:
        parts.extend(["--platform", request.platform])
    parts.extend([crane_reference(request), target])
    command = " ".join(shlex.quote(part) for part in parts)
    if request.ca_bundle:
        command = f"SSL_CERT_FILE={shlex.quote(request.ca_bundle)} {command}"
    return command