"""信任分級狀態機（任務 1.49）。

TrustLevel 模型對應 `hwyuan-portal/backend/app/models.py` 的
`TrustLevel`（new / standard / trusted）。狀態機規則：

- new → standard：付款驗證（payment verified）後升級。
- standard → trusted：付款驗證 **且** 手動審查通過（admin review）後升級。
- trusted → standard：违规累計（violation）後下調；永久下調（permanent）。
- standard → new：严重违规後降級。
- 分級變更全部寫入 audit log（audit_logs 表精神）。

new 租戶限制（對應審查函數 `review_new_tenant_requests`）：
- 只能選最小方案（plan.min_trust_level 必須為 new，且為平台最低價方案）。
- 不能開放 TCP／UDP 連接埠（run_options ports 必須為空）。
- 不能使用專屬節點（dedicated node）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TrustLevel(str, Enum):
    """與 portal models.TrustLevel 同值。"""

    NEW = "new"
    STANDARD = "standard"
    TRUSTED = "trusted"


_ORDER = {TrustLevel.NEW: 0, TrustLevel.STANDARD: 1, TrustLevel.TRUSTED: 2}
_BY_ORDER = {v: k for k, v in _ORDER.items()}

# trusted 升級需要多少天無违规（示例值，正式值待使用者確認）
TRUSTED_MIN_DAYS_CLEAN = 30
# 违规累計幾次 → standard 降為 new
VIOLATIONS_TO_DEMOTE_TO_NEW = 3

# namespace 信任標籤 key（連動 1.19a：分級變更後同步更新租戶 namespace 標籤，
# 供 Kyverno／排程器判讀；實際下发由呼叫端（portal／operator）執行）
TRUST_LABEL_KEY = "hwyuan.trust-level"


def namespace_trust_labels(level: TrustLevel) -> dict[str, str]:
    """分級對應的 namespace 標籤（1.19a 連動）：{"hwyuan.trust-level": <level>}。

    升級（付款驗證→standard、審查→trusted）與降級（违规）後，呼叫端應以此
    更新租戶 namespace 標籤；本函式只产生標籤內容，不碰集群。
    """
    return {TRUST_LABEL_KEY: level.value}


@dataclass
class TenantTrustState:
    """單一租戶的信任狀態（对应 tenants.trust_level 及累計計數）。"""

    tenant_id: str
    level: TrustLevel = TrustLevel.NEW
    payment_verified: bool = False
    violations: int = 0
    days_clean: int = 0
    admin_reviewed: bool = False
    demoted_permanently: bool = False


@dataclass
class AuditEntry:
    """分級變更audit 紀錄。"""

    tenant_id: str
    old_level: TrustLevel
    new_level: TrustLevel
    reason: str


class TrustTransitionError(Exception):
    """非法的升級／降級請求。"""


@dataclass(frozen=True)
class RestrictionDecision:
    """new 租戶請求審查結果。"""

    allowed: bool
    plan_code: str | None
    violations: list[str] = field(default_factory=list)


class TrustStateMachine:
    """信任分級狀態機：new → standard → trusted（付款驗證升級）。"""

    def __init__(self) -> None:
        self._states: dict[str, TenantTrustState] = {}
        self._audit: list[AuditEntry] = []

    # --- 狀態存取 ---

    def state(self, tenant_id: str) -> TenantTrustState:
        if tenant_id not in self._states:
            self._states[tenant_id] = TenantTrustState(tenant_id)
        return self._states[tenant_id]

    def level(self, tenant_id: str) -> TrustLevel:
        return self.state(tenant_id).level

    @property
    def audit_log(self) -> list[AuditEntry]:
        return list(self._audit)

    # --- 升级 ---

    def verify_payment(self, tenant_id: str) -> TrustLevel:
        """付款驗證：記錄 verified；若當前為 new 且非永久降級則升級為 standard。"""
        st = self.state(tenant_id)
        st.payment_verified = True
        if st.level == TrustLevel.NEW and not st.demoted_permanently:
            return self._transition(st, TrustLevel.STANDARD, "付款驗證完成，new → standard")
        return st.level

    def approve_review(self, tenant_id: str) -> TrustLevel:
        """管理員審查通過：standard 且已付款驗證 → trusted。"""
        st = self.state(tenant_id)
        st.admin_reviewed = True
        if (
            st.level == TrustLevel.STANDARD
            and st.payment_verified
            and st.days_clean >= TRUSTED_MIN_DAYS_CLEAN
            and not st.demoted_permanently
        ):
            return self._transition(st, TrustLevel.TRUSTED, "付款驗證＋審查通過＋無违规天數達標")
        raise TrustTransitionError(
            f"standard → trusted 需付款驗證、審查通過且無违规 >= {TRUSTED_MIN_DAYS_CLEAN} 天"
        )

    def advance_days_clean(self, tenant_id: str, days: int) -> None:
        """每日排程：無违规天數累計（違規時重置見 record_violation）。"""
        self.state(tenant_id).days_clean += days

    # --- 降級 ---

    def record_violation(self, tenant_id: str, permanent: bool = False) -> TrustLevel:
        """記錄违规：逐級降級；累计 >= VIOLATIONS_TO_DEMOTE_TO_NEW 或
        permanent=True 時直接降為 new 且不再自動升級。"""
        st = self.state(tenant_id)
        st.violations += 1
        st.days_clean = 0
        st.payment_verified = False  # 违规後需重新付款驗證才回升
        st.admin_reviewed = False
        if permanent:
            st.demoted_permanently = True
        if permanent or st.violations >= VIOLATIONS_TO_DEMOTE_TO_NEW:
            return self._transition(st, TrustLevel.NEW, f"违规累計（{st.violations} 次），降為 new")
        if st.level == TrustLevel.NEW:
            return TrustLevel.NEW  # 已是最低級，僅累計計數
        # 逐級降：trusted → standard → new
        target = _BY_ORDER[_ORDER[st.level] - 1]
        return self._transition(st, target, f"违规累計（{st.violations} 次），降一級")

    # --- 限制審查（new 租戶） ---

    def review_new_tenant_request(
        self,
        tenant_id: str,
        *,
        plan: dict[str, Any],
        ports: list[int] | None = None,
        dedicated_node: bool = False,
        minimal_plan_code: str | None = None,
    ) -> RestrictionDecision:
        """new 租戶請求審查：最小方案＋無 TCP/UDP 埠＋非專屬節點。

        `plan` 形如 portal Plan 模型：{"code", "price_cents", "min_trust_level"}。
        `minimal_plan_code` 為平台最小方案代碼（通常最低價）；未提供時
        以 plan["min_trust_level"] == "new" 判定。
        """
        violations: list[str] = []
        if self.level(tenant_id) != TrustLevel.NEW:
            return RestrictionDecision(True, plan.get("code"), violations)

        # 1. 只能最小方案
        if minimal_plan_code is not None:
            if plan.get("code") != minimal_plan_code:
                violations.append(f"new 租戶只能使用最小方案（{minimal_plan_code}），請求 {plan.get('code')}")
        elif str(plan.get("min_trust_level")) != TrustLevel.NEW.value:
            violations.append(f"方案 {plan.get('code')} 的 min_trust_level 非 new，new 租戶不可用")

        # 2. 不能 TCP/UDP（不得請求任何連接埠）
        if ports:
            violations.append(f"new 租戶不能開放 TCP/UDP 埠：{ports}")

        # 3. 不能專屬節點
        if dedicated_node:
            violations.append("new 租戶不能使用專屬節點")

        return RestrictionDecision(not violations, plan.get("code"), violations)

    # --- 内部 ---

    def _transition(self, st: TenantTrustState, new_level: TrustLevel, reason: str) -> TrustLevel:
        old = st.level
        st.level = new_level
        self._audit.append(AuditEntry(st.tenant_id, old, new_level, reason))
        return new_level
