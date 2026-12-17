# WORKPKG-FX — BL-034／BL-035：abuse-alerts producer 設計＋Terraform `enable_abuse_alerts` 對齊

日期：2026-12-16｜狀態：**設計完成（未部署）**、**Terraform 旗標已翻為 `true` 且 `validate` 通過（未 apply）**

範圍：只修改 `hwyuan-infra/terraform/lab/main.tf`、`hwyuan-infra/terraform/lab/variables.tf`（旗標與註解）；新增本檔。未改 `modules/`、未改其他文件、未刪除或搬移任何檔案。
環境：`AWS_PROFILE=hwyuan`、`us-west-2`、account `175827184138`（Learner Lab assumed-role）。AWS 端只做唯讀查詢與 `events test-event-pattern`（無寫入）。

## 結論

1. **BL-034：abuse-alerts producer 設計定案（EventBridge 規則分流，不經 Lambda）**
   - 新增第二條 EventBridge rule `hwyuan-guardduty-abuse-to-sns`（default bus），event pattern 在既有的 `source=aws.guardduty`、`detail-type=GuardDuty Finding`、`detail.severity >= 4` 之上，再以 `detail.type` 前綴白名單篩出濫用類 finding，target 指向 `hwyuan-abuse-alerts`。
   - 既有 `hwyuan-guardduty-to-sns` → `hwyuan-platform-alerts` **維持全量（catch-all）不變**。分流採「扇出（fan-out）」：濫用類 finding 會同時進 `abuse-alerts` 與 `platform-alerts`；非濫用類（`Policy:*`、`Stealth:*` 等）只進 `platform-alerts`。
   - 選扇出而非嚴格互斥的原因：GuardDuty 會新增 finding type，若用排除式（`anything-but`）把平台規則改成非濫用，新類型可能兩邊都漏；平台規則保持全量可當備援，代價是濫用事件會觸發兩封 email。嚴格互斥方案見 §3.3（不建議首版採用）。
   - 為何不用 Lambda／SNS 訂閱篩選：Learner Lab 不能建 IAM role（Lambda target 不可行）；SNS email 訂閱不支援 filter policy，分流只能在 EventBridge rule 層做。EventBridge → SNS target 不需要 IAM role，授權由 SNS topic policy 提供（Terraform 模組會加 `events.amazonaws.com` ＋ `aws:SourceArn` 條件；Lab 現有預設 topic policy 亦已允許同帳號服務 principal，見 `docs/abuse-baseline.md` §1.2）。
   - event pattern 已用 `aws events test-event-pattern` 實測：濫用樣本（`CryptoCurrency:EC2/BitcoinTool.B!DNS`、severity 8）→ `true`；平台樣本（`Policy:S3/BucketPublicAccessGranted`、severity 5）→ `false`；低嚴重度濫用樣本（severity 2）→ `false`；平台全量 pattern 對平台樣本 → `true`（見 §證據 3）。
2. **BL-035：`enable_abuse_alerts` 預設值 `false` → `true` 對齊 Lab 現況**
   - `hwyuan-infra/terraform/lab/variables.tf` 的 `enable_abuse_alerts` default 改為 `true`，description 更新為「Lab 已於 WORKPKG-EM 以 CLI 建立 `hwyuan-abuse-alerts`；apply 前需先 import」。
   - `hwyuan-infra/terraform/lab/main.tf` 的 SNS 註解由「Lab 只有 platform-alerts、abuse 不存在」更新為「兩顆 topic 均已存在；`enable_abuse_alerts` 預設 true；首次 apply 前需 import `module.sns_abuse[0]`」。
   - `terraform fmt -check`（exit 0）與 `terraform validate`（`Success! The configuration is valid.`）皆通過；**未執行 `terraform apply`／`plan`**（依任務限制）。
