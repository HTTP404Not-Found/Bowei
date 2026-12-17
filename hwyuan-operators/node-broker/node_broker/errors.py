"""node-broker 的例外定義。"""


class NodeBrokerError(RuntimeError):
    """node-broker 所有例外的基底。"""


class WrongOperatorRoleError(NodeBrokerError):
    """node-broker 未以 `irsa-node-broker` 角色執行（DoD 1.26）。"""


class BoundaryRequiredError(NodeBrokerError):
    """建立 `tenant-<租戶>` 角色時缺少指定 permissions boundary（DoD 1.26）。"""


class RoleNotAllowedError(NodeBrokerError):
    """嘗試傳遞非 `tenant-<租戶>`（`/tenant-nodes/*`）的角色，或傳給非 EC2 服務。"""


class LaunchTemplateNotAllowedError(NodeBrokerError):
    """RunInstances 使用非租戶的 Launch Template（DoD 1.26）。"""


class UserDataTokenLeakError(NodeBrokerError):
    """user-data 中出現 token（DoD 1.25：user-data 不含 token，等待 SSM 交付）。"""


class TokenExpiredError(NodeBrokerError):
    """bootstrap token 已超過 TTL（15 分鐘），拒絕交付（DoD 1.27）。"""


class TokenTTLExceededError(NodeBrokerError, ValueError):
    """token TTL 超過 client-side 上限（900 秒），拒絕建立／交付（DoD 1.27）。

    双層守的第一層：rke2 server 不強制 900s 上限（`--ttl` 接受任意時長、
    default 24h，見 WORKPKG-KU.md 未解決事項 4），上限由 node-broker
    client-side 政策強制。同時繼承 `ValueError` 以相容既有呼叫端。
    """


class SsmUnavailableError(NodeBrokerError):
    """無法建立真實 SSM client（boto3 未安裝、aws CLI 不存在且無注入 runner）。"""


class S3UnavailableError(NodeBrokerError):
    """無法建立真實 S3 client（boto3 未安裝）。DoD 1.27a 登錄表持久化。"""


class EipNotApprovedError(NodeBrokerError):
    """沒有營運者核准紀錄時，API 拒絕配置 EIP（DoD 1.28）。"""


class NodeNotFound(NodeBrokerError, KeyError):
    """找不到指定的節點。"""

    def __init__(self, instance_id: str) -> None:
        super().__init__(f"node not found: {instance_id}")
        self.instance_id = instance_id