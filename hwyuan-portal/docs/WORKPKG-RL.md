# WORKPKG-RL：修「登入後 /apps 顯示未登入」

日期：2026-12-17
狀態：已完成并通过線上驗證（2026-12-17 02:00 CST rollout）

## 問題

使用者在 https://console.hwyuan.uk/login 完成 Cognito Hosted UI 登入（頁面顯示「已登入／前往主畫面／登出」），但點「我的應用」（/apps）仍顯示「尚未登入」。

## 根因

`frontend/lib/auth.ts` 的 `TOKEN_KEY` 常數在原始碼中被寫成字面量 `'***'`（3 個字元，推測是某次編輯／模板替換時被遮罩字串污染），而：

- `lib/api.ts` 的 `getAuthToken()`、`lib/sse.ts`、`components/AppShell.tsx`、`components/AdminShell.tsx` 全部讀寫 15 字元的 `'hwyuan_id_token'`。
- 因此 /login 頁把 Hosted UI 回呼 fragment 中的 id_token 存到 `localStorage['***']`（login 頁自己用 `isLoggedIn()` 讀同一個錯 key，所以顯示「已登入」）。
- /apps 頁的 `fetchApps()` 經 `authHeaders()` → `getAuthToken()` 讀 `localStorage['hwyuan_id_token']` → 空 → 不带 `Authorization` 標頭 → 後端回 401（缺少 bearer token）→ /apps 顯示「尚未登入」。

部署映像 `rb2-20261217` 的 bundle 可佐證：auth 模組（webpack module 7139）的 `setItem`/`getItem`/`removeItem` 用 3 字元 key，API 模組用 15 字元 key——存的與讀的对不上。

Implicit flow 本身正常：Cognito client callback（`https://console.hwyuan.uk/login`）、/login 頁的 fragment 解析（`parseTokenFromHash`，id_token 優先）、exp 檢查（30 秒緩衝）都正確；不是 hash 未解析、也不是 token 過期問題。

## 修法

`frontend/lib/auth.ts:21`：

```ts
// 修正前
const TOKEN_KEY = '***';
// 修正後
const TOKEN_KEY = 'hwyuan_id_token';
```

全 frontend 掃描確認無其他 `'***'` 字面量殘留（僅註解／文件字串中的合法用法）。

## 驗證

1. `npx tsc --noEmit`：通過（exit 0）。
2. 重建映像：`docker buildx build --platform linux/amd64`，带 Cognito build args（domain=hwyuan-console.auth.us-west-2.amazoncognito.com、client=43imsqu445q9202lagpnidgnu1、scopes=openid），tag `rl-20261217`。
3. Push ECR（175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend）→ `kubectl set image` → rollout。
4. 部署後確認（實測通過）：
   - 新 bundle（chunk 469-dd80cb8bde957de5）：auth 模組 `setItem`/`getItem`/`removeItem` 全部用 15 字元 `hwyuan_id_token`，無 `***` 殘留；Cognito domain/client id 已内嵌。
   - login chunk（page-96a3dfd1a7389bb1）：仍含 `location.hash` fragment 解析與 id_token 處理（implicit flow 未壞）。
   - pycognito SRP 取真 id_token（exp 3600s、iss 正確）注入 localStorage 後前往 /apps：頁首顯示帳號（28e123b0-…）＋「登出」，不再顯示未登入；重新整理後仍為已登入（token 保留）。
   - 清除 token 後 /apps：正確顯示「尚未登入＋前往登入」（真 401 路徑保留）。
   - 带 token 的 GET /v1/apps 通過 JWT 驗簽（不再 401）；目前回 404「租戶尚未建立」属租戶 provisioning 問題，不在本包範圍。
5. /apps 只在真 401 時顯示「尚未登入＋前往登入」（原有逻辑正確，未改）。

## 影响範圍

- 只改 `frontend/lib/auth.ts` 一行；`lib/api.ts`、`lib/sse.ts`、AppShell、AdminShell、login/apps 頁邏輯皆未動。
- 未改 STATUS-MATRIX.md、未改後端。
- 既有使用者 localStorage 中 `***` 的殘留 token  will 被忽略（過期 key），重新登入一次即可。