3. **現況盤點（唯讀實測，2026-12-16）**
   - `sns list-topics` 兩顆 topic 都在：`hwyuan-platform-alerts`、`hwyuan-abuse-alerts`；abuse-alerts 的 email 訂閱仍為 `PendingConfirmation`（接續 BL-032）。
   - `events list-rules` 只有 `hwyuan-guardduty-to-sns`（ENABLED，pattern 僅 `source`＋`detail-type`，無 severity 條件）target 指到 `hwyuan-platform-alerts`；**沒有任何 rule target 指到 `hwyuan-abuse-alerts`**，即 BL-034 的缺口，尚未在本包補上（本包只設計）。
   - Terraform 端 `module.eventbridge_guardduty`（`lab/security.tf`）在 `enable_guardduty=true` 時才會建，pattern 會加 `severity >= 4.0`（`var.guardduty_severity_at_least`）；`enable_guardduty` 預設仍 `false`。

### 分流對照表（`detail.type` 前綴）

| `detail.type` 前綴 | 代表 finding 例 | → `abuse-alerts`（新 rule） | → `platform-alerts`（既有 rule） |
|---|---|---|---|
| `CryptoCurrency:` | 挖礦（`CryptoCurrency:EC2/BitcoinTool.B!DNS`） | ✅ | ✅ |
| `Trojan:` | 惡意程式、DNS 外洩 | ✅ | ✅ |
| `Backdoor:` | C&C、Spambot | ✅ | ✅ |
| `Recon:` | 對外掃描、PortProbe | ✅ | ✅ |
| `PenTest:` | 滲透工具活動 | ✅ | ✅ |
| `Exfiltration:` | 資料外洩 | ✅ | ✅ |
| `Impact:` | 服務阻斷／資源異常 | ✅ | ✅ |
| `UnauthorizedAccess:` | 憑證外洩、暴力破解 | ✅ | ✅ |
| `ResourceConsumption:` | 資源濫用 | ✅ | ✅ |
| `AttackSequence:` | 多階段攻擊序列 | ✅ | ✅ |
| `Policy:`、`Stealth:`、`Discovery:`、`InitialAccess:`、`PrivilegeEscalation:`、`Persistence:`、`CredentialAccess:`、`DefenseEvasion:`、`LateralMovement:`、`Execution:`、`Behavior:`、未列舉之新類型 | S3 公開、CloudTrail 被關、異常行為等 | ❌ | ✅（catch-all） |

> 說明：`UnauthorizedAccess:*` 也可能代表平台自身遭入侵而非租戶濫用；因平台規則仍收全量，兩邊都看得到，不會漏。閾值沿用 `var.guardduty_severity_at_least`（預設 4.0）；若濫用值班要更安靜可另調高，但首版與平台一致。名單置於 `modules/eventbridge` 新變數（見 §3.2）以便日後調整。

## 設計細節（BL-034）

### 1) Event pattern（abuse rule，已驗證）

```json
{
  "source": ["aws.guardduty"],
  "detail-type": ["GuardDuty Finding"],
  "detail": {
    "severity": [{ "numeric": [">=", 4] }],
    "type": [
      { "prefix": "CryptoCurrency:" },
      { "prefix": "Trojan:" },
      { "prefix": "Backdoor:" },
      { "prefix": "Recon:" },
      { "prefix": "PenTest:" },
      { "prefix": "Exfiltration:" },
      { "prefix": "Impact:" },
      { "prefix": "UnauthorizedAccess:" },
      { "prefix": "ResourceConsumption:" },
      { "prefix": "AttackSequence:" }
    ]
  }
}
```

- `detail.severity` 用數值比較；`detail.type` 陣列內多個 `prefix` 條件為 OR。
- 平台 rule 維持 `{"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"]}`（Lab CLI 現況）或 Terraform 的 `+ severity >= 4.0`，皆為全量 catch-all，不動。

### 2) Terraform 變更設計（0.19b 實作時才做，本包未改 `modules/`）

**(a) `modules/eventbridge/variables.tf` 新增：**

```hcl
variable "type_prefixes" {
  description = "GuardDuty detail.type 前綴白名單（空清單＝不過濾）"
  type        = list(string)
  default     = []
}
```

**(b) `modules/eventbridge/main.tf` 的 `event_pattern` 調整為：**

