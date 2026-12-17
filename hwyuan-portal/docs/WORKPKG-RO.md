# WORKPKG-RO：登入安全加固 — Authorization Code + PKCE、token 改 sessionStorage、CSP 加嚴

日期：2026-12-17
狀態：已完成并通過線上驗證（2026-12-17，frontend 映像 `ro-20261217` rollout 完成）

## 問題（改造前）

1. **Implicit flow**：`console.hwyuan.uk` 的 Cognito Hosted UI 登入用 `response_type=token`，id_token 出現在 callback URL 的 `#fragment`——會留在瀏覽器歷史、可能被 referrer 與存取 log 記錄，且 XSS 可直接讀取。
2. **token 存 localStorage**：`hwyuan_id_token` 存 `localStorage`，跨分頁共享且永久留存（除非登出），XSS 竊取面最大。
3. **CSP 不夠嚴**：`next.config.mjs` headers() 的 CSP 含 `script-src 'self' 'unsafe-inline'`（Next.js App Router 的 inline flight scripts `self.__next_f.push(…)` 需要），等同放棄 script 注入防護；且無 `frame-ancestors`／`base-uri`／`form-action`。

## 修法

### 1. Cognito client（infra 端）

`us-west-2_XAPWZNwj1` / client `43imsqu445q9202lagpnidgnu1`（public client，無 secret）：

| 欄位 | 改造前 | 改造後 |
|---|---|---|
| AllowedOAuthFlows | `[code, implicit]` | **`[code]`**（移除 implicit） |
| AllowedOAuthScopes | `openid email profile` | 同（不變） |
| CallbackURLs | `https://console.hwyuan.uk/login` | 同（不變） |
| LogoutURLs | `https://console.hwyuan.uk/` | 同（不變） |
| ExplicitAuthFlows | USER_PASSWORD／SRP／REFRESH_TOKEN | 同（不變） |
| ClientSecret | 無 | 無（PKCE 不需要） |

- 變更方式：**boto3**（`update_user_pool_client`）。⚠️ 本環境的 `aws` CLI 会把命令中的 URL 字串參數替換成抓取回來的頁面內容（實測 `--callback-urls` 收到 HTML、报 InvalidParameter），**Cognito 參數含 URL 時一律用 boto3**。
- ⚠️ `update_user_pool_client` 的 OAuth 欄位若未帶齊（如只帶 ExplicitAuthFlows），API 會把 AllowedOAuthFlows／CallbackURLs 等**清空**——必須每次帶完整 OAuth 欄位組。
- **admin 不受影響**：`admin.hwyuan.uk` 的 ALB 認證用獨立 client `78pnhqbog7fsfcla5aqpkcou9p`（有 secret），未動。
- `PreventUserExistenceErrors` 維持原值（LEGACY），未趁机变更。

### 2. 前端 PKCE 流程（`frontend/lib/auth.ts` 重寫，300 行）

1. `buildCognitoLoginUrl(): Promise<string>`（**async**）：
   - `generateCodeVerifier()`：32 隨機字節 → base64url（43 字元，RFC 7636 要求 43–128）。
   - `computeCodeChallengeS256()`：`crypto.subtle.digest('SHA-256', …)` → base64url。
   - `generateState()`：16 隨機字節 base64url（CSRF 防護）。
   - verifier／state 存 sessionStorage（`PKCE_VERIFIER_KEY`／`PKCE_STATE_KEY`），導向 `{domain}/oauth2/authorize?response_type=code&client_id=…&redirect_uri=…&scope=…&code_challenge=…&code_challenge_method=S256&state=…`。
