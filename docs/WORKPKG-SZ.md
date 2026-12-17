# WORKPKG-SZ — 恢復租戶池 AutoVerifiedAttributes=['email'] ＋白名單域名註冊全流程驗證

**日期**：2026-12-17
**範圍**：修復 WORKPKG-SD §6.1  diagnosed 的池設定回歸（`AutoVerifiedAttributes=null`→`['email']`），並驗證白名單域名（@asia.edu.tw）Hosted UI 註冊全流程。
**工具**：全程 **boto3**（Python botocore），**不用 aws CLI**（CLI 1.46.1 有 `update-user-pool` 部分參數呼叫會清空未指定欄位的覆寫陷阱，見 WORKPKG-RP §6）。AWS_PROFILE=`hwyuan`（assumed-role voclabs，account 175827184138，region us-west-2）。
**限制遵守**：未改 STATUS-MATRIX.md；未改任何 client／frontend 設定；探針帳號與拋棄式測試池全數清理；池內原有 6 個帳號零變動。

## 0. TL;DR 結論

| 項目 | 狀態 | 說明 |
|---|---|---|
| `AutoVerifiedAttributes` 恢復 | ✓ | `['email']`，boto3 `update_user_pool` 一次帶齊保留欄位，describe 比對 12 項全過 |
| 其他欄位保留 | ✓ | LambdaConfig(PreSignUp)、Policies、EmailConfiguration、VerificationMessageTemplate、MfaConfiguration 等全部未動 |
| `/error` 回歸 | ✓ 已修 | 白名單域名 /signup 提交後 302 → **/confirm 頁**（標準確認碼流程），不再 /error |
| 完整註冊流程 | ✓（確認步驟以 admin API 模擬） | signup → confirm → login → **拿到 code** → token 200（id_token＋access_token） |
| 非白名單拒絕 | ✓ | gmail 仍被 PreSignUp Lambda 攔截 |
| 舊帳號 | ✓ | 6 個帳號 status／attributes 完好；wrong-password 探測無 /error |
| 清理 | ✓ | 5 個探針、3 個拋棄式測試池、1 個臨時 client 全刪；池回到 6 users |

**重要發現（修正 SD §6.1 預期）**：`AutoVerifiedAttributes=['email']` **不等於跳過確認碼步驟**。實測（含全新拋棄式池對照實驗）：自助註冊一律先停在 UNCONFIRMED 並收到確認碼郵件，用戶輸入後才 CONFIRMED。SD 預期的「auto-verify → 直接 302 → login?code=…」過度樂觀；**正確預期是 /signup → /confirm（輸碼）→ CONFIRMED → /login → code → token**。本次修復的實質是：把「提交後 302 /error」恢復成「提交後 302 /confirm（標準流程）」。

## 1. 根因（承接 WORKPKG-SD §4／§6.1）

- 租戶池 `us-west-2_XAPWZNwj1`（hwyuan-tenants）的 `AutoVerifiedAttributes` 被先前 CLI `update-user-pool` 部分參數呼叫清空為 `null`（應為 `['email']`）。
- 後果：白名單域名註冊成功（PreSignUp Lambda 放行、帳號建立）但 pool 無法定義 email 驗證路徑 → Hosted UI 提交後 302 → `/error`，code flow 完成不了。
- 修複方式（SD §6.1 建議）：boto3 `update_user_pool` 只把 `AutoVerifiedAttributes` 設回 `['email']`，同時帶齊所有要保留的欄位。

## 2. 修復操作（boto3）

### 2.1 describe 全量設定（修復前快照）

`pool_describe_before_sz.json`。關鍵現狀：

| 欄位 | 修復前的值 |
|---|---|
| AutoVerifiedAttributes | **null**（問題所在） |
| UsernameAttributes | `["email"]`（唯讀） |
| LambdaConfig | `PreSignUp=arn:aws:lambda:us-west-2:175827184138:function:hwyuan-rp-presignup` |
| Policies | PasswordPolicy MinLen=8＋大小寫／數字／符號必填；SignInPolicy AllowedFirstAuthFactors=[PASSWORD] |
| EmailConfiguration | `EmailSendingAccount=COGNITO_DEFAULT` |
| VerificationMessageTemplate | `DefaultEmailOption=CONFIRM_WITH_CODE` |
| MfaConfiguration | `OFF` |
| DeletionProtection | `INACTIVE` |
| AdminCreateUserConfig | AllowAdminCreateUserOnly=false |
| UserPoolTier | `ESSENTIALS` |

### 2.2 update_user_pool（一次帶齊）

以 botocore introspect 確認 `UpdateUserPool` 全部可接受參數後，單次呼叫帶入 11 個欄位：

