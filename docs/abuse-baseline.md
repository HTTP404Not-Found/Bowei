# 濫用防護基線（Abuse Protection Baseline）

> 任務：1.48（偵測與自動處理）、1.49（信任分級與檢舉）
> 日期：2026-12-16｜帳號：175827184138｜區域：us-west-2｜Profile：hwyuan（AWS Academy Learner Lab）
> 關聯文件：`docs/runbooks/abuse-handling.md`、`docs/legal/abuse-report-process.md`、`docs/legal/acceptable-use-policy.md`、`STATUS-MATRIX.md`

## 1. 設計總覽（1.48 / 1.49）

### 1.1 偵測層（GuardDuty）

- 每個帳號一條 GuardDuty detector，啟用資料來源：CloudTrail、VPC Flow Logs、DNS Logs、S3 Data Events、EKS Audit Logs、Malware Protection（EBS）、RDS Login Events、Lambda Network Logs。
- 共享池（Kata）租戶的主要訊號來自**網路層**（Flow Logs / DNS Logs）；EC2 Runtime Monitoring 可補充客體層訊號【推定：Kata 客体内能見度有限，待實測】。
- 偵測重點對應租戶濫用情境：加密貨幣挖掘（Trojan/Cryptomining）、對外掃描與 Recon、惡意程式、可疑 DNS（DGA、已知惡意網域）。

### 1.2 告警串接（EventBridge → SNS）

- EventBridge default bus 規則 `hwyuan-guardduty-to-sns`：
  - Event pattern：`{"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"]}`
  - Target：SNS topic `arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts`
- SNS topic 採預設 policy（`Principal: AWS:*` + `AWS:SourceOwner: 175827184138` condition），同帳號的 EventBridge 服務 principal 在授權範圍內，**無需修改 topic policy**。
- 【推定】下游 consumer：abuse-worker（尚未實作，見 §4）訂閱 SNS，依 finding 類型與嚴重等級啟動自動處理（通知 → 封堵 → 停用）。目前無订阅者，告警僅存在於 SNS/EventBridge 層。

### 1.3 DNS 過濾（Route 53 Resolver DNS Firewall）

- 設計：對租戶 DNS 查詢套用 firewall rule group，阻斷已知惡意／釣魚網域，並留存查詢日誌供事件溯源。
- **Learner Lab 限制**：本帳號 IAM 角色無 `route53resolver` 權限（見 §3.3），DNS Firewall 在 Lab 內無法建立或驗證；上線時需於正式帳號或以具權限角色部署。

### 1.4 信任分級（1.49）

- 模型：`TrustLevel`（`new` / `standard` / `trusted`，`hwyuan-portal/backend/app/models.py`），gates 出站網路政策與方案選擇。
- 設計規則【推定】：
  - `new`：新建租戶，套用限制型 Calico GlobalNetworkPolicy（封鎖 TCP 25/465/587 與常見 UDP 放大埠）。
  - `standard`：默认出站政策，無郵件埠以外的額外限制。
  - `trusted`：完整出站；違規累計後可永久下調。
- 分級變更記錄於 `audit_logs`，作為條款處置與申訴依據。

### 1.5 檢舉入口（1.49）

- 後端 API：`POST /v1/abuse/reports`（`hwyuan-portal/backend/app/routers/abuse.py`），寫入 `abuse_reports` 表（status 預設 `open`）。
- 对外流程：`docs/legal/abuse-report-process.md`（草稿）— 檢舉管道含 email `abuse@hwyuan.uk`（placeholder）與入口網站表單（`console.hwyuan.uk/report`，【推定，待實作】）。
- 人工處理流程：`docs/runbooks/abuse-handling.md`（含 GuardDuty 查詢指令、封堵、停用、取證、回滾）。

## 2. 已在前端／後端實作的部分

| 部分 | 位置 | 狀態 |
|---|---|---|
| 檢舉 API `POST /v1/abuse/reports` | `hwyuan-portal/backend/app/routers/abuse.py`（已掛載於 `app/main.py`） | ✅ 已實作（ intake + 寫入 DB） |
| `TrustLevel` 模型（new/standard/trusted） | `hwyuan-portal/backend/app/models.py` | ✅ 已實作 |
| `AbuseReport` 模型（reporter、target_tenant_id、target_app_id、reason、status） | `hwyuan-portal/backend/app/models.py` | ✅ 已實作 |
| 檢舉／申訴流程文件（草稿） | `docs/legal/abuse-report-process.md` | ✅ 草稿 |
| 濫用處理 runbook | `docs/runbooks/abuse-handling.md` | ✅ 已寫（含 `[待實測]` 標記） |
| 前端檢舉表單 | `hwyuan-portal/frontend`（grep `abuse` 無結果） | ❌ 未實作 |
| abuse-worker（自動處理 consumer） | `hwyuan-operators/`（無 abuse-worker 目錄） | ❌ 未實作 |

