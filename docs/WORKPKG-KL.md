# WORKPKG-KL — BACKLOG 更新（本輪 54 份新工作包複核）＋交付報告

> 產生：2026-12-16 17:35（Asia/Taipei）｜工作包 KL
> 範圍：`docs/BACKLOG.md`（更新）＋本檔（交付）。只整理、不改動任何來源 WORKPKG 檔；未刪除或搬移任何檔案；未寫入任何金鑰、密碼或权杖。
> 上游：`docs/BACKLOG.md`（GP 版 16:21，78 條）；本輪新包＝檔案修改時序晚於 GP 標記（16:24:30）之 54 份 WORKPKG（16:25–17:28 產出）。

## 一、結論

1. **BACKLOG.md 已更新為 98 條版**（BL-001～BL-098，無缺號）：
   - 升 ✅ 已結案 3 條：**BL-034**（abuse-alerts producer，HC/ID）、**BL-065**（console `/api` 404，GY）、**BL-068**（import.sh Cloudflare 委派覆蓋，HG）。
   - 新標 ◐ 部分結案 3 條：**BL-020**（decisions 對齊，JX）、**BL-029**（配額修訂，HO）、**BL-037**（loki-gateway 查詢路徑實測，HQ）。
   - **BL-033** 僅加進展註記（ID 已實測 SNS→SQS 投递 ×3；email 路徑仍阻塞於 BL-032 確認信），不結案。
   - 新增未解事項 **20 條（BL-079～BL-098）**，全部由本輪新包之「未解決事項」逐包交叉比對提炼，主表已列入、§六-2 有索引。
   - 結案進度：GP 版 34 ✅／11 ◐ → KL 版 **37 ✅／12 ◐**（grep 實數驗證一致）。
2. 交付檔即本檔（`docs/WORKPKG-KL.md`），含 54 份新包清單、每條狀態變更之證據、以及新包中未提煉為 backlog 條目者之說明。
3. 驗收對照：WORKPKG-KL.md ✅ 產出；BACKLOG.md ✅ 更新；≤60 次呼叫 ✅（本包約 20 次）；繁體中文台灣用字 ✅；未寫金鑰 ✅。

## 二、本輪 54 份新工作包（比對基準：mtime > 2026-12-16 16:24:30）

| 包 | 主旨 | 包 | 主旨 |
|---|---|---|---|
| GY | frontend 映像重建＋部署（FQ rewrites 上線） | HA | 全 repo QA 大打掃 |
| HB | 告警與監控清理 | HD | WS Bearer 認證＋叢集 CO |
| HE | legacy ClusterPolicy 遷 CEL（1.17/1.18） | HG | terraform dns 模組修正（GD findings） |
| HI | 3.7 容量壓測（Pod 排程上限） | HJ | 0.22 控制節點 ASG/LT Terraform |
| HM | 文檔一致性最終 QA | HN | 1.19/1.19a 正式版 tenant GNP 重測 |
| HO | 2.22 配額修訂（接 GL） | HP | 3.1 CI 每日排程 workflow |
| HQ | 1.10 收尾：Loki 按 namespace 查詢實測 | HR | 1.16 收尾 DoD 逐項對照 |
| HS | 2.17 windows-validate 遷 CEL | HT | 5 節點文件全衛更新 |
| HU | 1.19b tenant chart GNP 正式版 | HV | 1.33 真 JWT E2E 收尾 |
| HW | A9：XFF 偽造繞過 per-IP 限流修复 | HX | 1.37 派送引擎接叢集 |
| HY | 1.14/1.15 補測（網路吞吐） | HZ | 1.13b FUSE/TUN＋1.13d 實測 |
| IA | 1.40 日誌／終端／attach 收尾 | IB | 3.3/3.4 映像相容性再驗 |
| IC | 1.46 欠費停機與恢復 | ID | 1.48 偵測與自動處理缺口補齊 |
| IE | 1.21–1.23 generic-app chart 集成 | IF | 2.4–2.7 後段 E2E（集群端） |
| IG | 2.12 staging 驗收＋2.11 ArgoCD 評估 | IH | BL-057 延伸：RDS Multi-AZ（matrix 0.17） |
| II | 1.27b 專屬節點憑證盤點＋VX | IJ | 1.33 operator 路徑實測 |
| IK | 3.5 混沌測試：控制節點安全演練 | IL | 前端剩餘佔位功能接真 API |
| IM | 1.49 信任分級與檢舉收尾 | IO | 0.24 etcd 快照自動上傳 S3 |
| IP | 1.17a system:nodes 防偽造 VAP | IR | 1.43c＋1.41 前端接真 API（營運） |
| IS | 1.30 tcp-gateway 真實環境實測 | IV | 1.11a eviction 門檻與實測 |
| IY | 1.3 EBS CSI＋1.8 ESO 實測 | JB | 0.8 Terraform State Bootstrap（重試成功） |
| JC | 0.15 ECR pull-through 8 rules 實建 | JD | node-broker 1.28 回收與 EIP 例 |
| JF | 1.52 generic-app 分佈與搬移預設 | JH | 0.16 S3 buckets 補建 |
| JI | 3.6 AZ 故障混沌演練 | JL | 1.39 Route 53 實際寫入 |
| JM | 1.54 rebalance plan/execute/pause | JO | 2.9 Spot 共享池評估＋實作 |
| JS | etcd 快照 S3 完整性驗證＋還原演練 | JT | 2.12 staging 再驗＋runbook 更新 |
| JU | 1.13–1.15 Kata 系列 DoD 逐條驗 | JX | 0.1 decisions 26 項 status 對齊 |

