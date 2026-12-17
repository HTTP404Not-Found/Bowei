# 工作包 AG：docs/runbooks 8 份 runbook 補完（WORKPKG-AG）

> 產生日期：2026-12-16。依據：`plan/docs/tasks.md` 3.11（Runbooks DoD）、`docs/runbooks/*.md`（8 份原始版本）、`lab/DEPLOY_STATE.md`、`lab/CLUSTER-STATUS.md`、`docs/KUBECONFIG-AND-ACCESS.md`、`docs/WORKPKG-R.md`／`WORKPKG-S.md`（runbook 相關缺口）。
> 範圍聲明：本包僅改 `docs/runbooks/` 與本檔；未動其他目錄。未做任何叢集／AWS 對外動作。
> 全域限制：本檔與 runbook 不得含金鑰、憑據、token 內容；繁體中文臺灣用字。

## 總覽

8 份 runbook 全部補完：每份新增「版本＋摘要」標頭、「Lab 可實測性」判定、「前置條件」節、「失敗處理」節；所有步驟補上實際指令、預期輸出；原 `[待實測]` 裸字全部改為明確標示 **【未在 Lab 實測】**＋**【推定】**合理推測；原 `[待確認]` 統一為 **【待確認：…】**（保留待營運者／設計文件定案，非不確定裸字）。

| # | Runbook | 補完前 [待實測]（內文） | 補完後 | 補完前 [待確認] | 補完後【待確認】 | 行數前→後 | Lab 可實測性 |
|---|---|---|---|---|---|---|---|
| 1 | control-node-replacement.md | 1 | 0（→【未在 Lab 實測】×3） | 1 | 1 | 64→91 | **部分可測**（SSM＋journalctl＋kubectl 路徑可測；ASG 補替不可測，Lab 無 ASG） |
| 2 | etcd-restore.md | 1 | 0（→【未在 Lab 實測】×1） | 2 | 2 | 55→84 | **不可測**（Lab 無 etcd-s3 快照管線、無跨 Region token；3.9 演練待備份管線上線） |
| 3 | rke2-upgrade.md | 2 | 0（→【未在 Lab 實測】×2） | 0 | 0 | 59→86 | **部分可測**（升級前檢查與版本核對指令可測；system-upgrade-controller 未部署，滾動升級不可測） |
| 4 | attestor-reject-node.md | 2 | 0（→【未在 Lab 實測】×2） | 0 | 1 | 56→87 | **部分可測**（taint／providerID／SSM 指令可測；attestor 未部署，完整流程不可測） |
| 5 | image-import-failure.md | 0（僅標頭） | 0（→【未在 Lab 實測】×1） | 0 | 3 | 55→95 | **部分可測**（kubectl job／ECR 指令可測；Lab 有 img-compat 痕跡；importer／PTC 管線不可測） |
| 6 | tenant-suspension.md | 0（僅標頭） | 0（→【未在 Lab 實測】×1） | 2 | 2 | 52→81 | **部分可測**（drain／terminate 語法可測；無租戶 DB／billing-worker，完整流程不可測） |
| 7 | abuse-handling.md | 1 | 0（→【未在 Lab 實測】×1） | 2 | 2 | 55→89 | **不可測**（無 GuardDuty／EventBridge／abuse-worker／Calico GNP；待 1.48–1.49 上線） |
| 8 | windows-node-failure.md | 0（僅標頭） | 0（→【未在 Lab 實測】×1） | 4 | 4 | 69→97 | **不可測**（Windows 節點池屬 Phase 2 未上線；WORKPKG-R 2.13–2.21 全未開始） |

統計：
- 內文 `[待實測]` 裸字：**補完前 7 處 → 補完後 0 處**（另有 8 處標頭說明行已改寫為標記約定）。
- 新增【未在 Lab 實測】標示 12 處、【推定】合理推測 24 處（每處均附推測依據與回填時機；另每份標頭有 1 處標記約定說明行，不計入）。
- 每份均含：前置條件、逐步指令（含預期輸出）、驗證、回滾、失敗處理、Lab 可實測性判定、版本 v1.1＋摘要。
- 剩餘【待確認】共 15 處：均為需營運者決策或待其他工作包（API 文件、DB schema、條款天數、監控部署方式、Windows 服務名）定案者，非不確定的裸字。

## 逐份補完記錄

