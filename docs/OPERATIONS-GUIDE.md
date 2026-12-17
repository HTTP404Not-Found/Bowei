# 營運指引（OPERATIONS GUIDE）

> 本檔是 hwyuan Cloud 營運工作的總覽入口：常見任務索引、值班交接程序、升級步驟概要。
> 所有精細操作細節一律以 `docs/runbooks/*.md` 為準，本檔只做路由與概要，不重複步驟。
> 本檔不含任何金鑰、token 或帳密；需要憑據時參考 `ONCALL-CHEATSHEET.md` 的環境前置章節。

## 1. 文件地圖（先看這裡）

| 需求 | 文件 |
|---|---|
| 值班常用指令速查 | `docs/ONCALL-CHEATSHEET.md` |
| 操作-runbook（8 份） | `docs/runbooks/` |
| 營運政策（帳號刪除、成本保護、方案配額、保留政策、SLA） | `docs/ops/` |
| 災難復原演練設計與記錄 | `docs/phase3/dr-drills.md` |
| 濫用基線與偵測現況 | `docs/abuse-baseline.md` |
| 已知問題與限制 | `docs/known-issues.md` |
| 環境概述 | `docs/architecture-summary.md`、`docs/demo-guide.md` |
| 新增營運者 | `docs/ADDING-AN-OPERATOR.md` |

叢集基本盤（以 `ONCALL-CHEATSHEET.md` 為準）：RKE2 叢集、4 節點（1 control-plane + 3 worker）、AWS `us-west-2`。日常健康檢查一律先跑 `lab/smoke.sh`。

## 2. 常見任務手冊（一頁一任務）

每個任務只給「何時做、做什麼、去哪看細節」。執行前確認自己在值班或已交接。

### 2.1 每日健康檢查

- 何時：每次值班開始、每日固定時段。
- 做什麼：跑 `bash lab/smoke.sh`；`kubectl get nodes -o wide` 確認 4 節點 Ready；看 `kubectl get pods -A` 有無 CrashLoop／Evicted；用 NodePort 對照表實測對外連通。
- 細節：`docs/ONCALL-CHEATSHEET.md` §0–§1。

### 2.2 控制節點故障／替換

- 何時：control-plane 節點 NotReady、無法 SSH、或執行個體被終止。
- 做什麼：確認剩餘節點健康 → 依替換流程開新節點、加入叢集、清理舊对象。
- 細節：`docs/runbooks/control-node-replacement.md`。

### 2.3 etcd 備份與還原

- 何時：定期備份（依保留政策）、叢集狀態異常需回滾、或 DR 演練。
- 做什麼：備份快照 → 存放到指定位置 → 需要還原時依 runbook 逐步執行並驗證。
- 細節：`docs/runbooks/etcd-restore.md`；備份保留期見 `docs/ops/retention-policy.md` §3.5；演練腳本見 `docs/phase3/dr-drills.md` §3.9。

### 2.4 節點映像匯入失敗

- 何時：節點加入失敗、映像拉取／匯入報錯。
- 做什麼：檢查映像來源與版本 → 重新匯入 → 確認節點回到 Ready。
- 細節：`docs/runbooks/image-import-failure.md`；相容性背景見 `docs/phase3/image-compat-plan.md`。

### 2.5 Windows 節點故障

- 何時：Windows worker 節點失聯或 workload 異常。
- 做什麼：依 runbook 診斷（網路、kubelet、容器執行時）→ 必要時重建節點。
- 細節：`docs/runbooks/windows-node-failure.md`。

### 2.6 租戶停用（ Suspension ）

- 何時：租戶欠費、严重違規、或法律要求。
- 做什麼：確認停用範圍（網路、工作負載、帳號狀態）→ 執行停用 → 通知租戶 → 記錄。
- 細節：`docs/runbooks/tenant-suspension.md`；帳號層面見 `docs/ops/account-deletion.md`。

### 2.7 濫用處理

- 何時：收到濫用偵測告警或外部檢舉（垃圾郵件、掃描、挖矿等）。
- 做什麼：確認來源租戶與行為 → 依嚴重度處理（告警、限制、停用）→ 回填記錄。
- 細節：`docs/runbooks/abuse-handling.md`；偵測基線見 `docs/abuse-baseline.md`。

### 2.8 認證者拒絕節點（attestor reject）

- 何時：節點認證被拒、加入叢集失敗於認證階段。
- 做什麼：檢查憑據有效性與節點身分 → 依 runbook 處理。
- 細節：`docs/runbooks/attestor-reject-node.md`。

### 2.9 成本異常處理

- 何時：AWS Budgets 告警、單租戶費用異常飆升。
- 做什麼：先用成本歸戶找出來源 → 檢查配額是否被突破 → 必要時啟動保護措施。
- 細節：`docs/ops/cost-protection.md`；方案與配額上限見 `docs/ops/plans-and-quotas.md`。

