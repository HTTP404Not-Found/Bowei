# WORKPKG-HC — 0.19b 實作：EventBridge abuse-to-SNS rule＋Terraform `type_prefixes`

日期：2026-12-16｜狀態：**AWS rule 已建立並實測通過（ENABLED）**、**Terraform `type_prefixes` 已加入且 validate 通過（未 apply）**、本檔新增。

範圍：AWS 寫入僅限新建 EventBridge rule `hwyuan-guardduty-abuse-to-sns`（default bus）＋一筆 target（指向既有 `hwyuan-abuse-alerts` topic）＋`put-events` 探測（未命中任何 rule 的濫用 pattern；見證據 4）；檔案變更僅 `hwyuan-infra/terraform/modules/eventbridge/{variables.tf,main.tf}`、`hwyuan-infra/terraform/lab/security.tf`、新增本檔。未刪除或搬移任何檔案、未改其他文件、未執行 `terraform apply`／`plan`。

環境：`AWS_PROFILE=hwyuan`、`us-west-2`、account `175827184138`（Learner Lab assumed-role，本次未逾期、無需 awslab-sync）。

## 結論

1. **BL-034 producer 已接通（WORKPKG-FX 設計落地）**
   - 新建 rule `hwyuan-guardduty-abuse-to-sns`（default bus，ENABLED），event pattern 為 FX §設計細節 1：`source=aws.guardduty`＋`detail-type=GuardDuty Finding`＋`detail.severity >= 4`＋`detail.type` 10 個前綴白名單（`CryptoCurrency:`、`Trojan:`、`Backdoor:`、`Recon:`、`PenTest:`、`Exfiltration:`、`Impact:`、`UnauthorizedAccess:`、`ResourceConsumption:`、`AttackSequence:`）。
   - target：`Id=guardduty-abuse-sns` → `arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts`（`put-targets` 回傳 `FailedEntryCount=0`，`list-targets-by-rule` 確認）。
   - 既有 `hwyuan-guardduty-to-sns` → `hwyuan-platform-alerts` **未動**，維持全量 catch-all；分流採扇出（FX §結論 1）：濫用 finding 兩 topic 各收一份，非濫用只進 platform-alerts。
   - topic 授權：`hwyuan-abuse-alerts` 為 WORKPKG-EM 以 CLI 建立、現為預設 policy（`AWS:*`＋`AWS:SourceOwner=175827184138` 條件，含 `SNS:Publish`），同帳號 EventBridge 投递在授權範圍內（已用 `get-topic-attributes` 逐字確認，FX 未解事項 6 於此消除【推定部分轉確認】）。

2. **`aws events test-event-pattern` 實測（用已部署 rule 的同一份 pattern 檔）**
   - 濫用樣本（`CryptoCurrency:EC2/BitcoinTool.B!DNS`、severity 8.0）→ `Result: true`
   - 低嚴重度濫用樣本（同 type、severity 2.0）→ `Result: false`
   - 平台樣本（`Policy:S3/BucketPublicAccessGranted`、severity 5.0）→ `Result: false`（不进 abuse rule，符合分流設計）

3. **`put-events` 端到端探測**
   - `source=aws.guardduty` → `FailedEntryCount=1`、`ErrorCode=NotAuthorizedForSourceException`：確認 FX 的預言——`aws.` 保留前綴無法偽造，端到端驗證仍需真實 finding（或人工 `sns publish` 模擬下游）。
   - `source=custom.hwyuan` → 成功（`EventId=acccad84-1022-44b5-024f-2a21c3329e12`），證明 put-events 通路正常；該事件不合 abuse rule pattern，不會投遞。

