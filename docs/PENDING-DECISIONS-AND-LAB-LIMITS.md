# 待決策與 Lab 硬限制完整清單（PENDING-DECISIONS-AND-LAB-LIMITS）

> 版本 v1.1｜2026-12-17（Asia/Taipei，WORKPKG-RC6：反映 12-17 第二輪拍板——PD-1～PD-8 全數定案，見 `docs/DECISIONS-DEMO.md`；PD-4／PD-5／PD-6 移至 §A.1-bis 已定案；A14 Demo 付款流程拍板；hop limit=2 與公網 6443 移至 §C 待修安全問題；B.5 cluster-reset 改列 PD-8 風險取捨；RunInstances 矛盾標【待實測】）｜v1.0｜2026-12-16（Asia/Taipei）｜給 WAI 一次看全：「還需要拍板什麼」＋「Learner Lab 到底做不到什麼」。
> 彙整來源：`docs/OWNER-ACTIONS.md`、`docs/ops/pending-decisions.md`、`docs/USER-QUESTIONNAIRE.md`、WAI 問卷回覆（Learner Lab Demo 階段）、`STATUS-MATRIX.md`「Learner Lab 硬限制清單」章節，以及 WORKPKG-KJ／LU／LP／LR／LA／KN／KY／KH／LE／JO／LH／NA／LC／LB／MX 等交付檔，與 **WAI 2026-12-17 第二輪拍板**（`docs/DECISIONS-DEMO.md`）。
> 規則：本檔為唯讀彙整，未修改、未刪除、未搬移任何既有檔案；**不含任何金鑰**；所有【推定】值不得對外承諾。

---

## 快速總覽（30 秒版）

**A 節・WAI 拍板進度**：**PD-1～PD-8 已於 12-17 第二輪全數拍板**（決策記錄：`docs/DECISIONS-DEMO.md`；PD-4／PD-5／PD-6 移至 §A.1-bis 已定案）＋9 題商業化暫緩項（A14 已拍板：Demo 不做付款流程、畫面標示「尚未開發」）＋D1–D6／B1–B6＋pending-decisions A／B 類＋WORKPKG-KJ 未決 8 項。
- 12-17 第二輪：PD-1＝(a) 修 DoD（Kyverno admission 2＋background 1 放 worker，Lab 降級）；PD-2 fail-closed 測試有條件核准（6 條件）；PD-3 K＝1.2 只當內部【推定】；PD-4 不承諾；PD-5 不定價（$440.87 只是 Lab 成本參考）；PD-6 先實測（須先消 RunInstances 矛盾）；PD-7 SNS 已確認（H1 完成）；PD-8 破壞性演練 Demo 前不做。尚存最急：PD-6 RunInstances 矛盾**已於第三輪 RC3 重測消除**（隨需允許、Spot 顯式 deny；0.22 實測通過，見 B.3 與 WORKPKG-RC3.md）；PD-2 Quiet window 排定（條件齊備時）；B2 Cloudflare token、B4 Lab 重啟（答會做、未完成確認）。
- 問卷已定案 12 條 A 類（含 A4 多 namespace、A13 email only、A19 禁 Tor relay）；**與原建議相反者為 A1／A4／A14／A18／A19**（A13 之答與原建議②一致、非相反）；A1／A5／A6／A14–A18／A20 共 9 條暫緩至商業化。

**B 節・Lab 硬限制**：GPU 11 機型 explicit deny（GPU 節點不做）；xlarge 以上機型全拒；CloudFront／Spot RunInstances（**RunInstances 矛盾已於第三輪 RC3 重測消除：隨需允許、Spot 顯式 deny**，見 B.3）／Image Builder／DNS Firewall／SES／AMP／Service Quotas／CreateRole 全拒；公有 IP 重開即變、KVM 節點不在 terraform；破壞性演練（3.5／3.6／3.8／3.9、cluster-reset）全未做（**PD-8：Demo 前不做**，屬風險取捨）。hop limit=2 與公網 6443 非硬限制，改列 §C 待修安全問題。

---

## A. 需要 WAI 拍板的事

### A.1 關鍵決策（影響 Demo 建置或矩陣升等）——PD-1～PD-8 已於 12-17 第二輪全數拍板

> **12-17 第二輪拍板**：PD-1～PD-8 全數定案，完整決策記錄見 **`docs/DECISIONS-DEMO.md`**。
> 本節保留 PD-1／PD-2／PD-3／PD-7 之原題目記錄（拍板結果見 DECISIONS-DEMO.md §二）；PD-4／PD-5／PD-6 移至 §A.1-bis（已定案）；PD-8 新增於本表。