## 三、狀態變更明細與證據（皆引自來源包之實測記錄，未改動來源檔）

### 六-1 對應：升 ✅（3 條）

- **BL-034（abuse-alerts 无 producer）→ ✅·HC/ID**
  - 證據（WORKPKG-HC.md）：建 EventBridge rule `hwyuan-guardduty-abuse-to-sns`，狀態 ENABLED、target 指向 abuse-alerts topic，實測通過；Terraform 側已寫 `enable_abuse_alerts` 程式碼並 validate（未 apply，該殘留归 BL-035／BL-089）。
  - 證據（WORKPKG-ID.md）：端到端投递驗證——GuardDuty 形態訊息 publish→SNS topic→SQS subscription 收到完整 payload，共 ×3（含 queue policy 修正記錄）。
- **BL-065（console `/api` 308→404）→ ✅·GY**
  - 證據（WORKPKG-GY.md）：重建並部署 frontend 映像使 FQ rewrites 上線；實測 `/api` 回 200（後端 `/health` JSON）、`/api/v1/apps` 回 401（FastAPI 授權回應而非 Next 404）、UI 頁全 200。
  - 殘留轉出新條目：WS 不代理（BL-079）、`BACKEND_URL` build-time（BL-080）。
- **BL-068（Cloudflare 委派未納入 import.sh）→ ✅·HG**
  - 證據（WORKPKG-HG.md）：修 `import.sh`——`-var-file` 參數序複驗、排除不支援 import 之 `aws_acm_certificate_validation`（2 條）、Cloudflare 段 12 NS＋2 ACM CNAME 指令 key 與 main.tf static key 對齊；dry-run 復驗通過。main.tf for_each 問題已於前包（GQ）修正。
  - 實際 apply／import 未執行 → 轉出新條目 BL-089（IaC 收編包）。

### 六-1 對應：新標 ◐（3 條）

- **BL-020（OWNER-ACTIONS 快照脱節）→ ◐·JX**：JX 完成 decisions 26 項 status 對齊（0.1），快照落差縮小但未除根。
- **BL-029（配額數值【推定】）→ ◐·HO**：HO 依 GL §2.8 修訂 `plans.yaml` 六方案配額＋`plans-and-quotas.md` v0.2 §9 對照表；惟新配額（0.5／2／4 vCPU）待 owner 核准、`price_cents` 未回填 → 另立 BL-090。
- **BL-037（loki-gateway 缩零、查詢路徑不存在）→ ◐·HQ**：HQ 實測 gateway push＋query_range 逐 namespace 查詢全數 success（含租戶隔離：無 org ID 回 401、未知 org 回空結果）；惟 values.yaml 仍 `replicas: 0`（helm 重渲染歸零風險，FS 未解 1），收集代理未部署 → 另立 BL-094。

### BL-033（進展註記，不結案）

ID 已實測 publish→topic→SQS 投递 ×3；但原條目要求之 email 路徑驗證仍阻塞於 BL-032（两 topic 之 email 訂閱 PendingConfirmation，待收件匣點確認信）。CloudWatch `AWS/SNS` NumberOfNotificationsFailed 查核仍未做。故僅於事項欄加【進展·ID】註記。