### 1. control-node-replacement.md（控制節點替換）
- 原缺口：步驟 3「資料卷有資料→`rke2 server --cluster-reset`」標 `[待實測]`；RTO 目標值 `[待確認]`。
- 補完：cluster-reset 行為改為【未在 Lab 實測】＋【推定】（RKE2 官方流程重設 etcd 單一成員、私有 IP 變化需搭配 NLB 固定位址）；S3 還原分支旗標行為同樣標註。新增前置條件（ASG 名稱、資料卷 tag、SSM、token 取得管線）、每步驟預期輸出（InService／attached／日誌關鍵行）、etcdctl 完整憑證路徑指令、失敗處理 4 項（起不來／reset 失敗／工作節點連不上／元件 CrashLoop）。
- Lab 判定：部分可測——SSM 通道與 journalctl/kubectl 觀察路徑在 Lab 已驗證可用（`docs/KUBECONFIG-AND-ACCESS.md` §2）；ASG 自動補替路徑 Lab 無對應基礎設施。

### 2. etcd-restore.md（etcd 還原）
- 原缺口：步驟 3「實際旗標組合與 S3 認證方式」標 `[待實測]`；RPO/RTO `[待確認]`。
- 補完：還原指令改為【未在 Lab 實測】＋【推定】（`--cluster-reset-restore-path` 指向 s3:// 路徑、S3 認證走節點 IAM role 或 `etcd-s3-*` 欄位，以 0.3 實測為準）；新增前置條件（還原前一律先做 EBS 快照、token 只驗存在性不印內容、用後銷燬）、快照時間預期輸出、endpoint status 驗證、失敗處理 4 項（403／apiserver 起不來／還原點過舊／split-brain）。
- Lab 判定：不可測——Lab 無 etcd-s3 管線；可先測 token 取得、`aws s3 ls`、etcdctl 指令格式。tasks.md 3.9 演練依賴 WORKPKG-S 的備份管線。

### 3. rke2-upgrade.md（RKE2 升級）
- 原缺口：「Kata／Calico／CCM 版本相容」標 `[待實測]`；「降版是否被 RKE2 允許」標 `[待實測：…]`。
- 補完：相容性改為【未在 Lab 實測】＋【推定】（查 RKE2 release notes 相容表；Lab 用 rke2-canal 非 Calico，雙重阻塞，與 WORKPKG-R 2.15 一致）；降版改為【未在 Lab 實測】＋【推定】（官方不保證降版安全，storage version 寫入新格式後降版可能拒絕啟動；僅相鄰 patch 版緊急手段，跨 minor 一律走快照還原）。新增前置條件（手動 etcd 快照為回滾基準點）、Plan desiredReady 觀察、單節點 10 分鐘逾時介入、失敗處理含 DiskPressure（Lab 實測過 `crictl rmi --prune`）。
- Lab 判定：部分可測——升級前檢查指令與版本核對 jsonpath 可在 Lab（v1.37.3+rke2r1）直接回填；system-upgrade-controller 未部署。

### 4. attestor-reject-node.md（attestor 拒絕節點）
- 原缺口：「static pod 日誌路徑」標 `[待實測]`；「營運者是否有權限手動 patch taint」標 `[待實測：…]`。
- 補完：日誌路徑改為【未在 Lab 實測】＋【推定】（RKE2 static pod 日誌經 kubelet 寫至 `/var/log/pods/`；以實際部署方式為準，0.28 上線後回填）。手動 patch 權限問題改為【未在 Lab 實測】＋【推定】結論：NodeRestriction 下營運者技術上可能有權，但程序上禁止（繞過驗證會破壞信任模型），除非營運者書面批准。新增前置條件、terminate 預期輸出（Code=32）、`rke2 token list` 指令、失敗處理 4 項（attestor 自身故障／providerID 解析不到／Node 殘留／偽造但實例已消失）。
- Lab 判定：部分可測——taint 觀察與 EC2 核對指令可測；attestor 未部署於 Lab。

### 5. image-import-failure.md（映像匯入失敗）
- 原缺口：僅標頭 `[待實測]` 說明，內文無具體未測項，但缺前置條件與預期輸出。
- 補完：新增前置條件（Job 命名規則【待確認】）、每錯誤分類的查證指令與預期輸出、重試策略【推定：新建 Job 而非重跑，冪等由 digest 保證】、PTC rule 指令【未在 Lab 實測】、lifecycle policy 檢查、DiskPressure 清理（Lab 實測過）、失敗處理 4 項。
- Lab 判定：部分可測——`lab/IMG-COMPAT.md`、`img-compat-probe.yaml` 顯示 Lab 做過映像相容測試，kubectl job／ECR 指令語法可測；importer／PTC 完整管線不可測。

