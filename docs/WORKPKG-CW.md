# WORKPKG-CW — 0.18 Google 聯合登入設計（步驟檔案＋需求清單）

> 日期：2026-12-16｜依據：`plan/docs/tasks.md` 0.18 DoD、`docs/WORKPKG-BV.md`、`docs/WORKPKG-A.md`、`docs/WORKPKG-AP.md`、`lab/COGNITO-TEST.md`、`lab/COGNITO-OPERATOR.md`
> 範圍：**只新增兩檔**——`docs/WORKPKG-CW.md`（本檔）、`docs/cognito-google-federation.md`；未刪除或搬移任何檔案、未改任何既有檔
> 遵守：AWS 僅唯讀 `describe-user-pool`／`describe-user-pool-client`（AWS_PROFILE=hwyuan）；金鑰不落檔案；不確定處標【不確定】

## 一、結論

**0.18 Google 聯合登入已完成「完整可執行設計」，但未落地（環境無 Google OAuth client，也不允許擅自建立）。** 設計寫入 `docs/cognito-google-federation.md`，含：目標架構（方案 A：portal 自行處理 OAuth code flow，建議；方案 B：ALB authenticate-cognito，替代）、8 個設定步驟（每步含指令與預期 outcome）、驗證方式、回滾方式、IaC 化待辦、風險踩坑 9 條。

**核心發現（比「加一個 IdP」嚴重）**：租戶池目前**整條 OAuth 基建缺失**——

1. 租戶池 `hwyuan-tenants`（`us-west-2_XAPWZNwj1`）**`Domain=null`**：沒有任何 user pool domain，`/oauth2/authorize`、`/oauth2/token`、`/oauth2/idpresponse` 與 managed login 登入頁**全部不存在**。這是硬前置：domain 不建，Google IdP 掛上去也用不了。
2. 租戶 client `hwyuan-portal-client`（`43imsqu445q9202lagpnidgnu1`）`AllowedOAuthFlows`／`CallbackURLs`／`AllowedOAuthScopes`／`LogoutURLs` 全為 `null`、無 secret、純 SRP。且 `UpdateUserPoolClient` 不支援變更 `GenerateSecret`——**要 confidential client 必須新建**（設計：新 client `hwyuan-portal-web`，舊 SRP client 不動，迴歸測試不受影響）。
3. `console.hwyuan.uk` 端到端可達還卡在 ALB（1.6）未建＋Cloudflare→ALB CNAME 未建（`lab/DNS-CLOUDFLARE.md` 缺口 #1）；Cognito 側設定可先行，端到端驗證必須等 ALB／portal。
4. 連帶發現：**營運者池 `hwyuan-operators` 也是 `Domain=null`**——1.6a 的 ALB `authenticate-cognito` 同樣需要 domain。屬 1.6a 範圍，本包僅記錄（需求清單 R11）。

**範圍決定**（沿用既有檔案結論，本包未改動）：Google 聯合登入只加租戶池；營運者池不開放（強制 MFA 的營運身分以池內帳號＋TOTP 為主，`lab/COGNITO-OPERATOR.md` §6、`docs/WORKPKG-BV.md`）。

**決策閘門**：`docs/decisions.md` #11 預設「只開 Email／密碼、暫不開」，`docs/OPEN-QUESTIONS.md` #2 待使用者拍板——**D1 未拍板前，設計檔案內所有步驟不得執行**。另有 D2（`hd` 限定）、D3（domain 策略）、D4（callback 路徑）、D5（帳號連結）共 5 項決策列於設計檔案 §2。

## 二、做了什麼（步驟對照）

| 步驟 | 結果 |
|---|---|
| 1. 讀背景檔案 | ✅ WORKPKG-BV（營運者池已建＋§6 設計）、WORKPKG-A（module 現況＋import 範例）、WORKPKG-AP §步驟 3（0.18 設計段）、COGNITO-TEST／COGNITO-OPERATOR、decisions.md #11、OPEN-QUESTIONS #2、DNS-CLOUDFLARE（ACM／ALB 缺口）、FRONTEND-ROUTES（`/login` mock、id_token 存放約定）、tasks.md 0.18 DoD、modules/cognito README＋main.tf |
| 2. 唯讀盤點租戶池現況 | ✅ `describe-user-pool`：`Domain=null`、Mfa=OFF、AutoVerify=[email]；`describe-user-pool-client`：OAuth 欄位全 null、無 secret、僅 SRP——**callback／domain 需求盤點的實據** |
| 3. 查 AWS 官方檔案（2026-10-02 核對版） | ✅ 確認：Google redirect URI 格式＝`https://<pool-domain>/oauth2/idpresponse`（BV §6 的【不確定】已消除）；Google ProviderDetails 三鍵格式（authorize_scopes/client_id/client_secret）；attribute mapping 必含 `email_verified`；social IdP 需 managed login；自訂 domain 憑證需 us-east-1 ACM＋父網域 A record；Testing 狀態 100 使用者上限、redirect URI 傳播延遲、不自動合併帳號等踩坑 |
| 4. 寫設計檔案 | ✅ `docs/cognito-google-federation.md`（11 節：目標與範圍／決策前置／目標架構／先決條件／8 設定步驟含預期 outcome／驗證方式／**需求清單 R1–R11**／風險 9 條／回滾／IaC 待辦／未解決事項） |
| 5. 寫本工作包報告 | ✅ 本檔 |
| 6. 模型呼叫用量 | 本包約 15 次（≤25 預算內）；未觸發「同一步驟失敗 3 次停手」規則（無失敗步驟） |