4. **Terraform：`modules/eventbridge` 新增 `type_prefixes` 變數（FX §2a/2b 落地，只 validate）**
   - `variables.tf`：新增 `type_prefixes`（`list(string)`，default `[]`＝空清單不過濾，向後相容）。
   - `main.tf`：新增 `locals.detail_conditions`，組合 `severity_at_least` 與 `type_prefixes`；`event_pattern` 改為有 detail 條件時才嵌 `detail` 區塊。既有平台規則用法（無 `type_prefixes`）輸出的 pattern 與舊版完全相同，無 drift 風險。
   - `lab/security.tf`：新增第二個模組實例 `module.eventbridge_guardduty_abuse`（count 綁 `var.enable_guardduty && var.enable_abuse_alerts`，rule 名 `${var.name_prefix}-guardduty-abuse-to-sns`，target `module.sns_abuse[0].topic_arn`，帶 10 前綴白名單）。
   - `terraform fmt -check`（lab 與 module 皆 exit 0）；`terraform validate`：module 目錄 `Success!`、lab 目錄 `Success!`（lab 需先 `terraform init` 安裝新模組實例，已執行，僅本機 init、無 backend 寫入）。**未 apply**：CLI 已建的 rule/topic 與 Terraform 狀態尚未對齊，apply 前須先 import（見未解決事項 1）。

## 證據

### 1) rule 建立與 target（CLI 輸出）

```
$ aws events put-rule --name hwyuan-guardduty-abuse-to-sns \
    --description "GuardDuty abuse findings (type prefix whitelist, severity>=4) -> hwyuan-abuse-alerts SNS (WORKPKG-HC / 0.19b, design from WORKPKG-FX)" \
    --event-pattern file://hc-abuse-pattern.json --state ENABLED --profile hwyuan --region us-west-2
{ "RuleArn": "arn:aws:events:us-west-2:175827184138:rule/hwyuan-guardduty-abuse-to-sns" }

$ aws events put-targets --rule hwyuan-guardduty-abuse-to-sns \
    --targets "Id=guardduty-abuse-sns,Arn=arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts" \
    --profile hwyuan --region us-west-2
{ "FailedEntryCount": 0, "FailedEntries": [] }

$ aws events list-targets-by-rule --rule hwyuan-guardduty-abuse-to-sns
{ "Targets": [ { "Id": "guardduty-abuse-sns",
                 "Arn": "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts" } ] }
```

### 2) `describe-rule`（部署後狀態確認）

```
$ aws events describe-rule --name hwyuan-guardduty-abuse-to-sns --profile hwyuan --region us-west-2
Name: hwyuan-guardduty-abuse-to-sns | State: ENABLED | EventBus: default
EventPattern（節錄）: {"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"],
  "detail":{"severity":[{"numeric":[">=",4]}],
            "type":[{"prefix":"CryptoCurrency:"},{"prefix":"Trojan:"}, … 共 10 個 prefix]}}

$ aws events list-rules --name-prefix hwyuan-guardduty
[ { "Name": "hwyuan-guardduty-abuse-to-sns", "State": "ENABLED" },
  { "Name": "hwyuan-guardduty-to-sns",       "State": "ENABLED" } ]   # 平台規則未動
```

### 3) `test-event-pattern`（pattern 檔與已部署 rule 相同）

```
$ aws events test-event-pattern --event-pattern file://hc-abuse-pattern.json --event file://fx-abuse-event.json
{ "Result": true }     # CryptoCurrency:EC2/BitcoinTool.B!DNS, severity 8.0

$ aws events test-event-pattern --event-pattern file://hc-abuse-pattern.json --event file://fx-abuse-lowsev-event.json
{ "Result": false }    # CryptoCurrency 但 severity 2.0 < 4

$ aws events test-event-pattern --event-pattern file://hc-abuse-pattern.json --event file://fx-platform-event.json
{ "Result": false }    # Policy:S3/BucketPublicAccessGranted → 只進平台規則
```

### 4) `put-events` 探測