### 6. tenant-suspension.md（租戶停權）
- 原缺口：僅標頭說明；SQL 欄位 `[待確認]`、子網域保留天數 `[待確認 天數]`。
- 補完：SQL 示意保留但【待確認】指向 `docs/DATA-MODEL.md` 定案後回填；新增前置條件（API 優先、SQL 需營運者確認、終止實例需確認）、affected rows／SELECT 回讀驗證、生效延遲【推定】、drain 卡住（PDB）處理、失敗處理 4 項（reconciler 掛掉人工 scale 過渡／PDB／IAM 殘留／誤停權回報 billing 邏輯）。
- Lab 判定：部分可測——drain／terminate 語法可用測試資源演練；無租戶 DB／billing-worker。

### 7. abuse-handling.md（濫用處理）
- 原缺口：「Kata 客體內能見度有限」標 `[待實測]`；admin API 端點與申訴流程 `[待確認]`。
- 補完：Kata 能見度改為【未在 Lab 實測】＋【推定】（Kata 獨立核心、宿主看不見客體行程；Runtime Monitoring 在宿主層，主要靠 Flow Logs／DNS 側寫；1.48 上線後實測回填）。新增前置條件（GuardDuty 啟用範圍、on-call、GNP 名稱、稽核表、DNS Firewall）、Severity≥6 緊急分界【推定】、namespace label 反查指令、橫移檢查與無差別驅逐指令、 Finding 標記已處理指令、失敗處理 4 項（漏報／停用未生效／橫移／NAT IP 已列黑）。
- Lab 判定：不可測——整條偵測鏈路（GuardDuty→EventBridge→SNS→abuse-worker→Calico GNP）在 Lab 皆不存在；待 tasks 1.48–1.49。

### 8. windows-node-failure.md（Windows 節點故障）
- 原缺口：僅標頭說明（`[待實測]`／`[待確認]`）；服務名、監控部署方式等 `[待確認]`。
- 補完：新增前置條件（Phase 2B 上線、SSM Agent、授權方案、node-broker Windows 分支——WORKPKG-R 2.18 未實作故阻塞替換流程）；PowerShell 指令補完（Restart-Service、Get-Content config.yaml）；服務名【待確認：推定 rke2-agent 或含 rancher 字樣，2B 上線回填】；替換流程標註【未在 Lab 實測】（依賴 2.18）；RuntimeClass 驗證指令；失敗處理 4 項（SSM 連不上／attestor 拒絕／Pod 排不回（toleration）／監控無數據）。
- Lab 判定：不可測——Windows 節點池未上線（WORKPKG-R：2.13–2.21 全未開始、Lab 無 Windows 節點、Lab 用 rke2-canal）。

## 未解決事項（移交）

1. **【待確認】15 處**需外部定案：營運 API 端點（admin.hwyuan.uk）、DB schema 欄位（DATA-MODEL.md）、子網域保留天數、申訴流程（architecture.md 598 行）、Windows 服務名與監控部署方式（2.20）、RTO/RPO 目標值實測回填（3.9）。
2. **Lab 實測缺口**：etcd-restore 與 abuse-handling 兩份完全不可在現行 Lab 測（備份管線、GuardDuty 鏈路未建）；rke2-upgrade／attestor／control-node-replacement 的「自動化工具鏈」部分（system-upgrade-controller、attestor、ASG）未部署，僅指令語法可測。
3. **WORKPKG-R 相依**：windows-node-failure 的替換流程被 2.18（node-broker Windows 分支）阻塞；rke2-upgrade 的 Calico 相容性被 Lab 用 canal（0.25）阻塞。
4. 所有【推定】內容屬合理推測，**不等於實測結果**；各 runbook 已標明回填時機（對應任務編號上線後）。

## 驗證方式（本包 DoD）

- `grep -rn "待實測" docs/runbooks/` → 0 筆（已全部改為【未在 Lab 實測】或移除）。
- 8 份皆含 `## 前置條件`、`## 失敗處理`、`> 版本：v1.1`、`Lab 可實測性` 標頭（已逐份 grep 確認，見上方統計）。
- 全文以 OpenCC s2tw 回掃：8 份皆 clean（無簡體字殘留）。
- 未改 `docs/runbooks/` 以外任何檔案；本檔為唯一新增檔。
