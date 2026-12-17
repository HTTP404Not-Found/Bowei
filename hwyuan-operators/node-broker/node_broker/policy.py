"""`irsa-node-broker` 的 IAM 政策模擬（architecture.md §9 角色表）。

真實環境中這些條件由 IAM permissions／conditions 強制；這裡以程式碼模擬，
讓 mock client 與 broker 都能驗證「嘗試建立無 boundary 的角色或傳遞其他角色會失敗」。
"""

from __future__ import annotations

from .errors import (
    BoundaryRequiredError,
    RoleNotAllowedError,
    UserDataTokenLeakError,
)
from .token import validate_ttl_seconds

#: 租戶節點角色必須套用的 permissions boundary（固定值）。
TENANT_BOUNDARY_ARN = "arn:aws:iam::000000000000:policy/tenant-nodes-boundary"

#: 租戶節點角色的路徑前綴；`iam:PassRole` 只限 `/tenant-nodes/*`。
TENANT_ROLE_PATH = "tenant-nodes/"


def tenant_role_name(tenant: str) -> str:
    """`tenant-<租戶>` 角色名稱（DoD 1.26）。"""
    return f"tenant-{tenant}"


def tenant_role_arn(account_id: str, tenant: str) -> str:
    """租戶節點角色 ARN（含 `/tenant-nodes/` 路徑前綴）。"""
    return (
        f"arn:aws:iam::{account_id}:role/"
        f"{TENANT_ROLE_PATH}{tenant_role_name(tenant)}"
    )


class IamPolicy:
    """模擬 `irsa-node-broker` 角色上的限制條件。"""

    def __init__(
        self,
        *,
        account_id: str = "000000000000",
        boundary_arn: str = TENANT_BOUNDARY_ARN,
    ) -> None:
        self.account_id = account_id
        self.boundary_arn = boundary_arn

    # --- iam:CreateRole 必須帶指定 permissions boundary ---
    def assert_can_create_role(self, role_name: str, boundary_arn: str | None) -> None:
        if boundary_arn != self.boundary_arn:
            raise BoundaryRequiredError(
                f"IAM 拒絕建立角色 {role_name}：必須帶 permissions boundary "
                f"{self.boundary_arn}（實際：{boundary_arn!r}）"
            )

    # --- iam:PassRole 只限 /tenant-nodes/* 且只能傳給 EC2 ---
    def assert_can_pass_role(self, role_arn: str, service: str) -> None:
        marker = f"role/{TENANT_ROLE_PATH}"
        if marker not in role_arn:
            raise RoleNotAllowedError(
                f"IAM 拒絕 PassRole：{role_arn} 不在 /{TENANT_ROLE_PATH}* 範圍內"
            )
        if service != "ec2":
            raise RoleNotAllowedError(
                f"IAM 拒絕 PassRole：{role_arn} 只能傳給 ec2（實際：{service}）"
            )

    def assert_is_tenant_role(self, role_arn: str, tenant: str) -> None:
        expected = tenant_role_arn(self.account_id, tenant)
        if role_arn != expected:
            raise RoleNotAllowedError(
                f"角色 {role_arn} 不是租戶 {tenant} 的專屬角色（期望 {expected}）"
            )

    # --- user-data 不含 token（DoD 1.25；DoD 1.26 的節點建立安全條件） ---
    @staticmethod
    def assert_user_data_clean(user_data: str) -> None:
        lowered = user_data.lower()
        for leak in ("token", "kubelet-token", "server-token", "ca-sha256"):
            if leak in lowered:
                raise UserDataTokenLeakError(
                    f"user-data 含 '{leak}'：token 只能經 SSM Run Command 交付"
                )

    # --- token TTL client-side 上限（双層守的部署層；DoD 1.27） ---
    @staticmethod
    def assert_token_ttl(ttl_seconds: object) -> int:
        """政策層驗証：token TTL 不得超過 900s（rke2 server 不強制此上限）。

        模擬「部署時 IAM policy／程序再加一道」（WORKPKG-KU.md 未解決事項 4）：
        真實環境應以 admission policy／程序檢查强制同一上限；此處以同一
        `validate_ttl_seconds` 邏輯於政策層重複驗証（fail-closed）。
        """
        return validate_ttl_seconds(ttl_seconds)