# modules/sns — 0.19a 告警主題（含訂閱／送達驗證設計段）

> 本模組为單主題骨架；0.19a 需實例化两次：`platform-alerts` 與 `abuse-alerts`
> （例：根模組以 `module "sns_platform" { source = "../modules/sns"; name = "platform-alerts" }`、
> `module "sns_abuse" { ... name = "abuse-alerts" }`）。

## DoD 對照（tasks.md 0.19a）

| DoD 要求 | 設計 | 狀態 |
|---|---|---|
| 两个主题 platform-alerts／abuse-alerts | 以 `name` 變數實例化两次 | ✅（設計） |
| Email 訂閱確認 | 見下「訂閱確認流程」 | ✅（設計） |
| 測試訊息送達 | 見下「送達驗證」 | ✅（設計） |

## 訂閱確認流程（email）

1. `aws_sns_topic_subscription.email`（protocol = `email`）建立後狀態為
   `PendingConfirmation`；订阅者收到 AWS 通知信，须点击确认链接。
2. Terraform **无法自动确认**订阅（AWS 限制）；确认前 `aws sns publish` 不会投递到该 endpoint。
3. 验证指令（确认前后各跑一次）：
   - `aws sns list-subscriptions-by-topic --topic-arn <arn> --query 'Subscriptions[].{Endpoint:Endpoint,Arn:SubscriptionArn}'`
   - 确认成功后 SubscriptionArn 非 `pending-subscription-confirmation` 字样。
4. 建议将订阅邮箱清单放在部署 runbook（不入代码库），并与 0.19b 告警路由文件一起维护。

## 送達驗證（測試訊息）

1. 订阅确认后发送测试讯息：
   `aws sns publish --topic-arn <arn> --subject "[test] hwyuan alert pipeline" --message "0.19a delivery check"`
2. 验证点：
   - 订阅邮箱收到测试信（人工确认，记录时间与讯息内容）。
   - CloudWatch：`AWS/SNS` 指标 `NumberOfNotificationsFailed`、`DeliverySuccess`/`DeliveryFail`
     （以 topic 或 subscription 维度）应为 0 失败；首次订阅后 24h 内观察。
   - 【不確定】SNS delivery status logging（Firehose/CloudWatch Logs）需额外开通，本包不纳入。
3. 两个主题都要各跑一次测试；`abuse-alerts` 建议另加一条假 abuse 事件格式（例：
   `{"event":"rate_limit_exceeded","tenant":"example"}`）确认下游 consumer 解析正常（若 0.19b 已接 Lambda）。

## 已知限制

- 本模組未含 topic policy／KMS 加密／Lambda 訂閱；0.19b（告警路由）接手時再擴充。
- `email_subscriptions` 預設空＝不建訂閱（避免误发确认信）；正式環境由 runbook 带入。