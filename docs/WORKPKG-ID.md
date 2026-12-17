# WORKPKG-ID — 1.48 偵測與自動處理：缺口逐項補＋端到端實測

日期：2026-12-16｜狀態：告警訂閱者＋端到端投递＋自動處理流程已實測補齊；DNS Firewall、Runtime Monitoring 維持 Lab 限制（見「未解決事項」）
範圍：AWS 寫入＝SNS 訂閱 ×2（SQS）、SQS 佇列 ×2（含 queue policy）、測試 publish ×5、GuardDuty 讀取與 `test-event-pattern`／`update-findings` 嘗試；檔案變更僅新增本檔。未刪除或搬移任何檔案。
環境：`AWS_PROFILE=hwyuan`、`us-west-2`、account `175827184138`（Learner Lab assumed-role）、CLI aws-cli/1.46.1。

## 結論

1. **告警訂閱者缺口已補（矩阵 1.48 列「告警訂閱者」）**：兩顆 topic 各新增一筆 **SQS 訂閱（已確認，非 PendingConfirmation）**：
   - `hwyuan-abuse-alerts` → `hwyuan-abuse-alerts-queue`（SubscriptionArn `…:e8c8214b-7724-4db6-8d22-98d054b7f2f9`）
   - `hwyuan-platform-alerts` → `hwyuan-platform-alerts-queue`（SubscriptionArn `…:cf526430-0f21-455f-92fe-641f30922a08`）
   - 兩佇列皆設 queue policy，僅允許對應 topic（`aws:SourceArn` 條件）投递 `sqs:SendMessage`。原 email 訂閱（`112021004@live.asia.edu.tw`）仍為 `PendingConfirmation`（WORKPKG-CI 遗留，需人工點確認連結，CLI 無法代確認）。
2. **端到端投递已實測（矩阵「端到端投递未驗證」缺口）**：以 GuardDuty finding 形態的訊息 `sns publish` → topic → SQS `receive-message` **實際收到完整 payload**（abuse topic 兩則：probe 4 `MessageId 14293edd-d148-568a-989f-5d4182f6cec5`、probe 5 `b72fd5d8-2e67-598c-94b9-b6447a47cb53`；platform topic 一則：`604d496d-9ce6-50df-b6e9-2af1c8ad1d1c`）。注意：queue policy 未設定前投递不會進佇列（probe 2／3 因此落空），這是 SNS→SQS 的常見坑，已在本文記錄。
3. **GuardDuty→EventBridge 段以「分段驗證」補齊**：
   - 兩條 rule 均 `ENABLED`、target 正確（`hwyuan-guardduty-to-sns`→platform catch-all；`hwyuan-guardduty-abuse-to-sns`→abuse，pattern＝severity≥4＋10 前綴白名單，WORKPKG-HC 建）。
   - `test-event-pattern` 用 HC 同份 pattern／event 檔重跑：abuse rule 對 `CryptoCurrency:EC2/BitcoinTool.B!DNS` sev 8.0 → `true`；sev 2.0 → `false`；`Policy:S3/BucketPublicAccessGranted` → `false`；platform rule catch-all → `true`。全部符合分流設計。
   - `put-events` 偽造 `source=aws.guardduty` 仍被拒（`NotAuthorizedForSourceException`，HC 證據沿用）——**真實 finding 才会走完整链路**，無法以 CLI Injector 補上最後一哩。
4. **Lab 内已有真實 GuardDuty findings（偵測層 live 證明）**：detector `88d13dd62ff72675ee4a503777faf6d6` 内有 3 筆真實 finding（2026-12-16 08:10–08:12 UTC）：
   - `UnauthorizedAccess:IAMUser/InstanceCredentialExfiltration.OutsideAWS`（sev 8.0，外部 IP 140.245.120.154 使用 LabRole credential，無資源標籤）→ 符合 abuse pattern，但建立時間早於本包 SQS 訂閱（08:49 UTC），SNS 不回放，故未投递。
   - `Recon:EC2/PortProbeUnprotectedPort` ×2（sev 2.0，`hwyuan-worker-2`／`hwyuan-worker-3`）→ 只進 platform catch-all。
   - 此後新产生的 finding 即會经完整链路投递到 SQS 佇列（訂閱已確認）。
