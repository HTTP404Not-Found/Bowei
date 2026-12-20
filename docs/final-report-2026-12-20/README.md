# hwyuan Cloud 雲端服務期末報告 — 查證與成本計算

雲端服務課程期末報告的資料查證與成本計算產出（2026-12-20）。

## 內容

| 檔案 | 說明 |
|---|---|
| research/00-document-analysis.md | 附件需求文件分析與缺口 |
| research/01-github-verification.md | GitHub 量化數據查核 |
| research/02-diagram-console.md | AWS 架構圖 SVG 解析與主控台公開面觀察 |
| research/04-live-account-snapshot.md | Learner Lab 帳戶實際資源與帳務快照 |
| research/05-svg-vs-live-crosscheck.md | 架構圖主張 vs 實際帳戶交叉核對 |
| research/06-cost-calculation-2026-12-20.md | 成本計算結果（四類成本） |
| cost/calc_cost.py | 成本計算腳本（Python） |
| cost/build_ppt.py | 簡報生成腳本（python-pptx，28 頁） |
| hwyuan-cloud-final-report.pptx | 28 頁期末報告簡報（Canva 設計 ID：DAHeQiyDx9A） |
| [Canva 簡報](https://www.canva.com/d/NeHyP74z7lRLf24) | 線上限上版（28 頁、1920×1080） |

## 關鍵數字（2026-12-20）

- Actual AWS Cost（Cost Explorer / Budgets API）：USD 0（Learner Lab 沙盒不出帳；Forecast $0.012、Budget $50/月）
- Estimated Infrastructure Cost：**$549.10/月**（us-west-2 官方牌價 × 實際資源，730 hr/月）
  - EC2 $414.00、ELB $49.28、公有 IPv4 $43.80、EBS $29.44、WAF $11.00、Route 53 $1.50、ECR $0.07、S3 $0.02
- Cost per Tenant：$549.10 ÷ N（10 戶 $54.91、15 戶 $36.61、20 戶 $27.45）；$49 方案兩平 12 戶
- Platform Pricing：plans.yaml price_cents 全為 null（pricing.md v2 建議價屬推定）

## 備註

- 資料來源：AWS API 唯讀查詢 + AWS 官方公開定價（Price List API / awsstatic），詳見 06 文件
- 未計入：ELB LCU、WAF/Route 53 請求量、Lambda 呼叫、GuardDuty 事件量等用量依存項目