# WORKPKG-QH1｜運行中 App 詳情頁「連接埠」編輯區（加／改／刪 → PATCH → 生效）

日期：2026-12-18
範圍：纯前端（`frontend/app/apps/[id]/page.tsx`、`frontend/lib/api.ts`）；後端零改動（`apps.py` 屬 QF1 in-flight，不碰）
映像：`175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:qh1-20261218`（manifest `sha256:54d0dba1…`）
狀態：已部署上 production（rollout 完成）

## 背景

使用者要求：在運行中 app 詳情頁（`https://console.hwyuan.uk/apps/5f63b97b07fc4b32b59284ef26e933a4?tab=scaling`）直接調整連接埠。

查証結論：後端已齊備——`PATCH /v1/apps/{id}` 接 `run_options.ports`（`port_validation.validate_ports` → 422 附欄位路徑）、`GET /v1/apps/{id}/ports` 回生效狀態、schema `PortSpec`（name/container_port/protocol/expose）。缺口在前端：`components/PortEditor.tsx` 只被 `DeployWizard.tsx` 使用；詳情頁只有唯讀顯示（PA3 版本被後續 PR1 對同一檔的改動覆蓋）。QH1 補回。

## 改動

### `frontend/lib/api.ts`
- `ApiAppPortsStatus` 對齊 PA1 後端實際回應 shape：`{app_id, configured, primary_port, effective:{service:{ports}, ingress_route:{entry_points, routes}, available, error?}}`；移除 PA3 -era 假設欄位（desired/synced/updated_at 等不存在嘅欄位）。

### `frontend/app/apps/[id]/page.tsx`
- 新增 `portSig()`（忽略 name 嘅 dirty 偵測簽名）＋ `PortsPanel` 元件：
  - **初值**：`portsToSpecs(app.run_options?.ports, primary_port)`——官方 int[] 兼容轉換器（`lib/port-policy.ts`），舊格式無痛升級。
  - **編輯**：嵌入共用 `PortEditor`（與 DeployWizard 同一元件、同一驗證規則，不另寫第二套）。
  - **額度**：`fetchPlans()` 取 app plan 嘅 `max_external_ports` 傳畀 PortEditor（`PlanLimits`／`/v1/quotas/limits` 無此欄位，只能用 plans 端點）。
  - **送出**：`updateApp(id, {run_options: {...既有 run_options, ports, primary_port}})`——整包 merge，保留 env/volumes/command/stdin/tty/args，避免後端整覆重設為預設值。
  - **錯誤**：顯示 422 `ApiError.fields` 欄位級錯誤（後端附欄位路徑）。
  - **未改動／驗證錯誤時 button disabled**（portSig 比較）。
  - **成功後**：re-fetch app ＋ 重取 `fetchAppPorts` 生效狀態。
- **scaling tab**（`tab === 'scaling'`）加入「連接埠」Section——使用者 URL 就係 tab=scaling，不另開新 tab key。
- **生效狀態**：顯示 `GET /v1/apps/{id}/ports` 嘅 configured／effective（service ports、ingress routes）；kubectl 失敗時 graceful 降級「尚未部署或無權限讀取，僅顯示期望設定」，不擋編輯。
- **埠 URL**：PA4 規則——主埠 bare subdomain、其他 `<port>-<subdomain>`（`portEndpoint`／`formatPortLabel`）。
- **overview 分頁修復**：ports 推導改用 `portsToSpecs`＋埠列渲染，避免 PortSpec dict 顯示成 `[object Object]`。
- 簡體字 typo 修復（「并經」「只顯示」→繁體）。

## 驗證（全部實際執行結果，2026-12-18）

| 項 | 結果 |
|---|---|
| `npx tsc --noEmit` | 0 錯誤 |
| `npm test` | 28/28 pass |
| 後端 pytest `test_port_validation.py` | 25 passed |
| 後端 pytest `test_workpkg_pa2.py`＋`pa4`＋`test_apps.py` | 46 passed（GET /ports shape、PATCH run_options、422 驗證契約） |
| `scripts/build-frontend.sh qh1-20261218` | build＋push ECR 成功（linux/amd64） |
| `kubectl set image` ＋ rollout | successfully rolled out；deploy image 確認係 `:qh1-20261218` |
| `curl /login \| grep -c '尚未設定 Cognito'` | 0（Cognito build-arg 有內嵌） |
| 詳情頁 `curl …?tab=scaling` | HTTP 200（8.3KB shell；client-rendered，HTML 入無字樣属正常） |
| 「連接埠」字樣（pod 內 definitive grep） | 存在於 `.next/static/chunks/app/apps/[id]/page-*.js` 同 `.next/server/app/apps/[id]/page.js` |
| 線上路由 `GET /v1/apps/5f63…/ports`（無 token） | **401**「缺少bearer token」——路由已上、auth guard 生效 |

