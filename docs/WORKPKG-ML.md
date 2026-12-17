# 工作包 ML：HPA `target_utilization` 後端 schema＋migration＋tests

> 產生日期：2026-12-16。依據：`docs/WORKPKG-IL.md` 未解決事項 #4（前端 AutoScalingPanel 的 `target_utilization` 為唯讀顯示，因後端 `AppAutoscaling` schema 無此欄位）；`hwyuan-portal/frontend/lib/api.ts:46`（`run_options.autoscaling.target_utilization?: number` 已存在於讀取型別）。
> 範圍聲明：只寫 `hwyuan-portal/backend/`（`app/schemas.py`、`app/routers/apps.py`、`alembic/versions/`、`tests/`、`openapi.json`）與本檔；未改前端、未改 `hwyuan-gitops`、未改其他 `WORKPKG-*.md`；未刪除或搬移任何檔案；未寫入任何金鑰。
> 測試基線：本包後全套 **550 passed**（本包新增 14 個測試、舊測試零破壞；本包前基線未單獨量測，550−14＝536 為推算值；其後並行工作包持續合入，最新全套量測為 563 passed）。重現：`cd hwyuan-portal/backend && .venv/bin/python -m pytest -q`（注意：並行工作包 MD 的 `tests/test_workpkg_md.py` 在寫完前會有 collection error，可暫以 `--ignore=tests/test_workpkg_md.py` 跑）。

## 一、需求來源

`docs/WORKPKG-IL.md` 未解事項 #4原文：「HPA target_utilization 唯讀：後端 `AppAutoscaling` schema 無此欄位（僅 enabled／min／max），前端顯示 run_options 現值為唯讀；若需可編輯需後端先補欄位」。本包即補上該欄位，讓前端日後可把唯讀顯示升級為可編輯。

## 二、設計決策

| 決策 | 內容 | 理由 |
|---|---|---|
| 欄位型別與界限 | `AppAutoscaling.target_utilization: int \| None = Field(default=None, ge=1, le=100)` | 前端顯示格式「CPU 目標 {n}%」；沿用 `RebalanceRequest.threshold_percent` 的 `ge=1, le=100` 百分比先例 |
| 儲存方式 | 不新增 DB 欄位；存於既有 `apps.run_options` JSON 的 `autoscaling` 鍵 | HPA 設定本體（1.53／工作包 CO）即存於此，preview／reconciler 讀取路徑不需改 |
| PATCH 語義 | 由「整塊替換」改為 **merge**：只覆蓋 client 實際送出的欄位（`model_dump(exclude_none=True)` 後與既有 `run_options["autoscaling"]` 合併） | 前端 `AppAutoscalingIn` 目前不帶 `target_utilization`；若維持整塊替換，前端每次存 HPA 都會把既有目標值洗掉 |
| 預設值 | `enabled=True` 且 merge 後仍無 `target_utilization` 時補 `DEFAULT_TARGET_UTILIZATION = 70`（定義於 `app/schemas.py`） | 讓既有／新開 HPA 的應用有一致基線；`enabled=False` 不補（無語義） |
| Migration 性質 | 純資料回填（無 DDL）：新 revision `e9a1c3d5b7f2`（down_revision `a7c9e1b3d5f2`，工作包 MJ），對既有 enabled 且缺 `target_utilization` 的 `run_options` 補 70 | JSON 欄位加鍵不需要 DDL；回填讓存量資料與 router 新語義一致。回填邏輯抽成 `backfill(bind)` 純函式供測試直接呼叫 |

## 三、實作落點