```
$ aws events put-events --entries '[{"Time":"2026-12-16T08:00:00Z","Source":"aws.guardduty",
    "DetailType":"GuardDuty Finding","Detail":"…crypto mining sample…"}]'
{ "FailedEntryCount": 1,
  "Entries": [ { "ErrorCode": "NotAuthorizedForSourceException",
                 "ErrorMessage": "Not authorized for the source." } ] }
# → aws. 保留前綴無法偽造（FX §5 預言成立）；端到端需真實 finding。

$ aws events put-events --entries '[{"Time":"…","Source":"custom.hwyuan","DetailType":"hc-test",
    "Detail":"{\"msg\":\"WORKPKG-HC put-events probe\"}"}]'
{ "FailedEntryCount": 0, "Entries": [ { "EventId": "acccad84-1022-44b5-024f-2a21c3329e12" } ] }
# → put-events 通路正常；custom source 不合 abuse rule pattern，不投遞。
```

### 5) `hwyuan-abuse-alerts` topic policy（逐字確認，消除 FX 未解事項 6）

```
$ aws sns get-topic-attributes --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts
Policy: {"Version":"2008-10-17","Statement":[{ "Sid":"__default_statement_ID",
  "Effect":"Allow","Principal":{"AWS":"*"},
  "Action":[…,"SNS:Publish",…],
  "Resource":"arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts",
  "Condition":{"StringEquals":{"AWS:SourceOwner":"175827184138"}}}]}
# → 同帳號（含 events.amazonaws.com 代發）在授權範圍內，EventBridge→SNS 投递無授權缺口。
```

### 6) Terraform 變更 diff 摘要

```diff
--- a/hwyuan-infra/terraform/modules/eventbridge/variables.tf
+++ b/hwyuan-infra/terraform/modules/eventbridge/variables.tf
 variable "severity_at_least" { … }
+variable "type_prefixes" {
+  description = <<-EOT
+    GuardDuty detail.type 前綴白名單（WORKPKG-FX 分流設計）；空清單＝不過濾（catch-all）。
+    例如 abuse rule 帶 ["CryptoCurrency:", "Trojan:", ...]；平台 rule 保持空清單收全量。
+  EOT
+  type        = list(string)
+  default     = []
+}

--- a/hwyuan-infra/terraform/modules/eventbridge/main.tf
+++ b/hwyuan-infra/terraform/modules/eventbridge/main.tf
+locals {
+  detail_conditions = merge(
+    var.severity_at_least != null ? {
+      severity = [{ numeric = [">=", var.severity_at_least] }]
+    } : {},
+    length(var.type_prefixes) > 0 ? {
+      type = [for p in var.type_prefixes : { prefix = p }]
+    } : {}
+  )
+}
 resource "aws_cloudwatch_event_rule" "guardduty" {
   …
   event_pattern = jsonencode(
     merge(
       { source = ["aws.guardduty"], detail-type = ["GuardDuty Finding"] },
-      var.severity_at_least != null ? { detail = { severity = […] } } : {}
+      length(local.detail_conditions) > 0 ? { detail = local.detail_conditions } : {}
     )
   )
 }

--- a/hwyuan-infra/terraform/lab/security.tf
+++ b/hwyuan-infra/terraform/lab/security.tf
+# ---------- 0.19b EventBridge abuse 分流 rule（WORKPKG-FX 設計、WORKPKG-HC 實作） ----------
+locals {
+  guardduty_abuse_type_prefixes = [
+    "CryptoCurrency:", "Trojan:", "Backdoor:", "Recon:", "PenTest:",
+    "Exfiltration:", "Impact:", "UnauthorizedAccess:",
+    "ResourceConsumption:", "AttackSequence:",
+  ]
+}
+module "eventbridge_guardduty_abuse" {
+  source = "../modules/eventbridge"
+  count  = var.enable_guardduty && var.enable_abuse_alerts ? 1 : 0
+
+  rule_name         = "${var.name_prefix}-guardduty-abuse-to-sns"
+  description       = "GuardDuty abuse findings → abuse-alerts SNS"
+  sns_topic_arn     = module.sns_abuse[0].topic_arn
+  severity_at_least = var.guardduty_severity_at_least
+  type_prefixes     = local.guardduty_abuse_type_prefixes
+}
```

