# WORKPKG-BK1 — admin 運營 UI：cost-guard／legal-holds／retention／audit export（前端接線 12 條）

- **日期**：2026-12-17
- **範圍**：BJ1 稽核找出「後端有、前端沒接」的 12 條路由，全部在 `hwyuan-portal/frontend` 補上 API 函式與頁面。
- **不改**：STATUS-MATRIX.md；backend（BE2 正在修，本包未動）。

## 0. TL;DR

- **api.ts 新增 12 條路由函式＋型別**（全部 `require_operator` 端點，無 mock fallback）。
- **新增 3 個 admin 頁面**：`/admin/cost-guard`、`/admin/legal-holds`、`/admin/retention`（含 audit export 區）；AdminShell 导航加 3 個分頁。
- **`npx tsc --noEmit` exit 0**；`npm run build` exit 0，新路由 `/admin/cost-guard`（3.95 kB）、`/admin/legal-holds`（3.36 kB）、`/admin/retention`（4.67 kB）全過。
- **映像**：`hwyuan-portal-frontend:bk1-20261217-r1`（buildx `--platform linux/amd64`，QEMU 交叉建置；Cognito 三 build-arg 與執行中映像一致，不退化）。
- **部署與線上驗證**：見 §3（後端 Pending 期間的實際結果如實記錄）。

## 1. 12 條路由 → 前端接線對照

全部位於 `backend/app/routers/costguard.py`（4 條）與 `retention.py`（8 條），前端函式位於 `frontend/lib/api.ts`：

| # | 方法 | 路由 | api.ts 函式 | 使用頁面 |
|---|---|---|---|---|
| 1 | GET | `/v1/admin/cost-guard` | `fetchCostGuard()` | cost-guard（設定＋records 表） |
| 2 | POST | `/v1/admin/cost-guard/check` | `runCostGuardCheck({tenant_id, used_gb?, open_ports?, month_cost?})` | cost-guard（手動檢查表單） |
| 3 | POST | `/v1/admin/cost-guard/check-from-usage` | `runCostGuardCheckFromUsage(tenant_id)` | cost-guard（用量檢查按鈕） |
| 4 | POST | `/v1/admin/cost-guard/{tenant_id}/resume` | `resumeCostGuard(tenant_id)` | cost-guard（PAUSE 列「恢復」按鈕） |
| 5 | GET | `/v1/admin/legal-holds` | `fetchLegalHolds(includeReleased)` | legal-holds（清單＋含已解除切換） |
| 6 | POST | `/v1/admin/legal-holds` | `createLegalHold({case_number, scope_type, tenant_id?, note?})` | legal-holds（設定表單） |
| 7 | DELETE | `/v1/admin/legal-holds/{hold_id}` | `releaseLegalHold(hold_id)` | legal-holds（生效中列「解除」按鈕） |
| 8 | GET | `/v1/admin/retention` | `fetchRetention()` | retention（政策表，含 last_purge） |
| 9 | POST | `/v1/admin/retention/policies` | `upsertRetentionPolicy({category, retention_days?, delete_method?, note?})` | retention（Upsert 表單） |
| 10 | PATCH | `/v1/admin/retention/policies/{category}` | `patchRetentionPolicy(category, {legal_hold?, hold_case?, …})` | retention（類別層 legal hold 表單） |
| 11 | POST | `/v1/admin/retention/purge` | `triggerRetentionPurge({category?, dry_run?})` | retention（purge 表單，預設 dry-run） |
| 12 | GET | `/v1/admin/audit-logs/export` | `exportAuditLogs(query)`（JSON）／`exportAuditLogsCsv(query)`（CSV 下載） | retention（匯出區：條件＋JSON 預覽＋CSV） |

