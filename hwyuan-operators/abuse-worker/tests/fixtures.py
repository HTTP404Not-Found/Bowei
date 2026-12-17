"""abuse-worker 單元測試 fixture：對應「壓測」「電話」等測試 finding 與
真實惡意 finding 的樣本（資料形態與 GuardDuty finding detail 一致）。"""

import copy

# 平台 EC2 資源打标範例：hwyuan.tenant-id / hwyuan.app-id
TENANT_A = "tenant-alpha"
APP_A1 = "app-alpha-1"
TENANT_B = "tenant-beta"
APP_B1 = "app-beta-1"


def _base_detail(**over):
    detail = {
        "Id": "finding-0001",
        "Arn": "arn:aws:guardduty:us-west-2:175827184138:detector/88d13dd62ff72675ee4a503777faf6d6/finding/finding-0001",
        "Type": "Trojan:EC2/CryptoCurrencyMiner",
        "Title": "Cryptomining activity detected",
        "Description": "EC2 instance communicating with known mining pool",
        "Severity": 8.0,
        "Resource": {
            "ResourceType": "Instance",
            "InstanceDetails": {
                "InstanceArn": "arn:aws:ec2:us-west-2:175827184138:instance/i-0abc",
                "ImageId": "ami-0fixture",
                "Tags": {"hwyuan.tenant-id": TENANT_A, "hwyuan.app-id": APP_A1},
            },
        },
    }
    detail.update(over)
    return detail


# --- 測試 finding fixtures（壓測／電話），應 IGNORE ---

FINDING_LOAD_TEST = _base_detail(  # 壓測
    Id="finding-loadtest-1",
    Type="Trojan:EC2/LoadTestTool",
    Title="[壓測] 平台負載測試產生之 finding",
    Description="內部壓測脚本觸發，非濫用",
    Severity=8.0,
)

FINDING_PHONE_TEST = _base_detail(  # 電話（語音驗證）
    Id="finding-phone-1",
    Type="Backdoor:EC2/PhoneVerificationProbe",
    Title="[電話] 電話驗證流程探针 finding",
    Description="電話語音驗證測試所产生，非濫用",
    Severity=6.0,
)

# --- 真实 finding fixtures ---

FINDING_CRYPTOMINING = copy.deepcopy(FINDING_LOAD_TEST)
FINDING_CRYPTOMINING.update({
    "Id": "finding-crypto-1",
    "Type": "Trojan:EC2/CryptoCurrencyMiner",
    "Title": "Cryptomining activity detected",
    "Description": "Instance contacting known mining pool",
    "Severity": 8.0,
})

FINDING_PORT_SCAN = _base_detail(
    Id="finding-scan-1",
    Type="Recon:EC2/PortProbeUnprotectedPort",
    Title="Port probing activity",
    Description="Instance probing external ports",
    Severity=5.0,
    Resource={"ResourceType": "Instance", "InstanceDetails": {"Tags": {"hwyuan.tenant-id": TENANT_B, "hwyuan.app-id": APP_B1}}},
)

FINDING_LOW = _base_detail(
    Id="finding-low-1",
    Type="UnauthorizedPolicy:EC2/TraDecryption",
    Title="Low severity policy finding",
    Severity=2.0,
)

FINDING_PENTEST = _base_detail(
    Id="finding-pentest-1",
    Type="PenTest:IAMUser/InstanceCredentialsAccess",
    Title="Authorized penetration test",
    Severity=8.0,
)

FINDING_UNTAGGED = _base_detail(
    Id="finding-untagged-1",
    Type="Trojan:EC2/CryptoCurrencyMiner",
    Title="Cryptomining on unknown instance",
    Severity=8.5,
    Resource={"ResourceType": "Instance", "InstanceDetails": {"Tags": {}}},
)


def sns_envelope(detail: dict) -> dict:
    """包成 SNS → EventBridge 投递形态（Message 為 JSON 字串）。"""
    import json

    event = {
        "source": "aws.guardduty",
        "detail-type": "GuardDuty Finding",
        "detail": detail,
    }
    return {"Type": "Notification", "Message": json.dumps(event)}


def sns_envelope_str(detail: dict) -> str:
    import json

    return json.dumps(sns_envelope(detail))
