# hwyuan Cloud 每租戶成本保護

> **【草稿】** 版本 v0.1-draft｜2026-12-16｜狀態：草稿；所有門檻與流量配額為【推定】，待成本模型（3.10）與實測後定案。
> 依據：`tasks.md` 2.26 DoD（出網流量與連接埠數上限；單一租戶費用異常時暫停並通知；AWS Budgets 依方案分類告警）；architecture.md 資料流 E（計量與計費）、I（濫用防護）、`docs/ops/plans-and-quotas.md`。

## 1. 風險與目標

單一租戶失控（挖礦、出網流量爆量、大量連接埠、UDP 放大、下載鏡像）可能造成：NAT Gateway／資料傳輸費暴增、AWS 帳號被列黑名單或遭處置（R3）、其他租戶受影響。目標：**任何單一租戶的異常成本在數分鐘至數小時內被限制、偵測、暫停並通知**。

## 2. 控制層次

| 層次 | 控制 | 實作 | 狀態 |
|---|---|---|---|
| 方案硬上限 | 對外埠數、Pods、CPU／記憶體、儲存 | ResourceQuota（`services.nodeports`） | 已設計 |
| 流量硬上限 | Pod 出網頻寬 | NetworkPolicy／CNI bandwidth annotation（`kubernetes.io/egress-bandwidth`）【待實測 canal 支援】 | 待實測 |
| 流量配額（軟上限） | 每月出網 GB／租戶 | billing-worker／OpenCost hourly 累計 → 超額通知／停用 | 待實作 |
| 映像大小 | 壓縮後大小上限 | 准入政策（見 `plans-and-quotas.md`） | 待實作 |
| 計費保護 | 餘額不足 → 寬限期 → 縮 0 | billing-worker 每 5 分鐘預估、每小時對帳 | 架構既定 |
| 異常偵測 | 單租戶日／時費用異常 | OpenCost + 門檻規則 → SNS `abuse-alerts`／`platform-alerts` | 待實作 |
| 雲端預算 | 依方案分類告警 | AWS Budgets（cost allocation tags）＋Cost Anomaly Detection | 待實作 |

## 3. 每方案出網流量與埠數上限（【推定】）

| 方案 | 月出網流量 | 對外埠上限 | Pod 出網頻寬（暫定） |
|---|---|---|---|
| `shared-mini` | 5 GB | 0 | 5 Mbps |
| `shared-std` | 100 GB | 5 | 20 Mbps |
| `shared-pro` | 500 GB | 20 | 50 Mbps |
| `ded-linux` | 1 TB | 50 | 100 Mbps |
| `ded-gpu` | 1 TB | 20 | 100 Mbps |
| `ded-win2022` | 1 TB | 20 | 100 Mbps |

- 埠數上限已由 `services.nodeports` 強制；`tcp-gateway` 於建立 listener 前再檢查一次。
- 出網流量「軟上限」由 OpenCost 每小時網路成本資料換算；精確歸戶方式（共享池分攤）**不確定**，待 OpenCost 實測。
- 超額：達 80% 通知、100% 限制新部署、110% 暫停租戶（【推定】）。

## 4. 單租戶費用異常處理

1. **偵測**（示意規則，門檻待成本模型）：
   - 單租戶單日估算費用 > 方案月費之 30%【推定】，或
   - 單租戶單小時費用 > 前 7 日同時段平均 3 倍，或
   - OpenCost 網路成本單小時突增 > US$5【推定】。
2. **確認**：查 OpenCost allocation（namespace 標籤 `platform.hwyuan.uk/tenant`）、Flow Logs、GuardDuty；區分正常成長與濫用。
3. **處置**：`billing-worker`／`abuse-worker` 將租戶狀態設為 `suspended`（見 `runbooks/tenant-suspension.md`），並：
   - SNS 通知營運者（`abuse-alerts`）；
   - email 通知租戶（`support@hwyuan.uk` 為寄件者 placeholder），附原因與申訴管道。
4. **恢復**：租戶於 console 確認／加值／提出申訴後由營運者核准（非自動恢復）。
5. **事後**：記錄事件與成本，調整門檻。

## 5. AWS Budgets 依方案分類告警

前提：資源需帶 cost allocation tags（`platform.hwyuan.uk/tenant`、`platform.hwyuan.uk/plan`、`platform.hwyuan.uk/tier`，見第 6 節）。**共享池資源分攤方式（同一 NAT Gateway、節點）尚待實作**。

