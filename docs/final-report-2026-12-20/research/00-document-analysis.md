# 附件文件分析：hwyuan Cloud 雲端服務期末報告 — 專案需求與目前進度總結

分析時間：2026-12-20 17:38（台北時間）
分析者：root agent（MCode），搭配 3 個背景 worker agent 分工查證

## 一、這份文件是什麼

一份「課程期末報告製作專案」的 Why / Process / Problems / 需求 / 章節規劃 / 待辦清單總結。
核心目標：把原本《網站系統建置與規劃3A》的 Canva 簡報（hwyuan Cloud 多租戶應用共享平台），改寫成「雲端服務」課程的期末 PPT，重心從系統功能轉向 AWS 架構、Well-Architected 六大支柱、真實成本分析與實作證據。

文件自己講明的最高優先事項：
> 「目前最優先的工作不是製作 PPT，而是成功讀取 GitHub，完成技術資料與成本資料的查證。」

## 二、剛剛實測的外部連結狀態（2026-12-20 17:37 台北）

| 目標 | 文件說法 | 即時實測 | 備註 |
|---|---|---|---|
| GitHub repo HTTP404Not-Found/Bowei | 「公開，但尚未成功讀取」 | ✅ API 200、網頁 200 | 公開、非 fork、default branch `main`、約 24MB、主語言 Python、最後 push 2026-12-20T06:02Z（今天早上）；頂層：README.md、REBUILD.md、STATUS-MATRIX.md(約212KB)、docs/、plan/、hwyuan-infra、hwyuan-gitops、hwyuan-charts、hwyuan-operators、hwyuan-portal、hwyuan-site、lab-control、lab、scripts |
| AWS 架構圖 aws-poster.svg | 「尚未成功匯入」 | ✅ 200 | 約 79.7KB；`<title>`＝「hwyuan Cloud 的 AWS 架構與請求流程」；`<desc>` 提到 Route 53、ALB 加 WAF、Cognito、RKE2 叢集上的 portal、RDS、ECR，以及 CloudFormation 建立的 API Gateway／Lambda／DynamoDB／Step Functions 示範 API，與 IAM、Secrets Manager、CloudTrail、Gua…（片段） |
| console.hwyuan.uk | 「尚未實測」 | ✅ 200 | Next.js 頁面，標題「hwyuan 容器租借平台」 |
| hermes 記憶 MCP（Hindsight） | — | ❌ 逾時（000） | tailnet 端點 100.115.101.73:18888 無回應 → 本回合**無法 recall**，這份分析沒有引用任何過去記憶 |

> 也就是說：文件列為「卡住」的三個外部來源，現在兩個（GitHub、SVG）加上主控台其實都連得到；真正卡住的是資料**還沒有人去核對**，不是連線。

## 三、文件裡數字的可信度邊界

- 全部量化數據（40,108 LOC、741 files、756 tests、6 RKE2 nodes、11 Terraform modules、36 Docker Hub 範本、166 項工作分佈 92/14/47/2/11）文件自己標注「來自原始簡報，尚未透過 GitHub 獨立驗證」。
- 加總檢查：92+14+47+2+11 = 166 ✔；55.4+8.4+28.3+1.2+6.6 = 99.9%（四捨五入）✔ — 算術自洽，但僅此而已。
- repo 今天早上 06:02Z 還有新 push，STATUS-MATRIX.md 已達 212KB → 實際完成度可能已經比簡報的新，需以 repo 現況為準。
- 文件的「二、2 已從原始簡報掌握的系統架構」段落**實際是空的**（只有一句「依原始簡報整理的概念架構，尚未與 GitHub 原始碼交叉驗證」），架構描述本身沒有寫進這份文件。

## 四、文件本身的缺口與風險

