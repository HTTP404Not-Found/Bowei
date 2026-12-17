# WORKPKG-SD — Hosted UI /signup 白名單域名可用性確認

**日期**：2026-12-17
**範圍**：確認 Cognito Hosted UI `/signup` 表單渲染＋域名白名單（PreSignUp Lambda）行為；診斷 RP 回報的 `/signup → 302 → /error`。
**限制遵守**：本次**未改任何 client／pool／frontend 設定**（RO 并行改 client OAuth flows 與 frontend/app/login）。所有修改建議見 §6，留後續執行。全程只讀＋探针账号增删。

## 0. TL;DR 結論

| 項目 | 狀態 | 說明 |
|---|---|---|
| `/signup` 表單渲染 | ✓ 正常 | 正確參數下 200 出表單，非 /error |
| 白名單拒绝（gmail 等） | ✓ 正常 | PreSignUp Lambda 拦截，訊息清晰，未建号 |
| 白名單放行注册（@asia.edu.tw） | ✗ 中断 | Lambda 放行、账号建成功（UNCONFIRMED），但提交後 302 → /error |
| `/error` 根因 | 高信心 | pool `AutoVerifiedAttributes=null`（應為 `['email']`）回归 |
| 與 RO client 变更的關係 | 无关 | /error 在 RO 改 client 前、後都重现 |
| 前端注册入口 | 缺 | login 页无注册链接；可经 Hosted UI /login「建立帳戶」到达 |

**RP 診斷更正**：RP 說「AllowedCallbackURLs=null 既有問題」——實測 client `CallbackURLs=["https://console.hwyuan.uk/login"]`，**並非 null**。RP 看到的 `/error` 是測試 URL 缺 `redirect_uri` 或不匹配時的**預期行為**（正確參數下 /signup 是 200）。真正的问题是白名单放行後提交掉 /error，根因在 pool 设定回归（§4）。

## 1. 驗證環境
- 租户池：`us-west-2_XAPWZNwj1`（hwyuan-tenants）
- Client：`43imsqu445q9202lagpnidgnu1`（hwyuan-portal-client，public，無 secret）
- Hosted UI domain：`hwyuan-console.auth.us-west-2.amazoncognito.com`
- App callback：`https://console.hwyuan.uk/login`
- 方法：curl 手動走表單 POST（含 `_csrf`）＋真實瀏覽器（Browser Use，完整 PKCE S256 流程）
- 探针账号：`sd-probe*@asia.edu.tw`，测後全數 `admin-delete-user`（池回到 6 人，無残留）

## 2. `/signup` 表單渲染（任務 #2）

| URL 变体 | 結果 |
|---|---|
| `client_id` + `response_type=code` + `redirect_uri`（URL-encoded） | **200**，表單（`_csrf` / `username`[email] / `password`）✓ |
| 缺 `redirect_uri` | 302 → /error（明文 "Required request parameter 'redirect_uri'…"）— 预期 |
| `redirect_uri` 不匹配（`/wrong`） | 302 → /error — 预期 |
| `redirect_uri` 未 encode | 200（Cognito 容忍） |
| `/login`（完整 PKCE 参数） | 200，含兩個 `/signup` 链接（带完整 OAuth 参数） |
| `/oauth2/authorize`（PKCE） | 302 → /login — 正确 |

**結論**：表單本身没问题。RP 的「/signup → 302 → /error」是参数测试的误判，不是 client 设定坏。

Client 現況（只读确认，未改）：
- `CallbackURLs=["https://console.hwyuan.uk/login"]`、`LogoutURLs=["https://console.hwyuan.uk/"]`
- `AllowedOAuthFlows=["code"]`（RO 於 03:13:45 從 `["code","implicit"]` 改为 code-only）
- `AllowedOAuthScopes=[email,openid,profile]`、`SupportedIdentityProviders=[COGNITO]`
- 租户池只有这一个 client（**無第二个 client**）

