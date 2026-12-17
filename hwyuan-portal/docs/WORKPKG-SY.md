# WORKPKG-SY：診斷 yuenhowai20050213@gmail.com 登入回「Incorrect username or password.」

日期：2026-12-17
狀態：已診斷（根因＝密碼錯誤，非設定 bug）＋已經使用者同意設臨時密碼並通過登入驗證
AWS：AWS_PROFILE=hwyuan（account 175827184138）、region us-west-2

## 0. 結論（TL;DR）

- **帳號完全正常**：CONFIRMED、Enabled、email_verified=true、在 `operators` group。
- **錯誤訊息是真的「密碼錯誤」**：實測 Hosted UI 對「存在帳號＋錯密码」回 `Incorrect username or password.`，對「不存在帳號」回 `User does not exist.`——使用者看到的是前者，代表 **email 找得到帳號、但密碼不對**。
- **不是** username 格式問題、**不是** PreSignUp Lambda、**不是** RO 的 client 改動、**不是**前端誤譯。
- **重設密碼失敗**：`/forgotPassword` 流程本身正常，但池用 `COGNITO_DEFAULT` 共用寄件器（no-reply@verificationemail.com），Gmail 投递率低（易進垃圾筒/被扔），驗證碼可能根本沒收到。
- **处置（已取得使用者同意）**：`admin_set_user_password` permanent=false 設臨時密碼 → 狀態 `FORCE_CHANGE_PASSWORD` → 臨時密碼置於 `~/hwyuan/lab/sy-temp-password.txt`（chmod 600，**值不在本文件與回報中**）。使用者下次登入會被導向 Change Password 畫面自設新密碼。

## 1. 調查證據（對照任務清單）

### 1.1 admin-get-user（租戶池 hwyuan-tenants，`us-west-2_XAPWZNwj1`）

| 欄位 | 值 |
|---|---|
| Username（池內） | `a861f380-7091-7020-d60b-30439f368174`（UUID） |
| email attribute | `yuenhowai20050213@gmail.com` |
| email_verified | true |
| Enabled | true |
| UserStatus（調查時） | CONFIRMED |
| Groups | `operators`（tenants 池內，SX 所加） |
| 建立/修改時間 | 2026-12-17 01:27 / 02:31（UTC+8） |

池內所有 6 個帳號的 Username 都是 UUID（email 只是 attribute）。**但實測 Cognito 可用 email 解析到此帳號**（見 1.4），所以「Username 是 UUID」不是登入失敗原因。

### 1.2 describe-user-pool / describe-user-pool-client

- 池：PasswordPolicy 8+／大小寫／數字／符號；`SignInPolicy.AllowedFirstAuthFactors=[PASSWORD]`；**MFA OFF**（不影響）；`EmailSendingAccount=COGNITO_DEFAULT`；`PreventUserExistenceErrors=LEGACY`。
- Client `43imsqu445q9202lagpnidgnu1`（hwyuan-portal-client，**無 secret**，public client）：
  - `AllowedOAuthFlows=[code]`（RO 2026-12-17 03:13 改 code-only PKCE；implicit 已移除）✓ 與前端一致。
  - `ExplicitAuthFlows=[ALLOW_USER_PASSWORD_AUTH, ALLOW_USER_SRP_AUTH, ALLOW_REFRESH_TOKEN_AUTH]`（RO 未動，WORKPKG-RO §1 表格記載「同（不變）」）✓。
  - CallbackURLs=`https://console.hwyuan.uk/login`、scopes=`email openid profile` ✓。
- **觀察项（不影響使用者）**：`admin-initiate-auth`＋`ADMIN_USER_PASSWORD_AUTH` 回 `InvalidParameterException: Auth flow not enabled for this client`，與 describe 顯示的 flows 矛盾（疑與本環境 CLI/控制面quirk 有關）；但**使用者面向**的 `initiate-auth`＋`USER_PASSWORD_AUTH` 完全正常（見 §3 驗證），後端只驗 JWT、不使用 initiate-auth，故無影響。

### 1.3 Hosted UI 登入欄位

`https://hwyuan-console.auth.us-west-2.amazoncognito.com/login`（HTTP 200）：欄位 label 為 **「Email」**、placeholder `name@host.com`、`name="username"`。使用者輸入 email 是**符合介面指引**的。

### 1.4 关键重現測試（模拟 Hosted UI 登入 POST，帶 cookie＋CSRF）