- 每個方案一個月度 Budget（實際 tag filter 語法依 AWS 文件；此處為示意）：
  ```json
  {
    "BudgetName": "hwyuan-plan-shared-std",
    "BudgetLimit": {"Amount": "300", "Unit": "USD"},
    "TimeUnit": "MONTHLY",
    "BudgetType": "COST",
    "CostFilters": {"TagKeyValue": ["user:platform.hwyuan.uk/plan$shared-std"]}
  }
  ```
  ```bash
  aws budgets create-budget --account-id <account-id> \
    --budget file://budget.json \
    --notifications-with-subscribers '[{"Notification":{"NotificationType":"ACTUAL","ComparisonOperator":"GREATER_THAN","Threshold":80},"Subscribers":[{"SubscriptionType":"EMAIL","Address":"support@hwyuan.uk"}]}]'
  ```
- 告警門檻：50%／80%／100% 實際支出（【推定】）；另開 Cost Anomaly Detection（console 設定，透過 SNS 通知）。
- Budgets 只通知，不自動停用；自動停用由第 4 節的租戶級規則負責。

## 6. 資源標籤與成本歸戶

- 必要標籤：`platform.hwyuan.uk/tenant`、`platform.hwyuan.uk/plan`、`platform.hwyuan.uk/tier`。
- 需確認標籤可傳遞至：EC2（專屬節點）、EBS、NLB、S3、ECR、Kubernetes namespace。共享池資源（節點、NAT）無法逐一歸屬，需 OpenCost Allocation API（含 network costs）換算【待實測】。
- Cost and Usage Report / cost allocation tags 需在 AWS 帳號啟用（Learner Lab 權限待確認）。

## 7. 實作現況（對照 backend，唯讀盤點）

> 盤點日期 2026-12-16；來源：`hwyuan-portal/backend/app/services/cost_guard.py`、`app/services/suspension.py`、`app/services/quotas.py`、`tests/test_cost_guard.py`。

| 文件設計 | 實作現況 | 差距 |
|---|---|---|
| 出網流量上限 → 暫停 | ✅ `cost_guard.py` 之 `check_egress(tenant_id, used_gb)`：超過 `monthly_egress_limit_gb`（預設 100 GB）→ PAUSE＋通知；✅ API 接線完成（工作包 IN）：`GET /v1/admin/cost-guard`（設定＋各租戶狀態）、`POST /v1/admin/cost-guard/check`、`POST /v1/admin/cost-guard/{tenant_id}/resume`（皆需 operators）；PAUSE／resume 寫 audit_logs（`cost_guard.pause`／`cost_guard.resume`） | 資料來源（OpenCost／usage 累計）未接入，目前靠 operator API 手動／外部 worker 呼叫；門檻為單一全局值，per-tenant 覆寫接口已留（`CostGuardConfig`）；保護狀態為 process-local（重啟重置），待換 Redis／DB 後端 |
| 連接埠數上限 → 暫停 | ✅ `check_ports(tenant_id, open_ports)`：超過 `max_open_ports`（預設 20）→ PAUSE | 同上，需接入 tcp-gateway／NodePort 實際清單；與 `plans.yaml` 之 `max_external_ports` 需同步 |
| 費用異常 → 暫停並通知 | ✅ `check_monthly_cost(tenant_id, month_cost)`：超過 `monthly_cost_threshold`（預設 500 TWD）→ PAUSE＋notify callback；`resume()` 人工恢復 | 文件 §4 之三條規則（日 30%、小時 3 倍、US$5 突增）未實作，僅有單一月份費用門檻；通知實際發送待接 events 服務 |
| 方案硬上限（ResourceQuota） | ⚠️ API 層配額檢查已有（`quotas.py`）；集群 ResourceQuota 由 plans.yaml 提供模板 | reconciler 套用未實作（見 plans-and-quotas §7） |
| Pod 出網頻寬（CNI annotation） | ❌ 未實測未實作 | pending-decisions B11 |
| AWS Budgets 依方案告警 | ❌ 無 Budgets 設定、cost allocation tags 啟用狀態待確認 | pending-decisions B14 |
| OpenCost 歸戶 | ❌ 未接入 | pending-decisions B12 |
| 暫停後之租戶溝通 | ✅ `suspension.py` 有停權流程；`cost_guard` 通知寫入 record 並可接 callback | email 範本與申訴入口未定（pending-decisions B15） |

## 8. 待確認事項

- [ ] 所有門檻、月流量配額與頻寬值為【推定】，待 3.10 成本模型。
- [ ] CNI bandwidth annotation 在 rke2-canal 是否可用【待實測】。
- [ ] 共享池 OpenCost 網路成本歸戶與 NAT 分攤方法【待實測】。
- [ ] AWS Budgets tag filter 語法與 cost allocation tags 啟用權限。
- [ ] 通知管道（email 範本、console 橫幅）與恢復審核流程。
- [ ] 是否需每日成本報表給營運者。
