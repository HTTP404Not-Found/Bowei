# 工作包 LZ：修 BotoSSMClient boto3 Session bug＋離線迴歸測試

> 2026-12-16 執行。承接 WORKPKG-KU「未解決事項 1」：KU 4A-1a 發現 `BotoSSMClient`
> 未注入 client 的預設路徑對任何真實 boto3 必炸 TypeError。本包完成修法＋離線測試。
> 限制遵守：未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。

## 結論

**BUG 已修（blocking 1.27 真實使用解除）＋2 個離線迴歸測試＋全測通過（57 passed）。**

## Bug 描述（承 KU 4A-1a）

`node_broker/aws_ssm.py` `BotoSSMClient.__post_init__` 舊寫法：

```python
self.client = boto3.client(
    "ssm",
    profile_name=self.profile_name,   # ← boto3.client() 不接受此參數
    region_name=self.region_name,
)
```

`profile_name` 是 `boto3.Session()` 的參數；`boto3.client()` 傳入會拋
`TypeError: Session.client() got an unexpected keyword argument 'profile_name'`
（實際錯誤訊息來自 botocore 內部）。既有 16 個 AWS client 測試全部注入 fake client，
故未暴露；但「未注入 client」的預設路徑（正式部署路徑）對任何真實 boto3 必炸。

## 修法

```python
session = boto3.Session(profile_name=self.profile_name)
self.client = session.client("ssm", region_name=self.region_name)
```

- `profile_name` → `boto3.Session()` 層（正確位置）；
- `region_name` → `session.client()` 層；
- 兩者為 `None` 時 boto3 走環境預設（default profile／default region），行為正常。
- 檔案：`node_broker/aws_ssm.py`（`__post_init__`，僅此一處；全 repo grep 確認無其他
  `boto3.client(profile_name=…)` 同型錯誤）。

## 離線測試（新增 2 個，`tests/test_aws_ssm.py`）

| 測試 | 內容 |
|---|---|
| `test_boto_default_path_builds_client_via_session` | monkeypatch 真實 boto3 的 `Session`／`client`：驗證預設路徑構造順序為 `Session(profile_name=…)` → `session.client("ssm", region_name=…)`，**並防呆攔截模組層 `boto3.client()`**（若退回舊寫法即 AssertionError）；再驗證構造出的 client 可正常 `send_command`（預檢＋參數映射）。全程無任何 AWS API 呼叫。 |
| `test_boto_default_path_without_profile_or_region` | 不帶 profile／region 的預設路徑也能構造（Session 接受 None）。 |

## 驗證證據

| 項 | 指令／方式 | 結果 |
|---|---|---|
| 全測 | `python3 -m pytest tests/ -q`（node-broker/） | **57 passed in 0.28s** ✅（基線 55＋新增 2，無迴歸） |
| 真 boto3 構造（離線，不送 API） | `BotoSSMClient(profile_name='hwyuan', region_name='us-west-2')` | 構造成功，client 型別 `SSM` ✅（KU 4A-1a 此處原為 TypeError） |
| 真 boto3 構造（無參數） | `BotoSSMClient()` | 構造成功 ✅ |
| lint | patch 工具自動語法檢查 | 通過 ✅ |

環境：Python 3.14.9、boto3 1.43.115（與 KU 基線一致）。

## 改檔清單

| 檔案 | 變更 |
|---|---|
| `hwyuan-operators/node-broker/node_broker/aws_ssm.py` | `BotoSSMClient.__post_init__` 預設路徑改用 `boto3.Session`（含修法註解） |
| `hwyuan-operators/node-broker/tests/test_aws_ssm.py` | 新增 2 個離線迴歸測試 |
| `docs/WORKPKG-LZ.md` | 本檔 |

## 未解決事項

1. **端到端真實交付**仍需有 `tenant` tag 的正式環境租戶節點（KU 未解決事項 2 沿用）；
   本修法解除了「程式碼層」阻塞，但 Lab 仍無租戶節點可實跑。
2. 正式部署時建議同時補「IAM 端 `ssm:SendCommand` 租戶 tag 條件」作為伺服器端強制
   （程式碼本地預檢已存在，雙層防御）。
3. KU 未解決事項 3～6（RegistrationStore 真實實作、900s TTL 雙層守、
   `replace_if_unhealthy` 真實端、attestor 部署）不在本包範圍，沿用原文。

## 限制遵守

- 只改 `node_broker/aws_ssm.py`、`tests/test_aws_ssm.py`、本檔；未動其他程式碼／文件。
- 未刪除／搬移任何檔案；測試全程 monkeypatch，無真實 AWS API 呼叫、無金鑰寫入。
- 同一步驟失敗 0 次（未達停手線）。