| 測試 | Username | Password | Hosted UI 結果 |
|---|---|---|---|
| A | `yuenhowai20050213@gmail.com` | 錯的 | **`Incorrect username or password.`**（＝使用者症狀） |
| B | `a861f380-…`（UUID） | 錯的 | `Incorrect username or password.` |
| C | `nobody-here-12345@example.com`（不存在） | 錯的 | **`User does not exist.`** |

A≠C 證明：**email 能被解析到帳號**（admin-get-user 用 email 也成功、fake email 則回 User does not exist）。A/B 同訊息證明該訊息只表示「帳號存在、密碼不符」。→ **根因：密碼錯誤**（忘記／打錯；WORKPKG-RN 記載此帳號曾成功登入並建租戶 `ec60d811…`，帳號本身一向可用）。

### 1.5 PreSignUp Lambda（RP，`hwyuan-rp-presignup`）

- 02:34 才掛上池（LambdaConfig）；使用者帳號 **01:27 建立，早於 Lambda**，未被其觸及。
- PreSignUp 只在 **signup** 觸發，**login 完全不經過它**——結構上不可能影響登入。
- 雲端 log 中的 `域名不在允许范围（收到：gmail.com）` exception 是 **RP 自己的探測呼叫**（同批還有 `evil-asia.edu.tw` 測試），非此使用者的註冊 attempts。
- 附註：若該使用者今日 02:34 後「自助註冊」gmail 確實會被拒——但他走的是**登入**既有帳號，錯誤訊息是登入錯誤，與註冊白名單無關。

### 1.6 前端錯誤訊息（`frontend/lib/auth.ts`、`app/login/page.tsx`）

- 前端**沒有**自建 username/password 表單；`/login` 只有「使用 Cognito 登入」按鈕＋開發模式貼 token。
- `exchangeCodeForToken()` 失敗時显示 Cognito 原始 `error_description`（auth.ts L163–172）；`/login` 頁只轉示 `error_description`（page.tsx L62–66、L81–85）。
- `Incorrect username or password.` 是 **Hosted UI 自己渲染的文字**（`id="loginErrorMessage"`，amazoncognito.com 網域），**不是前端誤譯**。→ 無需修正，未改任何前端程式碼。

### 1.7 Forgot-password 流程（補充調查）

- `/forgotPassword` 頁面正常（HTTP 200，欄位同样要求 Email）。
- `ForgotPassword` API（username=email）**成功**：回 `CodeDeliveryDetails {Destination: y***@g***, DeliveryMedium: EMAIL}`。
  - ⚠️ 副作用披露：SY 測試時實際觸發了一封驗證碼邮件至該 Gmail（2026-12-17 ~03:2x，24 小時有效）。使用者完成 Change Password 流程後可忽略該邮件。
- 池 `EmailSendingAccount=COGNITO_DEFAULT`（共用寄件器 no-reply@verificationemail.com，每日配額共享、**Gmail 投递率差**）→ 最可能解释「重設密碼失敗」＝驗證碼邮件沒進收件匣（垃圾筒/被扔），而非流程故障。
- 建议（**未實作**，需另行核准）：改用 SES（`EmailSendingAccount=DEVELOPER`＋verified sender）提升投递可靠性。

## 2. 处置：臨時密碼（已取得使用者同意）

- 工具：boto3 `admin_set_user_password(UserPoolId, Username=email, Permanent=False)`。
  - ⚠️ 未用 aws CLI：本環境 CLI v1.46.1 會竄改字串參數（WORKPKG-RO §1 已記載；實測 `--password` 也被改到回 `InvalidPasswordException: Password not long enough`，而密码本體 20 字元合格），且 CLI v1 的 `--permanent` 是無值旗標（false 要用 `--no-permanent`）。
- 临时密碼：20 字元（含大小寫／數字／符號，符合池政策），寫入 **`~/hwyuan/lab/sy-temp-password.txt`**（`chmod 600`）。**值不寫入本文件、不在回報中出现。**
  - ⚠️ 更新（見 §7）：原檔含 3 行 `#` 註解，已改為**只含密碼本身**（20 bytes、單行、無尾換行），避免「複製整檔」带入註解。
- 结果：`UserStatus` → `FORCE_CHANGE_PASSWORD`、`Enabled=true`。

## 3. 驗證（全部通過）

