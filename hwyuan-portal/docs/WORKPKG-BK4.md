# WORKPKG-BK4 — registry 憑證／租戶匯出／審計／app metrics／方案詳情 UI（前端接線 9 條）

- **日期**：2026-12-17
- **範圍**：BJ1 稽核（`docs/WORKPKG-BJ1.md`）找出「後端有、前端沒接」的 9 條路由：
  registry 憑證 GET/PUT/DELETE（row 80–82）、registry DELETE（row 79）、租戶匯出 GET /v1/export（row 71）、
  自身審計 GET /v1/tenants/me/audit-logs（row 97）、app metrics GET /v1/apps/{id}/metrics（row 48，實測 200 但無 UI）、
  方案詳情 GET /v1/plans/{plan_id}（row 74，code-only）。
- **不改**：STATUS-MATRIX.md；backend（BE2 併行中，本包未動任何後端檔）。
- **併行注意**：`lib/api.ts`、`DeployWizard.tsx`、`AppShell.tsx` 等多檔由其他工作包（BK1/BK3/BK5/RO 等）同時修改；
  本包一律以 grep 錨點定位＋增量 patch，未覆盖任何他人變更（build 前以 `find -newermt` 確認工作樹完整）。

## 0. TL;DR

- **api.ts 新增 9 條路由函式＋7 個型別**（檔尾「WORKPKG-BK4」區，:2030–2172；無 mock fallback）。
- **新增 2 個頁面**：`/registries`（私有 registry 清單＋憑證管理＋刪除）、`/account`（帳號資料＋匯出＋自身審計）。
- **新增 1 個分頁**：`/apps/[id]`「用量曲線」（GET /v1/apps/{id}/metrics?days=，自建零依賴 SVG 元件 `components/UsageCurve.tsx`）。
- **新增 1 個面板**：`/deploy` 步驟 3「方案詳情」（GET /v1/plans/{plan_id}，best-effort）。
- **AppShell 導航**新增「私有 Registry」「帳號與資料」兩項；`docs/FRONTEND-ROUTES.md` 附 BK4 增補節（append-only）。
- **`npm run typecheck`（tsc --noEmit）exit 0**；**`npm run build` exit 0**，新路由 `/registries`（4.18 kB）、`/account`（4.41 kB）全過。
- **映像**：`hwyuan-portal-frontend:bk4-20261217-r2`（buildx `--platform linux/amd64`，QEMU 交叉建置；
  Cognito 三 build-arg 與執行中映像一致：domain=`hwyuan-console.auth.us-west-2.amazoncognito.com`、
  client=`43imsqu445q9202lagpnidgnu1`、scopes=`openid email profile`，不退化）。
  **修訂 history**：r1（`sha256:563efbeb…`）建置快照早於兩處繁中修正（placeholder「不显示」→「不顯示」、
  空態「所选」→「所選」、confirm「确定／无法撤销」→「確定／無法撤銷」）→ 作廢，改以 r2 部署；
  r1 與 r2 僅此字串差異，API 驗證結果（§4.3）對兩者皆成立。
- **部署與線上驗證**：見 §4。

## 1. 9 條路由 → 前端接線對照

前端函式位於 `frontend/lib/api.ts`（:2030–2172，全部沿用既有 `request<T>`＋`authHeaders(token)`）：

| # | 方法 | 路由 | api.ts 函式 | 使用頁面 |
|---|---|---|---|---|
| 1 | GET | `/v1/registries/{id}/credentials` | `fetchRegistryCredentials(registryId)` | /registries（「憑證狀態」按鈕） |
| 2 | PUT | `/v1/registries/{id}/credentials` | `putRegistryCredentials(registryId, {username, password})` | /registries（寫入憑證表單） |
| 3 | DELETE | `/v1/registries/{id}/credentials` | `deleteRegistryCredentials(registryId)` | /registries（「revoke 憑證」按鈕） |
| 4 | DELETE | `/v1/registries/{id}` | `deleteRegistry(registryId)`（204） | /registries（「刪除 registry」按鈕） |
| 5 | GET | `/v1/export` | `fetchMyExport()` | /account（匯出 JSON 下載） |
| 6 | GET | `/v1/tenants/me/audit-logs?limit=` | `fetchMyAuditLogs(limit)` | /account（審計表格，limit 20–1000） |
| 7 | GET | `/v1/apps/{id}/metrics?days=` | `fetchAppMetrics(appId, days)` | /apps/[id]「用量曲線」分頁 |
| 8 | GET | `/v1/plans/{plan_id}` | `fetchPlanDetail(planId)`（公開端點） | /deploy 步驟 3 方案詳情面板 |
| 9 | GET | `/v1/registries` | `fetchRegistries()`（既有） | /registries（清單主體） |