**型別**（`lib/api.ts`，逐欄位對齊後端 `_record_out`／`_policy_out`／`_hold_out`／purge 回傳）：
`ApiCostGuardConfig`、`ApiCostGuardRecord`、`ApiCostGuardOut`、`ApiCostGuardDecision`、`ApiCostGuardCheckOut`、`ApiCostGuardUsageCheckOut`、`ApiLegalHold`、`ApiLegalHoldListOut`、`ApiRetentionPolicy`、`ApiRetentionOut`、`ApiPurgeOut`、`ApiAuditExportLog`、`ApiAuditExportOut`、`ApiAuditExportQuery`。

**錯誤語義如實顯示**（不吞）：check 未提供任何指標→400；租戶不存在→404；hold 案號重複→400；hold 已解除→409；retention 類別不存在→404；非 purge_job 類別 purge→400；legal hold 中 purge→409；export since/until 非 ISO→400、format 非 json/csv→400。全部經 `ApiError.status/detail` 呈現在 ErrorBox／表單错误行。

## 2. 頁面設計（照 AdminStates 四態，無假資料）

- **`/admin/cost-guard`**（`app/admin/cost-guard/page.tsx`）：
  - 「目前設定」表（enabled、egress/ports/cost 上限、currency）＋「租戶保護狀態」表（paused、pause_reasons、last_decision、updated_at；PAUSE 列有「恢復」按鈕→#4）。
  - 手動檢查表單（#2：至少一項指標；送出後顯示 decisions 明細＋paused/reasons）；用量檢查（#3：顯示 used_gb、month_cost、currency、窗口起點）。
  - records 空→EmptyBox（註記 process-local 語義：未檢查過的租戶不在清單，可用手動檢查建立）。
- **`/admin/legal-holds`**（`app/admin/legal-holds/page.tsx`）：
  - 清單（案號、範圍 tenant/platform＋租戶、備註、建立者、生效中/已解除）；「含已解除」切換（#5 的 include_released）。
  - 設定表單（#6：案號、範圍下拉；tenant 範圍時租戶 ID 必填——前端先行驗證，後端仍回 404）；生效中列「解除」（#7）。
- **`/admin/retention`**（`app/admin/retention/page.tsx`）：
  - 政策表（類別、保留天數、刪除方式、類別層 legal hold＋案號、最後 purge（dry-run 標記＋筆數）、更新者/時間）。
  - Upsert 表單（#9）；PATCH 表單（#10：legal_hold 開關＋案號）；purge 表單（#11：類別＋dry-run 核取框預設勾選，結果顯示 deleted_rows／cutoff／held_tenants_excluded／purge_run_id）。
  - 稽核匯出區（#12）：租戶/action/actor/since/until 條件；「匯出 JSON（預覽）」顯示前 50 筆明細；「下載 CSV」以 Blob 觸發瀏覽器下載（檔名 `audit-logs-export.csv`）。
- **導航**：`components/AdminShell.tsx` 的 `ADMIN_NAV` 加「成本保護」「法律保留」「保留政策」三項（pathname 精確比對高亮，沿用既有機制）。

## 3. 驗證記錄（2026-12-17）

**環境**：BE2 已修好，backend pod 已 Running（驗證時 endpoints 正常），因此本包完成完整線上驗證。
**映像**：`bk1-20261217-r1`（buildx linux/amd64，QEMU 交叉建置）→ digest `sha256:aaddc1ac23bedcfd2b6f73b64d0d8b50067eb4475c5e5712741f62c19ef169b5` → `kubectl set image deploy/frontend` → rollout 成功（新 pod `frontend-648755fdc5-7w6zb` Running）。
**Build-arg**：Cognito 三值（domain/client_id/scopes）與既有映像一致，登入頁不退化。

### 3.1 讀取路徑（真 token＝operators 群組 IdToken，port-forward svc/backend）

