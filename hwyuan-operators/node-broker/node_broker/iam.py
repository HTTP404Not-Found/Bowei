"""IAM mock：建立／刪除租戶節點角色，強制 permissions boundary。"""

from __future__ import annotations

from dataclasses import dataclass

from .policy import IamPolicy, tenant_role_name
from .errors import NodeNotFound


@dataclass(frozen=True)
class Role:
    name: str
    path: str
    arn: str
    boundary_arn: str


class MockIAMClient:
    """純記憶體 IAM client（不連 AWS）。

    `create_role` 會經過 `IamPolicy.assert_can_create_role`，
    缺少指定 permissions boundary 時拋 `BoundaryRequiredError`（等同真實 IAM 拒絕）。
    """

    def __init__(self, policy: IamPolicy) -> None:
        self.policy = policy
        self._roles: dict[str, Role] = {}

    def create_role(
        self,
        tenant: str,
        *,
        boundary_arn: str | None = None,
        path: str = "tenant-nodes/",
    ) -> Role:
        name = tenant_role_name(tenant)
        # 已存在且 boundary 正確則直接重用（冪等）
        existing = self._roles.get(name)
        if existing is not None:
            if existing.boundary_arn != boundary_arn:
                from .errors import BoundaryRequiredError

                raise BoundaryRequiredError(
                    f"角色 {name} 已存在但 boundary 不符（期望 {existing.boundary_arn}）"
                )
            return existing
        self.policy.assert_can_create_role(name, boundary_arn)
        role = Role(
            name=name,
            path=path,
            arn=f"arn:aws:iam::{self.policy.account_id}:role/{path}{name}",
            boundary_arn=boundary_arn or "",
        )
        self._roles[name] = role
        return role

    def get_role(self, name: str) -> Role:
        if name not in self._roles:
            raise NodeNotFound(name)
        return self._roles[name]

    def delete_role(self, name: str) -> None:
        self._roles.pop(name, None)

    def list_roles(self) -> list[Role]:
        return list(self._roles.values())