**型別**（逐欄位對齊後端 schemas／routers）：
`ApiRegistryCredentialStatus{registry_id, secret_ref, exists, revoked}`、
`ApiRegistryCredentialPut{username, password}`、
`ApiExportOut{tenant, apps, settings, audit_logs, usage, builds}`（對應 `account.ExportOut`）、
`ApiAuditLogRow{id, tenant_id, actor, action, target, detail, created_at}`（對應 `retention._audit_row`）、
`ApiMyAuditLogsOut{tenant_id, count, logs}`、
`ApiMetricsPoint{period_start, period_end, cpu_core_hours, memory_gb_hours, storage_gb_hours, network_gb, cost_cents}`（對應 `schemas.MetricsPoint`）、
`ApiAppMetricsOut{app_id, app_name, status, window_start, window_end, days, allocation, totals, series}`（對應 `schemas.AppMetricsOut`）。

**錯誤語義如實顯示**（不吞、不 fallback）：
- credentials GET/PUT/DELETE 404＝registry 不存在或跨租戶 → 表格內該列顯示 `[status] detail`。
- DELETE registry 404 detail「凭证不存在」→ actionMsg 如實顯示。
- export／audit 404 detail 含「租戶尚未建立」→ 整頁切換為 `<TenantSetup />`（照 domains 頁模式）。
- metrics 404「應用不存在」→ 分頁內 ErrorBox＋重試（重試計數 tick 強制重 fetch）。
- plans/{id} 404「方案不存在：{id}」→ 詳情面板顯示失敗訊息，**不 fallback 到清單資料**、不擋 wizard。

## 2. 頁面設計（誠實原則，無假資料）

### 2.1 `/registries`（新增，`app/registries/page.tsx`）

- 四態：loading／unauthorized（401→登入提示）／no-tenant（404「租戶尚未建立」→TenantSetup）／error（detail＋重試）／data。
- 清單欄：名稱、registry_host、secret_ref、建立時間、**憑證狀態**（lazy：點「憑證狀態」才 fetch；
  顯示 `exists`→「存在」／`revoked`→「已 revoke」／否則「不存在」＋secret_ref）、操作。
- **寫入憑證**：username＋password 表單（password `type="password"`、`autoComplete="new-password"`）；
  PUT 成功後**立即清空 password  state**，畫面只顯示 `secret_ref`——明文永不驻留、永不顯示（與後端契約一致：
  API 永不回傳明文，明文只存入 Secrets Manager）。
- **revoke 憑證**：`window.confirm` 二次確認，文案明示「刪除後部署拉取將無法使用此憑證（可重新 PUT）」；
  DELETE 冪等，成功後狀態列更新為「已 revoke」。
- **刪除 registry**：`window.confirm` 二次確認；成功（204）後自清單移除該列。
- 空態：「尚無私有 registry」＋說明文字。

### 2.2 `/account`（新增，`app/account/page.tsx`）

- 帳號區：GET /v1/tenants/me——username、namespace、信任等級（new/standard/trusted 中文化）、配額、建立時間。
- 匯出區：「匯出我的資料（JSON）」按鈕 → GET /v1/export → 浏览器原生 `Blob`＋`URL.createObjectURL` 下載
  `hwyuan-export-{username}-{date}.json`；成功後顯示各區塊筆數（apps/audit/builds/settings/usage）。
  文案明示「後端保證不含任何秘密素材（憑證只以 secret_ref 呈現）」。
- 審計區：GET /v1/tenants/me/audit-logs，limit 	select（20/50/100/200/500/1000，上限對齊後端 `min(limit,1000)`）；
  表格欄：時間、操作者（actor）、動作（action）、對象（target）；「共 N 筆」顯示後端回傳 count；四態＋重試。