5. **自動處理流程已用「真實投递的訊息」實測（矩阵「自動處理」缺口）**：abuse-worker（`hwyuan-operators/abuse-worker/`）**50 tests passed**（本包重跑）。另將 SQS 實際收到的兩封 SNS envelope 喂入 `AbuseWorker.process_sns_message`（hook 以 log 記錄）：
   - 無平台標籤 finding → `NOTIFY`（人工分流，符合設計）
   - 有標籤（`hwyuan.tenant-id=tenant-demo`）＋ sev 8.0 crypto → `DISABLE_APP`
   - 同 tenant 累犯（第 2、3 次）→ `DISABLE_TENANT`，且信任分級 audit log 記錄违规降級
   - 即「解析→定位租戶→分類→處置 hook→信任下調」全鏈路在真實投递資料上跑通。
6. **DNS Firewall：維持不可行**。本包重試 `route53resolver list-firewall-rule-groups` 仍 `AccessDeniedException`（Lab 角色無任何 route53resolver 權限）。設計保留於 `docs/abuse-baseline.md` §1.3，待正式帳號。
7. **Runtime Monitoring agent：維持未啟用，但前提已查證**。detector `RUNTIME_MONITORING`／`EKS_RUNTIME_MONITORING` 為 `DISABLED`；账号内有 5 台 running 的 hwyuan EC2（worker×4＋control×1），且 **SSM agent 已上線**（`ssm describe-instance-information`：至少 `i-09ea8faaf36422b4e` PingStatus `Online`、agent 3.3.4793.0）——EC2 agent management 的 SSM 前提部分成立。启用属 GuardDuty 寫入（本包範圍限 EventBridge/SNS），且 CLI 1.46.1 **無 `guardduty update-findings` 指令**（3 次尝试均 usage error，依「失敗 3 次停手」規則弃掉 archive→activate 触发事件的想法），故未動 detector 設定。啟用步骤見「未解決事項」。

## 證據（CLI 實測輸出）

### 1) 既有建設盘点（唯讀）

```
$ aws guardduty list-detectors --region us-west-2
{ "DetectorIds": ["88d13dd62ff72675ee4a503777faf6d6"] }   # Status=ENABLED，8 個資料來源 ENABLED

$ aws events list-rules --region us-west-2
# hwyuan-guardduty-abuse-to-sns、hwyuan-guardduty-to-sns（均 ENABLED）

$ aws events list-targets-by-rule --rule hwyuan-guardduty-to-sns --region us-west-2
{ "Targets": [ { "Id": "guardduty-sns",
                 "Arn": "arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts" } ] }

$ aws events list-targets-by-rule --rule hwyuan-guardduty-abuse-to-sns --region us-west-2
{ "Targets": [ { "Id": "guardduty-abuse-sns",
                 "Arn": "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts" } ] }
```

abuse rule pattern（`describe-rule` 逐字）：`source=aws.guardduty`＋`detail-type=GuardDuty Finding`＋`detail.severity numeric >= 4`＋`detail.type` 10 前綴（`CryptoCurrency:`、`Trojan:`、`Backdoor:`、`Recon:`、`PenTest:`、`Exfiltration:`、`Impact:`、`UnauthorizedAccess:`、`ResourceConsumption:`、`AttackSequence:`）。

### 2) 真實 findings（`get-findings`，2026-12-16 08:10–08:12 UTC）

```
Id: 42d13ef363c28657a218e83486e35402
Type: UnauthorizedAccess:IAMUser/InstanceCredentialExfiltration.OutsideAWS
Severity: 8.0  Tags: {}
Desc: Credentials created exclusively for an EC2 instance using instance role LabRole
      have been used from external IP address 140.245.120.154.

Id: 9ad13ef443c2c6a5c533814eeae657cc / acd13ef4409d16d69d23c0aee3b3ffb1
Type: Recon:EC2/PortProbeUnprotectedPort  Severity: 2.0
Tags: hwyuan-worker-2 / hwyuan-worker-3（project=hwyuan）
```

### 3) `test-event-pattern`（HC 同份檔案，本包重跑）

```
$ aws events test-event-pattern --event-pattern file://hc-abuse-pattern.json --event file://fx-abuse-event.json
{ "Result": true }    # CryptoCurrency:EC2/BitcoinTool.B!DNS, severity 8.0
$ … --event file://fx-abuse-lowsev-event.json
{ "Result": false }   # severity 2.0 < 4
$ … --event file://fx-platform-event.json
{ "Result": false }   # Policy:S3/… 只進平台規則
$ aws events test-event-pattern --event-pattern '{"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"]}' --event file://fx-abuse-event.json
{ "Result": true }    # 平台 catch-all 收全量
```

注：本包自建的最小 event 檔在 CLI 1.46.1 下 repeatedly 回 `ValidationException: Parameter Event is not valid`（含 id/time/detailType 等各種變體，>3 次），改用 HC 已验证过的档案後全部正常——屬 CLI／事件格式相容性问题，不影響结论。