1. **API 登入驗證**：`initiate-auth`（USER_PASSWORD_AUTH，email＋臨時密碼）→ **`ChallengeName=NEW_PASSWORD_REQUIRED`**（Session 存在）→ 密碼有效、强制改密码流程生效（系統支援改密碼流程，故採用 permanent=false 而非 true）。
2. **Hosted UI 端验证**：模拟登入 POST（email＋臨時密碼）→ **302 → `/changePassword`**；GET 該頁 → HTTP 200、標題「Change Password」、欄位 `password`＋`confirmPassword`。使用者在瀏覽器 will 看到改密碼畫面。
3. 未提交任何新密碼（不改使用者的最終密碼）；`admin-initiate-auth` 异常不影響上述两條路径。

## 4. 使用者的下一步

1. 開 `https://console.hwyuan.uk/login` → 「使用 Cognito 登入」。
2. Hosted UI 輸入：Email＝`yuenhowai20050213@gmail.com`、Password＝`~/hwyuan/lab/sy-temp-password.txt` 第一行（請向營運側取了）。
3. 会被導向 **Change Password** 畫面 → 自設新密碼（8+ 字元、含大小寫／數字／符號）→ 自動導向主畫面，之後都用手動新密碼登入。
4. 之前收到的驗證碼邮件（若有）可忽略。若登入後 /apps 又見 404，用一鍵建租戶卡片重建即可（WORKPKG-RN）。

## 5. 变更／產出清單

| 項目 | 状态 |
|---|---|
| 前端／後端程式碼 | **未改**（無 bug 可修：前端無誤譯、client 設定正確） |
| Cognito 池設定 | 未改（僅對該使用者 admin-set-user-password） |
| `~/hwyuan/lab/sy-temp-password.txt` | 新增（chmod 600） |
| `docs/WORKPKG-SY.md` | 新增（本文件） |

## 6. 遗留／建议（未實作）

1. **邮件投递**：`COGNITO_DEFAULT` → SES，避免未来 forgot-password 邮件丢失（需核准＋SES 設定）。
2. **admin-initiate-auth 异常**：`ADMIN_USER_PASSWORD_AUTH` 回「Auth flow not enabled」與 describe 矛盾；若未来要用 admin API 做密碼重設/測試，先改走 boto3 或釐清此 quirk。
3. 临时密碼檔案用後請提醒使用者**盡快完成 Change Password**，之後由營運側刪除 `sy-temp-password.txt`。

## 7. Follow-up（第二次回報「仍見錯誤」）：根因＝複製整檔带入註解；已修

使用者回報用臨時密碼登入仍見 `Incorrect username or password.`。四項檢查：

1. **Hosted UI 流程重測（正常）**：模拟 POST（email＋檔内第一行密碼）→ **302 → `/changePassword`**，無 loginErrorMessage。FORCE_CHANGE_PASSWORD 流程本身**沒有問題**，故未启用 permanent=true 备用路徑（指令条件不成立），密码值也未重发（同一组）。
2. **檔案字元檢查（根因）**：原檔共 **4 行**（密碼＋3 行 `#` 註解：user/pool/設定時間），無 CR、第一行 20 字元干净。實測「**把整檔内容当密碼**」→ 302 导回 `/login`（＝登入失敗，與使用者症状一致）。→ 使用者大概率一次複製了整檔（含註解）。
3. **並行工作包（SZ）检查（無影响）**：`docs/` 只有 RL/RN/RO/SY，无 SZ；池 `LastModifiedDate`＝1797446054（02:34，RP 挂 lambda 那次，此後未变）、client `LastModifiedDate`＝1797448425（03:13，RO 的 code-only PKCE，此後未变）。无第三方改動。
4. **修正**：`sy-temp-password.txt` 重写为**只含密码本身**（`printf '%s'`，20 bytes、單行、無尾換行、600）。重新驗證（以「整檔内容＝密码」的方式）：
   - `initiate-auth`（USER_PASSWORD_AUTH）→ `NEW_PASSWORD_REQUIRED`（session 存在）✓
   - Hosted UI 模拟 POST → **302 → `/changePassword`** ✓
   - `UserStatus` 仍 `FORCE_CHANGE_PASSWORD` ✓

**给使用者的话**：现在打开 `~/hwyuan/lab/sy-temp-password.txt`，**整份内容就是密码**（20 字元、單行）——直接全选複製即可；貼上後若仍失败，請注意剪贴簿可能带尾随空白/换行，建议手动核对字元。登入後依指示完成 Change Password。