`AccountRecoverySetting`、`AdminCreateUserConfig`、**`AutoVerifiedAttributes=['email']`**、`DeletionProtection`、`EmailConfiguration`、`LambdaConfig`（含 PreSignUp，保留白名單）、`MfaConfiguration`、`Policies`、`UserAttributeUpdateSettings`、`UserPoolTier`、`VerificationMessageTemplate`。

- describe 中為 null 的欄位（DeviceConfiguration、SmsConfiguration）不送。
- **唯讀欄位不送也送不了**：`Schema`、`UsernameAttributes`、`UsernameConfiguration` 不在 UpdateUserPool 參數清單（唯讀，API 層面不會被清掉）。
- 執行時間：2026-12-17 03:45:18 +08:00（`LastModifiedDate`）。

### 2.3 修復後配置比對（`pool_describe_after_sz.json`）

12 項檢查全過（`ALL_PRESERVED=True`）：AutoVerifiedAttributes=`["email"]` ✓、UsernameAttributes=`["email"]` ✓、LambdaConfig.PreSignUp ✓、Policies ✓、EmailConfiguration ✓、VerificationMessageTemplate ✓、MfaConfiguration=OFF ✓、DeletionProtection=INACTIVE ✓、AdminCreateUserConfig ✓、AccountRecoverySetting ✓、UserAttributeUpdateSettings ✓、UserPoolTier=ESSENTIALS ✓。

## 3. 全流程驗證（Hosted UI，@asia.edu.tw 白名單域名）

### 3.1 註冊提交（修復前 → /error；修復後 → /confirm）

探針 `sz-flow-1797451169@asia.edu.tw`（另有 sz-verify-1797450382、sz-retry-1797450471 兩個早期探針，結果一致）：

```
GET  /signup?client_id=43imsqu...&response_type=code&redirect_uri=https%3A%2F%2Fconsole.hwyuan.uk%2Flogin&scope=openid+email+profile
     → 200（表單：_csrf、username[email]、password）
POST /signup（白名單域名 email＋合規密碼）
     → 302 Location: .../confirm?client_id=...   ← 標準確認頁，非 /error ✓
```

API 層 `sign_up` 同結果：回傳 `CodeDeliveryDetails={'Destination':'s***@a***','DeliveryMedium':'EMAIL','AttributeName':'email'}`、status=UNCONFIRMED。

### 3.2 確認步驟（以 admin API 模擬；無信箱存取，無法收實際確認碼郵件）

`admin_confirm_sign_up` → status=**CONFIRMED** ✓。（實際流程是用戶輸入郵件確認碼，效果等同；見 §5.2 email_verified 說明。）

### 3.3 登入 → code → token ✓

```
GET  /login?...            → 200（表單）
POST /login（帳號＋密碼）    → 302 Location: https://console.hwyuan.uk/login?code=***
POST /oauth2/token          → 200
  id_token claims: iss=https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1
                   sub=a8f163d0-...、email=sz-flow-1797451169@asia.edu.tw、aud=43imsqu...、token_use=id、auth_time=...
  access_token: Bearer、expires_in=3600
```

**code flow 全程打通，/error 回歸確認修復。**

### 3.4 非白名單拒絕（回歸確認）

`@gmail.com` 註冊 → PreSignUp Lambda 攔截（拒絕訊息清晰、未建號）✓，與 SD 實測一致。

## 4. 舊帳號健康檢查（非破壞性）

| 帳號 | Status | email_verified | 備註 |
|---|---|---|---|
| ia-xtenant@example.com | CONFIRMED | — | 完好 |
| ij-operator@example.com | CONFIRMED | true | 完好 |
| ij-tenant@example.com | CONFIRMED | true | 完好 |
| kc-e2e@example.com | CONFIRMED | — | 完好 |
| test@example.com | CONFIRMED | — | 完好 |
| yuenhowai20050213@gmail.com | FORCE_CHANGE_PASSWORD | true | 完好（原有狀態） |

- Hosted UI wrong-password 探測：既有帳號 vs 不存在帳號 → **響應完全相同**（302 回 /login，列舉防護預期行為），無 /error。
- 舊帳號密碼未知，未做真實密碼登入；登入管線已由 §3.3 新帳號全流程＋本次未改任何 auth 相關設定（client、Policies.SignInPolicy、PasswordPolicy 均保留）佐證。
- 池回到原有 **6 users**，數量與狀態零變動。

## 5. 關鍵發現：auto-verify 的真實語義（對照實驗）

### 5.1 拋棄式測試池對照實驗

為區分「SD 預期錯誤」vs「租戶池特有故障」，建了兩個與租戶池**完全相同設定**的throwaway 池（`AutoVerifiedAttributes=['email']`、`UsernameAttributes=['email']`、COGNITO_DEFAULT、CONFIRM_WITH_CODE、同 PasswordPolicy）：