```hcl
locals {
  detail_conditions = merge(
    var.severity_at_least != null ? {
      severity = [{ numeric = [">=", var.severity_at_least] }]
    } : {},
    length(var.type_prefixes) > 0 ? {
      type = [for p in var.type_prefixes : { prefix = p }]
    } : {}
  )
}

resource "aws_cloudwatch_event_rule" "guardduty" {
  name        = var.rule_name
  description = var.description

  event_pattern = jsonencode(merge(
    {
      source      = ["aws.guardduty"]
      detail-type = ["GuardDuty Finding"]
    },
    length(local.detail_conditions) > 0 ? { detail = local.detail_conditions } : {}
  ))
}
```

（`aws_sns_topic_policy` 與 `aws_cloudwatch_event_target` 不變；每個 rule 針對自己的 topic 建 policy，`aws:SourceArn` 條件指向該 rule ARN，不會互相覆蓋。若未來同一 topic 掛多條 rule，需把 policy 合併到單一 statement 清單，否則後寫覆蓋前寫——列為實作注意事項。）

**(c) `lab/security.tf` 新增第二個模組實例：**

```hcl
locals {
  guardduty_abuse_type_prefixes = [
    "CryptoCurrency:", "Trojan:", "Backdoor:", "Recon:", "PenTest:",
    "Exfiltration:", "Impact:", "UnauthorizedAccess:",
    "ResourceConsumption:", "AttackSequence:",
  ]
}

module "eventbridge_guardduty_abuse" {
  source = "../modules/eventbridge"
  count  = var.enable_guardduty && var.enable_abuse_alerts ? 1 : 0

  rule_name         = "${var.name_prefix}-guardduty-abuse-to-sns"
  description       = "GuardDuty abuse findings → abuse-alerts SNS"
  sns_topic_arn     = module.sns_abuse[0].topic_arn
  severity_at_least = var.guardduty_severity_at_least
  type_prefixes     = local.guardduty_abuse_type_prefixes
}
```

`count` 綁 `enable_abuse_alerts`，旗標為 false 時不會參照不存在的 `module.sns_abuse[0]`。

### 3) 替代方案與取捨

| 方案 | 結論 | 原因 |
|---|---|---|
| A. 兩條 rule、扇出（**採用**） | ✅ | 不需 IAM role、不需改 topic policy 邏輯；平台規則 catch-all 不漏新 finding type |
| B. 兩條 rule、嚴格互斥（平台規則加 `anything-but` prefix） | 暫不採用 | EventBridge `anything-but` 對多個 prefix 的支援需先實測；新 finding type 會被平台吃掉而不進 abuse；省下的只是重複 email |
| C. Lambda 分類再 publish | ❌ | Learner Lab 不能建 IAM role；多一層可故障點 |
| D. SNS 訂閱 filter policy | ❌ | email 訂閱不支援 filter policy；且需 message attributes（EventBridge input transformer） |
| E. EventBridge Pipes／SQS | ❌ | 需 role 或額外消費者，超出 0.19b 需求 |

### 4) 其他 producer（非 GuardDuty，後續）

- **入口網站檢舉 API**（`POST /v1/abuse/reports`）：正式環境可由後端 task role 直接 `sns:Publish` 到 `hwyuan-abuse-alerts`（Learner Lab 無 IAM role，不可行）。訊息格式沿用 `modules/sns/README.md` 建議：`{"event":"abuse_report","tenant":"...","detail":"..."}`。
- **成本異常**（`docs/ops/cost-protection.md`）：OpenCost 門檻規則未來可 publish 到 `abuse-alerts`，事件名建議 `cost_anomaly`／`rate_limit_exceeded`。
- 因此 `abuse-alerts` 的 consumer（abuse-worker，未實作）需同時處理兩種 payload：GuardDuty 原生 event（含 `detail.type`、`detail.severity`、`detail.resource`）與上述簡式 JSON envelope；建議以是否存在 `detail.type` 區分，或於 0.19b 實作時定義 envelope 包裝 GuardDuty 事件。

