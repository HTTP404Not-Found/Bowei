# Cognito Google 聯合登入設計（0.18，租戶池）

> 日期：2026-12-16｜依據：`plan/docs/tasks.md` 0.18 DoD、`docs/WORKPKG-BV.md`、`docs/WORKPKG-A.md`、`docs/WORKPKG-AP.md`、`lab/COGNITO-TEST.md`、`lab/COGNITO-OPERATOR.md`、AWS 官方檔案（2026-10-02 核對版）
> 性質：**只寫設計＋設定步驟，未執行任何 AWS／Google 寫入操作**（環境無 Google OAuth client，無法落地）
> 遵守：未刪除或搬移任何檔案；金鑰（Google client secret、Cognito client secret）一律不寫入本檔案與 repo

## 1. 目標與範圍

- 任務：0.18 DoD「租戶帳號池（Email 驗證、Google 聯合登入 `[待確認]`、`console.hwyuan.uk` callback）」中的 Google 聯合登入部分。
- **只加在租戶池 `hwyuan-tenants`**（`us-west-2_XAPWZNwj1`）。營運者池 `hwyuan-operators` **不開放** Google 聯合登入——強制 MFA 的營運身分以池內帳號＋TOTP 為主（沿用 `lab/COGNITO-OPERATOR.md` §6 與 `docs/WORKPKG-BV.md` 的建議）。
- 現況基準（本包以唯讀 `describe-user-pool`／`describe-user-pool-client` 於 2026-12-16 確認）：
  - 租戶池：`Domain=null`（**沒有任何 user pool domain**）、MFA=OFF、AutoVerify=[email]、UsernameAttrs=[email]、自助註冊開放（AdminCreate=false）。
  - 租戶 client `hwyuan-portal-client`（`43imsqu445q9202lagpnidgnu1`）：`AllowedOAuthFlows=null`、`CallbackURLs=null`、`AllowedOAuthScopes=null`、`LogoutURLs=null`、無 client secret；ExplicitAuthFlows 僅 `ALLOW_USER_SRP_AUTH`＋`ALLOW_REFRESH_TOKEN_AUTH`（純 SRP）。
  - repo 與環境查無任何 Google OAuth client id／secret（`docs/WORKPKG-BV.md` §一已 grep 確認）。
- 結論先行：**Google 聯合登入目前完全無法落地**，缺的不是「加一個 IdP」而已，而是整條 OAuth 基建（domain→client OAuth 設定→IdP→callback）。需求清單見 §7。

## 2. 決策前置（使用者拍板專案）

| # | 決策 | 現況 | 影響 |
|---|---|---|---|
| D1 | 是否開放 Google 聯合登入 | `docs/decisions.md` #11：預設**只開 Email／密碼、暫不開**；`docs/OPEN-QUESTIONS.md` #2 待使用者確認 | 未拍板前本檔案所有步驟不得執行 |
| D2 | 是否限定 Google Workspace（`hd` claim） | `docs/WORKPKG-AP.md` 未解決事項 #6：【待確認】 | 若限定：需 pre token generation Lambda 或 portal 側過濾（§6.3） |
| D3 | 登入網域策略：預設 `amazoncognito.com` prefix domain vs 自訂 domain（如 `auth.hwyuan.uk`） | 租戶池無 domain | 預設 domain 零憑證成本、最快落地；自訂 domain 需新 ACM 憑證＋DNS（§5 步驟 3b） |
| D4 | app callback 路徑 | `docs/WORKPKG-AP.md`：「ALB→portal `/oauth2/callback`（實際路徑以 portal 工作包為準）」 | 本檔案以 `https://console.hwyuan.uk/oauth2/callback` 為佔位，落地前與 portal 工作包核對 |
| D5 | 同 email 帳號是否自動連結（Google 使用者 vs 既有 SRP 使用者） | 未決策 | Cognito **不會**自動合併；若要連結需額外設計（§6.4） |

## 3. 目標架構（方案 A：portal 自行處理 OAuth，建議）