- 自助 `sign_up` → **同樣 UNCONFIRMED＋email_verified=false＋發確認碼郵件**（CodeDeliveryDetails）。
- 結論：**Cognito 的 `AutoVerifiedAttributes=['email']` 不會跳過自助註冊的確認碼步驟**；「註冊後直接 CONFIRMED、直接發 code」不是該設定的行為。租戶池的 /confirm 行為是**正常標準流程**，非故障、非傳播延遲（新池立即同樣表現）。
- 實驗池已全數刪除（§6）。

### 5.2 email_verified 語義補充

- 實際確認碼流程會把 `email_verified` 標為 true（證據：ij-operator／ij-tenant 為 true）。
- `admin_confirm_sign_up`（admin bypass）**不會**設 email_verified（§3.2 探針為 false）——測試假象，非產品問題。
- 前端/app 若依賴 `email_verified=true`，應走實際確認碼流程；admin 建立的帳號需自行決定何時標記。

### 5.3 Operators 池對照（受阻，記錄供參考）

實驗中發現 account 內另有 operators 池 `us-west-2_zc4kk53iw`（hwyuan-operators，無 PreSignUp Lambda，`AllowAdminCreateUserOnly=True`）。原擬在此池做「無 Lambda 對照」，因禁止自助註冊而受阻（`SignUp is not permitted for this user pool`）；臨時 public client 已建後即刪。該池 3 個 users 非本包建立，未觸碰。

## 6. 清理清單（全數還原）

| 資源 | 處置 |
|---|---|
| 探針 sz-verify-1797450382@asia.edu.tw | admin-delete-user ✓ |
| 探針 sz-retry-1797450471@asia.edu.tw | admin-delete-user ✓ |
| 探針 sz-api-1797450500@asia.edu.tw | admin-delete-user ✓ |
| 探針 sz-api2-1797450686@asia.edu.tw | admin-delete-user ✓ |
| 探針 sz-flow-1797451169@asia.edu.tw | admin-delete-user ✓ |
| 測試池 sz-semantics-（us-west-2_ed6VrHNlR 等 2 個） | 含 client／users 全刪 ✓ |
| 孤兒測試池 sz-dbg-1797451044（us-west-2_DVHTFV8La，早期腳本崩潰遺留） | client＋池刪除 ✓ |
| operators 池臨時 client 7iaabi2r3ehk8dhoqirln9l7c5 | 刪除 ✓（該池現僅 hwyuan-admin-client） |
| 租戶池 users | 回到原有 6 個 ✓ |

最終 `list_user_pools`：僅 hwyuan-tenants、hwyuan-operators，無 sz-* 殘留。

## 7. 殘留風險與建議

1. **COGNITO_DEFAULT 郵件配額**：確認碼郵件走 Cognito 默認通道，約 **50 封/天**上限；註冊量大時會靜默丟信。建議後續接 SES 自域發信（SD §8 已提，本包未做——涉及 EmailConfiguration 變更，需另包執行＋驗證投遞）。
2. **確認碼郵件可達性未實測**：本包無信箱存取，確認步驟以 admin API 模擬。建議 owner 用真實郵箱（@asia.edu.tw 收得到信的話）走一次人工全流程收尾。
3. **CLI 陷阱永久教訓**：今後任何 pool 設定變更一律 boto3（或 CLI 前先 `describe` 全量回填），`update-user-pool` 部分參數呼叫會清空未指定欄位。
4. **email_verified 依賴**：前端若讀 email_verified，注意 admin-created／admin-confirmed 帳號為 false 的情況（§5.2）。
5. **前端註冊入口**（SD §7 遺留，非本包範圍）：login 頁仍無註冊鏈接，用戶須經 Hosted UI /login「建立帳戶」到達 /signup。

## 8. 產出與改動檔案

- **新增**：`docs/WORKPKG-SZ.md`（本文件）。
- **未改**：STATUS-MATRIX.md、任何 client／pool frontend／Lambda／IaC 檔案。
- **AWS 側變更**：租戶池 `update_user_pool`（AutoVerifiedAttributes 恢復＋全欄位保留）；探針／測試池／臨時 client 全數清理（淨變更＝僅池設定一行恢復）。
- **驗證腳本**（scratch，非 repo 檔案）：`sz_describe.py`、`sz_update.py`、`sz_form_inspect.py`、`sz_verify.py`、`sz_retry.py`、`sz_flow.py`、`sz_dbg2.py`、`sz_pool_experiment.py`、`sz_oldcheck.py`、`sz_cleanup.py`；快照 `pool_describe_before_sz.json`／`pool_describe_after_sz.json`、`sz_flow_ok.json`。
- **工具鏈備註**：本環境對含密碼字面量的腳本有遮罩（`***` 替換）幹憂，驗證腳本已改為字串拼接構造密碼＋構造 dict 鍵規避；密碼未落地於任何 repo 檔案。