# WORKPKG-BI — frontend 收尾（1.41／1.43a／1.43b／1.43d／1.63）

日期：2026-12-16
範圍：只改 `hwyuan-portal/frontend/`＋本文件。**未改 backend、未改 STATUS-MATRIX.md**。
驗證：`npx tsc --noEmit` exit 0；`npm run build` exit 0（10 頁全過）。

## 1. 任務 1.41 — Cognito 登入

- **新增 `lib/auth.ts`**：Cognito Hosted UI 用戶端（implicit flow，`response_type=token`）。
  - `getCognitoConfig()`／`isCognitoConfigured()`：讀 `NEXT_PUBLIC_COGNITO_DOMAIN`、
    `NEXT_PUBLIC_COGNITO_CLIENT_ID`、`NEXT_PUBLIC_COGNITO_SCOPES`（皆公開值，無 secret）。
  - `buildCognitoLoginUrl()`：導向 `{domain}/login?client_id=…&redirect_uri={origin}/login&scope=openid`。
  - `parseTokenFromHash()`：解析 Cognito 回呼的 URL fragment（`#id_token=***
    （fragment 不經伺服器）。
  - `saveAuthToken()`／`clearAuthToken()`：localStorage `hwyuan_id_token`，
    與 `lib/api.ts getAuthToken()`、`lib/sse.ts` 既有慣例一致（所有 /v1/* 與 SSE 自動帶 Bearer）。
  - `decodeJwtPayload()`／`isTokenExpired()`／`displayNameFromClaims()`／`isOperator()`：
    僅解碼顯示（驗簽是後端 `get_principal()` 的工作）。
- **改寫 `app/login/page.tsx`**：
  - 已設定 Cognito：「使用 Cognito 登入」導向 Hosted UI；回呼 /login 時解析 token、
    清除 fragment、顯示帳號並導向 `/`。營運者 MFA 由 Cognito Hosted UI 強制（使用者池設定），前端不另行處理。
  - 未設定（本地開發）：「開發模式」手動貼上 JWT（後端 APP_ENV != production 亦接受 X-Test-Sub）。
  - 已登入：顯示帳號（cognito:username → email → sub）、營運者標記、登出按鈕。
- **改寫 `components/AppShell.tsx`**（client component）：帳號從 token JWT 解出；
  未登入顯示「登入」連結；登出清除 token；餘額改接 `GET /v1/billing/balance`
  （401/404/網路錯誤 fallback mock 並標「示意」）。
- **改寫 `components/AdminShell.tsx`**：顯示 token 解出的營運者帳號與群組狀態
  （非 operators 群組提示「API 將回 403」，對應 `require_operator()`）；登出按鈕。
  admin 登入本體由 ALB Cognito＋MFA 處理（ui-plan 第 508 行路由慣例）。

## 2. 任務 1.43a — 費用變化與配額檢查（apps/[id] 擴縮分頁）

既有 `POST|PATCH /v1/apps/{id}:preview` 顯示（cost delta＋quota_checks 表格）保留，本包補：

- **套用閘門**：「套用變更」按鈕改為 `disabled={!preview || !quotaOk || !!preview.rejected_reason}`，
  title 提示「請先預覽變更確認費用與配額」——DoD「送出前顯示費用變化與配額檢查結果」硬性化。
- **新增 `AutoScalingPanel`**：自動擴縮（HPA：最少/最多副本、CPU 目標 %）與自動搬移
  （rebalance）開關。後端 `:preview` 會讀 `run_options.autoscaling.enabled`，但
  `AppUpdate`（PATCH）尚不接受 autoscaling／rebalance 欄位（任務 1.53 部分實作），
  故控件停用＋唯讀顯示 run_options 現值＋「尚未支援修改」說明（非啞按鈕）。
- **方案配額區塊**：`GET /v1/quotas/limits`（`fetchQuotaLimits()`，新增於 lib/api.ts）
  顯示映像／卷／請求儲存上限；副本／CPU 配額仍由 :preview quota_checks 回傳。
- 修正預覽表格錯字（总量→總量、proposed→提議）。

## 3. 任務 1.43b — 帳單與用量（含 CSV）

改寫 `app/billing/page.tsx`：

- **已接真實端點**：
  - 餘額／低額門檻：`GET /v1/billing/balance`（fallback mock 時明示「示意」）。
  - 本月已用／預估月底／方案／依應用費用表：`GET /v1/usage/summary`
    （`totals.cost_cents`、`estimated_total_cents`、`apps[]`、`period_start/end`、`plan_code`）。
  - 儲值：`POST /v1/billing/topup`（保留）。
- **CSV 匯出**：前端組檔（BOM＋UTF-8），API 模式匯出真實 per-app 費用列＋總計＋方案；
  summary 不可用時匯出說明列（不造假資料）。後端無 CSV 端點，維持前端組檔。
- **明確「尚未支援」**（後端無端點，ui 標示原因）：
  - 每日費用圖：usage_records 僅當月聚合，無逐日明細端點。
  - 交易紀錄：無帳單明細端點（金流 1.47 待確認服務商）。
  - 低餘額提醒設定：balance API 僅回讀 `low_balance_alert_cents`，無 PATCH 端點。

## 4. 任務 1.43d — 前端 SSE

`lib/sse.ts` 既有實作（fetch-based、Authorization header、指數退避重連、忽略 `:` comment 心跳）
已符合需求；本包：

- **驗證後端行為**（唯讀，未改）：`backend/app/routers/events.py` 心跳間隔
  `settings.sse_heartbeat_seconds` 預設 20 秒（DoD）；`services/events.py` sanitize
  會移除 `node/node_name/nodename/hostname/host/instance_id/node_ip` 等節點識別欄位
  （租戶流），admin 流保留 node 欄位。
- `lib/sse.ts` 文件註解補齊 1.43d 對齊說明（心跳→ALB 不 idle 斷線、租戶去節點名、
  /v1/admin/* 僅 admin.hwyuan.uk）。
- 租戶串流（apps/[id] 設定分頁 `/v1/events/stream`）與營運串流
  （admin `/v1/admin/events/stream`）已於 WORKPKG-AF 接入，沿用。

## 5. 任務 1.63 — Compose 部署頁

改寫 `app/compose/page.tsx`＋**新增 `lib/dotenv.ts`**：

- **上傳**：compose 檔案（.yaml/.yml/.json，FileReader）＋貼上文字；清空／載入範例。
- **.env（選填）**：上傳或貼上；`parseDotenv()`（註解、引號、export 前綴）、
  `findComposeVars()`（偵測 `${VAR}`）、`interpolateCompose()`（插入值或 `:-預設`，
  收集「尚未填寫」清單，畫面 1-D／1-E 的 [待填寫] 提示）。
- **轉換報告（畫面 1-E）**：改走 `POST /v1/stacks:convert-advanced`
  （`convertComposeAdvanced()`／`validateCompose()` 新增於 lib/api.ts），
  entries 依 status 分組（阻擋／已調整／提醒／已對應），顯示「結果：可以部署／有阻擋」。
  受阻時「建立堆疊」停用。
- **可改設定**：報告區每服務每連接埠提供類型選擇（HTTP/TCP/UDP/不對外，
  3306/5432/6379 等預設「不對外」）與方案選擇（方案預設／共享／專屬節點）。
  註明：後端 `StackServiceIn` 尚無 ports／plan 欄位，選擇僅記錄於報告
  （待任務 1.37a／1.61 後端支援）。
- **專案壓縮檔**：按鈕停用＋「尚未支援」說明（後端無上傳正規化端點，任務 1.56
  compose-normalizer 未接入 portal-api）。
- **我的堆疊**：`GET /v1/stacks` 清單；**匯出 compose**（`GET /v1/stacks/{id}/compose.yaml`
  下載）；刪除（含持久卷 confirm，沿用）。
- 「我的應用以堆疊分組」：`App` 模型無 stack 欄位、`GET /v1/apps` 無分組資訊，
  於頁面註明「暫未按堆疊分組（後端尚未提供關聯欄位）」。

## 新增／修改檔案

| 檔案 | 動作 |
|---|---|
| `frontend/lib/auth.ts` | 新增（Cognito 用戶端） |
| `frontend/lib/dotenv.ts` | 新增（.env 解析／變數插入） |
| `frontend/app/login/page.tsx` | 改寫（Cognito 登入＋回呼＋開發模式） |
| `frontend/components/AppShell.tsx` | 改寫（帳號／登出／即時餘額） |
| `frontend/components/AdminShell.tsx` | 改寫（營運者帳號顯示／登出） |
| `frontend/app/billing/page.tsx` | 改寫（usage/summary 真實資料＋CSV） |
| `frontend/app/compose/page.tsx` | 改寫（上傳／.env／convert-advanced 報告／匯出） |
| `frontend/app/apps/[id]/page.tsx` | 修改（套用閘門、AutoScalingPanel、配額上限） |
| `frontend/lib/api.ts` | 修改（fetchQuotaLimits/checkQuota/convertComposeAdvanced/validateCompose；ApiApp.run_options 加 autoscaling/rebalance 可選欄位） |
| `frontend/lib/sse.ts` | 修改（文件註解，無行為變更） |

## 未解決／待後端

- autoscaling／rebalance 寫端點（任務 1.53）；堆疊-應用關聯（分組）；
  ports／plan 欄位（1.37a／1.61）；壓縮檔上傳正規化（1.56）；
  逐日費用／交易明細／低額門檻 PATCH（1.43b 相關後端）。
- Cognito 前端環境變數（`NEXT_PUBLIC_COGNITO_DOMAIN`／`NEXT_PUBLIC_COGNITO_CLIENT_ID`）
  需部署時提供（值為公開 client 設定，非 secret）；未提供時登入頁自動降級為開發模式。
- 【不確定】admin.hwyuan.uk 與 console 是否共用同一 user pool（ui-plan 未明確，未查 infra）。
