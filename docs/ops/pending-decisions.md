# hwyuan Cloud 待確認決策總表（pending decisions）

> 版本 v1.1｜2026-12-16（WORKPKG-OD 對照修訂：B3／B4／B9／B17 現況更新）｜v1.0 來源：`docs/ops/` 5 份與 `docs/legal/` 4 份草稿中所有【待確認】／【待律師】／【推定】項目之集中整理。
> 用途：一次性拍板表。每項含編號、項目、出處、選項、建議值、影響。
> 分類：**A 必須由使用者（營運者）拍板**（涉及金錢、法律承諾、對外承諾、產品方向）；**B 我們可推定或實測定案**（工程實測、成本模型推算即可收斂，不需使用者逐項確認，但定案後公告）。
> 注意：本表不定案任何對外承諾；A 類未拍板前，相關文件維持【草稿】狀態。

## A. 必須由使用者拍板

| 編號 | 項目 | 出處 | 選項 | 建議值 | 影響 |
|---|---|---|---|---|---|
| A1 | 各方案價格與計費單位 | `plans-and-quotas.md`（待 3.10 成本模型）、`terms-of-service.md` 第 4 條 | 自由定價／成本加成／市场比價 | 待 3.10 完成後由使用者定價；`plans.yaml` 之 `price_cents` 現全部 `null` | 正式收費前提；ToS 第 4.2 條「正式價格公告前不據以收費」 |
| A2 | 方案命名與分級（是否保留 shared-mini/std/pro 三級） | `plans-and-quotas.md` §7 | 保留三級／整併為兩級 | 保留三級（與信任分級、`plans.yaml` 已實作之 schema 一致） | 影響 console 方案選擇器、文件、plans.yaml 代號 |
| A3 | 專屬節點機型與 GPU 數量 | `plans-and-quotas.md` §7 | 依成本模型選型 | 待 3.10 成本模型（Learner Lab 降級值不可作為正式依據） | 專屬方案配額上限、ded-gpu/ded-win2022 之实际可用 |
| A4 | 單租戶是否允許多 namespace | `plans-and-quotas.md` §3 | 允許／不允許（每租戶一個 namespace） | 不允許（配額與清除流程均以 namespace 為單位，簡化 2.24 刪除流程） | 配額模型、帳務歸戶、帳號刪除清除範圍 |
| A5 | 保留期限之法規需求（個資法、商業會計、稅務） | `retention-policy.md` §2、§6 | 30 天／90 天／1 年／3 年／5 年 各類分別定 | 需法務確認後回填；帳務紀錄建議至少 3 年（不臆測更長） | 2.23 DoD 之法務前提；privacy-policy §4 保存期間 |
| A6 | 帳務紀錄保存年限是否需 5 年或更久 | `retention-policy.md` §6 | 3 年／5 年／其他 | 待法務；不自行推定 | 計量／帳務資料「不自動刪除」之定案 |
| A7 | CloudTrail S3 是否加 Object Lock（WORM） | `retention-policy.md` §6 | 加／不加 | 不加（成本與複雜度高；法律保全以第 5 節 legal hold 程序取代），除非法務要求 | 稽核日誌不可篡改承諾的強度 |
| A8 | 刪除帳號之冷靜期天數 | `account-deletion.md` §8 | 7／14／30 天 | 30 天（現行草稿值，給租戶充分反悔期） | 刪除流程時序；ToS 第 10 條 |
| A9 | 子網域回收天數（與 PSL 申請之關係，0.6a） | `account-deletion.md` §8、decisions.md 第 5 項 | 7／30／60 天 | 30 天（現行草稿值） | 子網域再利用、PSL 申請排程 |
| A10 | 是否承諾 SLA、目標值與補償比例 | `sla-and-status.md` §6 | 不承諾（Phase 1）／99.5%＋99.9%／其他 | Phase 1 不承諾；2.29 三控制節點後再公告（decisions.md 第 19 項既定） | ToS 第 9 條；任何對外可用性承諾的法律責任 |
| A11 | 狀態頁網域與靜態頁架構 | `sla-and-status.md` §6 | `status.hwyuan.uk`＋CloudFront／Cloudflare Pages／Route 53＋S3 | 正式環境用 CloudFront；Learner Lab 期間暂缓 | 2.25 DoD 之「公開狀態頁」落點 |
| A12 | 支援窗口與是否提供 24×7 付費支援 | `sla-and-status.md` §6 | 仅工作日／24×7 | 工作日 09:00–18:00（Asia/Taipei）；abuse 收件 24×7（自動收件、人工限時） | 客服人力成本；SLA 補償連動 |
| A13 | 是否建置 console 工單系統與檢舉表單 | `sla-and-status.md` §6、`abuse-report-process.md` | 建置／email only | email only 起步（abuse@ 已可收）；工單系統延後 | 2.25 支援管道、濫用檢舉流程之自動化程度 |
| A14 | 金流服務商 | `terms-of-service.md` 第 4.6 條、`privacy-policy.md` §4、decisions.md 第 10 項 | 各金流商比較 | 待評估（影響發票、退款、個資處理條款） | ToS/privacy 之法務條文、計費 webhook 實作 |
| A15 | 營運者法律主體名稱、統一編號、地址 | `terms-of-service.md`、`privacy-policy.md` | — | 使用者提供 | 個資法第 8 條應告知事項；所有 legal 文件生效前提 |
| A16 | 準據法與管轄法院 | `terms-of-service.md` §14 | 中華民國法律＋臺北地院／其他 | 中華民國法律＋臺北地院（現行草稿） | ToS 效力；需律師確認 |
| A17 | 責任上限、條款變更通知期（14 日）、18 歲門檻 | `terms-of-service.md` 草稿待確認事項 | 各為【推定】 | 12 個月費用上限／14 日／18 歲（現行草稿值） | 需律師審閱確認 |
| A18 | 律師審閱排程（4 份 legal 草稿） | `docs/legal/` 全部 | — | 上線公告前完成；在此之前不得對外公告 | 0.6 DoD；所有對外生效文件之前提 |
| A19 | Tor relay／公開 resolver 等高风险用途：一律禁止或事前核准 | `acceptable-use-policy.md` 草稿待確認事項 | 禁止／個案核准 | 個案核准（現行草稿：需事前書面核准） | AUP 條文；高價值客戶之彈性 |
| A20 | 濫用案件 P1–P3 時限、申訴期限（7 日）、覆核時限（10 工作日） | `abuse-report-process.md` 草稿待確認事項 | 各為【推定】 | 24h／3 工作日／5 工作日初判；7 日申訴；10 工作日覆核（現行草稿值） | 檢舉流程對外承諾；需與 AUP 處置表一致 |
| A21 | 介紹網站是否使用分析 cookie | `privacy-policy.md` §9 | 使用（需同意機制）／不使用 | 不使用（最小化個資蒐集）；若使用需先公告並取得同意 | privacy-policy 條文；網站實作 |

