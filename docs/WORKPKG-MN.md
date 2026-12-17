# WORKPKG-MN — 2.23 purge 排程器実作

> 日期：2026-12-16。範圍：`hwyuan-portal/backend/`＋`hwyuan-gitops/`＋本檔。
> 規則：不得刪除或搬移任何檔案；同一步驟失敗 3 次即停手；不寫金鑰；繁體中文台灣用字。
> 關聯：`WORKPKG-IN.md` §5.2（purge 排程器未接）、`docs/ops/retention-policy.md` §3.6（purge job／分工）、`hwyuan-portal/backend/app/services/retention.py`（purge 核心，本包未改）。

## 1. 任務完成狀態

| 矩陣項 | 接線前狀態 | 本包完成後 |
|---|---|---|
| 2.23 purge 排程器（IN §5.2） | ❌ 未接：purge 僅手動／外部觸發（`POST /v1/admin/retention/purge`） | ✅ 排程器実作完毕：① CLI 單輪模式（`--once`，供 K8s CronJob）② 常駐 worker 回圈（`--loop`／`--interval`）③ API 行程內背景執行緒（`RETENTION_PURGE_ENABLED=true` opt-in）；CronJob manifest 落地 `hwyuan-gitops/platform/retention-purge/`；26 個新測試全過；`kubectl kustomize build` 通過 |

## 2. 程式碼變更清單

### 新增
| 檔案 | 內容 |
|---|---|
| `app/jobs/__init__.py` | 背景排程工作套件（目前仅 retention purge）。 |
| `app/jobs/retention_purge.py` | purge 排程器核心：`purgeable_categories()`（列出 `delete_method=purge_job` 類別）、`run_once()`（一輪 purge，逐類別錯誤隔離，回傳摘要）、`run_forever()`（worker 回圈，`stop_event`／`max_iterations` 可測）、`start_background_scheduler()`（lifespan 鉤子）、`main()`（CLI：`--once`／`--loop`／`--interval`／`--dry-run`／`--categories`）。與手動 API 完全同源（走 `services/retention.purge`），憑證同樣寫入 `purge_runs`＋audit_logs（actor=`system`）。 |
| `tests/test_retention_scheduler.py` | 26 個測試：purgeable 類別列舉、實刪（留新刪舊）、dry-run、平台／類別／租戶 legal hold（skipped≠失敗）、非預期例外隔離、環境變數 dry-run、worker 回圈（max_iterations／stop_event／失敗不中斷）、CLI exit code（error→1）與預設單輪、lifespan 啟動／停機、CronJob manifest 結構與金鑰安全檢查。 |
| `hwyuan-gitops/platform/retention-purge/cronjob.yaml` | ServiceAccount＋CronJob（namespace `hwyuan-portal`）：每日 `30 3 * * *`、`concurrencyPolicy: Forbid`、`backoffLimit: 2`、`activeDeadlineSeconds: 900`、跑 backend 映像 `python -m app.jobs.retention_purge --once`；`DATABASE_URL` 经 Secret `backend-secrets/database-url` 注入（不寫金鑰）；不存取 K8s API 故無 Role／RoleBinding。 |
| `hwyuan-gitops/platform/retention-purge/kustomization.yaml` | kustomize 入口（僅列 cronjob.yaml）。 |

### 修改
| 檔案 | 變更 |
|---|---|
| `app/main.py` | lifespan 新增 `start_background_scheduler()` 鉤子：`RETENTION_PURGE_ENABLED=true` 時啟動 daemon 執行緒、lifespan 結束時 set stop_event；預設（未設定）不啟動，不影響現有測試與 API 行為。 |

未改動：`app/services/retention.py`、`app/routers/retention.py`、`app/models.py`（排程器纯消費者，核心逻辑零改动）。

## 3. 実測證據

- **pytest 新檔**：`.venv/bin/python -m pytest tests/test_retention_scheduler.py -q` → **26 passed**。
- **pytest 全量**：`.venv/bin/python -m pytest -q` → **550 passed, 1 warning**（44.3s；含本包 26 個新測試，全綠無瞬時失敗）。
- **CLI 実測**（临时 sqlite `scratch/mn_purge.db`，种 3 筆：400 天、366 天、当天）：
  - `RETENTION_PURGE_DRY_RUN=true ... --once` → `deleted_rows=2`（預估）、`status=dry_run`、條目未刪。
  - `... --once`（實刪）→ `status=purged`、`deleted_rows=2`；DB 仅剩 `fresh.a`＋2 筆 `retention.purge` 稽核；`purge_runs` 兩筆 `(audit_logs, True, 2)`／`(audit_logs, False, 2)`。
  - exit code：正常 0；注入例外時 1（測試覆蓋）。