| # | 題目 | 選項 | 建議 | 影響 | 來源 |
|---|---|---|---|---|---|
| PD-1 | **1.16 DoD 第 1 項**（Kyverno 3 副本釘控制節點）：唯一控制節點 CPU requests 已 1585m／1600m（99%，剩 15m），每副本需 100m，物理上連 1 副本都放不下 | **(a) 修 DoD**：接受「admission 2＋background 1、分佈 worker」為新基準；**(b) 擴容**控制節點後恢復 3 副本釘選（需實例升級／新增 server 節點＋唯一控制節點重啟風險）；或延後維持「部分」 | **(a)**（零工成本、集群／repo 已一致、控制節點故障時准入不受影響，韌性優於原 DoD） | 選 (a) 需核准修訂 `plan/docs/tasks.md:146` DoD 文字；選 (b) 需指定機型／預算並核准 Quiet window；1.16 升等路徑由此定 | WORKPKG-LU |
| PD-2 | **1.16 fail-closed 主動測試之 Quiet window 排定**：程序已定稿未執行；窗口內 admission webhook 全掛，**全集群新資源建立會被拒** | 核准並指定時段（建議 ≤15 分鐘）＋確認無平行 agent／CI／部署在跑 | 排定（與 PD-1 連動；先基線存證再測） | 未排定前 1.16 第 2、3 項（fail-closed、控制節點停機不影響租戶）無法實測升等 | WORKPKG-LU §三 |
| PD-3 | **1.14③ 定價係數**：Kata overhead 以 RC 帳面 320Mi／250m × 成本模型推算 | ① 採 **K＝1.2**＋tier 表（shared-mini **1.5**／shared-std **1.2**／shared-pro **1.1**）＋兩附加條款（Micro-Pod 条款：小 Pod 係數急升，100m/128Mi 係數 3.5，建議 LimitRange ≥250m 或加價；網路密集型另計 premium）；② 改 bare metal 路線 | **① 且不改 bare metal**（Lab 無 bare metal、`pricing:GetProducts` 遭拒、全部量測為 NV L1 語境；重評觸發條件：密度缺口超出係數／租戶要求裸金屬吞吐／取得 bare metal 牌價） | 拍板後 1.14 可升「完成」；回填 `pricing.md` 屬 owner 動作 | WORKPKG-LP（KJ 亦列為 owner 待決） |
| PD-7 | **1.48／1.49 告警 email 確認**：全線投遞實測通過，但 owner 的 email 確認未做 | 確認訂閱／告警收件 | 完成確認（與 B1 SNS 確認信同一類動作） | 1.48／1.49 維持「部分」；告警送達承諾 | WORKPKG-KJ §2.3、§3.1 |
| PD-8 | **破壞性演練排定**（3.5 真實停機／3.6 真 AZ 故障／3.8 真重建／3.9 `--cluster-reset` 還原）：是否於 Demo 前執行 | （本項為 12-17 第二輪新增，原無選項文字） | **Demo 前不做**（12-17 第二輪拍板） | DoD 強度判準維持未驗證、列為風險；B.5「未做」改列風險取捨（非 Lab 權限限制） | 12-17 第二輪；docs/DECISIONS-DEMO.md §二.8 |

> **PD-1／PD-2／PD-3／PD-7 之 12-17 拍板結果**：PD-1＝(a) Kyverno admission 2＋background 1 放 worker（Lab 降級）；PD-2 fail-closed 測試有條件核准（在場／Lab 剛啟動／etcd 快照／≤15 分鐘／先停其他 agent／移除指令事先寫好）；PD-3 K＝1.2 只當內部【推定】、不算定價（1.14 可標「完成（係數推定）」）；PD-7 SNS 已確認（H1 完成）。細節見 `docs/DECISIONS-DEMO.md`。

### A.1-bis 已定案（12-17 第二輪拍板移入）