### 4) SQS 訂閱＋queue policy（本包新增資源）

```
$ aws sqs create-queue --queue-name hwyuan-abuse-alerts-queue --region us-west-2
{ "QueueUrl": "https://us-west-2.queue.amazonaws.com/175827184138/hwyuan-abuse-alerts-queue" }
（hwyuan-platform-alerts-queue 同法建立）

$ aws sns subscribe --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts \
    --protocol sqs --notification-endpoint arn:aws:sqs:us-west-2:175827184138:hwyuan-abuse-alerts-queue
{ "SubscriptionArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts:e8c8214b-7724-4db6-8d22-98d054b7f2f9" }   # 立即確認，非 pending

# queue policy（两佇列同款，僅對應 topic 可投递）：
{ "Version": "2012-10-17", "Statement": [ {
    "Sid": "Allow-SNS-SendMessage", "Effect": "Allow",
    "Principal": { "Service": "sns.amazonaws.com" },
    "Action": "sqs:SendMessage",
    "Resource": "arn:aws:sqs:us-west-2:175827184138:hwyuan-abuse-alerts-queue",
    "Condition": { "ArnEquals": { "aws:SourceArn": "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts" } } } ] }
```

**坑（实測踩到）**：佇列無 policy 時 SNS publish 成功（回 MessageId）但**不投递**（probe 2／3 落空、`ApproximateNumberOfMessages=0`）；set-queue-attributes 補上 policy 後 immediately 投递成功。另：`set-queue-attributes --attributes file://…json` 會被 CLI 展開成 list 而报型別错，须包一層 `{"Policy": "<json string>"}`。

### 5) 端到端投递（publish → SQS receive）

```
$ aws sns publish --topic-arn …:hwyuan-abuse-alerts --subject "[TEST] WORKPKG-ID probe 4" \
    --message '{"id":"gd-finding-4","source":"aws.guardduty","detail-type":"GuardDuty Finding",
      "detail":{"type":"CryptoCurrency:EC2/BitcoinTool.B!DNS","severity":8.0,
      "resource":{"instanceDetails":{"instanceId":"i-0test","tags":{"tenant":"t-demo","app":"a-demo"}}}}}'
{ "MessageId": "14293edd-d148-568a-989f-5d4182f6cec5" }

$ aws sqs receive-message --queue-url …/hwyuan-abuse-alerts-queue --max-number-of-messages 1 --wait-time-seconds 20
received: 1
Subject: [TEST] WORKPKG-ID probe 4
Message: {"id":"gd-finding-4","source":"aws.guardduty",…}   # payload 完整无损
```

probe 5（带 `hwyuan.tenant-id`／`hwyuan.app-id` 平台標籤、`MessageId b72fd5d8-…`）與 platform probe（`MessageId 604d496d-…`）同样收到。验证後已將測試訊息自兩佇列 delete 干净（`ApproximateNumberOfMessages` 皆 0）。

### 6) abuse-worker 測試＋真實訊息自動處理模擬

```
$ cd hwyuan-operators/abuse-worker && python3 -m pytest tests/ -q
50 passed in 0.09s
```

```python
# 输入＝SQS 实际收到的 SNS envelope（probe4 无标签、probe5 有标签）
w = AbuseWorker(notify=…, block=…, disable_app=…, disable_tenant=…)  # hooks 记录到 log
w.process_sns_message(probe4)  # → action=notify   reason=finding 無租戶標記，需人工定位
w.process_sns_message(probe5)  # → action=disable_app  target=tenant-demo/app-demo-1（sev 8.0 crypto）
w.process_sns_message(probe5)  # → action=disable_tenant（累犯 1 次）
w.process_sns_message(probe5)  # → action=disable_tenant（累犯 2 次）＋trust audit：违规累計降為 new
```

hook 调用轨迹：`NOTIFY` ×1、`DISABLE_APP` ×1、`DISABLE_TENANT` ×2——與 `docs/runbooks/abuse-handling.md` 處置階梯（通知→封堵→停用 app→停用 tenant＋信任下調）一致。

### 7) DNS Firewall 重試（仍被拒）

```
$ aws route53resolver list-firewall-rule-groups --region us-west-2
An error occurred (AccessDeniedException): … assumed-role/voclabs/user3871534=… is not
authorized to perform: route53resolver:ListFirewallRuleGroups …
```

### 8) Runtime Monitoring 前提查證