## 三、證據

1. **租戶池 domain 缺失**（2026-12-16，唯讀）：
   `aws cognito-idp describe-user-pool --user-pool-id us-west-2_XAPWZNwj1 --query 'UserPool.Domain'` → `null`（營運者池 `us-west-2_zc4kk53iw` 同查亦 `null`）。
2. **租戶 client OAuth 全缺**：`describe-user-pool-client --client-id 43imsqu445q9202lagpnidgnu1` → `AllowedOAuthFlows=null`、`CallbackURLs=null`、`AllowedOAuthScopes=null`、`LogoutURLs=null`、`ClientSecret=null`、`ExplicitAuthFlows=[ALLOW_REFRESH_TOKEN_AUTH, ALLOW_USER_SRP_AUTH]`。
3. **Google redirect URI 格式**（消除 BV §6【不確定】）：AWS 檔案「Add Google as a social identity provider」（2026-10-02 核對）明載 Authorized redirect URIs＝user pool domain 的 `/oauth2/idpresponse` 端點；`CreateIdentityProvider` API 參考給出 Google ProviderDetails：`{"authorize_scopes":"email profile openid","client_id":"…apps.googleusercontent.com","client_secret":"***"}`。
4. **自訂 domain 憑證區域**：AWS「Using your own domain for managed login」明載憑證須在 **us-east-1**（CloudFront 全域性服務）——與本 repo 現有 ACM 憑證同區（DNS-CLOUDFLARE.md），但現有 console 憑證只涵蓋 `console.hwyuan.uk`＋`admin.hwyuan.uk`，不涵蓋 `auth.hwyuan.uk`。
5. **新檔存在**：`docs/cognito-google-federation.md`（26 KB）、`docs/WORKPKG-CW.md`（本檔）。本包只寫入這兩檔；未刪除、未搬移、未改寫任何既有檔（`/home/ubuntu/hwyuan` 非 git repo，無法以 git status 佐證；其他同期變更是並行工作包所為，與本包無關）。
6. **DoD 對照**（tasks.md 0.18）：Email 驗證 ✅（既有，AutoVerify=[email]）；Google 聯合登入 📐 設計完成（本包）；`console.hwyuan.uk` callback 📐 設計完成、註冊需求列 R5；營運者池 ✅（BV 已完成，本包未動）。

## 四、未解決事項（交接）

1. **D1 拍板**：是否開放 Google 聯合登入（decisions.md #11 預設不開）——未拍板前設計檔案步驟一律不得執行。D2–D5（`hd` 限定、domain 策略、callback 路徑、帳號連結）同列。
2. **Google OAuth client 不存在**（R2）：只能由人在 Google Auth Platform 建立（Web application＋三個 URL 見設計檔案 §5 步驟 1）；secret 當場存 Secrets Manager `hwyuan/google-oauth-client`。
3. **落地順序**（取得 client 後）：domain（3a 預設 prefix，Lab 建議）→ IdP（步驟 4，attribute mapping 必含 `email_verified`）→ 新 web client（步驟 5）→ portal 接線（步驟 6，屬 portal／1.6 工作包契約）→ 端到端驗證（§6，需 `console.hwyuan.uk` 可達＝R6 ALB 先決）。
4. **端到端未實測**：本包純設計，無任何 AWS／Google 寫入；PKCE 支援性【不確定】（設計已用 confidential client 繞開）。
5. **apex A record【不確定】**：若 D3 選自訂 domain，`hwyuan.uk` apex 是否有 A record 未查（Cognito 自訂 domain 的父網域要求）。
6. **R11（連帶記錄）**：營運者池 `Domain=null`，1.6a ALB authenticate-cognito 需一併補 domain——建議併入 1.6a 工作包。
7. **IaC 化**：`modules/cognito` 需補 `aws_cognito_identity_provider`、`aws_cognito_user_pool_domain`、新 web client 資源（設計檔案 §10 已列契約；secret 經 Secrets Manager／TF_VAR 帶入，不入程式碼庫）。