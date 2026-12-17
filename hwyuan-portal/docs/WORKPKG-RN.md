# WORKPKG-RN｜登入後 /apps 回 404「租戶尚未建立」→ 建租戶並打通

狀態：已完成并通过線上驗證（2026-12-17 rollout）

## 問題

RL 修好 `TOKEN_KEY`（`hwyuan_id_token`）後，前端重新登入帶真 token 呼叫 `GET /v1/apps`
仍回 **404「租戶尚未建立」**。根因：後端所有資源端點（`/v1/apps`、`/v1/quotas`、
`/v1/registries`、`/v1/apps/{id}/domains`）都以 `tenants.cognito_sub == JWT.sub`
歸屬租戶；DB 的 tenants 表是空的（RD 審計：tenants=[]、apps=[]），沒有任何租戶列。

## 後端 POST /v1/tenants 盤點（任務 1）

- `backend/app/routers/tenants.py`：`POST /v1/tenants`（201，`CurrentPrincipal`＝任何
  通過 Cognito 驗簽的呼叫者皆可**替自己**建租戶；`cognito_sub` 取自 JWT `sub`，
  body 的 `cognito_sub` 欄位被忽略）、`GET /v1/tenants/me`、`GET /v1/tenants/{username}`。
- `backend/app/services/tenants.py:create_tenant()`：`validate_username`（`[a-z0-9]{3,20}`、
  不含 `-`）→ username 唯一 → cognito_sub 唯一 → 配額取 `shared-mini` plan（無則
  fallback 5 apps / 2000m / 2048MB）→ `namespace=t-<username>`、`TrustLevel.NEW`、
  建 Wallet(balance 0)。
- 權限結論：**無 operator 限制**，属 first-login 自助流程，設計上任何登入用戶可建。

## 前端改動（任務 2）

| 檔案 | 改動 |
|---|---|
| `lib/api.ts` | 新增 `TenantCreatePayload`、`createTenant()`（POST /v1/tenants，带 Bearer） |
| `lib/auth.ts` | 新增 `suggestTenantUsername(claims)`：从 `cognito:username`→email 本地部分推導合法 username，不合法時以 sub（去 `-`）補綴至 `[a-z0-9]{3,20}` |
| `components/TenantSetup.tsx`（新） | 一鍵建租戶引导卡片：預填推導 username、前端 regex 驗證、`createTenant()` 成功後 `window.location.reload()`；400（名稱已被使用）顯示可換名称重試 |
| `app/apps/page.tsx` | `source` 新增 `'no-tenant'` 狀態：攔截 `ApiError 404` 且 detail 含「租戶尚未建立」→ 渲染 `<TenantSetup/>`（不再顯示一般錯誤頁）；真 401 路徑保留 |

行為：登入 → /apps 遇到 404 → 顯示「建立你的租戶」引导（一鍵或改名）→ 建完自動
reload → `GET /v1/apps` 回 200 `[]` → 顯示空清單「還沒有任何應用」。

## 為目前登入帳號建租戶（任務 3）

使用者帳號：`yuenhowai20050213@gmail.com`（Cognito sub `a861f380-7091-7020-d60b-30439f368174`，
租戶池 us-west-2_XAPWZNwj1）。該帳號密碼不在本機（不應重設），故在 backend pod 內
直接调用 app 自身的 `create_tenant()` 服务建列（与 API 路径同一代码）：

- tenant `ec60d811dba246aab5a31c2c98e061c5`、username `yuenhowai20050213`、
  namespace `t-yuenhowai20050213`、trust `new`、quota 5/2000/2048、Wallet 0。

## 驗證（任務 4）

1. `npx tsc --noEmit`：通過。`npm run build`：通過（11 routes）。
2. 映像：`docker buildx build --platform linux/amd64` 帶 Cognito build args
   （domain=https://hwyuan-console.auth.us-west-2.amazoncognito.com、
   client=43imsqu445q9202lagpnidgnu1、scopes=`openid email profile`），
   tag `rn-20261217` → push ECR → `kubectl set image` → rollout 完成。
3. **真 token API 驗證**（pycognito SRP 取 test@example.com id_token，port-forward
   svc/backend，實測）：
   - `GET /v1/apps`（無租戶）→ **404「租戶尚未建立」**（重現問題）
   - `POST /v1/tenants {"username":"test"}` → **201**（id/namespace/quota 正確）
   - `GET /v1/apps` → **200 `[]`** ✅
   - `GET /v1/tenants/me` → **200**（租戶资料正確）
4. 用户帳號租戶已建（見上），其登入後 /apps 不再 404。

## 影响範圍

- 前端 4 檔（3 改 1 新）；後端零改動；未改 STATUS-MATRIX.md。
- 注意：backend 用 pod 內 `sqlite:////tmp/dev.db`（無 PVC）——pod 重啟會丢租戶列，
  属既有 lab 限制；屆時用戶重新登入走一鍵建租戶即可重建。
- 验证過程為 test@example.com 建了租戶 `t-test`（SRP 測試路徑產物，保留無害）。