```
瀏覽器                portal（console.hwyuan.uk）        Cognito managed login            Google
  │ 1. /login 按「以 Google 登入」                          │                            │
  │──────────────────────────────▶│                        │                            │
  │ 2. 302 → Cognito /oauth2/authorize?response_type=code  │                            │
  │    &client_id=<web client>&redirect_uri=<app callback> │                            │
  │    &identity_provider=Google                           │                            │
  │◀──────────────────────────────│                        │                            │
  │ 3. 瀏覽器直接前往 Cognito authorize（**必須有 pool domain**）                          │
  │──────────────────────────────────────────────────────▶│                            │
  │ 4. Cognito 302 → accounts.google.com                  │                            │
  │    （redirect_uri = Cognito 自己的 /oauth2/idpresponse）│                            │
  │──────────────────────────────────────────────────────────────────────────────────▶│
  │ 5. 使用者授權 → 302 回 Cognito /oauth2/idpresponse?code=…                            │
  │◀──────────────────────────────────────────────────────────────────────────────────│
  │ 6. Cognito 302 → app callback https://console.hwyuan.uk/oauth2/callback?code=…    │
  │◀──────────────────────────────────────────────────────│                            │
  │ 7. portal 後端以 code 換 token（POST /oauth2/token，Basic client_id:secret）        │
  │──────────────────────────────▶│                        │                            │
  │ 8. 設定 session／localStorage('hwyuan_id_token') → 導向 /dashboard                  │
```

要點：

1. **兩個不同的 callback，不可混淆**：
   - Google 側登記的 redirect URI＝**Cognito 自己的** `https://<pool-domain>/oauth2/idpresponse`（Cognito 收 Google 回呼的中繼站）。
   - Cognito app client 登記的 callback＝**portal 的** `https://console.hwyuan.uk/oauth2/callback`（使用者最終落點，D4 路徑待 portal 工作包確認）。
2. client secret 只存在 portal 後端（換 token 時用）；前端只拿到 id_token／session。符合 `docs/FRONTEND-ROUTES.md`「正式實作應導向 Hosted UI 並將 id token 存入 `localStorage('hwyuan_id_token')`」。
3. 後端 JWT 驗證參數**不變**：issuer／JWKS 仍是租戶池（`lab/COGNITO-TEST.md` §6）；唯一差異是 id_token 的 `aud`＝**新 web client 的 client id**（不是 `43imsqu445q9202lagpnidgnu1`）。
4. 既有 SRP client `hwyuan-portal-client` **完全不動**（`lab/cognito-test/srp_auth.py` 迴歸測試不受影響）。

### 方案 B（替代，不建議現在做）：ALB `authenticate-cognito`

- 與營運者池（1.6a）模式一致：ALB 直接對接 Cognito，callback 為 `https://console.hwyuan.uk/oauth2/idpresponse`（ALB 標準路徑）。
- 不建議理由：① ALB（1.6）尚不存在；② ALB 層拿不到細粒度租戶邏輯（方案 A 由 portal 換 token、可注入租戶／方案資訊）；③ DoD 寫的是「`console.hwyuan.uk` callback」，方案 A 的 app callback 語意相符。若 1.6a 定案改走 ALB，本設計 §5 步驟 5 的 callback 改換即可，其餘步驟通用。

## 4. 先決條件總覽

| 條件 | 狀態 |
|---|---|
| 租戶池 `hwyuan-tenants` 存在、email 驗證已開 | ✅（DoD 的 Email 驗證部分已完成） |
| D1 使用者拍板開放 Google | ❌ 待決策 |
| Google Auth Platform OAuth client（id＋secret） | ❌ 不存在，需人在 Google Console 建立 |
| 租戶池 user pool domain（managed login） | ❌ `Domain=null`，**硬前置**（無 domain 則無 `/oauth2/authorize`、`/oauth2/token`、`/oauth2/idpresponse` 任何端點） |
| 具 OAuth code flow＋callback 的 app client | ❌ 現有 client 純 SRP、無 secret、無 callback |
| `console.hwyuan.uk` 可達（ALB＋portal） | ❌ ALB 未建（1.6）、Cloudflare→ALB CNAME 未建（`lab/DNS-CLOUDFLARE.md` 缺口 #1） |

## 5. 設定步驟（取得 Google client 後執行；每步附預期 outcome）