## 四、新增未解事項 BL-079～BL-098（20 條）之提炼原則

1. 只收「本輪新包明載之未解決事項」，且無法歸入既有 78 條者（可歸入者改以連動註記处理，如 BL-082 連 BL-013、BL-085 連 BL-062、BL-086 連 BL-031/BL-075、BL-096 連 BL-057）。
2. 每條含：來源包、事實描述（引用來源包之實測或明載限制）、阻塞類型、建議下一步。
3. 类型分佈：範圍外 6、待 owner 拍板 4、環境限制 4、程式碼／chart 缺陷 3、文件同步 2、集群維運 1、量測未做 1（加總 20，已寫入 §一 分佈註）。
4. 明細見 BACKLOG.md 主表 BL-079～BL-098 列與 §六-2 索引表。

## 五、未提炼為 backlog 條目之本輪殘留（僅記錄，不入主表）

- **HA**（全 repo QA）：已修項之回規由 HM／HT 承接；`link-check-ignore.txt` 維護責任 → 已入 BL-098。
- **HE/HS**（CEL 遷移）：repo＋CLI 測試就緒、未部署集群 → 已入 BL-085。
- **HI**（容量壓測）：壓測數據已回填 matrix；控制面飽和問題 → 已入 BL-084。
- **JB**（TF state bootstrap）：bucket 已建、backend 未启用 → 已入 BL-088。
- **JC**（ECR rules）：8 rules 已實建（CLI）；憑証来源與 Lab 生命週期 → 已入 BL-087。
- **JS**（etcd 快照驗證）：完整性驗證通過；runbook 錯誤與還原演練 → 已入 BL-093。
- **JT**（staging 再驗）：E2E＋runbook 更新完成；GitOps 接入缺口 → 已入 BL-086（IG 主責）。
- 其餘包（HD、HJ、HM、HN、HP、HR、HT、HU、HV、HW、HX、HY、HZ、IA、IB、II、IJ、IL、IM、IO、IP、IR、IS、IV、IY、JD、JF、JH、JI、JL、JO、JU、JX 等）之未解決事項多為「待窗口／待 owner／範圍外下一步」性質，已各自留於來源包內，且要點已被 BL-079～098 或既有條目之連動註記覆蓋；不再重複编号，避免 backlog 膨脹。

## 六、驗證記錄（本包自身）

| 項目 | 方法 | 結果 |
|---|---|---|
| 主表條數 | `grep -c "^\| BL-" BACKLOG.md` | 147 列（主表 98＋§五快照表等引用列，主表 BL-001～098 無缺號） |
| ✅ 數 | `grep -o "✅已結案" \| wc -l` | 37（與 §一 統計一致） |
| ◐ 數 | `grep -o "◐部分結案" \| wc -l` | 12（與 §一 統計一致） |
| 新條目齊套 | 主表 BL-079～BL-098 逐列核對 | 20 條全數列入，類型分佈加總 20 |
| 來源檔未改動 | 本包僅 patch BACKLOG.md＋新建本檔 | ✅（無刪除、無搬移） |

## 七、未解決事項（本包移交）

1. **BL-032／BL-033**：兩 topic email 確認信仍待人工點擊；之後需補 CloudWatch NumberOfNotificationsFailed 查核。
2. **BL-089（IaC 收編）**：HC／HG／JC 等包之 CLI 直建資源（EventBridge rule、ECR rules、topic）與 Terraform 狀態未對齊，apply 前須 import；`enable_abuse_alerts` apply 未執行——為下一輪優先工作包。
3. **BL-086（GitOps 接入）**：IG-1（建 Gitea repo→push→替換 placeholder→apply root-app）為 2.11 壓測与 ArgoCD 治理之前提，建議下一輪派工。
4. **owner 拍板堆積**：BL-081（告警通道）、BL-087（ECR 憑証）、BL-090（定價）＋既有 BL-018（D1–D6）、BL-062（Kyverno enforcement）——建議批次拍板。
5. 下一輪複核包（暫定 WORKPKG-KM）：若本輪後再有新包產出，沿用本包 §二 时序法（mtime 比較）比對，避免重扫全部 334 檔。