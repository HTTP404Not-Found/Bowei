# hwyuan Cloud SLA、支援與狀態頁

> **【草稿】** 版本 v0.1-draft｜2026-12-16｜狀態：草稿；SLA 數字、賠償比例與支援時限皆為【推定】，未經使用者拍板前不構成對外承諾。
> 依據：`tasks.md` 2.25 DoD（SLA 條款、支援管道、公開狀態頁）；`decisions.md` 第 19 項（有付費租戶或承諾 SLA 時才升級 3 控制節點）；architecture.md H。

## 1. 前提：Phase 1 不承諾 SLA

目前為 **單一控制節點**（無 HA），依 decisions.md 第 19 項，SLA 承諾以「3 控制節點（任務 2.29）完成」為前提。在此之前：
- 平台以「合理努力（best effort）」提供服務，不提供可用性保證與補償。
- 本文件之 SLA 條款為 3 控制節點上線後之草案，須另行公告生效日。

## 2. SLA 條款草案（3 控制節點後適用）

### 2.1 定義
- **月可用性** ＝（當月總分鐘數 − 不可用分鐘數）÷ 當月總分鐘數 × 100%。
- **不可用**：該租戶應用之 HTTP 健康檢查連續 5 分鐘失敗，且非下列排除事項所致。
- **排除事項**：計畫性維護（依第 4 節公告）、租戶行為或設定（含欠費停機、超額、違反 AUP 之停用）、不可抗力、AWS 區域事件或上游網路、第三方服務（映像上游、金流）故障、DNS／瀏覽器快取問題。

### 2.2 可用性目標（【推定】）
| 方案 | 月可用性目標 | 量測 |
|---|---|---|
| 共享池（shared-*） | 99.5% | 外部 blackbox 探測（每分鐘）＋Traefik 指標 |
| 專屬節點（ded-*） | 99.9% | 同上（另以節點監控） |

### 2.3 補償（Service Credit，【推定】）
| 實際月可用性 | 補償（當月費用之比例） |
|---|---|
| 99.0% ≤ x < 99.5%（shared） | 10% |
| 95.0% ≤ x < 99.0% | 25% |
| x < 95.0% | 50% |

1. 租戶須於事件次月 30 日內提出申請（email 或工單），附影響期間與證據。
2. 補償以帳戶抵扣或退款為之，**為唯一救濟**。
3. 故意或重大過失不受上限限制；可歸責於平台且情節重大者依法律處理。

### 2.4 量測與回報
- 以平台外部監測紀錄為準；租戶可提供獨立證據，雙方協商【推定】。
- 平台於每月 10 日前公布前月可用性報表（狀態頁）。

## 3. 支援管道

| 管道 | 用途 | 服務時間 |
|---|---|---|
| `support@hwyuan.uk`（placeholder） | 一般客服、帳務、技術支援 | 工作日 09:00–18:00（Asia/Taipei）【推定】 |
| `abuse@hwyuan.uk`（placeholder） | 濫用檢舉（見 `legal/abuse-report-process.md`） | 24×7 收件；緊急案件即時處理 |
| `privacy@hwyuan.uk`（placeholder） | 個資權利請求 | 工作日 |
| console 工單系統 | 登入後建單、追蹤 | 待確認（是否建置） |

### 3.1 嚴重程度與回覆時限（【推定】）
| 等級 | 說明 | 首次回覆 | 更新頻率 |
|---|---|---|---|
| P1 | 服務全面中斷、資料外洩疑慮 | 1 小時 | 每 1 小時 |
| P2 | 功能嚴重受損、單一應用無法使用 | 4 小時 | 每 4 小時 |
| P3 | 一般問題、諮詢 | 1 工作日 | 依需要 |

## 4. 維護與事件溝通

1. **計畫性維護**：至少 72 小時前於狀態頁公告，載明時間（含時區）、影響範圍；緊急維護另通知。
2. **事件公告**：確認影響後 30 分鐘內於狀態頁發出；每 60 分鐘更新；解決後公告結案。
3. **事後報告**：P1 事件於 3 個工作日內發布摘要（原因、影響、改善措施）。
4. 維護窗口應避開租戶尖峰時段【推定】。

## 5. 公開狀態頁

1. 網址：`status.hwyuan.uk`【推定】，公開、免登入。
2. 架構：S3 靜態網站＋CloudFront【依 DoD 範例】；**Learner Lab 無法建 CloudFront**（見 decisions.md），正式環境才能驗證；短期替代可用 Cloudflare Pages／Route 53＋S3 static hosting【待確認】。
3. 內容：目前狀態（Operational／Degraded／Maintenance／Outage）、訂閱元件（console、apps 路由、tcp 路由、API）、歷史事件、維護預告。
4. 更新方式：營運者經 runbook 或 status-worker（待實作）更新 JSON，CI 部署；每次更新寫入稽核紀錄。
5. 訂閱：RSS／email 通知【推定，待實作】。

## 6. 實作現況（對照 backend 與 repo，唯讀盤點）

> 盤點日期 2026-12-16；來源：`hwyuan-portal/backend/`、`hwyuan-site/`、`docs/runbooks/`；狀態頁部分依 WORKPKG-LA 更新（WORKPKG-MZ 對齊）。

| 文件設計 | 實作現況 | 差距 |
|---|---|---|
| SLA 條款 | ❌ 純文件草案；backend 無可用性量測／補償邏輯 | Phase 1 本就不承諾（decisions.md 第 19 項），符合前提 |
| 支援管道 | ⚠️ `abuse@`／`support@`／`privacy@` 皆 placeholder；backend 有 `routers/abuse.py`（檢舉 API）但無工單系統 | 信箱需正式啟用；工單系統待拍板（pending-decisions A13） |
| 公開狀態頁 | ⚠️ 最小可行版已落地（WORKPKG-LA，2026-12-16）：`hwyuan-site/tools/status_check.py`（23 端點唯讀健康檢查，純標準庫、無金鑰、exit 0／1／2）＋`hwyuan-site/site/status-report.html`／`status-report.json`；實測 2026-12-16 17:38 CST **23／23 🟢 Operational** | 無 `status.hwyuan.uk` 正式網域／CloudFront（A11 待拍板；Learner Lab 無法建 CloudFront）；無 status-worker 自動發布與訂閱通知；可重跑檢查＋靜態報告為 2.25 DoD 之最小可行版 |
| 可用性量測 | ❌ 無 blackbox exporter 部署紀錄 | 待 A10 拍板後實作 |
| 事件公告與維護通知 | ⚠️ runbooks 有 suspension／abuse 流程，無狀態頁發布機制 | 待狀態頁架構定案 |
| 嚴重程度時限（P1–P3） | ❌ 無實作追蹤 | 文件【推定】值，待 A12／A20 拍板 |

## 7. 待確認事項

- [ ] SLA 是否承諾、目標值（99.5%／99.9%）與補償比例均為【推定】。
- [ ] 3 控制節點（2.29）時程。
- [ ] 狀態頁網域、靜態頁架構與更新自動化。
- [ ] 支援窗口、是否提供 24×7 付費支援。
- [ ] 是否建置 console 工單系統。
- [ ] 量測方法（blackbox exporter 部署）。