### 2.10 叢集升級（RKE2）

- 何時：安全更新、版本維護視窗。
- 概要：見本文 §4；完整步驟見 `docs/runbooks/rke2-upgrade.md`。

## 3. 值班交接程序

交接採「書面 + 口頭」雙軌，交接記錄寫入值班日誌（或 issue），雙方確認後才算完成。

### 3.1 交班前要準備

1. 完成或移交所有未結事件：每個未結事件要有當前狀態、下一步、下一步的執行條件。
2. 檢查是否有排程任務（備份、演練、升級視窗）在接班時段到期。
3. 確認告警通道的當前狀態（有無未讀告警、告警是否已收斂）。
4. 更新已知問題：值班期間新發現的問題補進 `docs/known-issues.md`。

### 3.2 交接內容清單（逐項確認）

- [ ] 叢集整體狀態（4 節點 Ready、無 CrashLoop）。
- [ ] 未結事件清單：事件、狀態、下一步、升級條件。
- [ ] 進行中的操作（例如正在升級、正在替換節點）與其中斷點。
- [ ] 今日執行過的變更（部署、設定修改、手動操作）與回滾方式。
- [ ] 告警觀察：今日觸發過哪些告警、如何處理。
- [ ] 特殊事項：法律保全（legal hold）、租戶申訴、待回填文件。

### 3.3 交接確認

- 接班人實際執行一次健康檢查（`lab/smoke.sh`）確認環境可用，不是只聽口頭報告。
- 兩方在交接記錄上署名／標記時間。
- 交接完成前，交班者不得離線；交接後 30 分鐘內共同值守，處理突發提問。

### 3.4 交接中的事故

- 交接時段發生事故時，由「當下的操作者」主導處置，另一人記錄；不因交接切割責任。
- 事故處置優先於交接完成；交接順延。

## 4. 升級步驟概要（RKE2 叢集）

> 完整逐步指令以 `docs/runbooks/rke2-upgrade.md` 為準。以下只是概要與判準，避免臨場查文件時漏掉前置。

### 4.1 升級前（必做）

1. 確認目前版本與目標版本（`kubectl get nodes -o wide` 看版本欄）。
2. 完成 etcd 備份（見 §2.3）——升級前備份是硬性前置，不是選項。
3. 跑健康檢查，確認叢集處於綠色健康狀態；不帶病升級。
4. 查 `docs/known-issues.md` 有無目標版本的已知問題。
5. 通知值班群組升級開始，公告維護視窗（若影響對外服務）。

### 4.2 升級中

1. 一次只升一類節點：先 control-plane（逐台），再 worker（逐台），不可同時多條線並行。
2. 每台節點升級後等其回到 Ready、且其上工作負載恢復，才動下一台。
3. 全程監控 `kubectl get events` 與 pod 狀態；出現異常立即停下，評估回滾。

### 4.3 升級後

1. 確認所有節點版本一致、全部 Ready。
2. 跑完整健康檢查（`lab/smoke.sh` + NodePort 實測）。
3. 回填升級記錄：版本、時間、耗時、異常、回滾與否。
4. 解除維護公告，通知值班群組升級完成。

### 4.4 回滾判準

- 任一節點升級後無法回到 Ready 且 15 分鐘內無法恢復。
- 核心工作負載（frontend、backend、demo）出現無法解釋的持續 CrashLoop。
- etcd 或 control-plane 出現健康告警。
- 回滾路徑：先還原節點到舊版本映像；若叢集狀態已不可靠，改走 `docs/runbooks/etcd-restore.md` 的還原程序。

## 5. 監控與告警概要

- 每日必查：節點狀態、pod 狀態、NodePort 連通、`kubectl top` 資源水位。
- 告警來源：GuardDuty（安全／濫用）、AWS Budgets（成本）、叢集事件（DiskPressure、eviction）。
- 告警處理路由：
  - 安全／濫用 → `docs/runbooks/abuse-handling.md`
  - 成本 → `docs/ops/cost-protection.md`
  - 叢集健康 → `docs/ONCALL-CHEATSHEET.md` + 對應 runbook
- 告警收斂原則：同類告警合併處理；處置後在值班日誌記一筆（時間、根因、動作），供交接與趨勢分析。

## 6. 文件维护约定

- Runbook 是操作細節的唯一來源；本檔只放索引與概要，避免兩份文件漂移。
- 每次實測後回填：runbook 中标記 `[待實測]` 的步驟，驗證後改成實測結果。
- 新增 runbook 時，同步在本檔 §2 加一列任務索引。
- 任何文件不得寫入金鑰、token、密碼；憑據管理見 `docs/ADDING-AN-OPERATOR.md`。