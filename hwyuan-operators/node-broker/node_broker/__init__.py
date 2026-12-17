"""node-broker：租戶專屬節點生命週期（任務 1.26、1.27、1.28）。

預設為純記憶體 mock（IAM／EC2／SSM／token），不連 AWS、無真實網路呼叫。
SSM 交付另有可注入的真實 client 介面（`aws_ssm.py`：boto3／aws CLI 兩條路徑），
以 `SSMClientProtocol` 與 mock 對齊；本輪僅做介面＋fake 測試，不呼叫真實 AWS API。
"""

from .broker import NodeBroker, NodeRequest, VALID_STATES
from .errors import (
    BoundaryRequiredError,
    EipNotApprovedError,
    LaunchTemplateNotAllowedError,
    RoleNotAllowedError,
    SsmUnavailableError,
    TokenExpiredError,
    UserDataTokenLeakError,
    WrongOperatorRoleError,
)
from .eip import ApprovalStore, EipAllocator
from .iam import MockIAMClient
from .ec2 import MockEC2Client
from .policy import IamPolicy
from .registry import RegistrationRegistry
from .aws_ssm import AwsCliSSMClient, BotoSSMClient, SSMClient
from .ssm import MockSSMClient, SSMClientProtocol
from .token import TOKEN_TTL_SECONDS, TokenService, validate_ttl_seconds

__all__ = [
    "NodeBroker",
    "NodeRequest",
    "VALID_STATES",
    "BoundaryRequiredError",
    "EipNotApprovedError",
    "LaunchTemplateNotAllowedError",
    "RoleNotAllowedError",
    "TokenExpiredError",
    "UserDataTokenLeakError",
    "WrongOperatorRoleError",
    "ApprovalStore",
    "EipAllocator",
    "MockIAMClient",
    "MockEC2Client",
    "IamPolicy",
    "RegistrationRegistry",
    "MockSSMClient",
    "SSMClientProtocol",
    "SSMClient",
    "BotoSSMClient",
    "AwsCliSSMClient",
    "SsmUnavailableError",
    "TOKEN_TTL_SECONDS",
    "TokenService",
    "validate_ttl_seconds",
]