### 7) Terraform 驗證（未 apply）

```
$ cd hwyuan-infra/terraform/modules/eventbridge && terraform fmt -check && terraform validate
Success! The configuration is valid.
$ cd ../../lab && terraform fmt -check -diff   # 無輸出，exit 0
$ terraform init -input=false                  # 安裝新模組實例（本機）
$ terraform validate
Success! The configuration is valid.
```

## 未解決事項

1. **【未做】Terraform import／apply**：CLI 已建的 `hwyuan-guardduty-abuse-to-sns`（rule＋target）、`hwyuan-abuse-alerts`（topic，FX 未解事項 1）與 Terraform 狀態未對齊。下次 `enable_guardduty=true` apply 前須先：
   - `terraform import 'module.eventbridge_guardduty_abuse[0].aws_cloudwatch_event_rule.guardduty' hwyuan-guardduty-abuse-to-sns`
   - `terraform import 'module.eventbridge_guardduty_abuse[0].aws_cloudwatch_event_target.sns' hwyuan-guardduty-abuse-to-sns:guardduty-to-sns`（target_id 以模組程式碼值為準）
   - `terraform import 'module.sns_abuse[0].aws_sns_topic.this' hwyuan-abuse-alerts`
   - topic policy 亦需 import（`module.eventbridge_guardduty_abuse[0].aws_sns_topic_policy.eventbridge`）或接受 apply 時被模組的 explicit policy（含 `aws:SourceArn` 條件）取代——取代後功能等價但內容不同，plan 時須注意。
2. **【未驗】端到端真實投遞**：`aws.` 保留前綴無法偽造（證據 4），rule 收真 finding 後是否成功投遞 abuse-alerts，需等真實 GuardDuty finding 或人工對照 CloudWatch `AWS/Events` 指標；目前僅 pattern 層與 target 掛載層驗證通過。
3. **【待人工】email 訂閱仍 PendingConfirmation（BL-032／WORKPKG-EM 未解事項 1）**：即使 producer 接通，收件匣未點確認前 abuse-alerts 的 email 不會投遞。
4. **【未建】DLQ／失敗告警**：EventBridge→SNS 投遞失敗只反映在 CloudWatch `FailedInvocations`，無 alarm、無 DLQ（FX 未解事項 5 沿用）。
5. **【文件未同步】其他文件仍寫「abuse-alerts 無 producer」**（`docs/BACKLOG.md` BL-034、`WORKPKG-EM.md`、`docs/INDEX.md` 等）：本包範圍僅新增本檔與 terraform 檔，未改其他文件，留待主 agent 收斂。
6. **【取捨沿用】扇出 vs 嚴格互斥**：首版採扇出（FX §3.3 方案 A）；若 owner 要求單一投遞，需先實測 `anything-but` 多 prefix 再改平台 rule pattern（FX 未解事項 3 沿用）。

## 遵守事項

- 未刪除／搬移任何檔案；只改 3 個 terraform 檔（modules/eventbridge 2 檔＋lab/security.tf）並新增本檔。
- 未寫入任何金鑰；文件僅含 ARN、rule 名稱、EventId、public endpoint 等公開資訊。
- AWS 寫入僅限：新建 rule、掛 target、`put-events` 探測（custom source 一筆、未命中任何投遞）；無刪除、無改既有資源。
- `terraform` 僅 `init`（本機）＋`fmt`＋`validate`，未 `plan`／`apply`。
- 同一步驟失敗未達 3 次：put-events 首次因 entries 檔名錯誤失敗 1 次，立即修正格式後成功（合計 2 次，未觸及上限）。
- 繁體中文台灣用字。