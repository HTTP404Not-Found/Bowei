"""GuardDuty finding 解析與自動處置判定（任務 1.48）。

輸入來源：EventBridge rule `hwyuan-guardduty-to-sns` 投递到 SNS topic
`hwyuan-platform-alerts` 的訊息（SNS 外層 envelope 內含 EventBridge event，
其 `detail` 為 GuardDuty finding）。本模組只負責「判定要停用哪個 app／
tenant、做什麼處置」，實際封堵／停用由注入的 hook 執行（見 worker.py）。

測試 finding（如平台自己的「壓測」「電話」驗證）以 fixture 表示，
標記為 TEST finding 時只記錄、不觸發自動停用。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

# 平台內部測試 finding 的標題標記（壓測、電話驗證等），不觸發自動停用。
TEST_FINDING_MARKERS = ("壓測", "電話")

# 高嚴重度＋惡意類型 → 停用 app／tenant 的 finding type 前綴。
DISABLE_TYPES = (
    "Trojan",
    "Cryptomining",  # 部分 type 名以此開頭（如 CryptoCurrency）
    "CryptoCurrency",
    "Backdoor",
    "Botnet",
)

# PenTest 類型：授权滲測，僅通知。
PENTEST_PREFIX = "PenTest:"

SEVERITY_BLOCK = 4.0   # >= 4.0：隔離（封堵網路）
SEVERITY_DISABLE = 7.0  # >= 7.0 且為惡意類型：停用


class Action(str, Enum):
    """自動處置動作。"""

    IGNORE = "ignore"        # 測試 finding／非租戶資源：只記錄
    NOTIFY = "notify"        # 低嚴重度：通知管理員
    BLOCK = "block"          # 中嚴重度：隔離租戶出站（封堵）
    DISABLE_APP = "disable_app"    # 高嚴重度：停用該 app
    DISABLE_TENANT = "disable_tenant"  # 高嚴重度且累犯：停用整個 tenant


@dataclass(frozen=True)
class FindingTarget:
    """finding 對應到的租戶／app。"""

    tenant_id: str | None = None
    app_id: str | None = None


@dataclass(frozen=True)
class GuardDutyFinding:
    """解析後的 GuardDuty finding。"""

    finding_id: str
    type: str
    title: str
    severity: float
    target: FindingTarget = field(default_factory=FindingTarget)
    description: str = ""
    raw: dict = field(default_factory=dict)

    @property
    def is_test_finding(self) -> bool:
        return any(m in self.title or m in self.description for m in TEST_FINDING_MARKERS)


@dataclass(frozen=True)
class Classification:
    """判定結果：處置動作＋目標＋原因。"""

    action: Action
    target: FindingTarget
    reason: str


def parse_finding(detail: dict[str, Any]) -> GuardDutyFinding:
    """從 GuardDuty finding detail（EventBridge detail 或 SNS 內嵌 JSON）解析。

    tenant/app 定位方式：
    1. `Resource.tags` 內的 `hwyuan.tenant-id` / `hwyuan.app-id`（平台打标）。
    2. EC2 resource 的 `InstanceTags`。
    找不到任何標記時 target 為 None（記錄但不自動停用）。
    """
    resource = detail.get("Resource") or detail.get("resource") or {}
    tags: dict[str, Any] = dict(resource.get("Tags") or {})
    instance_tags = (resource.get("InstanceDetails") or {}).get("Tags") or {}
    tags.update(instance_tags)

    target = FindingTarget(
        tenant_id=tags.get("hwyuan.tenant-id"),
        app_id=tags.get("hwyuan.app-id"),
    )
    return GuardDutyFinding(
        finding_id=str(detail.get("Id") or detail.get("id") or ""),
        type=str(detail.get("Type") or detail.get("type") or ""),
        title=str(detail.get("Title") or detail.get("title") or ""),
        severity=float(detail.get("Severity") or detail.get("severity") or 0.0),
        target=target,
        description=str(detail.get("Description") or detail.get("description") or ""),
        raw=detail,
    )


def parse_sns_envelope(message: str | dict) -> GuardDutyFinding:
    """解析 SNS 投递的訊息：SNS → EventBridge → GuardDuty finding。

    接受已解析的 dict 或原始 JSON 字串。
    """
    envelope = json.loads(message) if isinstance(message, str) else message
    # SNS 直接把 EventBridge event 放 Message 欄位（string 或 dict）
    event = envelope.get("Event") or envelope.get("Message") or envelope
    if isinstance(event, str):
        event = json.loads(event)
    # EventBridge event 的 detail 才是 finding
    detail = event.get("detail", event)
    if isinstance(detail, str):
        detail = json.loads(detail)
    return parse_finding(detail)


def classify_finding(
    finding: GuardDutyFinding,
    *,
    prior_violations: int = 0,
) -> Classification:
    """判定 finding 應做的自動處置。

    規則（對應 docs/abuse-baseline.md §1.2「通知 → 封堵 → 停用」）：
    - 測試 finding（壓測／電話等）→ IGNORE（只記錄，不停用自家測試資源）。
    - 無租戶標記 → NOTIFY（人工定位）。
    - PenTest 類型 → NOTIFY。
    - severity >= 7.0 且惡意類型（Trojan/Crypto/Backdoor/Botnet）：
      - 先前违规 >= 1 次 → DISABLE_TENANT
      - 否則 → DISABLE_APP（有 app 標記時）或 DISABLE_TENANT（僅 tenant 標記）
    - 4.0 <= severity < 7.0 → BLOCK（隔離出站）
    - severity < 4.0 → NOTIFY
    """
    if finding.is_test_finding:
        return Classification(Action.IGNORE, finding.target, "測試 finding（壓測／電話等），不自動停用")

    if finding.target.tenant_id is None:
        return Classification(Action.NOTIFY, finding.target, "finding 無租戶標記，需人工定位")

    if finding.type.startswith(PENTEST_PREFIX):
        return Classification(Action.NOTIFY, finding.target, "PenTest 類型，僅通知")

    is_malicious = any(finding.type.startswith(p) for p in DISABLE_TYPES)
    if finding.severity >= SEVERITY_DISABLE and is_malicious:
        if prior_violations >= 1:
            return Classification(
                Action.DISABLE_TENANT, finding.target,
                f"高嚴重度惡意 finding（{finding.type}）且累犯（{prior_violations} 次）",
            )
        if finding.target.app_id:
            return Classification(
                Action.DISABLE_APP, finding.target,
                f"高嚴重度惡意 finding（{finding.type}），停用 app {finding.target.app_id}",
            )
        return Classification(
            Action.DISABLE_TENANT, finding.target,
            f"高嚴重度惡意 finding（{finding.type}），停用 tenant {finding.target.tenant_id}",
        )

    if finding.severity >= SEVERITY_BLOCK:
        return Classification(Action.BLOCK, finding.target, f"中嚴重度 finding（{finding.type}），隔離出站")

    return Classification(Action.NOTIFY, finding.target, f"低嚴重度 finding（{finding.type}），通知管理員")