1. 系統架構段落空白，原始 Canva 簡報文字沒有附在這份文件裡。
2. 成本分析要求嚴格（四類成本：Actual AWS Cost／Estimated Infrastructure Cost／Cost per Tenant／Platform Pricing，且禁止虛構數字），但「Learner Lab 到底拿不拿得到帳單或用量匯出」還沒確認；四類中很可能只有後三類能從 repo + 官方定價做出來，第一類需要本人從 Lab 匯出。
3. 交付格式自相矛盾：問題表寫「Canva MCP 建立簡報失敗 → 改用其他可行方式製作 PPTX」，最終目標又寫「延續原本 Canva 的視覺風格…交付最終 Canva 或 PPTX」→ 要請使用者定案（PPTX 或 Canva，以及是否要貼原風格）。
4. 組員照片與個人貢獻：貢獻比例可從 repo 的 git 作者統計先粗查（只能當參考，不能當正式貢獻聲明），照片與正式貢獻文字必須由使用者/組員提供。
5. 28 頁章節表是草案，文件已自注「並非已確認的最終頁數」。
6. 「部分功能尚未完全實作，要明確標註完成度」→ 需要以 STATUS-MATRIX 最新版為準，而不是簡報的 166 項舊統計。

## 五、文件列出的 10 個問題 → 對應處理方式

| # | 問題 | 對應 agent / 做法 |
|---|---|---|
| 1 | AWS 服務是否真的有使用 | A：掃 Terraform aws_*、k8s 設定、boto3、CloudFormation |
| 2 | 架構圖與實際部署是否一致 | B 解析 SVG 主張 + A 的 IaC 證據，由 root 交叉比對 |
| 3 | 六大支柱分析不夠完整 | 待 A/B/C 事實到齊後，由 root 依事實補寫（需引用實作證據，不可空談） |
| 4 | 部分功能未完成 | A：讀 STATUS-MATRIX.md 最新狀態 |
| 5 | 缺少真實成本分析 | C：repo 內成本/定價/billing 證據 + AWS 官方牌價 + 預估表草稿 |
| 6 | Learner Lab 權限限制 | C 標注哪些成本資料要靠 Lab 匯出；替代方案寫清楚 |
| 7 | 缺少組員照片及貢獻 | git 作者統計（A）＋ 仍需使用者提供照片與正式貢獻文字 |
| 8 | Canva MCP 建立簡報失敗 | 待定案：PPTX（有 pptx skill 可用）或再試 Canva |
| 9 | GitHub 尚未成功讀取 | ✅ 已排除：公開可讀（本回合實測） |

## 六、本回合派出的多 agent 分工（3 個背景 worker，並行）

| Agent | 範圍 | 產出檔（workspace/research/） |
|---|---|---|
| A（worker） | GitHub 技術事實查核：重新量測 7 組自述數字、AWS 服務實際使用清單（含檔案路徑證據）、git 作者貢獻統計、docs/plan 目錄清單 | 01-github-verification.md |
| B（worker） | aws-poster.svg 完整解析（title/desc/全部文字標籤/流程步驟）＋ console.hwyuan.uk 未登入公開面觀察（被動、不登入、不掃描） | 02-diagram-console.md |
| C（worker） | 成本與定價：repo 內成本/定價/billing 證據、由 Terraform 抽資源規格、AWS 官方定價查詢、Estimated Infrastructure Cost 預估表草稿、四類成本對照 | 03-cost-evidence.md |
| root（我） | 彙整 A/B/C 結果、交叉比對、更新本分析、提出後續（六大支柱對應證據、PPT 章節↔證據對照表） | 00-document-analysis.md（本檔） |

### 邊界與限制
- 子 agent 全部唯讀分析 repo（clone 到 /tmp 各自目錄），不 push、不開 PR、不修改外部系統。
- 官方價格以查詢當下牌價為準，估算表一律標「預估」並列假設。
- 任何查不到的就標 unverified，不補數字。

## 七、仍需要使用者（人類）提供或定案的

1. Learner Lab 的 AWS 實際用量／帳單資料（Billing、Cost Explorer 或 Lab 用量頁截圖/CSV），或確認只能接受「無實際帳單 → 全為預估」。
2. 組員照片與個人貢獻文字（author 統計只能當旁證）。
3. 交付格式定案：PPTX 或 Canva。
4. 原始 Canva 簡報文字／存取（SVG 與 repo 都有，但原簡報的視覺風格與 28 頁章節對應要對照）。
5. 最終頁數與章節是否採納 28 頁草案。
