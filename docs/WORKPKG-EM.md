# WORKPKG-EM — 0.19a 收尾：abuse-alerts topic 建立＋訂閱＋測試 publish

日期：2026-12-16｜狀態：**abuse-alerts topic 已建立**、email 訂閱已建立（PendingConfirmation）、測試訊息已 publish 成功；送達尚待人工確認訂閱（與 platform-alerts 相同限制）

範圍：只新增本檔；AWS 寫入僅限 SNS topic `hwyuan-abuse-alerts`（新建）＋一筆 email 訂閱＋一則測試 publish。
環境：`AWS_PROFILE=hwyuan`、`us-west-2`、account `175827184138`（Learner Lab assumed-role，本次未逾期、無需 awslab-sync）。

## 結論

1. **`hwyuan-abuse-alerts` topic 已建立**：命名跟隨 terraform `lab/main.tf` 慣例 `${var.name_prefix}-abuse-alerts`（name_prefix 預設 `hwyuan`）；`list-topics` 確認帳號內現有兩顆 topic（platform-alerts、abuse-alerts），符合 0.19a「兩顆主題」要求。
2. **abuse-alerts email 訂閱已建立**：`112021004@live.asia.edu.tw`，狀態 `PendingConfirmation`（AWS 限制：email 訂閱無法由 CLI／Terraform 自動確認，需收件匣點擊確認連結）。
3. **測試訊息 publish 成功**：MessageId `4dbc576a-c9c7-5362-a59b-34f688c0eeb6`；訊息內含 modules/sns/README.md 建議的假 abuse 事件格式 `{"event":"rate_limit_exceeded","tenant":"example"}`。訂閱確認前 publish 不會投递到 email endpoint，故本次驗證的是「topic 接受 publish」路徑。
4. **兩 topic 狀態盤點**（詳見下方狀態表）：platform-alerts 已有 EventBridge rule `hwyuan-guardduty-to-sns` 接入（WORKPKG-CI 記錄）；abuse-alerts 目前無任何 EventBridge／其他 producer 接入，屬「純新建、等待 0.19b 告警路由接手」。

### 兩 topic 狀態表

| Topic | ARN 後綴 | 訂閱（email） | 訂閱狀態 | 測試 publish | Producer 接入 |
|---|---|---|---|---|---|
| platform-alerts | `hwyuan-platform-alerts` | 112021004@live.asia.edu.tw | PendingConfirmation | ✅（WORKPKG-CI，MessageId `2ed44479-…`） | EventBridge rule `hwyuan-guardduty-to-sns`（ENABLED） |
| abuse-alerts | `hwyuan-abuse-alerts` | 112021004@live.asia.edu.tw | PendingConfirmation | ✅（本包，MessageId `4dbc576a-…`） | 無（留待 0.19b） |

## 證據（CLI 實測輸出）

### 1) 建立 topic

```
$ aws sns create-topic --name hwyuan-abuse-alerts --profile hwyuan --region us-west-2 --output json
{
    "TopicArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts"
}
```

### 2) email 訂閱

```
$ aws sns subscribe --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts \
    --protocol email --notification-endpoint 112021004@live.asia.edu.tw \
    --profile hwyuan --region us-west-2 --output json
{
    "SubscriptionArn": "pending confirmation"
}
```

### 3) 測試訊息 publish

```
$ aws sns publish \
    --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts \
    --subject "[TEST] WORKPKG-EM abuse-alerts SNS verification" \
    --message 'TEST from WORKPKG-EM at 2026-12-16. ... Fake abuse event payload: {"event":"rate_limit_exceeded","tenant":"example"}. This is a test message; no action needed.' \
    --profile hwyuan --region us-west-2 --output json
{
    "MessageId": "4dbc576a-c9c7-5362-a59b-34f688c0eeb6"
}
```

### 4) list-topics（確認兩顆都在）

```
$ aws sns list-topics --profile hwyuan --region us-west-2 --output json
{
    "Topics": [
        { "TopicArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts" },
        { "TopicArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts" }
    ]
}
```

### 5) list-subscriptions-by-topic（abuse-alerts）

```
$ aws sns list-subscriptions-by-topic \
    --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts \
    --profile hwyuan --region us-west-2 --output json
{
    "Subscriptions": [
        {
            "SubscriptionArn": "PendingConfirmation",
            "Owner": "175827184138",
            "Protocol": "email",
            "Endpoint": "112021004@live.asia.edu.tw",
            "TopicArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts"
        }
    ]
}
```

（platform-alerts 同指令回傳相同結構、同為 `PendingConfirmation`，與 WORKPKG-CI 記錄一致。）

## 未解決事項

1. **【待人工】abuse-alerts 訂閱確認**：收件匣應有一封 AWS Notification - Subscription Confirmation（與 platform-alerts 的確認信是兩封獨立信件，需各自確認）。確認前 publish 不投递——AWS 設計行為，非故障。
2. **【待人工】確認後補跑送達驗證**：兩 topic 各再 publish 一則測試信確認收信，並隔 20 分鐘以上查 CloudWatch `AWS/SNS` 指標（`NumberOfNotificationsFailed` 應無資料或 0）。
3. **【未接】abuse-alerts 無 producer**：目前無 EventBridge rule 或其他服務指向 abuse-alerts；0.19b 告警路由工作包需決定 abuse 事件的產生端（GuardDuty finding 分流？Lambda？）並接入。
4. **【未做】Terraform 同步**：本包以 CLI 直接建 topic；`lab/main.tf` 的 `sns_alerts_abuse` module 仍需 `var.enable_abuse_alerts = true` 後 apply／import 才算 IaC 落地，否則下次 apply 可能产生 drift 或重建。
5. **【不確定】Learner Lab 信箱可收信性**：同 WORKPKG-CI 未解事項 4——`112021004@live.asia.edu.tw` 為 Learner Lab 角色綁定信箱，【不確定】長期有效且可收 AWS 通知信；若收不到確認信建議改用其他信箱。

## 遵守事項

- 未刪除／搬移任何檔案；只新增本檔。
- 未寫入任何金鑰；文件僅含 ARN、MessageId、public endpoint（email）。
- 所有 CLI 步驟一次成功（未觸及「同一步驟失敗 3 次即停手」上限）。
- 繁體中文台灣用字。