## B. 我們可推定或實測定案（不需逐項拍板，定案後回填公告）

| 編號 | 項目 | 出處 | 收斂方式 | 建議值／現況 | 影響 |
|---|---|---|---|---|---|
| B1 | 各方案配額數值（CPU／記憶體／Pods／埠數） | `plans-and-quotas.md` §7 | 2.27–2.28 benchmark＋3.10 成本模型 | 現行 `plans.yaml` 已含【推定】值，schema 已驗證（`plans_data.py`） | 方案文件與 plans.yaml 同步回填 |
| B2 | Windows 映像實際大小（决定 ded-win2022 映像上限） | `plans-and-quotas.md` §7 | 2.13／2.21 實測 | 現行草稿 10 GiB【推定】 | 准入政策阈值 |
| B3 | 映像大小准入檢查（Kyverno／VAP）實作 | `plans-and-quotas.md` §5.3 | 於 `hwyuan-gitops/KYVERNO-CLI-TESTS.md` 補測試後回填 | API 層已有 `quotas.py` 之 image/volume 上限檢查（422）；集群准入框架已落地（WORKPKG-LN：Kyverno CEL 5 條＋既有 8 條 VAP 真 apply、READY=true、enforcement 實測生效），但映像／卷**大小檢查規則**尚未寫入 CEL／VAP 政策 | 2.22 DoD 之「映像大小上限」強制點 |
| B4 | 方案變更自動套用之 reconciler／控制器路徑 | `plans-and-quotas.md` §6 | 實作 plan-controller 時定案 | plan-controller 已實作且經集群實測（WORKPKG-CJ→FN→HO→KD：`render／patch／apply`、dry-run 預設；KD 於 ns `t-kd22-apply` 真套用 6 方案全 exit 0、38 tests passed）；殘餘缺口：reconciler／GitOps **自動觸發**未實作（需人工 `apply --execute`，KD 未解 #1）、既有租戶 ns 舊 `tenant-quota`／`tenant-defaults` 未遷移 | 「變更方案時自動套用」之 DoD 缺口（已由「無 controller」收窄為「無自動觸發＋未遷移」） |
| B5 | DB 欄位名（`tenants.plan` 等） | `plans-and-quotas.md` §6.2 | 以 `models.py` 為準 | 實況：`Tenant` 無 plan 欄位；配額以 `quota_apps/quota_cpu/quota_memory_mb` 表示 | 需 migration 或沿用 quotas 模型 |
| B6 | ECR 未拉取映像刪除天數 | `retention-policy.md` §2、§3.5 | 依 architecture 建議定案 | 30 天（現行草稿值） | ECR lifecycle policy |
| B7 | EBS 快照／RDS 自動備份保留天數 | `retention-policy.md` §3.5 | 依成本與還原需求定案 | EBS 7 天、RDS 7 天（Lab 現況 backup 為 1 天，正式環境需調高） | 備份策略；DLM/RDS 設定 |
| B8 | Loki／Flow Logs／CloudTrail 之實際 bucket／log group／config 名稱 | `retention-policy.md` §3、§6 | IaC 建立時定案（多數尚在 placeholder） | 見 §4 驗證指令；名称待 infra 落地 | 保留規則無法下達 until IaC 定名 |
| B9 | audit_logs 之實際 purge 實作（partition／批次刪除） | `retention-policy.md` §3.4 | 已實作（WORKPKG-IN＋MN，見 retention-policy §6） | `created_at` 索引已補、`retention_policies`／`purge_runs` 表已建（migration `f5e6d7c8b9a0`）；purge CLI＋背景執行緒（opt-in）＋CronJob manifest `hwyuan-gitops/platform/retention-purge/` 已落地；dry-run 預設、legal hold 回 409；26 測試（全量 550 passed）。殘餘：Loki／S3／CloudWatch 類別由 infra 端執行（B8）；CronJob 映像暫用 `:latest`，正式發布建議錨定 digest | 2.23 DoD「刪除規則定案並設定」（应用層已收斂；infra 端與法規年限待） |
| B10 | 介紹網站與 console 存取日誌是否納入保留政策 | `retention-policy.md` §6 | 工程評估（Cloudflare log pull 成本） | 建議納入 90 天；待 B8 定案 | 保留表完整性 |
| B11 | CNI bandwidth annotation（rke2-canal 出網頻寬） | `cost-protection.md` §7 | 實測 | 不確定 canal 支援 `kubernetes.io/egress-bandwidth`；替代：OpenCost 軟上限 | 2.26「出網流量上限」之硬上限層 |
| B12 | OpenCost 共享池網路成本歸戶與 NAT 分攤 | `cost-protection.md` §7 | OpenCost Allocation API 實測 | 不確定；先用 namespace 標籤粗歸戶 | 2.26 精確計費與異常偵測門檻 |
| B13 | 費用異常門檻（日 30%、小時 3 倍、US$5） | `cost-protection.md` §4 | 3.10 成本模型＋上線後調整 | 現行草稿值；`cost_guard.py` 已實作單一固定門檻（月 500 TWD、出網 100GB、埠 20），可 per-tenant 覆寫 | 2.26 DoD「費用異常時暫停並通知」已有程式碼落點 |
| B14 | AWS Budgets tag filter 語法與 cost allocation tags 啟用權限 | `cost-protection.md` §7 | AWS 帳號權限確認＋文件核對 | Learner Lab 權限待確認 | 2.26 DoD「Budgets 依方案分類告警」 |
| B15 | 通知管道（email 範本、console 橫幅）與恢復審核流程 | `cost-protection.md` §7 | 實作 notifications 服務時定案 | `cost_guard.py` 已留 `notify` callback 接口；suspend 流程見 `suspension.py` | 暫停後之租戶溝通 |
| B16 | 每日成本報表給營運者 | `cost-protection.md` §7 | 工程實作（OpenCost 報表） | 建議上線後第一季再加 | 營運效率，非阻塞 |
| B17 | 匯出 API 路徑與格式、匯出檔 7 天保存 | `account-deletion.md` §8 | 以已實作之 `/v1/export` 為準 | 實況：`GET /v1/export`（同步 JSON，非 job 制）；`account-deletion.md` §3.3 已由 WORKPKG-OD 對齊（job 制改列 Phase 2 演進選項）；殘餘：下載包結構、匯出檔 7 天保存未實作 | 2.24 DoD「租戶可匯出應用設定」（API 已收斂；打包機制待） |
| B18 | 是否提供映像檔匯出、備份匯出（Phase 2） | `account-deletion.md` §8 | Phase 2 自助備份（2.1a）完成後定 | 現行不提供映像匯出；備份匯出待 Phase 2 | 2.24 DoD「備份」部分 |
| B19 | SLA 量測方法（blackbox exporter 部署） | `sla-and-status.md` §6 | 工程實作 | 外部探測每分鐘＋Traefik 指標（現行草稿） | SLA 數字可信度 |
| B20 | 覆核人與營運者決策層級 | `abuse-report-process.md` 草稿待確認事項 | 營運者自定 | 建議：營運者本人為最終覆核人（Phase 1 人力有限） | 申訴流程之公正性表述 |
| B21 | 是否提供案件編號查詢頁面 | `abuse-report-process.md` 草稿待確認事項 | 工程評估 | 不提供（email 回覆即可） | 檢舉人體驗 |
| B22 | 行銷訊息之同意機制與撤回方式 | `privacy-policy.md` 草稿待確認事項 | 配合金流／CRM 選定 | Phase 1 不發行銷訊息（最小化） | privacy-policy 條文 |

## 使用規則

1. A 類拍板後：回填對應文件之【待確認】標記，並在本表標記「已定案＋日期＋決定值」。
2. B 類實測定案後：同上回填；不需等待使用者，但涉及對外數字者仍須公告。
3. 本表與 `docs/legal/` 之「草稿待確認事項」章節互相參照；legal 文件生效以 A15、A16、A17、A18 定案為前提。
4. 不得將本表任何【推定】值直接對外承諾。