| # | 題目 | 12-17 拍板 | 原選項與建議 | 影響 | 來源 |
|---|---|---|---|---|---|
| PD-4 | **2.25 SLA 數字**：`sla-and-status.md` §2 之可用性目標（99.5%／99.9%）與補償比例仍為【推定】 | **已定案：不承諾**（再確認問卷 A10＝①；只有一台控制節點、Lab 階段 EC2 可能被停；待 2.29 三控制節點完成後再評估是否承諾與數字） | 原選項：① Phase 1 不承諾；② 99.5%＋99.9%；③ 其他（原建議①） | ToS 第 9 條；任何對外可用性承諾的法律責任；**B19（B 類）量測方法**待實作（原誤植「A19」，已於 v1.1 更正——A19 為 A 類 Tor relay 題，與 SLA 量測無關） | WORKPKG-LA §四.1；pending-decisions A10；12-17 第二輪（DECISIONS-DEMO §二.4） |
| PD-5 | **1.14 定價 v2 六方案**：依 $440.87/月 基準重算之建議價 shared-mini $0／std $49／pro $99／ded-linux $219／ded-gpu $869／ded-win2022 $299 | **已定案：不定價**（再確認問卷 A1＝③；Demo 不收費、3.10 成本模型未完成）；**$440.87／月只是 Lab 成本參考**，非定價依據；原建議價全部維持【推定】，商業化後再拍板 | 原選項：① 接受；② 要改；③ 不定價（原建議③） | `plans.yaml` `price_cents` 全 null；ToS 4.2「正式價格公告前不據以收費」持續生效；專屬方案機型（HO 綁定）拍板後價格必須重算 | WORKPKG-LR；12-17 第二輪（DECISIONS-DEMO §二.5） |
| PD-6 | **1.4／0.22／0.23 是否先在 Lab 實測**：問卷原標「做不到」（N6／N7），WAI 指示先用 LabInstanceProfile 實測 | **已定案：先實測**（維持原建議①），但前提：**先消 `ec2:RunInstances` 權限矛盾**——JO 實測 explicit deny（連 `--dry-run` 都拒）vs KH／NA 實測 DryRun 通過（E18／E19），須先重測確認現行實際授權（**已於 12-17 第三輪 RC3 重測消除**：隨需允許、Spot 顯式 deny——見本表下方註與 `docs/WORKPKG-RC3.md`；B.3 已同步更新）；ASG 啟動範本用 Lab 預建 profile `LabInstanceProfile`，不必建新角色；服務連結角色可建 | 原選項：① 先實測；② 延後到正式環境（原建議①）。SSM 實測確認 LabRole 已具 Cluster Autoscaler 全部 8 項 autoscaling 動作＋ec2 describe；「Lab 是否允許建 ASG」尚未驗證（JO dry-run 因 CLI 語法三次失敗停手，未觸及授權層） | 0.22／0.23（ASG 自動復原、cluster-reset）與 1.4（CA 實跑）矩陣狀態；0.23 含 `--cluster-reset` 還原驗證——**連動註記**：cluster-reset 部分是否亦依 PD-8「破壞性演練 Demo 前不做」延後，本次拍板未處理 | 問卷回覆 N6／N7；WORKPKG-JO、WORKPKG-LH、WORKPKG-HJ；12-17 第二輪（DECISIONS-DEMO §二.6） |

> **PD-6 前提已消除（12-17 第三輪，WORKPKG-RC3 實測）**：RunInstances 7 組 dry-run 矩陣證實矛盾解答為「**隨需允許、Spot 被 `policy/Pvoclabs2` 顯式 deny**」——JO 的「全 deny」是誤判（其 ASG 失敗實因 `aws autoscaling` CLI 無 `--dry-run` 旗標，未觸及授權層）。Lab 建 ASG／LT **允許**；CA manifests 已 apply 到 lab 集群並完成端到端 scale-up 實測；ASG 自動補機（0.22）實測通過；`--cluster-reset`（0.23 本體）依 PD-8 維持不做。細節與清理確認見 `docs/WORKPKG-RC3.md`。

### A.2 問卷回覆的 9 題暫緩項目（等商業化、有營運主體後再定）

> WAI 已答：Demo 階段只定「建得出來、跑得動」的事；收錢、法律、營運主體相關 9 題一律暫不定案。下表草稿值可留在文件，但**不公告、不當成承諾**。

| 題 | 題目 | 問卷回覆現況 | 何時拍板 | 來源 |
|---|---|---|---|---|
| A1 | 各方案價格 | ③ 不定價（Demo 不收費）；日後 $0 方案須搭配付款方式或身分驗證，避免挖礦／釣魚 | 商業化後、3.10 成本模型完成時 | 問卷回覆；WORKPKG-LR |
| A5 | 保留期限法規需求 | Demo 期間日誌一律 30 天；正式值由法務定（個資原則上目的消失即刪除） | 決定營運主體後 | 問卷回覆；pending-decisions A5 |
| A6 | 帳務保存年限 | 暫不定案；注意營利事業**憑證至少 5 年、帳簿至少 10 年**（帳簿憑證辦法 §26／27），選項「3 年」低於下限 | 商業化時依法定 | 問卷回覆；pending-decisions A6 |
| A14 | 金流服務商 | ⑤ 暫不決定；金流須以營運主體簽約；**12-17 第二輪拍板：Demo 不做付款流程，畫面標示「尚未開發」**（原「Demo 展示付款流程用金流商測試環境」說法作廢） | 營運主體決定後（原建議綠界優先，僅列候選、非承諾） | 問卷回覆；12-17 第二輪（`docs/DECISIONS-DEMO.md` §二.9）；OWNER-ACTIONS D1 |
| A15 | 法律主體名稱／統編／地址 | 暫不提供 | 商業化第一步（其餘法律項全等它） | 問卷回覆；OWNER-ACTIONS D6 |
| A16 | 準據法與管轄法院 | ① 只用於草稿（中華民國法律＋臺北地院） | 律師審閱時 | 問卷回覆；pending-decisions A16 |
| A17 | 責任上限／14 日通知期／18 歲門檻 | ① 只用於草稿（12 個月費用上限／14 日／18 歲） | 律師審閱時 | 問卷回覆；pending-decisions A17 |
| A18 | 律師審閱排程（4 份 legal 草稿） | ② 暫不排（不對外營運就沒有對外條款要審） | 商業化決定後、公告前 | 問卷回覆；OWNER-ACTIONS D6 |
| A20 | 濫用案件時限／申訴 7 日／覆核 10 工作日 | ① 只用於草稿，不公告 | 有外部使用者前 | 問卷回覆；pending-decisions A20 |

