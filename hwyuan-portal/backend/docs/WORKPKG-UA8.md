# WORKPKG-UA8：hwyuan-portal/backend（B 組）

- **範圍**：STATUS-MATRIX.md（第十二版，2026-12-17）七列——2.5 用量儀表板、2.6 docker-compose 進階與 CLI、2.7 從 Git repo 建置、2.22 方案配額模板、2.23 日誌與稽核保留、2.24 帳號刪除與資料匯出、2.26 每租戶成本保護。
- **邊界**：只動 `hwyuan-portal/backend/**`；不改 STATUS-MATRIX.md；不刪不搬檔。
- **環境**：`backend/.venv/bin/python`（3.14）；`AWS_PROFILE=hwyuan`；`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（唯讀探測，未寫回）。
- **日期**：2026-12-17。

## 一、本包補齊的缺口（已驗證）

### 2.5 用量儀表板（部分→後端缺口補齊）
- `app/routers/usage.py`：`GET /v1/usage/summary` 新增 `period_start`／`period_end` Query 參數（service 层 `summarize_tenant` 本就支援統計窗口，先前 router 未暴露）。
- 新增 `_parse_iso_datetime()`：非 ISO 8601 → 400；`period_start > period_end` → 400。
- 測試：`tests/test_usage_periods_ua8.py`（4 個：窗口過濾舊紀錄、雙參數窗口、格式錯誤 400、起訖倒置 400）。
- 前端儀表板（2.5 DoD 的 UI 部分）不在 backend/** 範圍，維持原矩陣判定。

### 2.6 docker-compose 進階與 CLI（CLI 未實測→已實測）
- 補 `tests/test_cli_compose.py`（8 個）：dry-run 成功（exit 0）、含 `build:` 受阻並導向 `POST /v1/builds`（exit 1）、API 模式 200（验证 URL 與 token 透傳至 `/v1/stacks:convert-advanced`）、HTTP 4xx（exit 1）、網路錯誤 status=0（exit 1）、檔案不存在、YAML 損壞、`main()` argv 解析。全程注入 poster，零網路。
- **Live 實測**（真实子行程，非 mock）：
  - `compose up -f <合法 compose>` → exit 0，輸出「dry-run：…通過驗證」＋ services 清單＋「未對 portal 送出任何請求」。
  - `compose up -f <含 build: 的 compose>` → exit 1，輸出「受阻：…api.build：含 build: 的服務須改用 POST /v1/builds…（任務 2.7）」。
- 矩陣「CLI 工具 hwyuan compose up 未實測」缺口已補；`cli.py` docstring 引用的 `docs/WORKPKG-NZ.md` 不存在（未创建，避免越權補他包文件；Compose OCI 評估結論以本文件代替記錄：**不做 compose OCI 推送，build: 一律導向 2.7 Git 建置**）。

### 2.7 從 Git repo 建置（build runner 接線）
- portal 端 seam 已就緒且本包確認無代碼缺口：`services.builds.set_build_runner`＋`make_build_runner(executor)`；executor 未接線時 fail-loud（不偽造 digest），job 維持 queued。
- 新增 `scripts/verify_build_runner_live.py`（唯讀探測）：檢查叢集可達性、buildkit pod／deployment／daemonset、節點清單；結束碼 0＝有 BuildKit、1＝無（待處理）、2＝不可達。
- **Live 探測結果**（lab 集群，kubernetes 37.0.3）：50 namespaces、5 nodes（其中 ip-172-31-8-178 有 1 taint）、**buildkit 工作負載 0 個** → exit 1。
- **待處理**：DoD（BuildKit 於 Kata 節點內建＋push `tenants/<租戶>/`＋digest 部署）需**叢集端**先部署 BuildKit；`hwyuan-operators/` 亦無 image-builder operator。超出 backend/** 範圍，如實記錄不補造。

### 2.22 方案配額模板（確認無缺口，未改動）
- 現況已完整：`data/plans.yaml`＋`services/plans_data.py`＋`routers/plans.py`（`/v1/plans`，main.py:146 已註冊）＋`routers/quotas.py`（`POST /check`，image MB／volume GiB，超額 422）＋tests（test_plans_data.py、test_plans_api.py）。
- ResourceQuota 自動套用由 plan-controller（WORKPKG-CJ／EN／GW／KJ）與 gitops 側承擔，非 backend/**；數值待定案（BL-029）為运营決策。本包僅驗證既有測試通過。

### 2.23 日誌與稽核保留（保留，未改動）
- 矩陣判定「保留」：retention 8 端點＋service（DEFAULT_POLICIES 11 類、purge 僅 `audit_logs` 之 `PURGEABLE_METHOD="purge_job"`、legal-holds、export）＋jobs/retention_purge.py＋alembic `f5e6d7c8b9a0`＋tests（test_retention.py、test_retention_scheduler.py）皆已存在且通過。
- 待處理（部署側，超出 backend/**）：保留期【待確認 法規需求】、purge CronJob 正式發布應錨定 digest（現 :latest）。

### 2.24 帳號刪除與資料匯出（補齊匯出內容缺口）
- 對齊 `docs/ops/account-deletion.md` §3.1（用量與帳單、映像 digest 清單）：`app/routers/account.py` 的 `GET /v1/export` 新增兩欄位（具默认值、向後相容，旧欄位 tenant／apps／settings／audit_logs 不變）：
  - `usage`：`usage_svc.summarize_tenant()` 之用量與費用摘要。
  - `builds`：該租戶 BuildJob 清單（id／repo_url／repo_ref／image_name／status／image_digest／error_message／created_at／finished_at），**不含任何秘密素材**。
- 測試：`tests/test_account_export_ua8.py`（3 個：usage 摘要、builds 含 digest 欄位且離線如實 `image_digest=None`、空租戶预設值）。
- **待處理**：30 天冷卻期（矩陣原列「細節待定」）需新模型＋alembic 遷移，本包未做；§3.3 已註明「以實作為準（同步 JSON）」。

### 2.26 每租戶成本保護（補數據源接線缺口）
- `docs/ops/cost-protection.md` §7 缺口「數據源未接入」：新增 `POST /v1/admin/cost-guard/check-from-usage`（`app/routers/costguard.py`，`require_operator`）——出網流量與本月累計費用直接取自 `usage_records`（`period_end >= 当月1日`），`cost_cents`（分）換算為元後與 `monthly_cost_threshold`（500）比較；跑 `check_egress`＋`check_monthly_cost`；PAUSE 時寫 `audit_logs`（action=`cost_guard.pause`，detail 含 source="usage_records"／used_gb／month_cost）。
- 測試：`tests/test_costguard_usage_ua8.py`（6 個：非營運者 403／無憑證 401、未知租戶 404、egress 超標 PAUSE＋audit、費用超標 PAUSE、低於閾值 ALLOW、上月紀錄不計入本月窗口）。
- 注意：`CostGuardService` 的既有語意為「已 PAUSE 之租戶後續檢查短路回 ALLOW」，故 egress 與費用异常需分别成案驗證（測試已照此設計）。
- **待處理**（部署／規格側）：§4 三條規則（日 30%、小時 3 倍、US$5 突增）需先定数据源（OpenCost／CNI bandwidth）；AWS Budgets 未設定；per-tenant `CostGuardConfig` 覆寫介面已留但未接存储；狀態 process-local 重啟重置（待換 Redis／DB）。

## 二、修改／新增檔案清單

| 檔案 | 動作 | 對應列 |
|---|---|---|
| `app/routers/usage.py` | 修改：period_start／period_end 參數＋400 防呆 | 2.5 |
| `app/routers/account.py` | 修改：ExportOut 新增 usage／builds 欄位與計算邏輯 | 2.24 |
| `app/routers/costguard.py` | 修改：新增 `POST /check-from-usage`（usage_records 數據源） | 2.26 |
| `tests/test_usage_periods_ua8.py` | 新增（4 tests） | 2.5 |
| `tests/test_account_export_ua8.py` | 新增（3 tests） | 2.24 |
| `tests/test_costguard_usage_ua8.py` | 新增（6 tests） | 2.26 |
| `tests/test_cli_compose.py` | 新增（8 tests） | 2.6 |
| `scripts/verify_build_runner_live.py` | 新增（唯讀探測脚本） | 2.7 |

未改動：2.22（plans／quotas 已完整）、2.23（矩陣判定保留）、STATUS-MATRIX.md、frontend／gitops／charts／operators、`docs/ops/*.md`（在 backend 外，唯讀引用）。

## 三、驗證結果

- **全套測試**：`.venv/bin/python -m pytest tests/ -q` → **695 passed, 1 warning in 42.35s**（基線 659 passed＋本包新增 21＋其他工作包同期新增；0 failed）。
- **Live 驗證**：
  - CLI dry-run（合法 compose）→ exit 0；含 build: → exit 1 且導向 `POST /v1/builds`。
  - `verify_build_runner_live.py` 对 lab 集群 → 可達、0 buildkit 工作負載（exit 1，2.7 待處理）。
- **待處理彙總**（失敗 3 次規則未觸發；皆為范围外依赖）：
  1. 2.7：需叢集端部署 BuildKit（Kata）＋operators 端 image-builder；portal seam 已就緒。
  2. 2.23：保留期法规确认＋purge CronJob 錨定 digest（部署側）。
  3. 2.24：30 天冷卻期（需新模型＋alembic，未做）。
  4. 2.26：§4 三條規則（数据源未定）、AWS Budgets、per-tenant 配置存储。
  5. 2.5：前端儀表板 UI（非 backend/**）。
  6. 2.22：配額數值定案（BL-029，运营決策）。