| 端點 | 結果 |
|---|---|
| `GET /v1/admin/cost-guard` | **200**：config（egress 100GB／ports 20／cost 500 TWD／enabled）＋ records（初始空） |
| `GET /v1/admin/legal-holds`（含 `include_released=false`） | **200**：count 0，空清單 |
| `GET /v1/admin/retention` | **200**：11 條預設政策（audit_logs 365 天 purge_job 等） |
| `GET /v1/admin/audit-logs/export?format=json` | **200**：回傳真實稽核日誌（含 tenant_id／actor／action／detail） |
| `GET /v1/admin/audit-logs/export?format=csv` | **200**：`Content-Type: text/csv`＋`Content-Disposition: attachment; filename=audit-logs-export.csv`，表頭 `id,tenant_id,actor,action,target,detail,created_at` |
| 四條 GET 无 token | 全部 **401**「缺少bearer token」（require_operator 生效） |

錯誤路徑如實回傳：check 空 body→**422**；不存在租戶（check／check-from-usage／resume／legal-hold 建立）→**404**；不存在 hold id→**404**；`format=bogus`→**400**；`since=notadate`→**400**；policy category 空→**400**；不存在類別 PATCH／purge→**404**。

### 3.2 寫入路徑（真 token 實測，全部 200）

| 操作 | 結果 |
|---|---|
| `POST /cost-guard/check`（真實租戶 56b7e7f0…，低指標 used_gb=0.1） | **200**：`paused:false`，decisions egress/ports/cost 全 allow，租戶 entering records |
| `POST /cost-guard/check-from-usage`（同租戶） | **200**：`source:usage_records`、period_start 2026-12-01、used_gb 0、month_cost 0 TWD |
| `POST /cost-guard/{tenant_id}/resume`（同租戶） | **200**：paused:false、last_decision:allow、updated_at 更新 |
| `POST /legal-holds`（案號 BK1-VERIFY-20261217，platform scope） | **200**：建立成功，GET 清單 count 1 生效中 |
| `DELETE /legal-holds/{id}` | **200**：解除成功；`include_released=true` 清單仍見該筆（released 狀態） |
| `POST /retention/policies`（bk1_verify_test，30 天 manual） | **200**：upsert 成功（GET retention count 12） |
| `PATCH /retention/policies/bk1_verify_test`（legal_hold=true＋案號） | **200**：類別層 hold 生效 |
| `POST /retention/purge?category=bk1_verify_test&dry_run=true` | **200**：dry-run 回傳 deleted_rows 0／cutoff／held_tenants_excluded／purge_run_id。**注意**：後端对 manual 類別一律以 audit_logs 政策執行（response category=audit_logs、policy_retention_days=365），非 bk1_verify_test——後端現行行為，頁面如實顯示 response |

### 3.3 前端頁面（port-forward svc/frontend）

| 路徑 | 結果 |
|---|---|
| `/admin/cost-guard` | **200**，HTML 含「成本保護」 |
| `/admin/legal-holds` | **200**，HTML 含「法律保留」 |
| `/admin/retention` | **200**，HTML 含「保留政策」 |
| `/admin/audit`（既有頁，確認未受影響） | **200** |

### 3.4 殘留測試資料（如實記錄）

- legal hold `BK1-VERIFY-20261217`：已解除（inactive），清單含已解除時可見；無 DELETE-released API，屬正常殘留。
- retention policy `bk1_verify_test`：驗證用政策，無删除 API（只能 PATCH），保留作為文件證據；不影響 purge（manual 类别不進 purge_job 流程，且 purge 实际只跑 audit_logs）。
- cost-guard records 為 process-local，後端重啟即清空。

## 4. 限制與注意事項

- **cost-guard 狀態為 process-local**（後端 `CostGuardService` 記憶體；docs 註明正式部署可換 Redis/DB）：後端重啟後 records 清空、且多副本時狀態不共享——頁面如實呈現，未做額外假象。
- **purge 僅 `delete_method=purge_job` 的類別**（目前只有 audit_logs）可經 API 手動觸發；其他類別後端回 400（「由基礎設施端處理」），頁面如實顯示。
- **check-from-usage 的費用單位**：後端以 usage_records 的 `cost_cents/100` 換算為 config.currency 主單位（元）再比較——頁面直接顯示後端換算後的值。
- **本包未動 backend**：BE2 修復期間後端 Pending，線上 API 實測受限（見 §3）。