### A.3 OWNER-ACTIONS.md 的 D1–D6（拍板）與 B1–B6（親手做）— 含問卷回覆後狀態

| # | 事項 | 問卷回覆後狀態 | 備註 | 來源 |
|---|---|---|---|---|
| D1 | 金流服務商（1.47） | **暫緩**（A14＝⑤） | 原建議綠界 ECPay 優先、TapPay 備選；計費抽象層／回呼端點／ToS 4.6 全等此決定 | OWNER-ACTIONS D1 |
| D2 | Docker 訂閱等級（0.5） | **Demo 用免費個人帳號**（H5 會做：只讀 PAT）；Team／Business 訂閱延後 | 免費層有限流風險；0.15／1.34 上游來源 | OWNER-ACTIONS D2 |
| D3 | PSL 提交（0.6a） | **這階段不做**（H6） | PRIVATE 區要求網域剩餘註冊期 ≥2 年＋`_psl` TXT 常駐；等正式營運再送 | OWNER-ACTIONS D3 |
| D4 | 方案定價（3.10／A1） | **暫緩**（A1＝③） | 見 PD-5 | OWNER-ACTIONS D4 |
| D5 | Google 聯合登入（0.18） | **暫不開**（H3 不做） | Demo 只開 Email／密碼；要開需 OAuth client＋Cognito 4 硬前置 | OWNER-ACTIONS D5 |
| D6 | 法律文件生效前提（A15–A18） | **全部暫緩** | 見 A.2 | OWNER-ACTIONS D6 |

| # | Blockers（親手做） | 狀態（問卷回覆） | 要做什麼 | 來源 |
|---|---|---|---|---|
| B1／H1 | **SNS 確認信 ×2**（platform-alerts＋abuse-alerts） | **會做，最急** | 未確認訂閱 **48 小時後自動刪除**；不要直接點連結（郵件掃描可能誤觸退訂），改複製 `Token=` 值用 `aws sns confirm-subscription … --authenticate-on-unsubscribe true` 確認 | OWNER-ACTIONS B1；WORKPKG-CI、WORKPKG-EM |
| B2／H2 | Cloudflare API token | **會做** | 「Edit zone DNS」範本、資源只選 `hwyuan.uk`、設來源 IP 限制＋到期日；以 `TF_VAR_cloudflare_api_token` 傳入、**不入庫**；apply 前先看 plan 有無刪除既有紀錄 | OWNER-ACTIONS B2；WORKPKG-B |
| B3／H3 | Google OAuth client | 不做（D5＝暫不開） | — | OWNER-ACTIONS B3 |
| B4／H4 | AWS Academy Lab 重啟 | **會做**（每次開工前） | 階段結束執行中 EC2 可能被停；重啟後等節點全 Ready、更新 Lab 暫時憑證；Demo 當天提早啟動 | OWNER-ACTIONS B4；WORKPKG-DN |
| B5／H6 | PSL 提交確認 | 不做 | — | OWNER-ACTIONS B5 |
| B6／H5 | Docker Hub 帳號＋PAT | **會做**（免費帳號、只讀權杖） | Secrets Manager 名稱以 `ecr-pullthroughcache/` 開頭，內容 `username`＋`accessToken`，與快取規則同帳號同 Region | OWNER-ACTIONS B6；WORKPKG-LE 上游 phase0-baseline §0.5 |

### A.4 docs/ops/pending-decisions.md：A 類 21 條／B 類 22 條

- **A 類（須使用者拍板，21 條）**：問卷回覆已定案 **12 條**——A2 保留三級、A3 Lab 先用可開機型、**A4 允許多 namespace（每 compose 堆疊一個 `t-<用戶>--<堆疊>`，依 ADR 42，與原建議相反）**、A7 不加 Object Lock、A8 冷静期 30 天（做成可調）、A9 子網域回收 30 天、A10 不承諾 SLA、A11 狀態頁 Lab 暫緩、A12 僅工作日（Demo 不對外）、A13 email only、**A19 Tor relay／公開 resolver 一律禁止（與原建議相反）**、A21 不用分析 cookie。其餘 **9 條暫緩**見 A.2。全文與選項：`docs/ops/pending-decisions.md` §A。（來源：pending-decisions A1–A21；問卷回覆）
- **B 類（工程可實測定案，22 條，不需逐項拍板）**：B1 配額數值、B2 Windows 映像大小、B3 映像准入實作、B4 plan-controller 路徑、B5 DB 欄位、B6 ECR 未拉取刪除 30 天、B7 EBS／RDS 保留 7 天、B8 日誌資源定名、B9 audit purge 實作、B10 存取日誌納入保留、B11 CNI 頻寬 annotation、B12 OpenCost 網路歸戶、B13 費用異常門檻、B14 Budgets tag filter、B15 通知管道、B16 每日成本報表、B17 匯出 API 對齊、B18 映像／備份匯出（Phase 2）、B19 SLA 量測方法、B20 覆核人層級、B21 案件編號頁面、B22 行銷同意機制。定案後回填公告即可。（來源：pending-decisions B1–B22）