## 3. 本次在 Learner Lab 實際做到的事（含指令輸出）

### 3.1 GuardDuty detector：✅ 成功建立並启用

```
$ aws guardduty list-detectors
{
    "DetectorIds": []
}

$ aws guardduty create-detector --enable
{
    "DetectorId": "88d13dd62ff72675ee4a503777faf6d6"
}

$ aws guardduty get-detector --detector-id 88d13dd62ff72675ee4a503777faf6d6 --query 'Status'
"ENABLED"
```

Detector 狀態 `ENABLED`，資料來源全部 `ENABLED`：CloudTrail、DNSLogs、FlowLogs、S3Logs、Kubernetes AuditLogs、MalwareProtection(EBS)、RDS Login Events、Lambda Network Logs；`AI_PROTECTION`／`RUNTIME_MONITORING`（EC2/ECS/EKS agent）為 `DISABLED`（Lab 環境無對應资源／授權）。

```
$ aws guardduty list-findings --detector-id 88d13dd62ff72675ee4a503777faf6d6
{
    "FindingIds": []
}
```

（建立後尚無 findings，屬預期。）

### 3.2 EventBridge rule → SNS：✅ 成功建立

```
$ aws events put-rule --name hwyuan-guardduty-to-sns \
    --event-pattern '{"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"]}' \
    --state ENABLED \
    --description "GuardDuty findings forwarded to hwyuan-platform-alerts SNS topic (abuse baseline 1.48)"
{
    "RuleArn": "arn:aws:events:us-west-2:175827184138:rule/hwyuan-guardduty-to-sns"
}

$ aws events put-targets --rule hwyuan-guardduty-to-sns \
    --targets "Id=guardduty-sns,Arn=arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts"
{
    "FailedEntryCount": 0,
    "FailedEntries": []
}

$ aws events describe-rule --name hwyuan-guardduty-to-sns
{
    "Name": "hwyuan-guardduty-to-sns",
    "State": "ENABLED",
    "EventPattern": "{\"source\":[\"aws.guardduty\"],\"detail-type\":[\"GuardDuty Finding\"]}",
    ...
}

$ aws events list-targets-by-rule --rule hwyuan-guardduty-to-sns
{
    "Targets": [
        {
            "Id": "guardduty-sns",
            "Arn": "arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts"
        }
    ]
}
```

SNS topic policy 確認（預設 policy 已含同帳號服務 principal 授權，無需變更）：

```
$ aws sns get-topic-attributes --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts --query 'Attributes.Policy'
{"Version":"2008-10-17",...,"Principal":{"AWS":"*"},...,"Condition":{"StringEquals":{"AWS:SourceOwner":"175827184138"}}}
```

### 3.3 Route 53 Resolver DNS Firewall：❌ 被拒（权限不足）

```
$ aws route53resolver list-firewall-rule-groups

An error occurred (AccessDeniedException) when calling the ListFirewallRuleGroups operation:
User: arn:aws:sts::175827184138:assumed-role/voclabs/user3871534=112021004@live.asia.edu.tw
is not authorized to perform: route53resolver:ListFirewallRuleGroups on resource:
arn:aws:route53resolver:us-west-2:175827184138:firewall-rule-group/
because no identity-based policy allows the route53resolver:ListFirewallRuleGroups action
```

結論：Learner Lab 角色無 `route53resolver` 任何動作權限，DNS Firewall 無法在 Lab 內建立／驗證。設計保留於 §1.3，待正式帳號部署。

### 3.4 未做端到端投递驗證的原因

SNS topic 目前**無任何订阅者**（`aws sns list-subscriptions-by-topic` 回傳空），且投递失敗不會反映在 `put-targets`／`describe-rule` 結果中；建立订阅（email/lambda/SQS）涉及对外發送或新增資源設定，列為未解決事項（見 §5）。 rule 與 target 的設定層級驗證（FailedEntryCount=0、State=ENABLED）已完成。

## 4. 未做到的部分（1.48 缺口）