## 3. 域名白名單行為（PreSignUp Lambda `hwyuan-rp-presignup`）

### 3.1 拒绝路徑 ✓
- POST gmail 邮箱 → 302 回 /signup，页面显示：
  「PreSignUp failed with error 此註冊邮箱域名不在允许范围；仅接受 asia.edu.tw, live.asia.edu.tw 的邮箱（收到：gmail.com）。」
- Lambda 日志三笔 `[ERROR]`（03:01:27 / 03:01:34 / 03:01:51），均未建号 ✓

### 3.2 放行路徑 ✗（建号成功但掉 /error）
- POST `@asia.edu.tw` → Lambda 放行（日志無例外）→ **账号建立成功（UserStatus=UNCONFIRMED）** → POST 302 → **/error**
- 三次獨立重现（横跨 RO 改 client 前後、有无 PKCE）：

| 探针 | 時間(CST) | 方式 | client flows | 建号 | 結果 |
|---|---|---|---|---|---|
| probe#1 | 03:06:44 | curl | code+implicit（RO 改前） | `c8c133e0`（UNCONFIRMED，已删） | /error |
| probeB | 03:13:46 | curl | code（RO 改後） | `18812360`（UNCONFIRMED，已删） | /error |
| BR5 | 03:25:29 | 真實瀏覽器＋PKCE S256 | code | `c8118390`（UNCONFIRMED，已删） | /error |

- Lambda 日志对应三笔成功调用（03:06:44 `8e2f8b4a`、03:13:46 `1b1ffa32`、03:25:29 `4cf9dfc4`，均無例外）
- **關鍵**：/error 與 RO 的 client 变更无关（前後都重现）；與有无 PKCE 无关（curl 無 PKCE、瀏覽器有 PKCE 都 /error）

## 4. `/error` 根因分析

**現象**：白名单放行 → 账号建成功但停在 UNCONFIRMED → Hosted UI 提交後 302 → /error（通用错误页，無参数级明细）。

**池現況（只读）**：
- `AutoVerifiedAttributes=null` ← **回归点**
- `VerificationMessageTemplate=CONFIRM_WITH_CODE`、`EmailSendingAccount=COGNITO_DEFAULT`
- `UsernameAttributes=[email]`、`PasswordPolicy=null`（套用 Cognito 预设：≥8 字元、含大小写与数字）

**证据链**：
1. `WORKPKG-RP.md` 第 17 行记载池最终状态应为 `AutoVerifiedAttributes=['email']`。
2. `WORKPKG-RP.md` 第 123 行记载 CLI 1.46.1 陷阱：`update-user-pool` 部分参数呼叫会把未指定字段重置（含 `AutoVerifiedAttributes` 清成 null）；RP 挂接 Lambda 用的正是部分参数呼叫（第 36 行 `update-user-pool LambdaConfig={'PreSignUp': arn}`）。
3. CloudTrail：pool 於 12/17 02:17–02:34 有 5 次 `UpdateUserPool`（共用身分 `user3871534`），最後一次 02:34:14 = 池 `LastModifiedDate`。高度怀疑该时段的部分参数呼叫清掉了 `AutoVerifiedAttributes`。
4. 所有建号成功的探针都是 UNCONFIRMED + /error；既有 6 个账号都是 CONFIRMED。

**机制（高信心假设，未做修复实验证实）**：email 非自动验证 → 新号 UNCONFIRMED → `response_type=code` 流程无法对未确认用户发放授权码 → Hosted UI 落入 /error 而非正常确认码页面。

## 5. 使用者實際注册路徑（任務 #3）

實測 `console.hwyuan.uk/login`（真實瀏覽器）：
- 页面按钮：「使用 Cognito 登入」「存入 token」「回商店頁」— **無任何注册／signup 链接**。