### 無害測試（重要偏離，如實記錄）

任務要求用 operator/tenant token 對 `5f63b97b…` 做 live GET 200＋同值 PATCH 200。**未執行**，原因三項，全部查証過：

1. **Operator token 攞唔到 200**：`_get_tenant_for`（apps.py）無 operator bypass——operator（`ij-operator@example.com`，sub 無對應 tenant row）打 tenant-scoped endpoint 會回 404「租戶尚未建立」。屬 tenant 隔離設計，非 bug。
2. **Tenant token 攞唔到而唔傷人**：`5f63b97b…`（ubuntu4）屬 tenant `9d7f21a0…`＝Cognito 用戶 `112021073@live.asia.edu.tw`（真實用戶）。重置佢密碼先攞到 SRP token——會鎖 real user 出佢自己账号，違反無害原則。DB 入面只有兩個 tenant（呢個＋yuenhowai），都無安全可用嘅測試賬號。
3. **Live PATCH 本身唔係無害**：`update_app` 用 `body.run_options.model_dump()` **整覆** run_options，而 `RunOptions` schema 無 `plan` 欄位（plan 係 `AppCreate` 頂層欄位喺建立時寫入 `run_options["plan"]`）→ 任何含 run_options 嘅 PATCH 都會吞咗 `plan` 鍵（ubuntu4 現值 `plan=shared-mini`）。即係「PATCH 同值 ports」都會改動用戶 app 嘅記錄。

替代驗證（已做）：後端 pytest 46/46 喺 test DB 完整驗證 GET /ports 200 shape＋PATCH run_options 200＋422 契約；live 401 驗證路由同 guard。**用户 app `5f63b97b…` 嘅 ports 零改動**（DB 現況：`ports=[]`、`primary_port=null`、`plan=shared-mini`，QH1 前後的確係咁）。

## 已知限制與建議（後端，QH1 唔改）

1. **PATCH run_options 整覆吞 `plan`**（上述）。建議後端改为 merge：`new_ro = {**(app.run_options or {}), **body.run_options.model_dump()}`。`apps.py` 屬 QF1 in-flight 檔，建議 QF1 落地後跟進。前端已盡量merge（env/volumes/command/stdin/tty/args），但 `plan` 無法經 schema 帶入。
2. **autoscaling 鍵同理**：若 app 嘅 run_options 有 `autoscaling` 鍵，run_options PATCH 整覆會吞掉（`update_app` 只喺 `body.autoscaling` 非空時先 merge）。已查 DB：目前所有 app 嘅 run_options 都無 autoscaling 鍵，影響為零；_future_ 若 autoscaling 存返入 run_options 就要一併處理。
3. **Operator 睇唔到 tenant app 嘅 ports**：如屬需求（运维视角），後端要畀 `_get_tenant_for` 加 operator bypass 或獨立 admin endpoint。

## 注意（并行工作）

建置期間發現另一并行 session 喺同一 tree 建 `qj1-20261218`（14:02 開始，含 QH1 改動——共享工作目錄）。QH1 映像係 13:59 context snapshot（page.tsx@13:57、api.ts@13:56，即 QH1 測試通過嘅版本）；若 QJ1 其後部署，佢嘅映像會同時包含 QH1 同 QJ1 嘅改動。`lib/api.ts` 喺 14:07 有第三方改動（非 QH1），QH1 映像無包含。

## 改檔清單

- `frontend/lib/api.ts`——`ApiAppPortsStatus` 對齊實際回應
- `frontend/app/apps/[id]/page.tsx`——`PortsPanel`＋`portSig`＋scaling「連接埠」Section＋overview 埠列修復
- `docs/WORKPKG-QH1.md`——本文件