### 5) 未來實作驗證步驟（0.19b，不在本包執行）

```bash
# 1. 建 rule（--event-pattern 建議由 terraform 產生，此處僅示意）
aws events put-rule --name hwyuan-guardduty-abuse-to-sns \
  --event-pattern file://fx-abuse-pattern.json --state ENABLED --profile hwyuan --region us-west-2
# 2. 掛 target
aws events put-targets --rule hwyuan-guardduty-abuse-to-sns \
  --targets "Id=guardduty-abuse-sns,Arn=arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts" \
  --profile hwyuan --region us-west-2
# 3. 驗證
aws events list-targets-by-rule --rule hwyuan-guardduty-abuse-to-sns --profile hwyuan --region us-west-2
aws events test-event-pattern --event-pattern file://fx-abuse-pattern.json --event file://fx-abuse-event.json --profile hwyuan --region us-west-2
```

- topic policy：Lab 的 `hwyuan-abuse-alerts` 目前是預設 policy（同 `hwyuan-platform-alerts`），同帳號 `events.amazonaws.com` 在授權範圍內【推定：依 abuse-baseline §1.2 對 platform-alerts 的實測推論；上線時以 `get-topic-attributes` 再確認】。
- 【推定】無法用 `aws events put-events` 偽造 `source=aws.guardduty`（`aws.` 為 AWS 保留前綴）；端到端驗證需真實 finding 或直接 `sns publish` 模擬下游格式。

## 證據

### 1) Terraform 旗標變更 diff

```diff
--- a/hwyuan-infra/terraform/lab/variables.tf
+++ b/hwyuan-infra/terraform/lab/variables.tf
 variable "enable_abuse_alerts" {
-  description = "是否建立 abuse-alerts SNS topic（Lab 現況不存在，預設 false）"
+  description = <<-EOT
+    是否建立 abuse-alerts SNS topic。Lab 已於 WORKPKG-EM 以 CLI 建立
+    hwyuan-abuse-alerts，WORKPKG-FX 將預設改為 true 對齊現況；apply 前需先
+    terraform import 既有 topic，避免 AlreadyExists。
+  EOT
   type        = bool
-  default     = false
+  default     = true
 }

--- a/hwyuan-infra/terraform/lab/main.tf
+++ b/hwyuan-infra/terraform/lab/main.tf
 # ---------- 0.19a SNS 告警主題 ----------
-# Lab 現況：只有 hwyuan-platform-alerts 一個 topic；abuse-alerts 不存在，
-# 以 var.enable_abuse_alerts（預設 false）保留程式碼但不建立。
+# Lab 現況：hwyuan-platform-alerts 與 hwyuan-abuse-alerts 兩顆 topic 均已存在
+# （abuse-alerts 由 WORKPKG-EM 以 CLI 建立）；enable_abuse_alerts 預設 true
+# 對齊現況（WORKPKG-FX）。首次 apply 前需先 import module.sns_abuse[0]，
+# 否則會撞 AlreadyExists。
```

### 2) Terraform 驗證（未 apply）

```
$ cd hwyuan-infra/terraform/lab
$ terraform fmt -check -diff
（無輸出）
$ echo $?
0
$ terraform validate
Success! The configuration is valid.
$ echo $?
0
```

### 3) `aws events test-event-pattern`（唯讀，樣本 event 為自行構造）

```
$ aws events test-event-pattern --event-pattern file://fx-abuse-pattern.json --event file://fx-abuse-event.json
{ "Result": true }      # CryptoCurrency:EC2/BitcoinTool.B!DNS, severity 8.0

$ aws events test-event-pattern --event-pattern file://fx-abuse-pattern.json --event file://fx-platform-event.json
{ "Result": false }     # Policy:S3/BucketPublicAccessGranted, severity 5.0

$ aws events test-event-pattern --event-pattern file://fx-platform-pattern.json --event file://fx-platform-event.json
{ "Result": true }      # 平台全量 pattern 仍收 Policy 類

$ aws events test-event-pattern --event-pattern file://fx-abuse-pattern.json --event file://fx-abuse-lowsev-event.json
{ "Result": false }     # CryptoCurrency 但 severity 2.0 < 4
```