實際可達路徑：
```
console.hwyuan.uk/login
  → 点「使用 Cognito 登入」
  → Hosted UI /oauth2/authorize → /login（PKCE 参数保留）
  → /login 页有「建立帳戶」(Create account) 链接 → /signup?client_id=…&response_type=code&redirect_uri=…&scope=…
  → /signup 200 表單 ✓
  → 填白名单邮箱＋合规密码 → 提交
  → ✗ /error（卡死这最後一步）
```

**結論**：
- 注册路徑「存在」（可经 Hosted UI 登录页的 Create account 链接到达 /signup），但**最後提交步骤必失败**（/error），所以目前整条路**走不通**。
- 前端**不需要**为了「路徑存在」而加 signup link（Hosted UI /login 已有 Create account）；但纯 UX 上建议加一个直接注册链接减少跳转身次。
- **真正的阻断点是 pool `AutoVerifiedAttributes` 回归**（§4/§6.1），必须先修，否则加了链接也还是 /error。

## 6. 修復建議（留後續執行，本次未改任何设定）

### 6.1 池設定回归修復（阻断点，优先）
恢复 `AutoVerifiedAttributes=['email']`。**务必用 boto3 单一呼叫带齐所有要保留的字段**（避免再踩 CLI 1.46.1 部分参数重置陷阱，RP 文件第 123 行）：

```python
import boto3
c = boto3.client('cognito-idp', region_name='us-west-2')  # AWS_PROFILE=hwyuan
pool = c.describe_user_pool(UserPoolId='us-west-2_XAPWZNwj1')['UserPool']
c.update_user_pool(
    UserPoolId='us-west-2_XAPWZNwj1',
    AutoVerifiedAttributes=['email'],            # ← 恢复
    Policies=pool['Policies'],
    Schema=pool['Schema'],
    LambdaConfig=pool['LambdaConfig'],           # 保留 PreSignUp（白名单）
    EmailConfiguration=pool['EmailConfiguration'],
    UsernameAttributes=pool['UsernameAttributes'],  # ['email']
    # 其余可更新字段（DeletionProtection、UserAttributeUpdateSettings 等）依 describe 结果补齐；
    # 只读字段（Id、CreationDate、LastModifiedDate）不要带。
)
```
注意：`LambdaConfig.PreSignUp` 必须保留，否则白名单失效。

**修後重测**：Hosted UI 注册 `@asia.edu.tw` → 预期直接 302 → `https://console.hwyuan.uk/login?code=***`（email 自动验证 → 用户 CONFIRMED → 发授权码），不再 /error。再用 `gmail.com` 确认仍被拒。

### 6.2 前端注册入口（非阻断，UX 建议，留 RO／后续）
- 現況：`console.hwyuan.uk/login` 无注册链接。
- 建议：在 login 页加一个「註冊」链接，指向 Hosted UI `/signup`（带 `client_id`、`response_type=code`、`redirect_uri=https://console.hwyuan.uk/login`、`scope=openid+email+profile`，并依会话生成 `state`＋PKCE `code_challenge`）。
- 优先级：低于 §6.1。§6.1 修好前，加链接也还是 /error。
- 注意：RO 正在改 `frontend/app/login` 相关档，此项需与 RO 协调，避免冲突。

## 7. 清理確認
- 所有探针账号已 `admin-delete-user`：`c8c133e0`（probe#1）、`18812360`（probeB）、`c8118390`（BR5）。
- 池 `list-users` 计数 = **6**（与测试前一致，無残留）。
- 未改任何 client／pool／frontend 设定（全程只读＋探针账号增删）。

## 8. 未决／需後續注意
- §4 机制为高信心假设；§6.1 修复後须实跑重测确认（尤其确认 email 自动验证後用户是否直接 CONFIRMED 并发码）。
- 若修复後仍 /error，下一步排查方向：确认码邮件发送（COGNITO_DEFAULT 投递率）、或改用 SES 自域 email、或检查 Hosted UI 确认码页面行为。
- `PasswordPolicy=null` 套用 Cognito 预设（≥8、大小写、数字）；探针提交时密码须合规，否则会在表单验证层被退回（不触发 Lambda，与白名单无关）。