> 環境：`export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""`
> **金鑰紀律**：Google client secret 與新 client secret 全程不落 shell history／repo／檔案。建議用 `--cli-input-json file://`（檔案 chmod 600、用畢清除）或 boto3 從 Secrets Manager 讀值帶入；本檔案所有 `<…>` 佔位符不得以真實值替代後 commit。

### 步驟 1：Google Auth Platform 建 OAuth client（人在 Google Console）

1. [Google Cloud Console](https://console.cloud.google.com/) → 建或選專案 → **Google Auth Platform** → Get started（app 名稱、支援 email、受眾選 **External**、聯絡資訊）。
2. **Branding** → Authorized domains：加入 `amazoncognito.com`（方案 A 用預設 domain 時）；若 D3 選自訂 domain（如 `auth.hwyuan.uk`），改加其可註冊根網域（`hwyuan.uk`）——注意根網域授權會覆蓋所有子網域，安全性評估見 §8。
3. **Data Access** → scopes：加 `openid`、`.../auth/userinfo.email`、`.../auth/userinfo.profile`（只要這三個基本 scopes，可避開未驗證應用限制，見 §8）。
4. **Clients** → Create client → 應用型別 **Web application**：
   - Authorized JavaScript origins（無路徑）：`https://hwyuan-tenants.auth.us-west-2.amazoncognito.com`
   - Authorized redirect URIs：`https://hwyuan-tenants.auth.us-west-2.amazoncognito.com/oauth2/idpresponse`
   -（prefix 以步驟 3 實際建成的 domain 為準；若 `hwyuan-tenants`  prefixes 已被佔用，改用替代 prefix 並同步更新這三個 URL。）
5. 建立後立即記錄 **Client ID** 與 **Client secret**（2025-06 後建立的 client，secret 只顯示一次）。

**預期 outcome**：取得 `…apps.googleusercontent.com` 形式的 client id＋一段 secret；Google Console 三個 URL 與步驟 3 的 domain 一致。

### 步驟 2：secret 存入 Secrets Manager

```bash
# 值由操作者當場輸入，不經過 shell history（read -s）或另機輸入
aws secretsmanager create-secret --name hwyuan/google-oauth-client \
  --description "Google OAuth client for Cognito tenant-pool federation" \
  --secret-string '{"client_id":"<GOOGLE_CLIENT_ID>","client_secret":"***"}'
```

**預期 outcome**：`aws secretsmanager describe-secret --secret-id hwyuan/google-oauth-client` 存在；repo 與檔案無明文（與 `hwyuan/cognito-ops-admin-client` 同一管理模式）。

### 步驟 3：建租戶池 domain（managed login）——硬前置

**3a. 預設 prefix domain（建議先做這個）**

```bash
aws cognito-idp create-user-pool-domain \
  --user-pool-id us-west-2_XAPWZNwj1 \
  --domain hwyuan-tenants
```

**預期 outcome**：domain `https://hwyuan-tenants.auth.us-west-2.amazoncognito.com` 生效；`describe-user-pool` 的 `Domain` 欄位由 `null` 變為 `hwyuan-tenants`；開 browser 打 `https://hwyuan-tenants.auth.us-west-2.amazoncognito.com` 會導向 managed login 登入頁。若 prefix 已被全 AWS 佔用（create 報已存在），換 prefix（如 `hwyuan-tenant-auth`）並回頭改步驟 1 的三個 Google URL。

**3b.（可選，D3 選自訂 domain 時）自訂 domain `auth.hwyuan.uk`**

- 需要 **us-east-1 的 ACM 憑證**（Cognito 自訂 domain 掛在 CloudFront 上，憑證必須在 us-east-1——AWS 檔案明載）。現有 console 憑證（`6645a6f3-…`，us-east-1）**只涵蓋 `console.hwyuan.uk`＋`admin.hwyuan.uk`，不涵蓋 `auth.hwyuan.uk`**，需新簽（或改簽 `*.hwyuan.uk` wildcard）。
- DNS：Cloudflare（`hwyuan.uk` 權威區）補 `auth` CNAME → Cognito 提供的 alias target；另注意 Cognito 要求自訂 domain 的**父網域有有效 A record**（`hwyuan.uk` apex 是否有 A record：【不確定】，建前先用 `dig A hwyuan.uk @1.1.1.1` 確認）。
- 指令：`aws cognito-idp create-user-pool-domain --user-pool-id us-west-2_XAPWZNwj1 --domain auth.hwyuan.uk --custom-domain-config CertificateArn=arn:aws:acm:us-east-1:175827184138:certificate/<新憑證>`。
- 教訓：自訂 domain 生效需 DNS 傳播＋CloudFront 佈建，且 Google 側 Authorized domains 要同步改（§8）。**Lab 階段建議直接用 3a 預設 domain，正式環境再切自訂。**

**注意**：social IdP 要求 pool 啟用 managed login。本池為 2026-12 新建，建 domain 後預設即為 managed login；若 console 顯示舊版 hosted UI，需先啟用 managed login（branding version 2）——【不確定】舊池遷移的確切指令，新池應不會遇到。

### 步驟 4：建 Google identity provider

```bash
# provider-details 含 secret：用 cli-input-json 檔案（chmod 600）或 boto3，避免 shell history
aws cognito-idp create-identity-provider \
  --user-pool-id us-west-2_XAPWZNwj1 \
  --provider-name Google \
  --provider-type Google \
  --provider-details '{"authorize_scopes":"email profile openid","client_id":"<GOOGLE_CLIENT_ID>","client_secret":"***"}' \
  --attribute-mapping '{"email":"email","email_verified":"email_verified","name":"name","given_name":"given_name","family_name":"family_name"}'
```

（ProviderDetails 格式依 AWS `CreateIdentityProvider` API 參考之 Google 範例：`authorize_scopes`／`client_id`／`client_secret` 三鍵。）

**預期 outcome**：`aws cognito-idp list-identity-providers --user-pool-id us-west-2_XAPWZNwj1` 出現 `Google`；`describe-identity-provider` 的 ProviderDetails 含 client_id（secret 以遮罩呈現）。**attribute mapping 必須含 `email_verified`→`email_verified`**：沒對映時 Cognito 會把 email 視為未驗證（AWS 檔案明示），影響後續 email 信任與帳號連結判斷。

### 步驟 5：建 web app client（OAuth code flow＋callback＋Google）

**為什麼新建而不是改舊 client**：`UpdateUserPoolClient` 不支援變更 `GenerateSecret`（該參數只在 `CreateUserPoolClient` 存在）；舊 client `hwyuan-portal-client` 無 secret，若直接上 code flow 而無 secret/PKCE，token 交換無法安全認證。【不確定】Cognito authorize 端點是否支援 PKCE（`code_challenge`）——本設計**不依賴 PKCE**，改走 confidential client＋後端換 token，繞開此不確定項。

```bash
aws cognito-idp create-user-pool-client \
  --user-pool-id us-west-2_XAPWZNwj1 \
  --client-name hwyuan-portal-web \
  --generate-secret \
  --allowed-o-auth-flows code \
  --allowed-o-auth-flows-user-pool-client \
  --allowed-o-auth-scopes openid email profile \
  --callback-urls https://console.hwyuan.uk/oauth2/callback \
  --default-redirect-uri https://console.hwyuan.uk/oauth2/callback \
  --logout-urls https://console.hwyuan.uk/ \
  --supported-identity-providers COGNITO Google \
  --explicit-auth-flows ALLOW_USER_SRP_AUTH ALLOW_REFRESH_TOKEN_AUTH
```

新 client secret 存入 Secrets Manager（建議 `hwyuan/cognito-portal-web-client`，與營運者池 `hwyuan/cognito-ops-admin-client` 同一模式）。

**預期 outcome**：`describe-user-pool-client` 顯示 `AllowedOAuthFlows=[code]`、`CallbackURLs=[https://console.hwyuan.uk/oauth2/callback]`、`SupportedIdentityProviders=[COGNITO, Google]`、secret 存在（值不記錄）；舊 SRP client 組態零變動。

### 步驟 6：portal 接線（屬 portal／1.6 工作包，此處只列契約）

1. `/login` 頁加「以 Google 登入」→ 前端 302 到：
   `https://hwyuan-tenants.auth.us-west-2.amazoncognito.com/oauth2/authorize?response_type=code&client_id=<hwyuan-portal-web-client-id>&redirect_uri=https%3A%2F%2Fconsole.hwyuan.uk%2Foauth2%2Fcallback&scope=openid+email+profile`
   （強制走 Google 時加 `&identity_provider=Google`。）
2. 後端 route handler `/oauth2/callback`：收 `code` → `POST https://hwyuan-tenants.auth.us-west-2.amazoncognito.com/oauth2/token`（`grant_type=authorization_code`＋`redirect_uri`，`Authorization: Basic base64(client_id:client_secret)`，secret 從 Secrets Manager 取）→ 驗 id_token（iss／aud＝新 client id／RS256，參數同 `lab/COGNITO-TEST.md` §6，僅 aud 不同）→ 設 session／寫 `localStorage('hwyuan_id_token')` → 導向 `/dashboard`。
3. state／nonce 防 CSRF：authorize 請求帶隨機 `state`，callback 校驗後繼續（Cognito 託管頁會回傳）。
4. 登出：導向 `https://hwyuan-tenants.auth.us-west-2.amazoncognito.com/logout?client_id=<web-client-id>&logout_uri=https://console.hwyuan.uk/`。

**預期 outcome**：真實瀏覽器走完整流程後拿到 id_token；後端驗證透過（與現有 SRP 使用者的 token 驗證程式碼共用，僅 aud 換值）。

### 步驟 7（可選，D2）：限定 Google Workspace（`hd` claim）

- Google 只對 Workspace 帳號回傳 `hd`（hosted domain）claim。做法：pool 加 **pre token generation Lambda trigger**，檢查 token 內 `hd` 是否等於允許的組織（如 `hwyuan.uk`），不符則拒絕發 token；或退而在 portal 端解析 id_token 的 `hd` 拒絕（較弱，token 已發出）。
- 建議：若 D2 拍板「不限定」（預設方向，任何 Gmail 可註冊），此步驟跳過；限定方案等決策後再開工作包實作。【不確定】pre token generation trigger 對聯合身份使用者的 `hd` claim 傳遞細節，實作時需實測。

### 步驟 8（可選，D5）：同 email 帳號連結

- Cognito **不會**自動把 Google 聯合使用者與同 email 的既有 SRP 使用者合併（AWS 檔案明示）。
- 若要連結：pre sign-up Lambda trigger ＋ `aws cognito-idp admin-link-provider-for-user`；**只在可信的 `email_verified=true` 上連結**（否則任何人可先用該 email 註冊 Google 帳號搶走既有帳號——安全紅線）。
- 預設建議：Lab 階段**不做自動連結**（兩種身份各自獨立），正式環境若需要再評估。

## 6. 驗證方式（落地後）

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
# 1. domain 已建
aws cognito-idp describe-user-pool --user-pool-id us-west-2_XAPWZNwj1 --query 'UserPool.Domain'
# 2. Google IdP 已掛
aws cognito-idp list-identity-providers --user-pool-id us-west-2_XAPWZNwj1
# 3. web client 組態
aws cognito-idp describe-user-pool-client --user-pool-id us-west-2_XAPWZNwj1 \
  --client-id <hwyuan-portal-web-client-id> \
  --query 'UserPoolClient.{Flows:AllowedOAuthFlows,Callbacks:CallbackURLs,IdPs:SupportedIdentityProviders}'
# 4. authorize 端點存在（預期 302 導向 accounts.google.com，而非 404）
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' \
  'https://hwyuan-tenants.auth.us-west-2.amazoncognito.com/oauth2/authorize?response_type=code&client_id=<web-client-id>&redirect_uri=https%3A%2F%2Fconsole.hwyuan.uk%2Foauth2%2Fcallback&identity_provider=Google'
```

端到端 checkpoint（AWS 官方檔案）：瀏覽器完成 Google 帳號選擇後，經 `/oauth2/idpresponse` 回到 app 拿到授權碼；User management 出現新聯合使用者（provider=Google、`email` 有值、`email_verified=true`）；全程無 `redirect_uri_mismatch`。

## 7. 需求清單：租戶池目前缺的 callback／domain（盤點結果）

| # | 專案 | 現況（2026-12-16 唯讀確認） | 需要什麼 | 阻塞級別 |
|---|---|---|---|---|
| R1 | 使用者決策 D1 | decisions.md #11 預設不開 | 使用者拍板「開／不開」 | **前置決策**（不開則全案凍結） |
| R2 | Google OAuth client | repo／環境不存在 | Google Auth Platform 建 Web application client（§5 步驟 1）→ client id＋secret | **外部依賴**（只有人能建） |
| R3 | **Pool domain** | `Domain=null` | `create-user-pool-domain`（預設 prefix，§5 步驟 3a）；自訂 domain 為可選 3b | **硬前置**：無 domain 則 OAuth 全端點不存在，Google IdP 掛了也無法用 |
| R4 | **App client OAuth 設定** | Flows／Scopes／Callbacks／LogoutURLs 全 `null`、無 secret | 新建 confidential client `hwyuan-portal-web`（code flow＋scopes＋Google，§5 步驟 5）；舊 client 不動 | **硬前置** |
| R5 | **App callback 註冊** | 無 | `https://console.hwyuan.uk/oauth2/callback`（D4 路徑待 portal 工作包確認）＋logout URL | Cognito 側可先註冊；**端到端可達成需 R6** |
| R6 | `console.hwyuan.uk` 可達性 | ALB（1.6）未建；Cloudflare→ALB CNAME 未建（DNS-CLOUDFLARE.md 缺口 #1） | ALB 建好＋CNAME 回填＋portal 部署 | 端到端測試阻塞（不阻塞 R3–R5 的 Cognito 側設定） |
| R7 | 自訂 domain 憑證（僅 D3 選自訂時） | 現有 ACM console 憑證（us-east-1）只涵蓋 console／admin.hwyuan.uk | `auth.hwyuan.uk` 需新 ACM 憑證（us-east-1）＋Cloudflare CNAME→Cognito alias target＋apex A record 確認【不確定】 | 可選；Lab 建議跳過 |
| R8 | Google consent screen 狀態 | — | Testing 狀態＋只用基本 scopes（openid/email/profile）→ 無需列測試使用者、無警告、授權不過期；**未驗證應用有 100 新使用者永久上限**（不可重置） | 注意項（上線前視規模決定要不要送驗證） |
| R9 | `hd` 限定決策 D2 | 待確認 | 若限定：pre token generation Lambda（§5 步驟 7） | 可選 |
| R10 | 帳號連結策略 D5 | 待確認 | Cognito 不自動合併同 email；要連結需 trigger＋`AdminLinkProviderForUser`（§5 步驟 8） | 可選（預設不做） |
| R11 | （連帶記錄）營運者池 domain | `hwyuan-operators` 也是 `Domain=null` | 1.6a ALB `authenticate-cognito` 同樣需要 domain——**屬 1.6a 範圍，本包不動**，僅記錄 | 提示（非本包阻塞） |

## 8. 風險與踩坑（源自 AWS 官方檔案 2026-10 核對版＋本 repo 現況）

1. **redirect URI 傳播延遲**：Google 側 Authorized origins／redirect URIs 變更需 5 分鐘到數小時生效；症狀＝`redirect_uri_mismatch`（URI 沒登記）或 `origin_mismatch`（origin 沒登記）。改完別急著重試，等傳播。
2. **secret 只顯示一次**：2025-06 後建的 Google client，secret 關閉頁面後不可再檢視——步驟 1 當場存 Secrets Manager。
3. **`email_verified` 不對映＝email 視為未驗證**：attribute mapping 漏掉 `email_verified` 時 Cognito 把 email 當未驗證，影響信任判斷與未來帳號連結。
4. **不自動合併帳號**：Google 聯合使用者與同 email 的 SRP 使用者是兩個身份；要連結只能走 §5 步驟 8，且只在可信 `email_verified` 上連結（防搶注）。
5. **Google Authorized domains 是根網域粒度**：若自訂 domain 走 `auth.hwyuan.uk`，Branding 需授權 `hwyuan.uk` 根網域——等於把**所有子網域**都變成合法 redirect 來源，攻擊面擴大。這是 Lab 階段建議用 `amazoncognito.com` 預設 domain 的次要原因（主因是憑證成本）。
6. **prefix domain 全球唯一**：`hwyuan-tenants.auth.us-west-2.amazoncognito.com` 的 prefix 若被他人佔用，create 會失敗；備選 prefix 要同步改 Google 側三個 URL。
7. **Learner Lab 帳號**：所有 AWS 側資源（domain、IdP、client）在 labs 重置後消失；Google 側 client 不受影響（可複用）。重置後重跑 §5 步驟 3–5 即可。
8. **Cookie 大小**：managed login 在自訂 domain 下會設 `cognito`、`cognito-fl`、`XSRF-TOKEN` cookie；若未來 portal 在同網域設大量自有 cookie，注意瀏覽器上限（AWS 檔案建議不要把自有 cookie 設在放 pool domain 的子網域上——用 `auth.` 子網域正好避開 `console.` 主應用）。
9. **MFA**：租戶池 MFA=OFF；Google 聯合使用者不會有 TOTP。租戶政策可接受，但 D1 拍板時應一併告知（營運者池不受影響，仍強制 MFA）。

## 9. 回滾方式

```bash
# 1. 從 client 移除 Google（保留 COGNITO）
aws cognito-idp update-user-pool-client --user-pool-id us-west-2_XAPWZNwj1 \
  --client-id <hwyuan-portal-web-client-id> --supported-identity-providers COGNITO
# 2. 刪除 Google IdP
aws cognito-idp delete-identity-provider --user-pool-id us-west-2_XAPWZNwj1 --provider-name Google
# 3. 刪除新 web client（不影響舊 SRP client）
aws cognito-idp delete-user-pool-client --user-pool-id us-west-2_XAPWZNwj1 --client-id <hwyuan-portal-web-client-id>
# 4.（僅在需要時）刪除 domain——注意：刪除後所有 OAuth 端點與 managed login 立即失效
aws cognito-idp delete-user-pool-domain --user-pool-id us-west-2_XAPWZNwj1 --domain hwyuan-tenants
# 5. Secrets Manager 中 hwyuan/google-oauth-client、hwyuan/cognito-portal-web-client 視需要刪除
```

## 10. IaC 化待辦（本包只列，不實作）

`hwyuan-infra/terraform/modules/cognito/`（`docs/WORKPKG-A.md` 已把模組改為可選 OAuth）後續需補：

1. `aws_cognito_identity_provider`（provider_type=Google；client_secret 經 `TF_VAR_` 或 Secrets Manager data source 帶入，**不入程式碼庫**——與 BB 的 Cloudflare token 同一處理方式）。
2. `aws_cognito_user_pool_domain`（預設 prefix；自訂 domain 另需 ACM＋DNS 資源）。
3. 新 web client 資源（`generate_secret=true`＋OAuth 參數；secret 建議改由 Secrets Manager 託管、portal runtime 讀取，避免進 tfstate——state backend 加密狀態【不確定】，見 `modules/cognito/README.md` 未實作段）。
4. 營運者池資源對應（BV 未解決事項已列，屬另一工作包）。

## 11. 未解決事項（交接）

1. **D1–D5 五項決策**未拍板（§2）；D1 不開則全案凍結。
2. **Google client id／secret 不存在**——只能由人在 Google Console 建立（R2）。
3. **ALB／portal 未部署**（R6）：Cognito 側設定可先行，但端到端驗證必須等 `console.hwyuan.uk` 可達。
4. **PKCE 支援性【不確定】**：本設計以 confidential client 繞開；若 portal 工作包想改純前端（public client），需先實測 Cognito 是否接受 `code_challenge`。
5. **apex A record【不確定】**：自訂 domain 要求父網域有 A record，`hwyuan.uk` apex 現況未查（D3 選自訂時才需要）。
6. **舊版 hosted UI 遷移指令【不確定】**：新池預期不會遇到；若 console 顯示舊版 UI，需查 managed login 啟用程式。
7. 營運者池 domain 缺口（R11）屬 1.6a，本包僅記錄。