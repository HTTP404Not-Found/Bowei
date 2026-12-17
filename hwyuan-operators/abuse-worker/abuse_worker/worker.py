"""abuse-worker 主流程（任務 1.48 / 1.49 整合）。

`AbuseWorker.process_sns_message`：SNS 訊息 → 解析 finding → 判定處置 →
執行 hook（通知／封堵／停用）。`process_abuse_report`：檢舉 intake →
對應 tenant/app → 累計违规 → 信任分級自動下調。所有外部副作用（SNS 通知、
Calico 封堵、app 停用）以注入 hook 表達，預設為記錄型 mock，不連真實 AWS。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .findings import (
    Action,
    Classification,
    FindingTarget,
    GuardDutyFinding,
    classify_finding,
    parse_sns_envelope,
)
from .trust import TrustStateMachine


@dataclass
class ActionRecord:
    """已执行的自動處置紀錄（对应 runbook 的處置軌跡）。"""

    finding_id: str
    action: Action
    target: FindingTarget
    reason: str
    executed: list[str] = field(default_factory=list)


class AbuseWorker:
    """SNS consumer 主體：finding → 處置；檢舉 → 信任下調。"""

    def __init__(
        self,
        *,
        trust: TrustStateMachine | None = None,
        notify: Callable[[str], None] | None = None,
        block: Callable[[FindingTarget], None] | None = None,
        disable_app: Callable[[FindingTarget], None] | None = None,
        disable_tenant: Callable[[FindingTarget], None] | None = None,
    ) -> None:
        self.trust = trust or TrustStateMachine()
        self._notify = notify or (lambda msg: None)
        self._block = block or (lambda t: None)
        self._disable_app = disable_app or (lambda t: None)
        self._disable_tenant = disable_tenant or (lambda t: None)
        self.records: list[ActionRecord] = []
        # 每個 tenant 的違規累計（供 classify_finding 累犯判定）
        self._violations: dict[str, int] = {}

    # --- 1.48 finding 處理 ---

    def process_sns_message(self, message: str | dict) -> ActionRecord:
        """處理一封 SNS 投递的 GuardDuty finding 訊息。"""
        finding = parse_sns_envelope(message)
        return self.process_finding(finding)

    def process_finding(self, finding: GuardDutyFinding) -> ActionRecord:
        tenant_id = finding.target.tenant_id or ""
        classification = classify_finding(
            finding, prior_violations=self._violations.get(tenant_id, 0)
        )
        record = ActionRecord(
            finding_id=finding.finding_id,
            action=classification.action,
            target=finding.target,
            reason=classification.reason,
        )
        self._execute(classification, record)
        self.records.append(record)
        return record

    def _execute(self, c: Classification, record: ActionRecord) -> None:
        if c.action == Action.IGNORE:
            record.executed.append("record_only")
            return
        if c.action == Action.NOTIFY:
            self._notify(f"finding {record.finding_id}: {c.reason}")
            record.executed.append("notify")
            return
        if c.action == Action.BLOCK:
            self._block(c.target)
            self._bump_violation(c.target.tenant_id or "")
            record.executed.append("block")
            return
        if c.action == Action.DISABLE_APP:
            self._disable_app(c.target)
            self._bump_violation(c.target.tenant_id or "")
            record.executed.append("disable_app")
            return
        if c.action == Action.DISABLE_TENANT:
            self._disable_tenant(c.target)
            self._bump_violation(c.target.tenant_id or "")
            # 停用 tenant 同時把信任分級永久下調
            if c.target.tenant_id:
                self.trust.record_violation(c.target.tenant_id, permanent=True)
            record.executed.append("disable_tenant")

    def _bump_violation(self, tenant_id: str) -> None:
        if tenant_id:
            self._violations[tenant_id] = self._violations.get(tenant_id, 0) + 1

    # --- 1.49 檢舉處理 ---

    def process_abuse_report(self, report: dict[str, Any]) -> dict[str, Any]:
        """處理 `POST /v1/abuse/reports` 進口的檢舉（AbuseReport 模型）。

        - 有 target_tenant_id：累計违规；達到降級門檻時自動下調信任分級。
        - 回傳處理結果（status、trust_level、downgraded）。
        """
        tenant_id = report.get("target_tenant_id")
        result: dict[str, Any] = {
            "report_status": "processed",
            "tenant_id": tenant_id,
            "trust_level": None,
            "downgraded": False,
        }
        if not tenant_id:
            result["report_status"] = "needs_triage"  # 無目標，人工分流
            return result
        old_level = self.trust.level(tenant_id)
        new_level = self.trust.record_violation(tenant_id)
        result["trust_level"] = new_level.value
        result["downgraded"] = _ORDER_LT(new_level, old_level)
        return result


def _ORDER_LT(a: Any, b: Any) -> bool:
    order = {"new": 0, "standard": 1, "trusted": 2}
    return order[a.value] < order[b.value]
