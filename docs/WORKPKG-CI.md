# WORKPKG-CI — 0.19a SNS 訂閱＋測試訊息送達驗證

日期：2026-12-16｜狀態：訂閱已建立（PendingConfirmation）、測試訊息已 publish 成功；**送達尚待人工確認**（email 訂閱無法由 CLI 確認，見「未解決事項」）

範圍：只新增本檔；AWS 寫入僅限 SNS topic `hwyuan-platform-alerts` 的一筆 email 訂閱＋一則測試 publish。
環境：`AWS_PROFILE=hwyuan`、`us-west-2`、account `175827184138`（Learner Lab assumed-role）。

## 結論

1. **Topic 存在且告警鏈路已接通**：`hwyuan-platform-alerts` 為本帳號 us-west-2 唯一 SNS topic；EventBridge rule `hwyuan-guardduty-to-sns`（ENABLED，pattern＝`aws.guardduty` / `GuardDuty Finding`）的 target 正是此 topic。
2. **原本零訂閱**：`list-subscriptions-by-topic` 回傳空陣列——即 GuardDuty 告警此前無任何投递出口。
3. **已建立一筆 email 訂閱**：`112021004@live.asia.edu.tw`（使用者本人信箱、可實際收信驗證；`admin@hwyuan.uk` 在 repo 文件中皆為 placeholder、無法確認信箱存在，故不采用）。Subscribe 回傳 `pending confirmation`，`list-subscriptions-by-topic` 確認狀態為 `PendingConfirmation`——符合 AWS 限制（Terraform／CLI 都無法自動確認 email 訂閱，見 `hwyuan-infra/terraform/modules/sns/README.md` 訂閱確認流程段）。
4. **測試訊息 publish 成功**：`aws sns publish` 回傳 MessageId `2ed44479-2a29-5eec-be77-27e51d4441fc`。注意：訂閱確認前 publish 不會投递到該 endpoint（modules/sns/README.md 第 19 行已載明此行為），故此測試驗證的是「topic 接受 publish」路徑；「email 收信」路徑需待訂閱確認後再驗。
5. **`abuse-alerts` topic 尚不存在**：`list-topics` 只有 `platform-alerts` 一顆；0.19a 設計要求實例化兩顆（modules/sns/README.md），本包範圍僅 platform-alerts，abuse-alerts 留待後續工作包。

## 證據（CLI 實測輸出）

### 1) list-topics

```
$ aws sns list-topics --profile hwyuan --region us-west-2 --output json
{
    "Topics": [
        {
            "TopicArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts"
        }
    ]
}
```

### 2) 訂閱前 list-subscriptions-by-topic（空）

```
$ aws sns list-subscriptions-by-topic \
    --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts \
    --profile hwyuan --region us-west-2 --output json
{
    "Subscriptions": []
}
```

### 3) EventBridge rule → SNS target（既有建設，本包只讀）

```
$ aws events list-rules --profile hwyuan --region us-west-2 --output json
# Rules 內含：
#   Name: hwyuan-guardduty-to-sns, State: ENABLED
#   EventPattern: {"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"]}
#   Description: GuardDuty findings forwarded to hwyuan-platform-alerts SNS topic (abuse baseline 1.48)

$ aws events list-targets-by-rule --rule hwyuan-guardduty-to-sns --profile hwyuan --region us-west-2 --output json
{
    "Targets": [
        {
            "Id": "guardduty-sns",
            "Arn": "arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts"
        }
    ]
}
```

### 4) 建立 email 訂閱＋確認狀態

```
$ aws sns subscribe --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts \
    --protocol email --notification-endpoint 112021004@live.asia.edu.tw \
    --profile hwyuan --region us-west-2 --output json
{
    "SubscriptionArn": "pending confirmation"
}

$ aws sns list-subscriptions-by-topic \
    --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts \
    --profile hwyuan --region us-west-2 --output json
{
    "Subscriptions": [
        {
            "SubscriptionArn": "PendingConfirmation",
            "Owner": "175827184138",
            "Protocol": "email",
            "Endpoint": "112021004@live.asia.edu.tw",
            "TopicArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts"
        }
    ]
}
```

### 5) 測試訊息 publish

```
$ aws sns publish \
    --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts \
    --subject "[TEST] WORKPKG-CI SNS delivery verification" \
    --message "TEST from WORKPKG-CI at <UTC timestamp>. Verifying SNS topic hwyuan-platform-alerts delivery path (GuardDuty->EventBridge->SNS). This is a test message; no action needed." \
    --profile hwyuan --region us-west-2 --output json
{
    "MessageId": "2ed44479-2a29-5eec-be77-27e51d4441fc"
}
```

### 6) CloudWatch SNS 指標（驗證時點為空）

```
$ aws cloudwatch get-metric-statistics --namespace AWS/SNS \
    --metric-name NumberOfNotificationsFailed --start-time 2026-12-16T00:00:00Z \
    --end-time 2026-12-17T00:00:00Z --period 3600 --statistics Sum \
    --profile hwyuan --region us-west-2 --output json
{"Label": "NumberOfNotificationsFailed", "Datapoints": []}
# NumberOfNotificationsPublished／PublishSize 同區間亦為空 Datapoints
```

解讀：AWS/SNS 指標最多延遲約 20 分鐘出現，且訂閱確認前無投递事件可計；「Datapoints 空」不等於失敗，但也無法由此證明投递成功。

## 未解決事項

1. **【待人工】訂閱確認**：`112021004@live.asia.edu.tw` 收件匣應有一封 AWS SNS 確認信（主旨类似 "AWS Notification - Subscription Confirmation"），需使用者點擊確認連結。確認前任何 publish（含上面的測試信）不會投递到該信箱——這是 AWS 設計行為，非故障。確認後重跑 `list-subscriptions-by-topic`，`SubscriptionArn` 應由 `PendingConfirmation` 變為完整 ARN。
2. **【待人工】確認後補跑送達驗證**：再 publish 一則測試信，確認信箱收到；並隔 20 分鐘以上查 CloudWatch `AWS/SNS` 的 `NumberOfNotificationsFailed`（應無資料或 0）與 `DeliverySuccess`。此為 0.19a DoD「測試訊息送達」的最後一步。
3. **【未建】`abuse-alerts` topic**：0.19a 要求兩顆主題，目前只有 `platform-alerts`；建立與訂閱驗證留待後續工作包（本包範圍外）。
4. **【不確定】Learner Lab 信箱可收信性**：`112021004@live.asia.edu.tw` 為 Learner Lab 角色綁定信箱，【不確定】該信箱長期有效且可收 AWS 通知信；若收不到確認信，建議改用其他可收信信箱重新訂閱（舊訂閱可留待過期或由 owner 删除）。
5. **【不確定】SNS delivery status logging**：需另外開啟（Firehose／CloudWatch Logs destination），`modules/sns/README.md` 已標本包不納入；若需完整投递審計，另開工作包處理。

## 遵守事項

- 未刪除／搬移任何檔案；只新增本檔。
- 未寫入任何金鑰；文件僅含 ARN、MessageId、public endpoint（email）。
- 同一步驟失敗未達 3 次（所有 CLI 均一次成功）。