### A.5 WORKPKG-KJ 未決清單（第十版彙整，8 項）

> 12-17 第二輪註：第 1 項「owner 待決」4 件已全部拍板——1.48 email 確認（PD-7 SNS 已確認）、1.14 定價係數（PD-3 K＝1.2 只當內部【推定】）、1.16 升等路徑（PD-1＝(a)＋PD-2 有條件核准）、2.25 SLA 數字（PD-4 不承諾）；見 `docs/DECISIONS-DEMO.md`。以下原清單保留為歷史記錄。

1. **owner 待決**：1.48 email 確認、1.14 定價係數 K＝1.2 拍板、1.16 升等路徑（Quiet window）、2.25 SLA 數字拍板。
2. **環境阻塞**：1.29 GPU（explicit deny）、1.65 CloudFront（Lab 拒絕）、1.3／1.8／1.10 無 IRSA、2.9 Spot Fleet（IamFleetRole invalid＋不能建 IAM role）、2.14 Image Builder／IAM role（AccessDenied）。
3. **代碼缺陷待修**：1.30 `create_target_group` 缺 VpcId（真實環境必失敗）、1.51 descheduler repo policy no-op、1.21b hostname 修正版 OCI 重推受阻、1.40 attach interactive 501。
4. **未執行之實測**：0.8 並發 apply 鎖競爭、2.11 之 2,000 App＋ServiceMonitor、2.12 Terraform 變數化 staging、3.5 真實停機、3.6 真 AZ 故障、3.8 真重建、0.24 每日 EBS 快照／跨區 token／24 份保留、1.36a 多 registry＋自簽 CA。
5. **GitOps 缺口**：1.37／1.38 ArgoCD 無 repositories／Applications；1.2 root app automated sync 未驗。
6. **殘留未開始**：0.5、0.6a。
7. **未及深抽之包**：KB、HE、JY、IR、IV、KZ 等（升等判定需後續輪次補抽）。
8. **紀律建議**：任何升等作業同步重算統計表，避免落後。

（來源：WORKPKG-KJ §三）

---

## B. Lab 硬限制（Learner Lab 做不到的事）

### B.1 運算與執行個體

| 限制 | 影響 | 證據 |
|---|---|---|
| **GPU／ML 機型全數 explicit deny**：11 種（g4dn.xlarge／2xlarge／4xlarge、g5.xlarge／2xlarge、g6.xlarge、g6e.xlarge、p2.xlarge、p3.2xlarge、p4d.24xlarge、inf1.xlarge）皆被 `policy/Pvoclabs2` 拒；控制組 t3.large／t3.medium allowed；deny keyed on 機型、與 AMI 無關；機型在 us-west-2 有供貨（政策問題非供貨問題） | 1.29 GPU 節點實測不可行；**GPU 節點不做（N2）**，替代＝一般節點掛 GPU 池標籤＋taint 只驗證排程規則；集群端 nvidia RuntimeClass／device plugin 骨架已就緒，正式環境補節點即可驗證 | WORKPKG-KN；問卷 N2 |
| **機型只能 nano–large**：t3／m5／c5／m8i／g4dn 之 xlarge 以上全拒；large／medium（含 Graviton t4g／c6g／c7g）allowed | 規劃中的控制節點 m8i.2xlarge、工作節點 m8i.xlarge **都超過上限**；1.25 專屬節點 apply 待 AMI＋配額裁決 | STATUS-MATRIX 硬限制清單 #3；問卷回覆 |
| **EC2 數量／vCPU 上限**：問卷回覆（2021 版服務說明）載同 Region ≤32 vCPU、≤9 台；LK 實測 `describe-account-attributes` 回傳 **max-instances=20、max-elastic-ips=5**（舊文件「9 台／32 vCPU」屬推定） | 集群規模（1 控制＋3 工作＋KVM 節點）已貼近上限；配額無法從 API 精讀（見 B.3 Service Quotas），**以 Lab 實測值為準** | 問卷回覆；WORKPKG-LK；STATUS-MATRIX 硬限制 #6 |
| **Region 只有 us-east-1 與 us-west-2**：Region 等於已決定；us-west-1 `backup:CreateBackupVault` → AccessDenied（us-east-1 允許） | 2.1b 跨 Region DR 只能 west→east；多 Region 架構免談 | 問卷回覆；WORKPKG-LC |
| **工作階段結束時執行中 EC2 可能被停止**；重啟後公有 IP 可能改變 | 集群會跟著停；每次開工前須重啟 Lab、等節點全 Ready、更新 Lab 暫時憑證；Demo 當天提早啟動 | 問卷 H4；OWNER-ACTIONS B4 |
| **唯一控制節點容量耗盡**：CPU requests 1585m／1600m（99%、剩 15m），NoSchedule taint | Kyverno「3 副本釘控制節點」物理不可行（1.16 DoD 第 1 項）；任何需控制節點容量的元件都放不下 | WORKPKG-LU §二 |
| **跨帳號不可能**：Lab 為單一帳號、不能建跨帳號 trust role | 2.1b 跨帳號備份維持「生產環境任務」結論；2.29 三控制節點（選做）超出 Lab | WORKPKG-LC；問卷 N6 |

