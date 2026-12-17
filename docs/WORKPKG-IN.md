# WORKPKG-IN — 2.23／2.24／2.26 收尾

> 日期：2026-12-16。範圍：`hwyuan-portal/backend/`＋本檔＋`docs/ops/` 三份現況表回填。
> 規則：不得刪除或搬移任何檔案；同一步驟失敗 3 次即停手；不寫金鑰；繁體中文台灣用字。
> 關聯：`WORKPKG-Q.md`（盤點）、`docs/ops/retention-policy.md`（2.23）、`docs/ops/account-deletion.md`（2.24）、`docs/ops/cost-protection.md`（2.26）。

## 1. 任務完成狀態

| 矩陣項 | 收尾前狀態 | 本包完成後 |
|---|---|---|
| 2.23 日誌與稽核保留 API | ❌ 僅 `GET /v1/admin/audit-logs` 查詢；purge／政策／legal hold 未實作 | ✅ 保留管理 API 全組落地（政策查询／修改、purge dry-run 與實刪、legal hold、稽核匯出 json／csv、租戶自身稽核查詢） |
| 2.24 帳號刪除與資料匯出 | ⚠️ `GET /v1/export`＋`DELETE /v1/tenants/me` 已有但匯出缺稽核紀錄；文件未回填 | ✅ 匯出含 `audit_logs` 欄位（＝§3.1 audit.json 內容）；新增 `GET /v1/tenants/me/audit-logs`；4 個新測試＋30 項真实 HTTP 実測 |
| 2.26 每租戶成本保護 | ⚠️ `cost_guard.py` 服務層已有但**未接任何 API** | ✅ `/v1/admin/cost-guard` 三端點接線（status／check／resume），PAUSE 與 resume 寫 audit_logs；9 個新測試＋実測 |

## 2. 程式碼變更清單

### 新增
| 檔案 | 內容 |
|---|---|
| `app/services/retention.py` | 保留服務：`DEFAULT_POLICIES`（loki_tenant／loki_platform 30d compactor、flow_logs 90d、dns_logs 90d、cloudtrail 365d、audit_logs 365d purge_job、billing 不自動刪……，皆【推定】，法規待確認見 retention-policy §7）；`ensure_default_policies`、`purge`（dry-run 計數＋實刪＋legal hold 排除＋PurgeRun 記錄）、`tenant_audit_logs` |
| `app/routers/retention.py` | `prefix=/v1/admin`、全部 `require_operator`：`GET /retention`、`POST /retention/policies`、`PATCH /retention/policies/{category}`、`POST /retention/purge`（預設 `dry_run=true`）、`GET /audit-logs/export`（json／csv，tenant_id／action／since／until 過濾）、`GET／POST／DELETE /legal-holds` |
| `app/routers/costguard.py` | `prefix=/v1/admin/cost-guard`：`GET ""`（設定＋各租戶記錄）、`POST /check`（至少一項指標；PAUSE 寫 `cost_guard.pause`）、`POST /{tenant_id}/resume`（寫 `cost_guard.resume`）；`set_cost_guard_service()` 測試注入點 |
| `alembic/versions/f5e6d7c8b9a0_..._2_23.py` | 新 head（`d4e5f6a1540b` → `f5e6d7c8b9a0`）：建 `retention_policies`、`purge_runs`、`legal_holds` 三表＋`audit_logs.created_at` 索引 |
| `tests/test_retention.py` | 26 個測試：權限 403、預設政策、upsert／PATCH 與 audit、purge dry-run／實刪／404／400、legal hold 409（平台層＋類別層）、hold CRUD、匯出 json／csv／過濾、租戶自身稽核 scope |
| `tests/test_costguard_api.py` | 9 個測試：403、config／records、超流量 PAUSE＋audit、邊界內 ALLOW、月費用門檻、缺指標 400、未知租戶 404、resume＋audit |

### 修改
| 檔案 | 變更 |
|---|---|
| `app/models.py` | 新增 `RetentionPolicy`／`PurgeRun`／`LegalHold` 三 class；`AuditLog.created_at` 加 `index=True` |
| `app/main.py` | 註冊 `retention.router`、`costguard.router` |
| `app/routers/account.py` | `ExportOut` 加 `audit_logs` 欄位；匯出內含租戶自身稽核紀錄；新增 `GET /v1/tenants/me/audit-logs`（僅本租戶、上限 1000） |
| `app/services/cost_guard.py` | 新增 `all_records()`（operator 查詢用） |
| `tests/test_account.py` | 新增 4 個測試（匯出含稽核、自身稽核 scope／401／404） |
| `tests/test_workpkg_gc.py` | **既有失敗修正**：chart 以 `\| quote` 渲染 apiVersion（帶引號），原斷言未考慮；改為去引號後比對（含 calico v3 對照段） |

