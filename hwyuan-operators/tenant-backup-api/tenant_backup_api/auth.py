"""認證 hook：token → TenantContext（骨架不连 Cognito／DB）。

正式実作两选项（设计文件 §4）：
A. portal-api 验证 JWT 后以内部 service token 调用本服务，并带
   ``X-Tenant-Id``／``X-Tenant-Namespace`` header（本服务仍须验证来源）。
B. 本服务直接验证 Cognito JWT（与 backend 同 user pool），
   再以 tenant_id 查 portal DB（只读）取 namespace。

骨架以 ``TenantResolver`` 协议隔离；测试注入 fake。
"""

from __future__ import annotations

from typing import Protocol

from .models import TenantContext


class AuthError(Exception):
    """认证／授权失败（401／403）。"""


class TenantResolver(Protocol):
    """从请求认证信息解析租户上下文；失败抛 AuthError。"""

    def resolve(self, *, authorization: str | None, tenant_id_in_path: str | None = None) -> TenantContext: ...


class FakeTenantResolver:
    """测试用：接受 ``Bearer <tenant_id>`` 形式的伪 token。"""

    def __init__(self, namespaces: dict[str, str] | None = None) -> None:
        self.namespaces = namespaces or {}

    def resolve(self, *, authorization: str | None, tenant_id_in_path: str | None = None) -> TenantContext:
        if not authorization or not authorization.startswith("Bearer "):
            raise AuthError("缺少或非法 Authorization header")
        token = authorization.removeprefix("Bearer ").strip()
        tenant_id = token if token else (tenant_id_in_path or "")
        if not tenant_id:
            raise AuthError("无法解析租户")
        ns = self.namespaces.get(tenant_id)
        if ns is None:
            raise AuthError(f"未知租戶：{tenant_id}")
        if tenant_id_in_path and tenant_id_in_path != tenant_id:
            raise AuthError("路径租户与认证租户不符")
        return TenantContext(tenant_id=tenant_id, namespace=ns, actor=f"cognito-{tenant_id}")