### B.2 IAM 與角色

| 限制 | 影響 | 證據 |
|---|---|---|
| **`iam:CreateRole`／`iam:CreateUser` implicitDeny（Pvoclabs1）**；IAM 寫入全拒（連 `iam:GetPolicy` 都被拒）；帳號內僅 `LabInstanceProfile`（→`LabRole`）與 EMR 預設 profile | **0.9 GitHub OIDC、0.19 節點角色、1.2a 自架 IRSA 全部不可行（N1）**；失去 per-node 最小權限設計。IRSA 替代：IMDSv2 設必填＋hop limit 1 擋住租戶 Pod 拿 LabRole；平台元件用 hostNetwork 跑控制節點【待實測】 | STATUS-MATRIX 硬限制 #1；WORKPKG-A、WORKPKG-AI；WORKPKG-LH；問卷 N1 |
| **Spot Fleet 雙重阻塞**：`request-spot-fleet` 回 `IamFleetRole is invalid`＋不能建 IAM role；帳號內 **0 個 ASG**、cluster-autoscaler 未部署、5 台節點全手工 On-Demand | 2.9 Spot 共享池實作不可能；priority expander 設計已 dry-run 通過（未 apply）；NTH 中斷處理需 SQS＋IAM role 同阻塞 | WORKPKG-JO |
| **Image Builder 全拒**：`imagebuilder:ListImagePipelines`／`ListImageRecipes` 等任何 action 均 AccessDenied（連讀取都不行）；所需 service role／build instance profile 建不了；LabRole 不含 Image Builder／Inspector 權限且無法 attach 新 policy | 0.20a／2.14 之 AMI 烘焙與 SSM token 交付不可行；模組定位＝**程式碼完成＋validate 通過、未 apply**；Windows AMI 烘焙改走替代路徑（未執行） | WORKPKG-LE；WORKPKG-KH §一 |
| **服務連結角色可以建**（問卷 N7 註记）；ASG 啟動範本用 LabInstanceProfile 就不必建新角色 | 0.22／0.23／1.4 從「做不到」改判「**待實測**」——見 PD-6 | 問卷回覆 N6／N7；WORKPKG-LH |

> 註：本表原「hop limit 現況偏差」乙列已依 12-17 第二輪拍板改列**待修安全問題**（非 Lab 硬限制），移至 §C.1。

### B.3 被拒的服務與 API

