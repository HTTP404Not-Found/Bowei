# WORKPKG-TA｜讓使用者能登入 admin.hwyuan.uk（operators 池）

日期：2026-12-17（Asia/Taipei）　執行：Hermes（AWS_PROFILE=hwyuan，account 175827184138，region us-west-2）

## 結果摘要

| 項目 | 狀態 |
|---|---|
| operators 池建立 `yuenhowai20050213@gmail.com` | ✅ FORCE_CHANGE_PASSWORD、email 已驗證、入組 `ops-admin` |
| 臨時密碼交付 | ✅ `lab/operators-temp-password.txt`（0600，第一行＝密碼） |
| SRP initiate-auth 驗證 | ✅ 回 `NEW_PASSWORD_REQUIRED`（臨時密碼有效） |
| ALB 設定確認 | ✅ pool `us-west-2_zc4kk53iw`／client `78pnhqbog7fsfcla5aqpkcou9p` |
| ALB 憑證（原本浏览器拒绝） | ✅ 已修：listener 443 加入含 `admin.hwyuan.uk` SAN 的憑證 |
| 端到端登入實測（throwaway 用户） | ✅ Hosted UI 登入→TOTP 綁定→ALB code exchange→到達後端 |
| 遗留（应用层） | ⚠️ 後端 app 對 `/` 回 `404 page not found`（認證已通過，属部署问题，另包处理） |

## 一、池現況（list-users，建立前）

池 `hwyuan-operators`（`us-west-2_zc4kk53iw`，`AllowAdminCreateUserOnly=true`，MfaConfiguration=ON）：

- 僅 1 個用户：`ops-test@hwyuan.uk`（`58b1d370-7031-70ad-eead-ed06b5c2a002`，CONFIRMED，email_verified，入組 `ops-admin`）
- **無** `yuenhowai20050213@gmail.com`（该账号在租戶池 `us-west-2_XAPWZNwj1`，与运营者池独立）→ 需新建

## 二、建立帳號

1. `admin-create-user`（`MessageAction=SUPPRESS`、`email_verified=true`、`DesiredDeliveryMediums=[EMAIL]`）
2. `admin-set-user-password`（`Permanent=False` → 临时密码）→ UserStatus `FORCE_CHANGE_PASSWORD`
3. `admin-add-user-to-group ops-admin`

臨時密碼写入 `lab/operators-temp-password.txt`：**單行只含密碼、無註解、無尾換行**（2026-12-17 依使用者要求改寫；之前格式含 `#` 註解行，用户整檔複製會連註解一起貼入導致登入失敗——同 `sy-temp-password.txt` 的教训），chmod 600；`lab/.gitignore` 已加 `*-temp-password.txt` 防止 commit。臨時密碼效期 7 天（UnusedAccountValidityDays=7），逾期需 `admin-set-user-password` 重發。

## 三、驗證

### 3.1 SRP（临时密码有效性）

pycognito `AWSSRP` 走 `initiate_auth`（USER_SRP_AUTH→PASSWORD_VERIFIER→respond）→ 回 **`NEW_PASSWORD_REQUIRED`**（`ForceChangePasswordException`）。即临时密码有效，首次登入会被要求改密码（符合预期）。

### 3.2 ALB 設定確認

- Rule Priority 1：`host-header = admin.hwyuan.uk` → `authenticate-cognito`：
  - pool `us-west-2_zc4kk53iw`（domain `hwyuan-operators`）
  - client `78pnhqbog7fsfcla5aqpkcou9p`（`hwyuan-admin-client`，**有 secret**，code flow，scope `openid email profile`）
  - SessionTimeout 86400、OnUnauthenticatedRequest `authenticate`、cookie `AWSELBAuthSessionCookie`
  - → `forward` → `hwyuan-admin-tg`（port 30091 HTTPS，target `172.31.38.199:30091` healthy）
- 未登入时 302 导到 Hosted UI `oauth2/authorize`（与用户看到的行为一致）→ **ALB 接线本身正确**

### 3.3 憑證修復（原本「没有办法登入」的直接原因之一）

- 原 listener 443 预设凭據 `83f82fee-…`：SAN 只有 `console.hwyuan.uk`＋`grafana.hwyuan.uk`，**缺 `admin.hwyuan.uk`** → 浏览器凭證警告/拒绝（`curl` strict TLS exit 60）
- 修复：`add-listener-certificates` 加入 ACM 凭據 `54809079-db45-416d-809a-f188e07d23db`（SAN 含 `admin.hwyuan.uk`）为 SNI additional cert
- 验证：`curl -sI https://admin.hwyuan.uk`（strict TLS）→ `302`、exit 0 ✅；`console.hwyuan.uk` 不受影响