## 3. 実測證據

- **pytest 全量**：`.venv/bin/python -m pytest -q` → **437 passed, 1 warning**（收尾驗證時全綠；本包執行期間多次全量通過，其間曾見其他並行 agent 改檔造成之瞬時失敗，重跑即恢復）。
  - 新測試 3 檔合计 48 passed（test_retention 26＋test_costguard_api 9＋test_account 13）。
  - 全量期間曾零星出現非本包檔案（`test_workpkg_jl`／`test_workpkg_z`）之瞬時失敗（AttributeError／NameError），單檔重跑與後續全量皆通過（共享 tree 下其他並行 agent 同時改檔所致之觀察，非本包引入；如再現請以單檔重跑確認）。
- **真实 HTTP 実測**（uvicorn 127.0.0.1:8199、临时 sqlite、`X-Test-Sub`／`X-Test-Op` header；script：scratch `live_in_test.py`）→ **30 項 checks 全 PASS**，涵蓋：
  - 2.24：建租戶 201、export 含 audit_logs、DELETE 回 6 類 task 且 `deleted=false`、export 含 `account.delete_requested`、自身稽核僅本租戶條目、無 auth 401。
  - 2.23：非 operator 403、`GET /v1/admin/retention` 預設政策（含 audit_logs=365 天）、PATCH flow_logs→120 天、purge dry-run 只回筆數、platform legal hold 下 purge 409、解除後恢復 200、csv 匯出含 attachment 標頭、json 匯出 6 筆。
  - 2.26：config 預設值（100GB／20埠／500 TWD）、check 101GB→paused=true（reason「出網流量 101GB 超過上限 100GB」）、records 反映 paused、resume→false、非 operator 403。
- **文件回填**：`docs/ops/retention-policy.md` §6、`docs/ops/account-deletion.md` §6、`docs/ops/cost-protection.md` §7 之「實作現況」表已更新為落地後狀態。

## 4. 設計備註

- purge API 僅實作 `audit_logs`（`delete_method=purge_job`）之 DB 刪除；Loki compactor／S3 lifecycle／CloudWatch retention 類別由基礎設施端執行，後端只管理政策記錄與 purge run 憑證（符合 retention-policy §3.6 分工）。
- 所有預設保留年限為【推定】；法规需求確認前不得对外承諾合規年限（retention-policy §7）。
- cost_guard 保護狀態為 process-local（`_records` dict）；正式部署可由 billing-worker／cron 週期呼叫 check，介面不變即可換 Redis／DB 後端。
- 秘密素材一律只回 `secret_ref`；本包所有新端點與測試不含任何金鑰明文。

## 5. 未解決事項（移交）

1. **migration 未在實際 PostgreSQL 執行過**（測試環境用 `Base.metadata.create_all`）；部署前需 `alembic upgrade head` 驗證 `f5e6d7c8b9a0`。
2. purge **排程器未接**（cron／worker 定期呼叫 purge 端點）；目前僅手動／外部觸發。
3. Loki／Flow Logs／CloudTrail／DNS 之基礎設施端保留設定仍為 placeholder（bucket／log group 名未定，retention-policy §7）。
4. account-deletion.md §3.3 之 job 制 `POST /v1/export`＋pre-signed URL 設計與已實作同步 `GET /v1/export` 不一致（pending-decisions B17），文件已標注、實作未改。
5. 帳號刪除之 30 天冷靜期、取消刪除、清除 worker 未實作（目前為 dry-run 盤點）。
6. cost-protection.md §4 之三條費用異常規則（日 30%、小時 3 倍、US$5 突增）未實作，僅單一月份門檻。
7. `STATUS-MATRIX.md` 之 2.23／2.24／2.26 列文字更新不在本包範圍（範圍限定 backend/＋docs），請 owner 或後續包對齊。
8. 共享 tree 下並行 agent 同時改檔曾造成瞬時測試失敗（見 §3）；全量重跑可恢復。