| 限制 | 影響 | 證據 |
|---|---|---|
| **CloudFront 整個服務不可用**：`cloudfront:ListDistributions`／`CreateDistribution` 皆 AccessDenied（identity policy 無任何 cloudfront action） | 1.65 部署面不可行（S3 bucket 已建、terraform plan 就緒未 apply）；替代＝`site/` 包成靜態映像從商店流程部署為 `site-<用戶>.apps.hwyuan.uk`，安全標頭改在映像內網頁伺服器加；`status.hwyuan.uk` 正式狀態頁暫緩（A11） | WORKPKG-KY；問卷 N4 |
| **`ec2:RunInstances` 權限——第二輪標【待實測】，12-17 第三輪 RC3 重測已消矛盾**：**隨需 RunInstances 允許**；**Spot 遭 `policy/Pvoclabs2` 顯式 deny**；WORKPKG-JO 之「全 deny（連 `--dry-run` 都拒）」為**誤判**（其 ASG 失敗實因 `aws autoscaling` CLI 無 `--dry-run` 旗標、`Unknown options`，未觸及授權層）；WORKPKG-KH／NA 之「LT／RunInstances DryRun 通過（E18／E19）」正確；`DescribeSpotPriceHistory`、`pricing:GetProducts` 仍拒 | 0.22 ASG 自動補機**實測通過**（RC3 實建 ASG＋LT、端到端 scale-out＋CA 驗證）；`--cluster-reset`（0.23 本體）依 PD-8 維持不做；Spot 仍不可用；Spot 定價無法在帳號內複驗；Launch Template 建立**允許**；判讀以 `docs/WORKPKG-RC3.md` §二為準 | WORKPKG-RC3（重測消矛盾）；WORKPKG-JO（歷史記錄，已加更正註記）；WORKPKG-KH E18／E19；WORKPKG-NA；WORKPKG-LP（pricing 拒）；12-17 第二輪 PD-6、第三輪 RC3 |
| **DNS Firewall／GuardDuty Runtime Monitoring／SES**：`route53resolver` AccessDenied；detector 狀態 DISABLED；`ses:GetAccount`／`ListEmailIdentities` AccessDenied | N5 整組不做（Demo 不開放陌生人註冊、濫用風險低）；註冊驗證信改用 Cognito 內建寄信（有每日上限）；**商業化前必補** | WORKPKG-ID、WORKPKG-HB（問卷 N5 引用） |
| **AMP 與 Service Quotas 被拒**：`aps:ListWorkspaces` denied；`servicequotas:GetServiceQuota`（ec2/L-1216C4A1）AccessDenied | EC2 vCPU／EIP／NLB／ACM 配額**無法從 API 讀取**；OpenCost 自建作為 AMP 替代（不依賴 APS） | STATUS-MATRIX 硬限制 #6；docs/decisions.md §六.3；WORKPKG-LK；WORK-BREAKDOWN-REMAIN |
| **`sts:DecodeAuthorizationMessage` 被拒** | 無法解碼 deny 細節，僅能從錯誤訊息的政策 ARN（Pvoclabs2／Pvoclabs1）定性 | WORKPKG-KN |
| **Route 53 hosted zone 不確定**：simulate 顯示 allowed 但不評估 SCP；先前 Lab 經驗為不可建 | 0.14 委派記錄列未解決；正式執行第一步應先建一個 zone 驗證 | STATUS-MATRIX 硬限制 #4 |
| **root 治理項不適用**：無 root 存取，root MFA／Identity Center／CloudTrail／Budgets 不適用或 API 被拒 | 0.4 帳號基線之治理項需正式帳號執行；Lab 僅帳號盤點（唯讀）已實測 | docs/phase0-baseline.md §0.4；docs/decisions.md（WORKPKG-LK／MZ） |

### B.4 網路與位址

| 限制 | 影響 | 證據 |
|---|---|---|
| **公網 IP 為自動配發、非 EIP；重開 instance 即變**（短時間兩輪全變：control 44.247.27.229→44.251.163.29、worker 184.35.35.55→34.222.228.228 等）；EIP 上限 5 個（account attributes 實測） | 硬編碼 IP 的腳本／文件／kubeconfig 全失效；rke2 `tls-san` 與 SG 6443 白名單綁特定 IP，重開即失效；掃描腳本應改動態查詢；文件引用節點位址以 `aws ec2 describe-instances` 為準（**公網 6443 暴露本身已改列待修安全問題，見 §C.2**） | WORKPKG-EE；BACKLOG BL-056；WORKPKG-A §七.7；WORKPKG-LK |
| **KVM 節點（第 5 節點 `hwyuan-worker-kvm`）不在 terraform 管理內**（手工建立） | Lab 重設後成本基準變動：4 節點情境 ≈$363.61/月（$440.87−$77.26）；pricing v2 共享價可能須下修；IaC 重構需正視 | WORKPKG-LR §三.3；lab/IMG-COMPAT-2 |
| **全節點 DiskPressure 風險**（根碟 28–30 GiB，曾見 86–93%） | 3.1 隔離測試 BLOCKED、3.7 壓測中斷；磁碟清理為續測前置 | STATUS-MATRIX 附註；lab/ 量測檔 |

### B.5 破壞性演練未做（DoD 強度判準未驗證）——PD-8：Demo 前不做

> **12-17 第二輪 PD-8 拍板：破壞性演練 Demo 前不做**（3.5／3.6／3.8／3.9，含完整 `--cluster-reset` 還原）。下表「未做」諸項因此屬**風險取捨**、非 Lab 權限限制；DoD 強度判準維持未驗證，Demo 後或正式環境再評估。

| 限制 | 影響 | 證據 |
|---|---|---|
| **3.5 真實停機未做**：僅 cordon 10 分 07 秒零失敗之非破壞性代理演練 | DoD 強度判準未驗證，維持「部分」 | WORKPKG-KJ §2.3（IK） |
| **3.6 真 AZ 故障演練未做** | 同上 | WORKPKG-KJ §2.3（JI） |
| **3.8 真重建未執行**：DRY_RUN 全程 RC=0 | 同上 | WORKPKG-KJ §2.3（LI） |
| **3.9 資料還原**：etcd＋Velero restore dry-run 通過；**完整 `--cluster-reset` 還原未做——12-17 第二輪 PD-8 拍板：Demo 前不做（風險取捨；原記「Lab 不允許」，權限面實屬未驗證、非已證實之 Lab 限制）**；無 etcd-s3 快照管線、無跨 Region token | 0.23 之「終止控制節點→ASG 補機→掛回資料卷→`--cluster-reset` 恢復」未驗證；流程已設計（`runbooks/control-node-replacement.md`）；與 PD-6 之 0.22／0.23 實測連動（cluster-reset 部分是否亦依 PD-8 延後，本次拍板未處理） | WORKPKG-KJ；lab/CONTROL-RECOVERY §6；lab/DR-TEST；12-17 第二輪 PD-8 |

