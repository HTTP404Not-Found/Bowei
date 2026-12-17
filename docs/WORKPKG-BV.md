# WORKPKG-BV — 0.18 Cognito 營運者帳號池＋Google 聯合登入設計

> 日期：2026-12-16｜依據：`plan/docs/tasks.md` 0.18 DoD、`lab/COGNITO-TEST.md`、`docs/WORKPKG-A.md`
> 範圍：AWS Cognito（可建資源）；文件僅新增 `docs/WORKPKG-BV.md`、`lab/COGNITO-OPERATOR.md`
> 遵守：未刪除或搬移任何既有檔案／資源；租戶池 `hwyuan-tenants` 未動；密鑰不落 repo

## 一、結論

**營運者帳號池已建立完成**（0.18 營運者部分可標記完成）：

- Pool：`hwyuan-operators`（Id `us-west-2_zc4kk53iw`），`AllowAdminCreateUserOnly=true`（不開放自助註冊）、`MfaConfiguration=ON`（TOTP）、`DeletionProtection=ACTIVE`
- App Client：`hwyuan-admin-client`（Id `78pnhqbog7fsfcla5aqpkcou9p`），**有 client secret**、OAuth `code` flow、callback `https://admin.hwyuan.uk/oauth2/idpresponse`
- 群組：`ops-admin`
- 測試用戶：`ops-test@hwyuan.uk`（admin_create_user 建立、入組 `ops-admin`、CONFIRMED）
- Client secret 存於 Secrets Manager `hwyuan/cognito-ops-admin-client`（僅存此處，repo 與文件無明文）

**Google 聯合登入：僅完成設計**——repo 與環境中查無任何 Google OAuth client id／secret（grep `GOOGLE_CLIENT`／`clients.google.com` 僅命中 node_modules），無法落地，設計寫入 `lab/COGNITO-OPERATOR.md` §6。

## 二、做了什麼（步驟對照）

| 步驟 | 結果 |
|---|---|
| 1. 讀 COGNITO-TEST.md | 租戶池 `us-west-2_XAPWZNwj1`、client 無 secret 純 SRP；本包另建獨立營運者池，不改租戶池 |
| 2. 建營運者 pool | ✅ `hwyuan-operators`／`us-west-2_zc4kk53iw`（見下表） |
| 3. 建群組 `ops-admin` | ✅ `list-groups` 回傳 `["ops-admin"]` |
| 4. admin_create_user 測試用戶 | ✅ `ops-test@hwyuan.uk`：FORCE_CHANGE_PASSWORD →（永久密碼）→ CONFIRMED；已加入 `ops-admin`；`UserMFASettingList=[]`（預期：TOTP 於首次登入時強制綁定，admin API 無法預綁）【不確定】端到端登入＋TOTP 綁定未實測（需真實瀏覽器） |
| 5. Google 聯合登入 | 無 client id/secret → 寫設計（`lab/COGNITO-OPERATOR.md` §6），建議只加在租戶池、不加營運者池 |
| 6. 報告 | `lab/COGNITO-OPERATOR.md`（本檔） |

## 三、Pool／Client 實際組態（describe API 輸出）

Pool：`MfaConfiguration=ON`（僅 SOFTWARE_TOKEN_MFA，未開 SMS——避免 phone_number 屬性需求與 Lab 簡訊費用）；`UsernameAttributes=["email"]`；`AutoVerifiedAttributes=["email"]`；email 變更前需驗證；PasswordPolicy 8 字元＋四類字元全 required；tags Project=hwyuan。

Client：`AllowedOAuthFlows=["code"]`；scopes `openid email profile`；callback/default redirect `https://admin.hwyuan.uk/oauth2/idpresponse`；logout `https://admin.hwyuan.uk/`；`ExplicitAuthFlows=[ALLOW_USER_SRP_AUTH, ALLOW_REFRESH_TOKEN_AUTH]`；`PreventUserExistenceErrors=ENABLED`；Access/ID token 60 分鐘、Refresh 30 天；`SupportedIdentityProviders=["COGNITO"]`。

## 四、驗證證據

- `describe-user-pool`：Mfa=ON、AdminCreateUserOnly=true、DeletionProtection=ACTIVE、tags 正確。
- `describe-user-pool-client`：ClientSecret 存在（長度 >40，值未記錄）；flows/scopes/callbacks 如上。
- `admin-list-groups-for-user ops-test@hwyuan.uk` → `["ops-admin"]`。
- OIDC discovery 與 JWKS endpoint 皆 HTTP 200：
  `https://cognito-idp.us-west-2.amazonaws.com/us-west-2_zc4kk53iw/.well-known/{openid-configuration,jwks.json}`
- Secrets Manager `hwyuan/cognito-ops-admin-client`：client_id 相符、secret 已存入（len>40）。

## 五、過程備註（踩坑記錄）

1. 本機 AWS CLI v1.46.1 不支援 `--enabled-mfas`／`--tags`（CreateUserPool）；改用 boto3（venv 内 botocore 較舊，`SetUserPoolMfaConfig` 用 `SoftwareTokenMfaConfiguration={"Enabled":True}` 而非 `EnabledMfas`）。
2. `CreateUserPool` 直接設 `MfaConfiguration=ON` 會報「SMS configuration and Auto verification for phone_number are required」；解法：先建 pool（MFA OFF），再單獨 `set-user-pool-mfa-config` 開 ON＋僅 TOTP。
3. `AdminCreateUserConfig.UnusedAccountValidityDays` 與 PasswordPolicy 的 `TemporaryPasswordValidityDays` 互斥，只能用後者。
4. 舊版 `admin_create_user` 不認 `Message` 參數，需用 `MessageAction=SUPPRESS`＋`DesiredDeliveryMediums`。
5. 第一次存 Secrets Manager 時因讀錯 response 層級（`describe_user_pool_client` 回傳包一層 `UserPoolClient`）存入空 secret，已修正並驗證。

## 六、未解決事項（交接）

- **端到端 auth code flow＋TOTP 綁定未實測**：需真實用戶經 hosted UI 首次登入綁 TOTP；建議併入 1.6a（ALB authenticate-cognito）一起驗。
- **ALB 接線**（1.6a）：authenticate-cognito 指本 pool/client，secret 由 Secrets Manager 取。
- **groups claim**：Cognito token 不含 groups；後台驗營運者群組的方案（custom attribute＋Lambda trigger／authorizer）待 1.6a 決定。
- **Google 聯合登入**：待 Google client id/secret；設計已備妥（`lab/COGNITO-OPERATOR.md` §6），建議只用於租戶池。
- Terraform（`modules/cognito`）尚未新增營運者池資源對應；WORKPKG-A 已把 module 改為可選 OAuth，後續 IaF 化時需補一組 operator pool 資源（屬新工作）。