（pattern 內容見 §設計細節 1；`fx-platform-pattern.json` 即 `{"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"],"detail":{"severity":[{"numeric":[">=",4]}]}}`。）

### 4) AWS 現況（唯讀查詢，2026-12-16）

```
$ aws sns list-topics --profile hwyuan --region us-west-2
{
    "Topics": [
        { "TopicArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts" },
        { "TopicArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts" }
    ]
}

$ aws events list-rules --profile hwyuan --region us-west-2
# GuardDuty 相關僅一條：
#   Name: hwyuan-guardduty-to-sns, State: ENABLED
#   EventPattern: {"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"]}

$ aws events list-targets-by-rule --rule hwyuan-guardduty-to-sns
{
    "Targets": [
        {
            "Id": "guardduty-sns",
            "Arn": "arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts"
        }
    ]
}

$ aws sns list-subscriptions-by-topic \
    --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts
{
    "Subscriptions": [
        {
            "SubscriptionArn": "PendingConfirmation",
            "Protocol": "email",
            "Endpoint": "112021004@live.asia.edu.tw",
            "TopicArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts"
        }
    ]
}
```

## 未解決事項

1. **【未做】BL-035 apply／import**：本包只 validate。旗標改 `true` 後，下次 `terraform plan/apply` 會嘗試建立 `module.sns_abuse[0].aws_sns_topic.this`，但該 topic 已由 WORKPKG-EM CLI 建立，須先：
   `terraform import 'module.sns_abuse[0].aws_sns_topic.this' hwyuan-abuse-alerts`
   否則會撞 `AlreadyExists`。同理 `enable_guardduty=true` 時 detector 與既有 platform rule 也需逐一 import（既有問題，非本包新增）。
2. **【未做】BL-034 producer 實作**：本包只完成設計與 pattern 驗證；要真的接上須改 `modules/eventbridge`（新增 `type_prefixes`，超出本包允許寫入範圍）與 `lab/security.tf`，再以 CLI 或 Terraform 建 `hwyuan-guardduty-abuse-to-sns`。屬 0.19b 下一工作包。
3. **【設計取捨待確認】扇出 vs 嚴格互斥**：目前建議扇出（濫用事件兩 topic 各收一份、兩封 email）；若 owner 要求單一投遞，需先實測 `anything-but` 多 prefix 再改平台 rule pattern。
4. **【待人工】兩 topic 訂閱仍 PendingConfirmation（BL-032）**：即使 producer 接通，未點確認信前 email 仍不會投遞。
5. **【未建】DLQ／失敗告警**：EventBridge→SNS 失敗只會反映在 CloudWatch `FailedInvocations`，目前無 alarm、無 DLQ；建議 0.19b 一併納入。
6. **【未驗】Lab 的 `hwyuan-abuse-alerts` topic policy**：依 platform-alerts 經驗推定預設 policy 足夠，未逐字確認 `get-topic-attributes`（若 0.19b 用 Terraform 模組建 rule，模組會另加含 `SourceArn` 條件的 explicit policy，到時以 plan 為準）。
7. **【文件未同步】其他文件仍寫「abuse-alerts 無 producer／Lab 無此 topic」**（`docs/BACKLOG.md` BL-034/035、`WORKPKG-EM.md`、`WORKPKG-A.md` 等）：本包範圍僅新增 `WORKPKG-FX.md`，未改其他文件，留待主 agent 收斂。

## 遵守事項

- 未刪除／搬移任何檔案；只改 2 個 terraform 檔（旗標與註解）並新增本檔。
- 未寫入任何金鑰；文件僅含 ARN、endpoint（email）、rule 名稱等公開資訊。
- 未執行 `terraform apply`／`terraform plan`，未做任何 AWS 寫入（僅唯讀查詢與 `test-event-pattern`）。
- 同一步驟失敗未達 3 次（所有指令一次成功）。
- 繁體中文台灣用字。