```
$ aws guardduty get-detector --detector-id 88d13dd6… --query 'Features'
# RUNTIME_MONITORING: DISABLED（EC2_AGENT_MANAGEMENT／ECS_FARGATE_AGENT_MANAGEMENT／EKS_ADDON_MANAGEMENT 均 DISABLED）
# EKS_RUNTIME_MONITORING: DISABLED；AI_PROTECTION／AI_ANALYST: DISABLED

$ aws ec2 describe-instances --region us-west-2   # 5 台 running：hwyuan-control、worker-1/2/3、worker-kvm

$ aws ssm describe-instance-information --region us-west-2
# i-09ea8faaf36422b4e: PingStatus=Online, AgentVersion=3.3.4793.0（SSM 前提部分成立）
```

`aws guardduty update-findings`：CLI 1.46.1 無此指令（3 次尝试均 usage error，依規則停手），无法用 archive→activate 触发新 EventBridge 事件来做真实链路 live 观测。

## 缺口逐项状态（对照 STATUS-MATRIX.md 1.48 列）

| 缺口 | 状态 | 说明 |
|---|---|---|
| 告警訂閱者 | ✅ 已補 | 两 topic 各一筆已確認 SQS 訂閱＋queue policy；email 訂閱仍 PendingConfirmation（需人工） |
| 端到端投递未驗證 | ✅ 已驗證（SNS 段） | publish→topic→SQS 收到完整 payload ×3；GuardDuty→EventBridge 段以 rule＋pattern 比對＋真實 findings 存在補证 |
| 自動處理流程 | ✅ 已實測 | 50 tests passed＋真實投递 envelope 跑通 NOTIFY／DISABLE_APP／DISABLE_TENANT＋信任下調 |
| DNS Firewall | ❌ Lab 不可行 | route53resolver 權限被拒（重試仍同）；待正式帳號 |
| Runtime Monitoring agent | ❌ 未啟用（前提已查證） | SSM agent 上線中；启用属 GuardDuty 寫入、超出本包范围；步骤見下 |

## 未解決事項

1. **email 訂閱確認**：`hwyuan-platform-alerts`／`hwyuan-abuse-alerts` 的 email 訂閱（`112021004@live.asia.edu.tw`）需使用者点 AWS 确认链接（WORKPKG-CI 遗留）。SQS 订阅不依赖此确认，告警链路已可用。
2. **真實 finding 的 live 端到端观测**：现有 3 筆真實 findings 建立於訂閱之前（SNS 不回放）。其後任何新 finding（如再发生 port probe 或 credential exfiltration）即会投递到两佇列；监控指令：
   `aws sqs receive-message --queue-url https://us-west-2.queue.amazonaws.com/175827184138/hwyuan-abuse-alerts-queue --wait-time-seconds 20`
   （abuse-worker 部署时可直接以该佇列为 consumer 入口，`SnsConsumer` 已有 poll 逻辑。）
3. **Runtime Monitoring 启用步骤**（需 GuardDuty 寫入权限＋使用者同意）：
   - `aws guardduty update-detector --detector-id 88d13dd62ff72675ee4a503777faf6d6 --features '[{"Name":"RUNTIME_MONITORING","Status":"ENABLED","AdditionalConfiguration":[{"Name":"EC2_AGENT_MANAGEMENT","Status":"ENABLED"}]}]'`
   - 前提：目标 EC2 有 SSM agent（已部分成立）＋实例角色允许 SSM；Kata 共享池 guest 内 visibility 仍有限（`docs/runbooks/abuse-handling.md` 已载）。
4. **DNS Firewall**：需正式帳號或具 `route53resolver` 权限的角色；设计见 `docs/abuse-baseline.md` §1.3。
5. **CLI 1.46.1 缺 `guardduty update-findings`**：若需 archive/activate finding（runbook 处置步骤），须升级 CLI 或以 boto3 `guardduty.update_findings` 执行。
6. **STATUS-MATRIX.md 1.48 列更新**：本包不改矩阵（沿用惯例留主 agent 决定）；建议备注追加「【WORKPKG-ID】SQS 订阅×2 已确认＋端到端投递实测＋自动处理以真实 envelope 跑通（50 passed）；真实 findings ×3 已在 detector」。
7. **Terraform 对齐**：WORKPKG-HC 的 `module.eventbridge_guardduty_abuse` 尚未 apply（需先 import CLI 建的 rule/topic）；本包新增的 SQS 订阅／佇列／policy 亦无 Terraform 对应（`modules/sns` 若要纳入，需补 queue 资源与订阅，apply 前一并 import）。