2. callback `/login?code=***&state=…`：核對 state → `exchangeCodeForToken()` POST `{domain}/oauth2/token`（`grant_type=authorization_code` + `code` + `code_verifier` + `client_id` + `redirect_uri`；public client 無 secret；CORS 已實測放行）→ 取 `id_token`。
3. **token 不再出現在 URL**：移除 `parseTokenFromHash()`（不再解析 `#id_token=***
4. **token 儲存改 sessionStorage**：`getStoredToken()` 讀 `sessionStorage('hwyuan_id_token')`；首次讀取時若舊 `localStorage` 有值，**一次性搬移**到 sessionStorage 並 `removeItem`（既有使用者無縫迁移，不強制重登）。
5. 過期／401 重登：`isTokenExpired()`（30 秒緩衝）與 `lib/api.ts` 的 401 處理路径不变，僅讀取源改 sessionStorage。

呼叫端同步：`app/login/page.tsx`（收 `?code` 回呼、await 非同步 login URL）、`lib/api.ts`（`getAuthToken()` → `getStoredToken()`）、`components/AppShell.tsx`／`AdminShell.tsx`／`TenantSetup.tsx`（import 改 `getStoredToken`）。`lib/sse.ts` 原本即走 `getAuthToken()`，無需修改。

### 3. CSP 加嚴（per-request nonce）

**新增 `frontend/middleware.ts`**（69 行）：每個請求產生隨機 nonce，同時設進 **request** header 的 `Content-Security-Policy`（Next.js app-render `parseRequestHeaders → getScriptNonceFromHeader` 會解析它，自動替所有 inline script 加 nonce 屬性）與 **response** header（供瀏覽器執行）。

CSP  directives：

| Directive | 值 | 說明 |
|---|---|---|
| default-src | `'self'` | — |
| script-src | `'self' 'nonce-…'` | **移除 `'unsafe-inline'`**；inline flight scripts 由 Next 自动套 nonce |
| style-src | `'self' 'unsafe-inline'` | **保留**：應用大量使用 React `style={{…}}` 屬性，nonce 只適用 `<style>` 元素／`<script>`，拿掉會全站破版 |
| img-src | `'self' data:` | — |
| font-src | `'self'` | — |
| connect-src | `'self' https://{COGNITO_DOMAIN}` | token 換票 POST 需放行 Cognito；WS 同源 `wss://console.hwyuan.uk/…`（logs/terminal）依 CSP3 規範 `'self'` 匹配同 origin 的 wss 变体（spec：“'self' now matches https: and wss: variants of the page's origin”），不需另列 |
| frame-ancestors | `'none'` | 防 clickjacking（較舊的 X-Frame-Options 同时保留） |
| base-uri | `'self'` | — |
| form-action | `'self'` | — |
| object-src | `'none'` | — |

- `NEXT_PUBLIC_COGNITO_DOMAIN` 由 middleware 於 **runtime** 讀取 → `Dockerfile` runtime stage 新增 `ARG/ENV NEXT_PUBLIC_COGNITO_DOMAIN`（build-stage ENV 不會带到 runtime stage；此值為公開資訊，已內嵌於 browser bundle，非憑據）。
- **前提：全站必須 dynamic rendering**（nonce 型 CSP 對 pre-rendered 快取 HTML 無效）→ `app/layout.tsx` 加 `export const dynamic = 'force-dynamic'`；build 輸出確認所有路由為 `ƒ`（dynamic）、Middleware 已编譯。
- **`next.config.mjs` 移除旧 CSP header**（避免 request/response 双 CSP header 的交集語意混乱）；保留 HSTS（`max-age=31536000; includeSubDomains`）、`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: strict-origin-when-cross-origin`。
- middleware matcher 排除 `_next/static`、`_next/image`、`favicon.ico`（靜態資源不跑 middleware）。

### 4. Dockerfile

- runtime stage：`ARG NEXT_PUBLIC_COGNITO_DOMAIN=""` + `ENV NEXT_PUBLIC_COGNITO_DOMAIN=${NEXT_PUBLIC_COGNITO_DOMAIN}`（供 middleware runtime 读）。
- `ARG NEXT_PUBLIC_COGNITO_SCOPES` 預設 `openid` → `openid email profile`。

### 5. `.env.example`

Cognito 段落更新：標注 Authorization Code + PKCE、implicit 已移除、scopes 預設改 `openid email profile`、`NEXT_PUBLIC_COGNITO_DOMAIN` 兼供 runtime middleware 使用。

## 驗證（全部通過）

1. **型別／編譯**：`npx tsc --noEmit` + `npm run build` 通過；所有路由 `ƒ` dynamic、Middleware 编譯成功。
2. **本地 nonce 验证**（`next start -p 3100`）：同一請求的 CSP header nonce == body `<script nonce="…">`（`/login`、`/apps` 皆 MATCH）；無 nonce 的 script 數 = 0。
3. **部署**：`docker buildx build --platform linux/amd64`（build args：domain=`hwyuan-console.auth.us-west-2.amazoncognito.com`、client=`43imsqu445q9202lagpnidgnu1`、scopes=`openid email profile`）→ tag `ro-20261217`（`sha256:ae24b53bcdaaffc9519d13ffc643156e57b50c04f787b431bcf003553fca260a`）→ push ECR → `kubectl set image` → `rollout status` Completed，pod Running（revision 14）。
4. **線上頁面**：`/`、`/login`、`/apps`、`/billing` 皆 HTTP 200，且每頁 CSP header 带 per-request nonce；`script-src` 無 `'unsafe-inline'`；`connect-src` 含 Cognito domain；header nonce == body script nonce（MATCH）；`cache-control: no-store`（dynamic 生效）。
5. **Cognito 行為**（實測）：
   - `/oauth2/authorize?response_type=code&…&code_challenge=…&code_challenge_method=S256` → **302** 导向 Hosted UI `/login`，URL 帶 `code_challenge` ✓。
   - `/oauth2/authorize?response_type=token`（implicit）→ 302 回 callback 带 **`#error=invalid_request&error_description=unauthorized_client`**，不核发 token ✓（implicit 已死）。
   - `POST /oauth2/token`（`grant_type=authorization_code` + `code_verifier`，假 code）→ 400 `{"error":"invalid_grant"}` 带 `access-control-allow-origin: https://console.hwyuan.uk` ✓（端点接受 PKCE 參數並進入 grant 驗證；CORS 放行）。
   - `grant_type=token` → 400 `{"error":"unsupported_grant_type"}` ✓。