1. **abuse-worker 自動處理**：`hwyuan-operators/` 尚無 abuse-worker；SNS 订阅、finding → 租戶定位 → 自動封堵／停用流程未實作。
2. **DNS Firewall**：Lab 權限不足（§3.3），未建立 rule group／ domain list。
3. **GuardDuty Runtime Monitoring（EC2 agent）**：detector 中為 `DISABLED`，未在 Lab 節點部署 agent。
4. **前端檢舉表單**：`console.hwyuan.uk/report` 未實作（目前僅 email 管道＋後端 API）。
5. **信任分級自動升降規則**：模型與欄位存在，但「違規累計 → 自動下調 trust_level」的 worker 邏輯未實作。
6. **告警订阅者**：SNS topic 無订阅者，告警無实际通知出口。

## 5. 未解決事項（需使用者確認）

- 是否為 SNS topic 建立订阅（email／Lambda／SQS）以完成端到端告警驗證？涉及对外發送與資源新增，未執行。
- DNS Firewall 需正式帳號或具 `route53resolver` 權限的角色；Learner Lab 內無法推进。
- `docs/legal/abuse-report-process.md` 為草稿（聯絡信箱 placeholder），正式啟用前需確認。
- STATUS-MATRIX.md 中 1.48 仍標「未開始」：本次完成的是「偵測與告警串接基線」（GuardDuty＋EventBridge→SNS 已上線），自動處理部分仍未做；矩陣更新留待主 agent 決定。

---

## 6. 後續更新（2026-12-16 下午／晚，WORKPKG-ID／JN／JJ 補齊 — WORKPKG-MY 對照追記）

> §4 第 1、6 項已過時：abuse-worker 已實作並實測；告警訂閱者已補。本節為只增不刪之追記。

1. **告警訂閱者已補（WORKPKG-ID，17:00）**：兩顆 topic 各新增一筆 **SQS 訂閱（已確認，非 PendingConfirmation）**——`hwyuan-abuse-alerts`→`hwyuan-abuse-alerts-queue`、`hwyuan-platform-alerts`→`hwyuan-platform-alerts-queue`；兩佇列皆設 queue policy（`aws:SourceArn` 條件，僅允許對應 topic 投递）。原 email 訂閱仍 PendingConfirmation（需人工點確認連結，CLI 無法代確認）。
2. **端到端投递已實測（WORKPKG-ID）**：GuardDuty finding 形態訊息 `sns publish`→topic→SQS `receive-message` **實際收到完整 payload ×3**（abuse×2、platform×1；MessageId 見 ID §結論 2）。注意：queue policy 未設前投递不會進佇列（常見坑，已記錄）。
3. **自動處理已實測（WORKPKG-ID／JN）**：abuse-worker 50 tests passed；將 SQS 實際收到的兩封 SNS envelope 喂入 `AbuseWorker.process_sns_message`——無平台標籤→NOTIFY（人工分流）、有租戶標籤→處置階梯執行；JN 完成檢舉 API→信任狀態機→worker→SNS 全線實測（test 資料、scratch DB，未改 repo 原始碼）。
4. **偵測鏈路 live 證據（WORKPKG-ID／JJ）**：detector 內有 3 筆真實 finding（含 1 筆 sev 8.0 `UnauthorizedAccess:IAMUser/InstanceCredentialExfiltration.OutsideAWS`）；abuse 分流規則 `hwyuan-guardduty-abuse-to-sns` ENABLED（severity≥4＋10 前綴白名單；`test-event-pattern` 分流實測符合設計）。真實 finding 才会走完整链路（CLI 偽造 source 被拒＝正確行為）。
5. **殘存缺口（1.48 維持「部分」之理由）**：DNS Firewall（Lab `route53resolver` 權限被拒）、GuardDuty Runtime Monitoring agent（Lab 未部署）、email 訂閱人工確認、abuse-worker 常駐 consumer 未部署。

## 更新（2026-12-16 晚，WORKPKG-OC 對照回填：§1.2 狀態更正）

§1.2（L21）「abuse-worker 尚未實作……目前無訂閱者」之敘述已過時（本註記不改原文，與既有 §4 追記一致）：告警訂閱者已補（WORKPKG-ID：兩 topic 各一筆 SQS 訂閱已確認＋queue policy；端到端投递實收完整 payload ×3）；abuse-worker 已實作並實測（JN：50 tests passed＋全線實測）。殘存缺口見 §6 第 5 項（DNS Firewall 權限被拒、Runtime Monitoring 未部署、email 訂閱待人工確認、常駐 consumer 未部署）。任務 1.48 维持「部分」。