| 項目 | 檔案／位置 | 內容 |
|---|---|---|
| Schema 欄位 | `app/schemas.py` | `AppAutoscaling` 新增 `target_utilization`（1–100）＋常數 `DEFAULT_TARGET_UTILIZATION = 70` |
| PATCH merge＋預設值 | `app/routers/apps.py` `update_app`（autoscaling 分支） | merge 語義；`enabled=True` 缺目標值時補 70；import `DEFAULT_TARGET_UTILIZATION` |
| Migration | `alembic/versions/e9a1c3d5b7f2_apps_autoscaling_target_utilization_ml.py` | `backfill(bind)`：走訪 `apps`，只處理 `run_options["autoscaling"]` 為 dict、enabled truthy、`target_utilization` 缺失（None 或 key 不存在）的記錄；回傳更新筆數。`downgrade` 為 no-op（預設值與使用者顯式設定 70 無法區分，JSON 無 DDL 可回滾） |
| OpenAPI 快照 | `openapi.json` | `components.schemas.AppAutoscaling` 補 `target_utilization`（其余路徑差异屬其他並行工作包，未動） |
| 測試 | `tests/test_workpkg_ml.py` | 14 個（見下節） |

### 遷移鏈

`bdc3ee42025f → a1c0e5f9d2b4 → d4e5f6a1540b → f5e6d7c8b9a0 → a7c9e1b3d5f2（MJ job_runs）→ e9a1c3d5b7f2（本包，head）`

已實測：乾淨 SQLite 上 `DATABASE_URL=... alembic upgrade head` 全鏈執行成功，`alembic_version` 落在 `e9a1c3d5b7f2`。注意：未在實際 PostgreSQL 上執行過【不確定】；`backfill` 採 SQLAlchemy Core（`sa.table`＋JSON 型別欄位），SQLite 與 PostgreSQL 均可執行。

## 四、測試（`tests/test_workpkg_ml.py`，14 個）

| 分組 | 測試 | 斷言重點 |
|---|---|---|
| Schema（5） | `test_schema_target_utilization_defaults_and_bounds`、`..._rejects_out_of_range`（0／101／-5 引數化）、`..._accepts_valid_range`（1／100） | 預設 None、界限 1–100、常數 70 |
| PATCH（6） | `..._persists_target_utilization`、`..._enabled_without_target_gets_default`、`..._merge_preserves_existing_target`、`..._invalid_target_rejected`（422）、`..._disabled_no_default_target`、`test_get_app_returns_target_utilization` | 落盤 `run_options["autoscaling"]`；未送出不洗掉既有值；enabled=False 不補預設；GET 回傳含目標值 |
| Migration（3） | `..._fills_enabled_missing_target`、`..._skips_existing_and_disabled`、`..._chain_head` | backfill 只補 enabled 缺值記錄、不覆蓋已設值、不动無 autoscaling 的 app；revision 鏈接正確 |

Migration 測試用獨立 in-memory SQLite＋`Base.metadata.create_all`，直接 import 遷移模組呼叫 `backfill(bind)`，不依赖 alembic 執行環境。

## 五、向後相容與前端接軌

- 前端現有 PATCH（`AppAutoscalingIn`：enabled／min_replicas／max_replicas）行為不變，且因 merge 語義反而更安全（不再洗掉 run_options 內其他 autoscaling 鍵）。
- 前端若要升級為可編輯：`lib/api.ts` 的 `AppAutoscalingIn` 加 `target_utilization?: number`，`app/apps/[id]/page.tsx` AutoScalingPanel 把唯讀 span 換成輸入框即可；後端已接受 1–100 整數、越界回 422。
- `:preview`／reconciler 讀 `run_options["autoscaling"]["enabled"]` 的路徑不受影響（只多一個鍵）。

## 六、未解決事項

1. 【不確定】`target_utilization` 的預設值 70 為本包選定（無 tasks.md 明確定義）；若产品侧另有指定（如 80），只需改 `app/schemas.py` 常數與 migration 的 `DEFAULT_TARGET_UTILIZATION`。
2. 【不確定】本遷移與既有遷移一樣未在實際 PostgreSQL 執行過（測試環境用 SQLite／create_all）；上線前建議在 staging PG 跑一次 `alembic upgrade head`。
3. 前端 AutoScalingPanel 的 `target_utilization` 仍是唯讀顯示（本包範圍限後端）；解鎖編輯屬前端工作包。
4. `openapi.json` 僅更新 `AppAutoscaling` 區塊；完整快照落後於 live app（缺 `/v1/admin/retention`、`/v1/apps/{app_id}:run-job` 等路徑），屬其他並行工作包職責，未越權更新。