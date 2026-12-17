# WORKPKG-AJ — docs/ops 5 份＋legal 4 份整理：集中決策表、2.23 保留 API 設計、實作現況對照

> 日期：2026-12-16｜依據：tasks.md 2.22–2.26、0.6（legal 草稿）DoD；WORKPKG-O/Q 之草稿狀態。
> 限制遵守：僅改 `docs/ops/`、`docs/legal/` 與本檔；未改 STATUS-MATRIX.md、docs/INDEX.md；未執行任何 AWS／叢集／apply 操作；backend 程式碼唯讀；未寫入任何金鑰；無對外動作。

## 一、做了什麼

### 1. 新增 `docs/ops/pending-decisions.md`（集中決策表）

- 把 `docs/ops/` 5 份與 `docs/legal/` 4 份中所有【待確認】／【待律師】／【推定】項目集中為 **A 類 21 項＋B 類 22 項＝43 項**（驗收標準要求 ≥10，已超標）。
- A 類＝必須由使用者拍板（價格、SLA 承諾、法律主體、金流商、保留年限法規、刪除冷靜期、子網域回收天數、律師審閱等）。
- B 類＝我們可推定或實測定案（配額數值、purge 實作、CNI 頻寬、OpenCost 歸戶、Budgets 權限等），每項含收斂方式。
- 每項含：編號、項目、出處、選項、建議值、影響；附使用規則（定案後回填、不得直接對外承諾）。

### 2. `docs/ops/retention-policy.md`（2.23）補「稽核日誌保留查詢 API 設計」（§3.6）

- **端點**：`/v1/admin/retention`（GET）、`/v1/admin/retention/policies`（POST/PATCH）、`/v1/admin/retention/purge`（POST，含 `dry_run`）、`/v1/admin/audit-logs/export`（GET）、`/v1/tenants/me/audit-logs`（GET，租戶自查）、`/v1/admin/legal-holds`（GET/POST/DELETE）。
- **資料模型**：新增 `retention_policies`（category、retention_days、delete_method、legal_hold、hold_case）與 `purge_runs`（dry_run、deleted_rows、detail）兩表，風格對齊 `models.py`；指出 `audit_logs.created_at` 缺索引。
- **量測**：5 項監控指標（最舊未刪日誌 age、purge 成敗、legal hold 天數、CloudTrail lifecycle 抽查、Loki compactor 延遲）＋purge 後驗證指令。
- 另新增「實作現況」節（§6）：盤點 `models.py`（AuditLog 存在）、`admin.py`（GET /v1/admin/audit-logs 已有）、purge/legal hold/租戶自查端點均未實作。

### 3. 2.22–2.26 每份補「實作現況」小節（唯讀盤點，未改任何程式碼）

| 文件 | 盤點來源 | 主要發現 |
|---|---|---|
| `plans-and-quotas.md` §7 | `plans_data.py`、`data/plans.yaml`、`quotas.py`、`routers/quotas.py`、`models.py` | 6 方案 schema 已定義並驗證（含 gpu／os_constraint／信任分級）；API 層映像／卷上限檢查已有（422）；**無 plan-controller 自動套用**；`Tenant` 無 `plan` 欄位（與文件假設不符）；代號 `ded-*` vs `dedicated-*` 不一致 |
| `retention-policy.md` §6 | `models.py`、`admin.py` | AuditLog 表與 admin 查詢端點已有；purge job、legal hold、保留政策表未實作 |
| `account-deletion.md` §6 | `routers/account.py`、`tests/test_account.py` | `GET /v1/export`（同步 JSON）與 `DELETE /v1/tenants/me`（dry-run 盤點＋audit log）已實作；秘密只回 `secret_ref`；30 天冷靜期、清除 worker、備份匯出未實作；ECR prefix 實況＝namespace |
| `sla-and-status.md` §6 | backend、`hwyuan-site/`、runbooks | SLA／狀態頁／blackbox 量測全無實作；`routers/abuse.py` 已有檢舉 API；信箱皆 placeholder |
| `cost-protection.md` §7 | `cost_guard.py`、`suspension.py`、`tests/test_cost_guard.py` | 三項檢查（出網 100GB／埠 20／月 500 TWD）已實作，PAUSE＋notify callback＋resume()；文件 §4 三條異常規則、Budgets、OpenCost、CNI 頻寬未實作 |

### 4. `docs/legal/` 4 份【待律師】一致性

- 4 份狀態行統一為「**待律師審閱**；審閱完成前不得對外公告或生效」，並各加一行指向 `docs/ops/pending-decisions.md` 之對應 A 編號。
- 4 份「草稿待確認事項」章節開頭加交叉引用（ToS→A1/A14–A18；privacy→A5/A14/A15/A18/A21/B22；AUP→A19/A20/A18；abuse→A13/A18/A20/B20/B21）。
- 未改任何條款本文；所有【推定】值保留原標記。

## 二、差距與後續（給後續工作包）

| 項目 | 現況 | 後續 |
|---|---|---|
| pending-decisions A1–A21 | 已集中，未拍板 | 使用者逐項拍板後回填各文件【待確認】標記 |
| 2.23 purge/legal hold API | 僅設計（§3.6） | 實作 `retention_policies`／`purge_runs` migration＋端點＋補 `created_at` 索引 |
| 2.22 plan-controller | 無 | reconciler 套用 ResourceQuota 時一併對齊代號（`ded-*` vs `dedicated-*`） |
| 2.24 匯出形式 | 同步 JSON vs 文件 job 制 | 文件已標註差距；對齊方向由實作方決定（B17） |
| legal 4 份生效 | 待律師（A18） | 律師審閱＋A15–A17 拍板後公告 |

## 三、驗收自檢

- [x] `docs/ops/pending-decisions.md` 存在，條目 43（≥10）✅
- [x] 2.23（retention-policy.md）有 API 設計段（§3.6：端點＋資料模型＋量測）✅
- [x] 2.22–2.26 每份有「實作現況」小節（唯讀盤點對照）✅
- [x] `docs/legal/` 4 份【待律師】一致性更新＋交叉引用 ✅
- [x] 本檔存在 ✅
- [x] 未改 STATUS-MATRIX.md／INDEX.md；未寫金鑰；無對外動作；backend 唯讀 ✅
