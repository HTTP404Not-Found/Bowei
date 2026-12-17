# 工作包 MJ：1.43 後端端點 — `:restart`／`:run-job`／metrics

> 產生日期：2026-12-16。依據：`docs/WORKPKG-IL.md` 未解事項 1（前端「重啟／執行 job／即時 CPU 曲線」後端無端點）。
> 範圍聲明：只寫 `hwyuan-portal/backend/`（`app/`、`tests/`、`alembic/versions/`）與本檔；未改前端、未改 `hwyuan-gitops`、未改其他 `WORKPKG-*.md`；未刪除或搬移任何檔案；未寫入任何金鑰。
> 測試基線：本包前 **509 passed** → 本包後全套 **573 passed**（本包新增 13 個測試；其間平行工作包另增測試，舊測試零破壞）。重現：`cd hwyuan-portal/backend && .venv/bin/python -m pytest -q`。

## 一、需求來源（IL 未解事項 1 原文）

> 「**重啟／執行 job／即時 CPU 曲線**：後端確認無端點（apps.py 僅 CRUD＋`:preview`；無 metrics time-series API；builds.py 為映像建置非 run-job）。需後端工作包新增 `POST /v1/apps/{id}:restart`、`POST /v1/apps/{id}:run-job`（或复用 builds 語意）、metrics 端點後，前端再替換「尚未支援」說明。」

勘察結論：全後端 grep `restart` 零業務命中；`builds.py` 為映像建置 pipeline（BuildCreate／BuildOut），語意不符 app run-job，故**不复用**、另立 `JobRun` 記錄模型。

## 二、新增端點與落點

| 端點 | 語義 | 後端落點 | 測試 |
|---|---|---|---|
| `POST /v1/apps/{id}:restart` | 不改期望規格；累計 `run_options.restart_count`＋`last_restarted_at`、寫 audit `app.restart`＋事件 `app.restarted`、best-effort 向 Argo CD 重新 apply（`app_reconciler.sync_app(db, app, "update")`，memory backend 預設回 `synced=true`；失败只寫 `app.reconcile_failed` audit，與 CRUD 同款鉤子）。實際 pod 重建由 operator／reconciler 端接手（DB 為 source of truth）。回 `AppRestartOut` | `app/routers/apps.py` `restart_app`（註冊於 `:preview` 之後、`GET /{app_id}` 之前，沿用冒號動作路徑慣例） | 3 個（計數累加＋synced、audit＋事件、404／已刪除／跨租戶） |
| `POST /v1/apps/{id}:run-job` | 建立一筆 `JobRun`（status=`queued`）作為執行記錄；`detail` 快照 `{name, mode, image, replicas, triggered_by}`；不限 mode（service 应用亦得以其映像跑一次性 job）；寫 audit `app.run_job`（detail 含 `job_run_id`）＋事件 `app.job_queued`；回 201 `JobRunOut` | `app/routers/apps.py` `run_job`；`db.flush()` 先取 `job.id` 再寫 audit | 4 個（queued＋detail 快照、audit 含 job id＋事件、job mode、404） |
| `GET /v1/apps/{id}/metrics?days=30` | 從 DB 聚合：`usage_records`（計費管線已聚合週期記錄，`period_end >= window_start` 過濾、依 `period_start` 排序成 `series` 供前端畫曲線）＋ `App` 当前配置（`allocation`：replicas／cpu_millicores／memory_mb／persistent／mode）＋ `totals`（cpu_core_hours／memory_gb_hours／storage_gb_hours／network_gb／cost_cents）。與 `GET /v1/usage/summary` 同一「portal reads its own DB only」原則，**无即時叢集指標**。`days` 1–365、預設 30 | `app/routers/apps.py` `app_metrics` | 6 個（空租戶零值＋allocation、聚合兩筆＋排序、視窗排除舊記錄、跨租戶隔離、404、跨租戶 POST 隔離） |

三端點共同守則：租戶未建立→沿用 `_get_tenant_for` 404；應用不存在或已軟刪除（`deleted_at`）→404「應用不存在」；跨租戶請求一律 404（不洩漏存在性）。

## 三、新增／修改檔案

- 新增：
  - `app/routers/apps.py` 三端點（`restart_app`／`run_job`／`app_metrics`）＋import 擴充
  - `app/models.py`：`JobRunStatus` enum（`queued`→`running`→`succeeded`｜`failed`）＋`JobRun` model（`job_runs` 表；`status` 用 `Enum(native_enum=False)`、`detail` JSON；與 `app_reconciler` 相同委派邊界）
  - `alembic/versions/a7c9e1b3d5f2_job_runs_1_43_mj.py`：`job_runs` migration（`revision="a7c9e1b3d5f2"`、`down_revision="f5e6d7c8b9a0"`；`status` 以 `String(16)`＋`server_default="queued"` 儲存，與模型 `native_enum=False` 一致）
  - `app/schemas.py`：`AppRestartOut`、`JobRunOut`、`MetricsPoint`、`AppMetricsOut`（import 加 `JobRunStatus`）
  - `tests/test_workpkg_mj.py`（13 個測試）
- 修改：`app/models.py`、`app/schemas.py`、`app/routers/apps.py`（皆為附加，未改動既有端點行為）

## 四、驗證證據

- `POST /v1/apps/{id}:restart` → 200：`{app_id, status, restart_count, restarted_at, synced}`；二次呼叫 `restart_count=2`，且 `run_options` 持久化（PATCH 不洗掉）。
- `POST /v1/apps/{id}:run-job` → 201：`{id, tenant_id, app_id, status:"queued", detail{...}}`；audit `app.run_job` detail 含 `job_run_id`。
- `GET /v1/apps/{id}/metrics?days=30` → 200：`{app_id, app_name, status, window_start, window_end, days, allocation, totals, series[]}`。
- OpenAPI 已含三條路徑：`/v1/apps/{app_id}:restart`、`/v1/apps/{app_id}:run-job`、`/v1/apps/{app_id}/metrics`。
- 測試：`tests/test_workpkg_mj.py` 13 passed；全套 `.venv/bin/python -m pytest -q` → **573 passed, exit 0**。

## 五、未解決／【不確定】

- **新 alembic 遷移尚未對實際 PostgreSQL 執行**：只寫入檔案，未跑 `alembic upgrade head`（測試環境靠 `Base.metadata.create_all`，與 CO／d4e5f6a1／f5e6d7c8 三份 migration 同款【不確定】）。
- **`JobRun` 無執行器**：骨架只記錄意圖（`queued`）；實際拉起 job、狀態流轉（`running`→`succeeded`／`failed`）由 operator／排程端接手，範圍外。
- **metrics 非即時**：資料來源為計費管線的 `usage_records`（週期聚合），无 per-second CPU 曲線；前端「即時 CPU 曲線」需監控端點（Prometheus 之類）另行開工作包【不確定：前端預期的取樣粒度】。
- **restart 不等價於 pod 重建完成**：回傳 `synced` 僅表示已 best-effort apply 到 Argo CD（memory backend 必成功）；實際重建狀態需前端輪詢 `GET /v1/apps/{id}` 或订阅事件。
- 本包前基線 509 passed、本包後 573 passed；其間曾見 `tests/test_workpkg_md.py::test_security_headers_on_429` 瞬时 failure（平行工作包 MD 修正中，`FrozenInstanceError`），復跑後 MD 10 passed、全套 green，與本包無關。