### 2.3 `/apps/[id]`「用量曲線」分頁（新增 tab）

- tab 陣列新增 `{ key: 'metrics', label: '用量曲線' }`（概覽／擴縮與資源之後）；`?tab=metrics` 深連可達。
- **僅在切到该分頁時才 fetch**（effect 依賴 `[id, tab, metricsDays, metricsTick]`），避免拖慢其他分頁。
- 窗口 select：7／30／90／365 天（對齊後端 `days` 1–365）；顯示 window_start～window_end。
- 合計區：cost_cents（cents＋`formatDollars`）、cpu_core_hours、memory_gb_hours、storage_gb_hours、network_gb、当前配置
  （replicas／cpu_millicores／memory_mb／mode；null 顯示「—」）。
- **曲線**：`components/UsageCurve.tsx`（新增，零依賴純 SVG polyline）——x 軸為各計費週期起始日（MM-DD）、
  y 軸為 cost_cents；hover `<title>` 顯示完整資訊；空 series 顯示空狀態文字，**不画示意線**；
  全零窗口 `maxV||1` 防除零。
- **誠實文案**：頁面明示「後端聚合 usage_records 之計費週期序列；**非即時叢集指標**」——
  後端 docstring 自述「portal reads its own DB only」，不得標示為即時。
- 同步修正 3 處過時「後端無 metrics 端點」注記（`apps/[id]/page.tsx` 概覽分頁、`usage/page.tsx` 頁首與來源行）。

### 2.4 `/deploy` 步驟 3「方案詳情」面板（新增）

- 所選方案变化時 fetch GET /v1/plans/{plan_id}（best-effort，失敗不擋 wizard——部署資格由後端權威验証）。
- 顯示：方案名稱／id／tier、月基本價（**`price_cents === null` → 「價格待定案（任務 3.10）」，不自造數字**）、
  需驗證、對外端口上限（0→「不對外」）、映像大小上限、卷大小上限、自訂網域上限、每副本資源上限。

### 2.5 AppShell 導航（`components/AppShell.tsx`）

NAV 陣列於「映像建置」（BK3）之後新增：
`{ href: '/registries', label: '私有 Registry' }`、`{ href: '/account', label: '帳號與資料' }`（各附 WORKPKG-BK4 注記）。

## 3. 建置

- `npm run typecheck`（`tsc --noEmit`）→ **exit 0**（含全部 BK4 新檔＋他人同期變更）。
- `npm run build`（`next build`）→ **exit 0**；路由表含 `/registries`（4.18 kB）、`/account`（4.41 kB）、
  `/apps/[id]`（12.7 kB，含 metrics 分頁）、`/deploy`（12 kB，含方案詳情面板）。
- 映像：`docker buildx build --platform linux/amd64`（宿主 aarch64，QEMU 交叉建置）
  → `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:bk4-20261217`。
- build context 為共享工作樹快照：build 前 `find app components lib -newermt` 確認含 BK3/BK5 等他人变更（未丢失）。

## 4. 部署與驗證（全部通過）

### 4.1 部署

- `docker buildx build --platform linux/amd64`（QEMU 交叉建置）→ push ECR
  → `hwyuan-portal-frontend:bk4-20261217-r2`（**`sha256:a71977d2b2cead4ef01727d810c66aaf00b4511f90e93c4e28c129ff4071d0b7`**；
  r1 `sha256:563efbeb…` 因兩處繁中修正作廢，見 §0 修訂 history）。
- `kubectl -n hwyuan-portal set image deploy/frontend frontend=…@sha256:a71977d2…`
  → `rollout status` **successfully rolled out**；pod `frontend-6d87447576-l7jqn` **1/1 Running**，
  image digest 與 push 結果一致（jsonpath 實測）。
- backend 同期為 `backend-5c4cbd9b66-wcjdm` Running（BE2 已修復 Pending；本包未動 backend）。

### 4.2 線上頁面與 bundle（console.hwyuan.uk 實測；r2 部署後重驗）