6. **線上 bundle 檢查**：login chunk 含 `code_challenge`／`code_verifier`／`code_challenge_method`／`S256`／`sessionStorage`／`oauth2/token`／`hwyuan_id_token`；共享 chunk 含 `crypto.subtle`＋`digest`（S256 實作）；**無** `id_token=*** `access_token=*** fragment 解析殘留；`localStorage` 仅出现在一時性迁移动径（旧值搬入 sessionStorage 後刪除）。
7. **完整 E2E**（真實使用者登入 → code → token）：需真人憑據（测试用户為 FORCE_CHANGE_PASSWORD 狀態、憑据不出境），未在本包自動验证；机制層（authorize 302、token 端點 CORS＋參數接受、bundle 邏輯）已全部验证。**建議下次實際登入時手动确认** `/login?code` 回呼成功、URL 無 token、`sessionStorage` 有 `hwyuan_id_token`。

## 残留風險／后续工作包

- **WS 握手 `?token=<JWT>`**：瀏覽器 WebSocket 無法自订 Authorization header，`lib/api.ts` `wsUrl()` 仍把 id_token 附在 query（可能落入存取 log）。根除需後端 `streams.py` 支援 `Sec-WebSocket-Protocol` 或短效一次性 ticket——**不在本包範圍**（改了会中斷 logs/terminal），已在 `wsUrl()` doc 註记。
- **`style-src 'unsafe-inline'` 保留**：React inline style 屬性所需（見上）；若要收紧需全站改 CSS class，成本大。
- **token 仍存 sessionStorage**：XSS 仍可讀（但跨分頁隔离、关分頁即清）；更彻底方案為 httpOnly cookie + BFF session，改動面大，另议。
- **`ALLOW_USER_PASSWORD_AUTH` 仍開**：Hosted UI 登入依赖 direct grant；若后续要收紧（只留 SRP）需评估 Hosted UI 兼容性。
- **回滚耦合**：frontend 回滚到旧版（implicit）时，Cognito client 需同时把 `implicit` 加回 AllowedOAuthFlows（用 boto3 带完整 OAuth 欄位組），否则旧版登入会被拒（`unauthorized_client`）。

## 回滚方式

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
# frontend 回上一版（revision 13，digest 5cc57747ad81f196fea83c1e42a57c4a2937243807ee5694f5330342b2b58523）
kubectl -n hwyuan-portal rollout undo deploy/frontend
# 或指定：kubectl -n hwyuan-portal set image deploy/frontend \
#   frontend=175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend@sha256:5cc57747…
# Cognito 同步回滚（仅当旧 frontend 需要 implicit 时；boto3，带完整 OAuth 欄位）：
#   AllowedOAuthFlows=['code','implicit']
```

## 改动档案清单

| 档案 | 变更 |
|---|---|
| `frontend/lib/auth.ts` | 重寫（300 行）：PKCE S256、`exchangeCodeForToken()`、sessionStorage＋一次性迁移、移除 fragment 解析 |
| `frontend/middleware.ts` | **新增**（69 行）：per-request nonce CSP（request＋response header） |
| `frontend/app/layout.tsx` | `export const dynamic = 'force-dynamic'` |
| `frontend/app/login/page.tsx` | 收 `?code` 回呼＋state 核對、async login URL、文案改 sessionStorage |
| `frontend/lib/api.ts` | `getAuthToken()` → `getStoredToken()`；`wsUrl()` doc 標注 `?token=*** 残留風險 |
| `frontend/components/AppShell.tsx`／`AdminShell.tsx`／`TenantSetup.tsx` | import＋呼叫改 `getStoredToken()` |
| `frontend/next.config.mjs` | 移除旧 CSP header（保留 HSTS／XCTO／XFO／Referrer-Policy）＋doc 更新 |
| `frontend/Dockerfile` | runtime stage 加 `ARG/ENV NEXT_PUBLIC_COGNITO_DOMAIN`；scopes 預設改 `openid email profile` |
| `frontend/.env.example` | Cognito 段落更新（code flow＋PKCE、runtime 用途、scopes） |
| `docs/WORKPKG-RO.md` | 本文件 |

未改：`STATUS-MATRIX.md`（依任務規定）、`lib/sse.ts`（无需改）、backend（WS token 改動不在本包範圍）。
