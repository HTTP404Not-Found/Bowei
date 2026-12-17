# modules/cognito — 0.18 帳號池（含 Google 聯合登入＋營運者池設計段）

> 本模組目前實作**租戶池骨架**（Email 驗證＋SRP）。以下設計段依任務要求只寫設計、不寫程式；
> Google 聯合登入在 tasks.md 0.18 標 `[待確認]`，實作前需使用者拍板。

## DoD 對照（tasks.md 0.18）

| DoD 要求 | 現況／設計 | 狀態 |
|---|---|---|
| 租戶池：Email 驗證 | `enable_email_verification = true` → `auto_verified_attributes = ["email"]` | ✅ |
| 租戶池：Google 聯合登入 `[待確認]` | 設計見下 | 📐（設計） |
| 租戶池：`console.hwyuan.uk` callback | 見下 callback 規劃 | 📐（設計） |
| 營運者池：不開放自行註冊 | `admin_create_user_config { allow_admin_create_user_only = true }`（本模組未含，見下） | 📐（設計） |
| 營運者池：強制 MFA | `mfa_configuration = "ON"` ＋ `software_token_mfa_configuration { enabled = true }` | 📐（設計） |
| 營運者池：App client 發 client secret＋授權碼流程 | `generate_secret = true`、`allowed_oauth_flows = ["code"]`、explicit flow 加 `ALLOW_USER_PASSWORD_AUTH`（授权码流程需） | 📐（設計） |
| 營運者池：callback 為 `admin.hwyuan.uk` 的 ALB 路徑 | 見下 callback 規劃 | 📐（設計） |

## Google 聯合登入設計（租戶池）

- 资源：`aws_cognito_identity_provider`，`provider_name = "Google"`、`provider_type = "Google"`、
  `attribute_mapping = { email = "email", name = "given_name"/"family_name", username = "sub" }`。
- 前置：在 Google Cloud Console 建 OAuth 2.0 Client（Web application）， authorized redirect URI 為
  Cognito hosted UI 的 `/oauth2/idpresponse`；client_id/client_secret 属敏感值——**不寫入代码库**，
  经 `TF_VAR_...` 或 Secrets Manager 带入（与 BB 的 Cloudflare token 同一处理方式）。
- App client：`supported_identity_providers = ["COGNITO", "Google"]`；使用者首次以 Google 登入時
  Cognito 以 `sub` 建 linked identity。
- Callback 規劃：租戶主控台 `console.hwyuan.uk` → ALB → portal 的 `/oauth2/callback`（实际路径以
  portal 工作包为准）；hosted UI 若启用，callback 为 `https://<domain>.auth.<region>.amazoncognito.com/oauth2/idpresponse`。
- 【不確定】Google Workspace 是否限定 org（`hd` claim）——若限定，需 Cognito pre token generation
  Lambda 校验或于 portal 侧过滤；待 0.18 定案。

## 營運者池設計（admin）

- **独立池**：与租戶池分开建第二个 `aws_cognito_user_pool`（例：`hwyuan-operators`），
  避免租戶凭据触及 admin 面；可直接复用本模組＋下列擴充參數。
- 不开放自行注册：
  - `admin_create_user_config { allow_admin_create_user_only = true }`（signup 仅能由 admin API 建立）。
  - App client 不给 `ALLOW_USER_PASSWORD_AUTH` 之外的自助注册流；portal 不暴露 sign-up 页面。
- 强制 MFA：`mfa_configuration = "ON"` ＋ `software_token_mfa_configuration { enabled = true }`
  （TOTP；运营者以 authenticator app 绑定）。不设 SMS（避免电信费用与门号绑定问题）。
- App client（授权码流程＋secret）：
  - `generate_secret = true`、`allowed_oauth_flows_user_pool_client = true`、
    `allowed_oauth_flows = ["code"]`、`allowed_oauth_scopes = ["openid","email","profile"]`。
  - `explicit_auth_flows = ["ALLOW_USER_PASSWORD_AUTH","ALLOW_REFRESH_TOKEN_AUTH"]`
    （授权码流程的 token exchange 需要）。
  - callback：`https://admin.hwyuan.uk/oauth2/idpresponse`（ALB 路径；traefik-admin 挂 8443→ALB，
    与〈介面定義 8〉#9 一致）。sign-out 路径 `https://admin.hwyuan.uk/logout` 一并带入 `logout_urls`（可选）。
- client secret 存储：Terraform state 会含 secret（sensitive）；正式环境建议改由 Secrets Manager
  托管、portal runtime 读取（与 0.16 S3/Secrets 模式一致）。【不確定】state backend 加密是否已开启
  （dns/versions.tf 的 S3 backend 段落仍为注释）。

## 未實作（本包范围外，只列待办）

1. `aws_cognito_identity_provider`（Google）＋client 挂接 — 待 0.18 定案后实作。
2. 运营者池参数（MFA／admin-only signup／generate_secret）— 本模組目前 hardcode
   `generate_secret = false`（租戶用），运营者池需参数化或另建 pool resource。
3. `aws_cognito_user_pool_domain`（hosted UI）与自定义域名 `console.hwyuan.uk`（需 ACM＋ACM 已建，见 0.14a）。