- **manifest**：`kubectl kustomize platform/retention-purge/` → build OK；pytest 内嵌斷言：5 欄 cron、Forbid、restartPolicy Never、runAsNonRoot、`DATABASE_URL` 僅經 `secretKeyRef`（無明文 value）、全檔無 AKIA／password／私鑰素材。
- **lifespan 整合測試**：`RETENTION_PURGE_ENABLED=true` 時 TestClient 進出各觸發一次啟動／stop_event set（測試 `test_lifespan_starts_and_stops_scheduler`）。

## 4. 設計備註

- **同源凭證**：排程器不另闢刪除路徑，全部走 `svc.purge`；因此 dry-run 計數、legal hold 排除（租戶級）、`purge_runs`／audit_logs 凭證與手動 API 行為一致，运维只需看同一組表。
- **只碰 purge_job 類別**：預設仅 `audit_logs`（365 天【推定】）；Loki／S3 lifecycle／CloudWatch 类别由基礎設施端執行（retention-policy §3.6 分工），排程器不越權。新增類別只要把政策 `delete_method` 改 `purge_job` 即自动纳入。
- **legal hold ≠ 失敗**：平台級／類別級 hold 使 purge 回 409，排程器记 `skipped` continued；租戶級 hold 由 `svc.purge` 排除該租戶條目。解 hold 後下一輪自动補刪（§5.3 語意）。
- **錯誤隔離與告警**：单類別非預期例外 → `status=error`、rollback、继续其他類別；单輪有 error 時 CLI exit 1 → CronJob `backoffLimit: 2` 重試＋failedJobsHistory 留憑證。worker 回圈模式则單輪失敗只記 log 不中斷（常駐服务优先存活）。
- **環境變數**（全部可选、無金鑰）：`RETENTION_PURGE_ENABLED`（lifespan 執行緒，預設关）、`RETENTION_PURGE_DRY_RUN`（預設 false＝實刪；观察期可先 true）、`RETENTION_PURGE_INTERVAL_SECONDS`（預設 86400）、`RETENTION_PURGE_CATEGORIES`（逗号清單）。
- **lab 过渡方案**：lab backend 用 pod 内 SQLite（`sqlite:////tmp/dev.db`），独立 CronJob pod 无法共用该檔案；lab 要在 backend Deployment 设 `RETENTION_PURGE_ENABLED=true` 用行程內排程器（`deploy/backend.yaml` 属 hwyuan-portal/deploy/，不在本包範圍，未改），或等 PostgreSQL DSN 定案后启用 CronJob。
- **安全**：CronJob 只需 ServiceAccount（不存取 K8s API，無 RBAC）；DB DSN 经 Secret 注入；映像沿用 backend（arm64 相容 python:3.12-slim）、non-root uid 10001。

## 5. 未解決事項（移交）

1. **migration `f5e6d7c8b9a0` 未在實際 PostgreSQL 執行過**（承 IN §5.1）：CronJob 上線前置＝`alembic upgrade head`＋建立 `backend-secrets/database-url` Secret（部署時建立，本包不寫金鑰）。
2. lab 启用路徑需改 `hwyuan-portal/deploy/backend.yaml`（加 `RETENTION_PURGE_ENABLED=true`）——該檔不在本包範圍（scope 限 backend/＋gitops/），請 owner 或後續包处理。
3. `docs/ops/retention-policy.md` §6 與 `WORKPKG-IN.md` §5.2 之「排程器未接」文字更新不在本包範圍，請 owner 對齊（本包即其解法）。
4. CronJob 映像暂用 `:latest`；正式上線建議钉住 digest（参照 `deploy/lab-override/backend.yaml` 例）。
5. Loki／Flow Logs／CloudTrail／DNS 基礎設施端保留設定仍為 placeholder（承 IN §5.3，bucket／log group 名未定）。
6. 排程频率（每日 03:30 UTC）与 `successfulJobsHistoryLimit: 7` 为【推定】运维参数，可依告警策略调整（改 manifest 即可，程式端無假設）。