### B.6 Windows 系列與其他環境限制

| 限制 | 影響 | 證據 |
|---|---|---|
| **Windows 節點不存在**：集群 5 節點全 linux/amd64；2.14 Image Builder／IAM role AccessDenied（見 B.2）；**2.13 已做**——servercore＋nanoserver 已自 MCR 匯入 ECR `mirror-public/windows/`（digest 完整保留；可靠路徑＝Python registry API blob 級複製，crane 本機 SIGSEGV、Linux docker 解包失敗） | 2.13 完成；2.14 完整 DoD 遭 IAM 阻塞；2.16 萬事俱备只欠 Windows 節點；2.15 真阻塞＝canal＋無節點；2.17–2.21 缺口見 `docs/windows/` v0.3 §15（windows-validate 已 CEL 化部署 READY=true，但尚無「非 2022 os.version 拒絕」規則、generic-app 防呆未實作） | WORKPKG-KH；WORKPKG-NA；WORKPKG-LE |
| **STS 暫時憑證會過期**；Lab session 結束、憑證撤銷之狀態曾發生後又恢復 | 所有 AWS 操作前須確認 `[hwyuan]` profile 有效；重啟 Lab 後更新憑證 | STATUS-MATRIX 硬限制 #8；WORKPKG-LF；問卷 H4 |
| **Kata 量測全為 NV 虛擬實例（Nitro L0 內 L1）語境** | 不可與 bare metal 直接對比；bare metal 切換決策無證據基礎（PD-3 之依據）；巢狀虛擬化在 Lab 可開機型上的可用性，問卷要求列第一個實測 | WORKPKG-LP；WORKPKG-JU；問卷回覆 |
| **ECR 端點為 us-west-2、token 區域綁定**：用 us-east-1 端點取的 token 在 registry API 層判 invalid | 後續 agent 易重踩；文件須標明 region | WORKPKG-KH §2.1 |
| **Lab 降級不得變成正式設計**（問卷原則）：N1／N4 之替代做法（LabInstanceProfile、site 映像部署）皆標「Lab 降級」 | 商業化時須全部改回正式設計（IAM 角色、CloudFront 等） | 問卷回覆 |

---

## C. 待修安全問題（12-17 第二輪拍板改列：非 Lab 硬限制）

> 以下 2 項原列於 B 節（Lab 硬限制），依 12-17 第二輪拍板改列**待修安全問題**移至本節：兩者皆屬可修正的設定／架構選擇，非 Lab 能力限制。

| # | 項目 | 現況 | 修正方向 | 來源 |
|---|---|---|---|---|
| C.1 | **IMDS hop limit=2 與 DoD 不符**（原 B.2「hop limit 現況偏差」列） | MX 實測 worker IMDSv2 required ✅，但 hop limit=2、與 DoD「hop limit 1」不符；現況 2 跳，租戶 Pod 可能仍取到 LabRole token | 依 DoD 收緊節點 LT hop limit 至 1；**連動註記**：CA 容器需 hop ≥2 才能經 IMDS 取得節點角色 credentials（IRSA 於 Lab 不可用，WORKPKG-LH §五），收緊時須同時決定 Lab CA 替代方案或修 DoD 文字 | WORKPKG-MX §一.3；WORKPKG-LH §五；WORKPKG-AP #8 |
| C.2 | **公網 6443（K8s API／rke2 supervisor 埠對公網暴露）**（原列於 B.4 影響欄） | SG `sg-0a0ded879f15b2787` 對公網 IP 開 6443／9345（現為白名單 `140.245.120.154/32`，設計上之維運通道）；白名單外 IP 之重掃待做 | 收緊 SG 白名單或改走私人端點；並與 B.4「公有 IP 重開即變」（白名單隨重開失效）並一併納入 gitops／動態管理 | WORKPKG-EE；docs/pentest/RESULTS.md 基線；EXPOSURE-SCAN.md |

---

## 使用規則

1. 本檔是索引，不是決策記錄：**Demo 階段 PD 拍板記錄於 `docs/DECISIONS-DEMO.md`（12-17 第二輪，PD-1～PD-8＋A14）**；其他拍板結果寫入 `docs/DECISIONS-LOG.md` 與對應文件（A 類回填【待確認】標記、B 類實測定案後回填）。
2. 任何【推定】值（定價、SLA、配額、保留天數）在拍板前不得对外承諾。
3. Lab 降級項目（B 節）於正式環境必須逐項改回正式設計；改回清單見問卷回覆「若之後要商業化，上線前要補的事」。