- HTTP 200：`/`、`/registries`、`/account`、`/apps`、`/deploy`、`/usage`。
- bundle 內容檢核（curl chunk → grep，r2 版 chunk）：
  - `/registries` page chunk（`page-3c7b614552622bfe.js`）含 `credentials` 端點字串 ✓；簡體字（不显示／确定）0 命中 ✓
  - `/account` page chunk 含 `audit-logs`＋`/v1/export` ✓；簡體字 0 命中 ✓
  - `/apps/[id]` page chunk 含 `metrics`＋`polyline`（UsageCurve）＋「用量曲線」分頁标签；「所選」繁中 1 命中、「所选」简中 0 ✓
  - `/deploy` chunk 含 `plans/`＋「方案詳情」面板 ✓

### 4.3 真 token API 驗證（IdToken 來自 `lab/cognito-test/bi1_token.json`，0600，內容未輸出；經 console.hwyuan.uk 同源 proxy）

| 端點 | 結果 |
|---|---|
| `GET /v1/tenants/me` | **200** `{username:test, namespace:t-test, trust_level:standard}` |
| `GET /v1/registries` | **200** `[]`（空清單→UI 空態） |
| `GET /v1/plans` | **200** `count:6` |
| `GET /v1/plans/shared-mini` | **200** `{name:共享池・入門…, tier:shared, price_cents:null, max_memory_mb:1024}`——price null 與 UI「價格待定案」一致 |
| `GET /v1/plans/no-such-plan-xyz` | **404** `{"detail":"方案不存在：no-such-plan-xyz"}`（UI 如實顯示、不 fallback） |
| `GET /v1/export` | **200** 含 tenant 完整物件 |
| `GET /v1/tenants/me/audit-logs?limit=5` | **200** `{tenant_id:…, count:5}` |
| `GET /v1/apps/{id}/metrics?days=30` | **200** `{days:30, window_start/end}`；`series:[]`、totals 全 0（測試租戶無用量記錄→UI 空狀態路徑如實呈現） |
| `GET /v1/apps/no-such-app-xyz/metrics` | **404** `{"detail":"應用不存在"}` |
| **憑證生命週期**：`POST /v1/registries`（測試列 bk4-verify-tmp） | **201** |
| `GET …/credentials`（初始） | **200** `{exists:false, revoked:true, secret_ref:""}` |
| `PUT …/credentials` `{username, password}` | **200** `{exists:true, revoked:false}`＋`secret_ref:hwyuan/tenants/…/registries/…`；**GET 回應實測不含明文密碼（False）** |
| `DELETE …/credentials`（revoke） | **200** `{exists:false, revoked:true, secret_ref:""}`（冪等；再 GET 同結果） |
| `DELETE /v1/registries/{id}` | **204**（測試列已清，無殘留） |
| 無 token 對照：`/v1/registries`、`/v1/export`、`/v1/tenants/me/audit-logs` | 皆 **401**（UI unauthorized 態路徑一致） |

**備注**：刪除 registry 後 `GET /v1/registries/{id}` 回 **405**——後端本就無單一 registry GET 路由（僅清單＋DELETE），
非錯誤；BK4 UI 刪除後直接自本地清單移除，不依賴此路由。

## 5. 邊界與已知限制

- **曲線元件為自建**：任務指示「用現有 usage 曲線元件」，但 grep 確認 frontend 此前**沒有任何 chart 套件或曲線元件**
  （package.json dependencies 僅 js-yaml/next/react/react-dom；components/ 無 chart 類）→ 自建零依賴 SVG 元件
  `components/UsageCurve.tsx`，不引入新依賴（build 體積＋0）。
- **metrics 非即時**：後端 series 為計費週期聚合（usage_records），UI 文案已如實標注；即時叢集指標仍需後端補端點。
- **憑證明文**：PUT 表單的 password 送出後即清空；GET 只回狀態——與後端「API 永不回傳明文」契約一致。
- **plans price_cents 全 null**（任務 3.10 待 owner 定案）→ UI 顯示「價格待定案」。
- **DELETE /v1/tenants/me 未接**：後端實作為「不真刪」（回 CleanupTask 清單、`deleted` 恒 false），
  屬帳號刪除流程，非本包範圍（BJ1 row 96 另案）。
- 未改 STATUS-MATRIX.md；未改任何 backend 檔；未刪除或搬移任何既有檔案。