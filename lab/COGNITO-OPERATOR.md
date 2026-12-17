# Cognito 營運者帳號池（COGNITO-OPERATOR）

- 建立日期：2026-12-16
- 對應任務：`plan/docs/tasks.md` 0.18（營運者帳號池部分）
- 環境：`export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""`
- 既有租戶池（未動）：`hwyuan-tenants`（`us-west-2_XAPWZNwj1`），見 `lab/COGNITO-TEST.md`

## 1. 資源摘要

| 資源 | 值 |
|---|---|
| User Pool 名稱 | `hwyuan-operators` |
| User Pool Id | `us-west-2_zc4kk53iw` |
| Issuer | `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_zc4kk53iw` |
| App Client 名稱 | `hwyuan-admin-client` |
| Client Id | `78pnhqbog7fsfcla5aqpkcou9p` |
| Client Secret | 有（存於 Secrets Manager `hwyuan/cognito-ops-admin-client`，本文件與 repo 不含明文） |
| 群組 | `ops-admin`（Description: Platform operators (admin.hwyuan.uk)） |
| 測試用戶 | `ops-test@hwyuan.uk`（admin_create_user 建立、已加入 `ops-admin`、永久密碼已設定【密碼隨機、未記錄】） |

## 2. Pool 組態（`describe-user-pool` 實際輸出）

| 項目 | 值 |
|---|---|
| MfaConfiguration | **ON**（SOFTWARE_TOKEN_MFA／TOTP enabled；未啟用 SMS MFA，避免 phone_number 屬性需求與 Lab 簡訊費用） |
| AdminCreateUserConfig | `AllowAdminCreateUserOnly = true`（**不開放自助註冊**） |
| UsernameAttributes | `["email"]` |
| AutoVerifiedAttributes | `["email"]` |
| PasswordPolicy | MinimumLength 8；大小寫／數字／符號全 required；TemporaryPasswordValidityDays 7 |
| UserAttributeUpdateSettings | email 變更前需驗證 |
| DeletionProtection | **ACTIVE** |
| Tags | Project=hwyuan、Component=cognito-operators |

## 3. App Client 組態（`describe-user-pool-client` 實際輸出）

| 項目 | 值 |
|---|---|
| GenerateSecret | true（client secret 存在，已驗證長度 >40 字元） |
| AllowedOAuthFlows | `["code"]`（**授權碼流程**） |
| AllowedOAuthScopes | `["openid", "email", "profile"]` |
| CallbackURLs | `https://admin.hwyuan.uk/oauth2/idpresponse`（ALB authenticate-cognito 標準路徑） |
| DefaultRedirectURI | 同上 |
| LogoutURLs | `https://admin.hwyuan.uk/` |
| ExplicitAuthFlows | `ALLOW_USER_SRP_AUTH`、`ALLOW_REFRESH_TOKEN_AUTH`（無 USER_PASSWORD_AUTH） |
| SupportedIdentityProviders | `["COGNITO"]`（Google 聯合登入尚未加入，見 §6） |
| PreventUserExistenceErrors | ENABLED |
| Token 效期 | Access 60 分鐘、ID 60 分鐘、Refresh 30 天 |

## 4. 測試結果

1. `admin_create_user`（`ops-test@hwyuan.uk`，`MessageAction=SUPPRESS`）→ 成功，`UserStatus=FORCE_CHANGE_PASSWORD`；設永久密碼後轉 `CONFIRMED`、`Enabled=true`。
2. `admin_add_user_to_group` → `ops-admin`；`admin_list_groups_for_user` 回傳 `["ops-admin"]` ✅
3. MFA 狀態：pool 層 `MfaConfiguration=ON` ✅。用戶端 `UserMFASettingList` 目前為空 `[]`——這是預期行為：MFA 在用戶**第一次登入時**被強制設定（Cognito 會導向 TOTP setup），admin API 無法預先替用戶綁定 TOTP。【不確定】完整「登入→TOTP 綁定→拿到 token」流程需真實用戶走 hosted UI／SRP，本次未執行端到端登入測試。
4. OIDC discovery／JWKS endpoint：皆回 **200** ✅
   - `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_zc4kk53iw/.well-known/openid-configuration`
   - `.../.well-known/jwks.json`