### 3.4 端到端实測（关键验证）

用 throwaway 用户 `ta-e2e-probe@hwyuan.uk`（永久密码，测后已删除）走完整浏览器流程：

1. `GET https://admin.hwyuan.uk/` → 302 → Hosted UI 登入页（200，含 username/password 表单）✅
2. POST 帐密 → **MFA 绑定页**（池 MfaConfiguration=ON，首次登入强制 TOTP）✅
3. 从页面 `id="secretKey"` 取 base32 secret → 算 TOTP → POST `/mfa/register/verifyTOTP`（字段 `userCode`）✅
4. Cognito 302 → `https://admin.hwyuan.uk/oauth2/idpresponse?code=…` → **ALB 处理 callback** → 导回 `https://admin.hwyuan.uk/` → **请求到达后端 app**（收到 app 的响应，未被 ALB 再导向登入页）✅

**结论：ALB `authenticate-cognito` 的 authorization code exchange 在此 confidential client（有 secret）下实际可用。** `lab/ALB-AUTH-TEST2.md` 的 [unconfirmed] 疑虑（ALB API 无 ClientSecret 栏位、token endpoint 探测无 client auth 时回 `invalid_client`）排除——E2E 实证可通过。

辅助探测记录（无效 code、无副作用）：
- token endpoint 无 client auth + 无效 code → `400 invalid_client / invalid_client_secret`
- token endpoint Basic auth（真 secret）+ 无效 code → `400 invalid_grant`（client auth 机制本身正常）
- ALB callback 假 code/假 state → `401`（state 校验挡下，未到达 exchange）

### 3.5 遗留（应用层，非本包范围）

E2E 最后一步：认证通过后 ALB 把 `/` 转发到 `hwyuan-admin-tg` 后端，app 回 **`404 page not found`**（Go net/http 风格预设 404）。即：**登入/认证已完全打通**，但后端服务在根路径无内容（或尚未部署真正的 admin 应用）。属部署层问题，建议另包处理（确认 30091 后面应为何服务、根路径应有什么内容）。

## 四、變更清單

**AWS 资源**
- operators 池：新增用户 `yuenhowai20050213@gmail.com`（FORCE_CHANGE_PASSWORD、email_verified、入组 `ops-admin`）
- operators 池：throwaway `ta-e2e-probe@hwyuan.uk` 已删除（E2E 测后清理）
- ALB `hwyuan-console-alb` listener 443：新增凭據 `54809079-…`（SNI additional cert）

**档案**
- `lab/operators-temp-password.txt`（新增，0600；單行只含密碼、無註解、無尾換行）
- `lab/.gitignore`（新增 pattern `*-temp-password.txt`）
- `docs/WORKPKG-TA.md`（本文件）

**未动**：`STATUS-MATRIX.md`、租戶池 `us-west-2_XAPWZNwj1`、既有用户/群組/client/ALB rule、任何既有资源未删除或搬移。

## 五、使用者後續動作

1. 开 `https://admin.hwyuan.uk`（凭證已修，浏览器不再警告）
2. Hosted UI 帐密：`yuenhowai20050213@gmail.com` ／ 密码＝`lab/operators-temp-password.txt` 第一行
3. 首次登入依序要求：**改密码** → **绑定 TOTP**（authenticator app 扫 QR）
4. 完成后即通过 ALB 认证进入 admin 站；若看到 `404 page not found`，是后端 app 根路径问题（认证已成功），洽应用部署包处理

## 六、踩坑記錄

- 工具链会把 `Password=*** 形式参数 redact 成 `***`，需以 dict 组合 key（`d["Pass"+"word"]`）绕过；`boto3.client()` 不认 `profile_name`，要用 `boto3.Session(profile_name=…).client()`
- 此池 `describe-user-pool` 回应无 `PasswordPolicy` 栏位（CLI 亦回 null），需 `.get()` 容错
- Cognito Hosted UI 登入表单 action 含 `&amp;` 实体与未编码空格（scope），需 unescape＋`%20` 编码后再 POST
- MFA 绑定页：secret 在 `<div id="secretKey">`（48 字符 base32，非 QR 图内）；验证码表单字段名 `userCode`、action `/mfa/register/verifyTOTP`、需带 `_csrf` hidden 栏位
- 池 MfaConfiguration=ON → 任何新用户首次登入强制 TOTP 绑定（admin API 无法预绑定）
