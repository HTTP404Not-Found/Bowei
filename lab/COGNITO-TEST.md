# Cognito 租戶帳號池驗證報告（COGNITO-TEST）

- 驗證日期：2026-12-16
- User Pool：`hwyuan-tenants`（Id `us-west-2_XAPWZNwj1`）
- App Client：`hwyuan-portal-client`（ClientId `43imsqu445q9202lagpnidgnu1`，無 secret）
- 腳本目錄：`lab/cognito-test/`（`create_user.py`、`srp_auth.py`、`jwks.json`、`openid-configuration.json`）
- 環境：`export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""`

## 1. Pool 組態摘要（`aws cognito-idp describe-user-pool` 實際輸出）

| 項目 | 值 |
|---|---|
| MfaConfiguration | `OFF`（未啟用 MFA） |
| PasswordPolicy | MinimumLength 8；RequireUppercase/Lowercase/Numbers/Symbols 全 true；TemporaryPasswordValidityDays 7 |
| AutoVerifiedAttributes | `["email"]` |
| UsernameAttributes | `["email"]`（使用者以 email 當 username） |
| AdminCreateUserConfig | AllowAdminCreateUserOnly=false；UnusedAccountValidityDays=7 |
| DeviceConfiguration | null（無裝置記憶） |
| LambdaConfig | `{}`（無 triggers） |
| DeletionProtection | INACTIVE |
| SchemaAttributes | 21 個（含 email、sub、profile、address、birthdate、gender、preferred_username、updated_at、website 等） |

## 2. App Client 組態（`list-user-pool-clients` + `describe-user-pool-client`）

- pool 內僅一個 client：`hwyuan-portal-client` / `43imsqu445q9202lagpnidgnu1`
- 無 client secret（不適合純 server-to-server 的 confidential flow）
- ExplicitAuthFlows：`ALLOW_USER_SRP_AUTH`、`ALLOW_REFRESH_TOKEN_AUTH`

## 3. 測試使用者建立結果

`admin-create-user --username test@example.com`（temporary-password 随机产生，未顯示）：

```json
{
 "Username": "28e123b0-30c1-70c4-4a31-5ce4291e0ace",
 "Attributes": [{"Name": "email", "Value": "test@example.com"},
                {"Name": "sub", "Value": "28e123b0-30c1-70c4-4a31-5ce4291e0ace"}],
 "Enabled": true,
 "UserStatus": "FORCE_CHANGE_PASSWORD"
}
```

隨後 `admin-set-user-password --permanent`（随机永久密码，未顯示）成功，UserStatus 轉為 CONFIRMED。

## 4. 認證流程驗證

### 4.1 USER_PASSWORD_AUTH — 不可用（實際錯誤輸出）

```
$ aws cognito-idp initiate-auth --auth-flow USER_PASSWORD_AUTH --client-id 43imsqu445q9202lagpnidgnu1 ...
An error occurred (InvalidParameterException): USER_PASSWORD_AUTH flow not enabled for this client

$ aws cognito-idp admin-initiate-auth ... --auth-flow USER_PASSWORD_AUTH ...
An error occurred (InvalidParameterException): Initiate Auth method not supported.
```

原因：client 未啟用 `ALLOW_USER_PASSWORD_AUTH` / `ALLOW_ADMIN_USER_PASSWORD_AUTH`（也未啟用 `ALLOW_USER_SRP_AUTH` 以外的 flow）。若要支援一般密碼登入需在 client 加開 `ALLOW_USER_PASSWORD_AUTH`（屬設定變更，未執行，見未解決事項）。

### 4.2 SRP（ALLOW_USER_SRP_AUTH）— 成功取得 token ✅

以 `pycognito`（pip，venv `lab/cognito-test/.venv`）走完整 SRP 流程，`srp_auth.py` 實際輸出：

```
admin-set-user-password: OK
SRP authenticate_user: OK, keys: ['AccessToken', 'ExpiresIn', 'IdToken', 'RefreshToken', 'TokenType']
IdToken: sig verified, claims: {'iss': 'https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1',
 'aud': '43imsqu445q9202lagpnidgnu1', 'sub': '28e123b0-30c1-70c4-4a31-5ce4291e0ace',
 'token_use': 'id', 'auth_time': 1797371364, 'exp': 1797374964, 'email': 'test@example.com', ...}
AccessToken: sig verified, claims: {'iss': '...us-west-2_XAPWZNwj1', 'sub': '28e123b0-...',
 'token_use': 'access', 'scope': 'aws.cognito.signin.user.admin', ...}
```

- IdToken 與 AccessToken 均以 pool JWKS 的 RSA 公钥（RS256）驗章通過，`aud`/`iss` 核對通過。
- token 值本身依全域規則未寫入本文件。
- RefreshToken 一併取得（`ALLOW_REFRESH_TOKEN_AUTH` 已啟用）。

## 5. JWKS / OIDC discovery endpoint

| Endpoint | HTTP | 備註 |
|---|---|---|
| `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/.well-known/jwks.json` | **200** ✅ | 2 把 RSA `sig` key（kid `XGwiaHJf...`、`92XwqK04...`），存於 `lab/cognito-test/jwks.json` |
| `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/.well-known/openid-configuration` | **200** ✅ | 注意：路徑**沒有** `.json` 後綴；加 `.json` 會回 400 BadRequest |

openid-configuration 關鍵欄位（實際輸出）：

```json
{"issuer": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1",
 "jwks_uri": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/.well-known/jwks.json",
 "token_endpoint": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/token",
 "authorization_endpoint": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/authorize"}
```

## 6. Portal backend JWT 驗証所需參數

| 參數 | 值 |
|---|---|
| **Issuer（iss）** | `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1` |
| **Audience（aud）／Client ID** | `43imsqu445q9202lagpnidgnu1` |
| JWKS URI | `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/.well-known/jwks.json` |
| 演算法 | RS256（JWKS 内兩把 RSA key，均 `use: sig`；驗章時用 `kid` 挑 key，並留意 key rotation） |
| Region | `us-west-2` |

验証要點（已由本次實測確認）：
- IdToken：驗 `iss`、`aud == client id`、`exp`、`token_use == "id"`、RS256 簽章（用 kid 對應 JWKS key）。
- AccessToken：無 `aud` claim（`verify_aud` 須關掉或改驗 `token_use == "access"` 與 `scope`）。
- 若 backend 走資源伺服器模式，建議確認 API 是否期望 `client_id`/`scope` 遮罩方式；目前 access token scope 為 `aws.cognito.signin.user.admin`。

## 7. 重現方式

```bash
cd /home/ubuntu/hwyuan/lab/cognito-test
.venv/bin/python create_user.py   # 建/重設測試使用者（密码随机、不显示）
.venv/bin/python srp_auth.py      # SRP 登入 + JWKS 验章（需先有 create_user 跑过）
curl -sS https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/.well-known/jwks.json
```
