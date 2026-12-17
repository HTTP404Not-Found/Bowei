"""匯入規劃：目標路徑 + digest 去重 + 命令產生（任務 1.36a）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional

from .crane import build_crane_command
from .models import ImportRequest
from .paths import target_path, validate_platform, validate_source


class PlanError(Exception):
    """匯入規劃過程中的錯誤。"""


@dataclass
class ImportPlan:
    """規劃結果：要執行的命令與被去重跳过的請求。"""

    commands: list[str] = field(default_factory=list)
    skipped: list[ImportRequest] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.commands)


class ImportPlanner:
    """以 digest 為基準規劃匯入，確保同一 digest 不重複複製。

    existing_digests：鏡像中已存在的 digest（例如從 DB 或存儲盤點取得）；
    plan() 後該 digest 立即記錄，因此同批次內的重複也會跳过。
    """

    def __init__(self, existing_digests: Iterable[str] = (), *, resolver=None):
        self._known_digests: set[str] = set(existing_digests)
        self._resolver = resolver

    def plan(self, request: ImportRequest) -> Optional[str]:
        """回傳單笔請求的 crane 命令；digest 已存在時回傳 None（去重）。

        請求不合法時拋 PathRuleError（fail-fast，不記錄去重狀态）。
        SSRF 守衛拒絕（私網位址）時拋 PrivateAddressError／UnsafeURLError
        （皆為 PathRuleError subclass，工作包 DO 修 pentest S7-1）。
        resolver 由 __init__ 注入，供 DNS rebinding 檢查。
        """
        validate_source(request.source, resolver=self._resolver)
        target = target_path(request.digest, request.tenant)  # 同時驗證 digest/tenant
        if request.platform:
            validate_platform(request.platform)
        if request.digest in self._known_digests:
            return None
        self._known_digests.add(request.digest)
        return build_crane_command(request, target, resolver=self._resolver)

    def plan_many(self, requests: Iterable[ImportRequest]) -> ImportPlan:
        """批次規劃：任何不合法請求直接拋錯（fail-fast）。"""
        plan = ImportPlan()
        for request in requests:
            command = self.plan(request)
            if command is None:
                plan.skipped.append(request)
            else:
                plan.commands.append(command)
        return plan