## 5. 與 ALB（1.6a）接線備註

- ALB `authenticate-cognito` 使用本 pool＋client（需 client secret，設定時從 Secrets Manager `hwyuan/cognito-ops-admin-client` 取）。
- ALB 預設會把用戶導向 `https://admin.hwyuan.uk/oauth2/idpresponse`，與本 client 的 callback 一致。
- 群組檢查：ALB 本身不驗群組；後台／portal-api 應檢查營運者群組歸屬。Cognito access token 不直接含 groups claim，需透過 API Gateway authorizer、後端呼叫 `admin_list_groups_for_user`，或在 pool 加自訂 attribute（如 `custom:groups`）由 Lambda trigger 注入。【不確定】最終方案待 1.6a 設計決定。

## 6. Google 聯合登入（設計，尚未落地）

repo 與環境內**找不到任何 Google OAuth client id／secret**，故僅留設計：

1. Google Cloud Console 建 OAuth 2.0 Client（Web application），authorized redirect URI 使用 Cognito 的 callback 格式：
   `https://<cognito-domain>/?redirect_uri=<app-callback>` 或 pool 的 hosted UI `response.html` 路徑。【不確定】確切格式需在 Google Console 建立應用、並對照 Cognito 文件核對後填入。
2. Cognito 側（取得 client id／secret 後執行）：
   - `aws cognito-idp create-identity-provider --user-pool-id us-west-2_zc4kk53iw --provider-name Google --provider-details '{"client_id":"...","authorized_scopes":["email","profile","openid"]}' --attribute-mapping '{...}'`
   - `aws cognito-idp update-user-pool-client --user-pool-id ... --client-id 78pnhqbog7fsfcla5aqpkcou9p --supported-identity-providers COGNITO Google`
3. 策略建議：**營運者池不開放 Google 聯合登入**（強制 MFA 的營運身分應以池內帳號＋TOTP 為主）；Google federation 只加在**租戶池** `hwyuan-tenants`（0.18 的 `[待確認]` 部分）。若要做，另開工作包。
4. secret 管理：Google client secret 存 Secrets Manager（建議名稱 `hwyuan/google-oauth-client`），不進 repo。

## 7. 重現／驗證指令

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
aws cognito-idp describe-user-pool --user-pool-id us-west-2_zc4kk53iw \
  --query 'UserPool.{Mfa:MfaConfiguration,AdminOnly:AdminCreateUserConfig.AllowAdminCreateUserOnly,DelProt:DeletionProtection}'
aws cognito-idp describe-user-pool-client --user-pool-id us-west-2_zc4kk53iw \
  --client-id 78pnhqbog7fsfcla5aqpkcou9p \
  --query 'UserPoolClient.{Flows:AllowedOAuthFlows,Callbacks:CallbackURLs,SecretPresent:ClientSecret}'
aws cognito-idp list-groups --user-pool-id us-west-2_zc4kk53iw
aws cognito-idp admin-list-groups-for-user --user-pool-id us-west-2_zc4kk53iw --username ops-test@hwyuan.uk
# 含 secret，勿印入文件或 log：
aws secretsmanager get-secret-value --secret-id hwyuan/cognito-ops-admin-client --query SecretString --output text
```

## 8. 未解決事項

- 端到端「登入→TOTP 綁定→auth code 回呼」未實測（需真實瀏覽器流程＋用戶手動綁 TOTP）。
- ALB authenticate-cognito 接線屬 1.6a 範圍，本工作包未動 ALB。
- Google 聯合登入待 client id／secret（設計見 §6）。
- 營運者 token 的 groups claim 注入方式待定（§5 備註）。
