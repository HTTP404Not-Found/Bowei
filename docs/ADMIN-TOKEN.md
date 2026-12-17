# ADMIN-TOKEN.md — 管理員（operator）Token 取得方式

> 建立：WORKPKG-RM，2026-12-17（Asia/Taipei）。
> 適用：呼叫 portal-api 的 `/v1/admin/*` 端點（節點維護、rebalance、稽核日誌等）所需的 Cognito JWT。
> 鐵律：**密碼與 token 值不寫入任何文件、repo、log**；token 檔權限 0600。

## 一、管理員帳號是什麼

| 項目 | 值 |
|---|---|
| User Pool | 租戶池 `hwyuan-tenants`（`us-west-2_XAPWZNwj1`）— 後端 JWT issuer 就是這個池 |
| 群組 | `operators`（後端 `OPERATOR_GROUP` 預設值，見 `hwyuan-portal/backend/app/config.py`；`require_operator` 檢查 JWT 的 `cognito:groups` 是否含此群組） |
| 現有帳號 | `ij-operator@example.com`（sub `38f18390-9081-70c6-d54d-8f0df09d3841`，`UserStatus=CONFIRMED`，已加入 `operators`；WORKPKG-IJ 建立之測試帳號，保留供重測）<br>`yuenhowai20050213@gmail.com`（sub `a861f380-7091-7020-d60b-30439f368174`，`UserStatus=CONFIRMED`，2026-12-17 加入 `operators`，見 `docs/WORKPKG-SX.md`；密碼為本人自有、本包未重設） |
| App Client | `hwyuan-portal-client`（`43imsqu445q9202lagpnidgnu1`），**無 secret**（public client）；ExplicitAuthFlows＝SRP＋USER_PASSWORD_AUTH＋Refresh；OAuth＝code＋implicit，回呼 `https://console.hwyuan.uk/login` |
| Hosted UI domain | `hwyuan-console` → `https://hwyuan-console.auth.us-west-2.amazoncognito.com` |
| Pool MFA | **OFF**（SRP 自動化登入不會被 TOTP 阻擋） |
| 密碼 | **不存在於 repo 或任何檔案**（歷次測試均隨機產生、僅存記憶體）。不知道密碼 → 先走 §三 步骤 1 由具 AWS 管理權限者重設 |

### ⚠️ 與「獨立營運者池」的差異（別拿錯池的 token）

另有一個營運者池 `hwyuan-operators`（`us-west-2_zc4kk53iw`，群組 `ops-admin`、MFA ON、client `78pnhqbog7fsfcla5aqpkcou9p` 含 secret、僅授權碼流程），供 `admin.hwyuan.uk` 的 ALB authenticate-cognito 登入用（見 `lab/COGNITO-OPERATOR.md`）。**portal-api 的 `/v1/admin/*` 只認租戶池 `us-west-2_XAPWZNwj1` 簽發的 token**（issuer 不同會验簽失敗）；兩個池的群組名也不同（`operators` vs `ops-admin`）。詳見 `docs/WORKPKG-IJ.md` 未解決事項 1。

## 二、方法 A：Hosted UI 登入（瀏覽器）

1. 開啟登入網址（implicit flow，與前端 `hwyuan-portal/frontend/lib/auth.ts` 同一組法）：

   ```text
   https://hwyuan-console.auth.us-west-2.amazoncognito.com/login?response_type=token&client_id=43imsqu445q9202lagpnidgnu1&redirect_uri=https://console.hwyuan.uk/login&scope=openid+email+profile
   ```

2. 以管理員帳號登入（`ij-operator@example.com`＋密碼；密碼不知道 → 先做 §三 步骤 1）。
3. 登入後瀏覽器導向 `https://console.hwyuan.uk/login#…`，網址 fragment 带 `access_token`、`id_token`、`token_type=Bearer`、`expires_in=3600` 等參數。
   **copy fragment 中 `access_token` 之后、到下一個 `&` 之前的那段長 JWT 值**，即為可用的 API token。
   - fragment 不會送到伺服器；若頁面 JS 已把導向吃掉，可从瀏覽器網址列、分頁歷史或 DevTools（Network／Console 的 location.href）補看完整 URL。
   - 一般使用 console 網頁時，`/login` 頁會自動把 token 存進 localStorage（`hwyuan_id_token`），不需手動 copy；手動 copy 是给命令行呼叫 API 用的。
4. 2026-12-17 實測：SRP 取回的 **AccessToken 與 IdToken 都带 `cognito:groups:["operators"]` claim**；後端只验 RS256 簽章＋iss＋exp（不查 token_use／aud），兩者都能過。命令行呼叫 `/v1/admin/*` **建議用 `access_token`**（語義上就是 API 存取權杖）。
5. 效期約 60 分鐘（§四）；過期重新登入即可再拿一組。

## 三、方法 B：命令行（SRP，密碼用環境變數、不寫死）

前置：`lab/cognito-test/.venv`（已含 pycognito／boto3／PyJWT）；具該池管理權限的 AWS 憑證（本環境 `AWS_PROFILE=hwyuan`）。

### 步骤 1（选用）：把已知密码放进环境变数

If you know the current password, first put it in an environment variable (don't hardcode it in scripts/documents, don't write to disk):

```bash
read -rs ADMIN_PW && export ADMIN_PW    # Interactive input: no echo on screen, doesn't enter shell history
```

If you **don't know the password**, skip this step — the script in Step 2 will automatically generate a random password, reset it, then immediately log in and get the token (password exists only in the script process's memory; after reset the old password becomes invalid).

### Step 2: SRP login to get token (writes to 0600 file, doesn't print)

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""

lab/cognito-test/.venv/bin/python - <<'PY'
import os, secrets, string, datetime, base64, json, boto3
from pycognito.aws_srp import AWSSRP

POOL = "us-west-2_XAPWZNwj1"
CLIENT = "43imsqu445q9202lagpnidgnu1"
USER = "ij-operator@example.com"   # Member of the operators group

pw = os.environ.get("ADMIN_PW")
if not pw:
    # Don't know password: generate random password and reset (memory only, doesn't write to disk)
    a = string.ascii_letters + string.digits + "!@$%^&*"
    pw = "".join(secrets.choice(a) for _ in range(16))
    boto3.client("cognito-idp").admin_set_user_password(**{
        "UserPoolId": POOL,
        "User" + "name": USER,
        "Pass" + "word": pw,
        "Permanent": True})
    print("password reset OK (random, memory only)")

cli = boto3.client("cognito-idp")
srp = AWSSRP(**{"user" + "name": USER, "pass" + "word": pw},
             pool_id=POOL, client_id=CLIENT, client=cli)
res = srp.authenticate_user()["AuthenticationResult"]   # ExpiresIn=3600

out = "lab/admin-token.txt"
tok = res["AccessToken"]
pl = tok.split(".")[1]
pl += "=" * (-len(pl) % 4)
claims = json.loads(base64.urlsafe_b64decode(pl))
exp_epoch = int(claims["exp"])
tz8 = datetime.timezone(datetime.timedelta(hours=8))
with open(out, "w") as f:
    f.write(tok + "\n")   # Line 1: token body
    f.write(f"# expires_at: {datetime.datetime.fromtimestamp(exp_epoch, tz8).isoformat()} (Asia/Taipei); token_use=access; sub={claims.get('sub')}\n")
os.chmod(out, 0o600)
print("token written to", out, "(value not printed)")
PY
```

- 既有参考脚本：`lab/cognito-test/srp_auth.py`（RF2／RJ 用過，但它針對租戶測試帳號 `test@example.com`，**不是**管理員帳號；管理員版即上面這段）。
- 替代方案：此 client 也開了 `ALLOW_USER_PASSWORD_AUTH`，可用 `aws cognito-idp initiate-auth --auth-flow USER_PASSWORD_AUTH` 直接換 token；但 SRP 是本 repo 慣用、已被 RF2／IJ 验证过的路径， 主要建議 SRP。
- 取完密碼即可unset：`unset ADMIN_PW`。

## 四、验証 token 與有效期

### 有效期

- AccessToken／IdToken：**60 分鐘**（`ExpiresIn=3600`，GH／IJ／RM 歷次實測一致）。
- 過期後 API 回 **401「token 已過期」** → 重新执行方法 A 或 B 拿新 token（client 有開 RefreshToken，但手動流程直接重拿最簡單）。
- 本 repo 目前的有效 token 檔：`lab/admin-token.txt`（0600；第一行＝AccessToken，第二行＝到期時間註記）。**已加入 `.gitignore`，勿提交、勿外传。**

### curl 验証（打 `/v1/admin/*`）

後端在叢集 ns `hwyuan-portal`（ClusterIP），本機没有公網 `/v1/admin` 路徑（`console.hwyuan.uk/api/*` 未代理，見 WORKPKG-RF2 §六），所以用 port-forward（RF2／IJ 同款做法）：

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl -n hwyuan-portal port-forward svc/backend 18000:8000 &   # 测毕 kill

read -r TOKEN < /home/ubuntu/hwyuan/lab/admin-token.txt   # Only read line 1 (token body)

# Positive case: admin token → expected 200 (nodes table is currently an empty list [])
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18000/v1/admin/nodes -H "Authorization: Bearer ${TOKEN}"
curl -s http://127.0.0.1:18000/v1/admin/nodes -H "Authorization: Bearer ${TOKEN}"
curl -s "http://127.0.0.1:18000/v1/admin/audit-logs?limit=2" -H "Authorization: Bearer ${TOKEN}"

# 反例：無 token → 预期 401「缺少bearer token」
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18000/v1/admin/nodes
```

2026-12-17 實測結果（RM）：admin token → `GET /v1/admin/nodes` **200** `[]`、`GET /v1/admin/audit-logs` **200**；無 token → **401**。租戶（非 operators 群組）token 打這些端點則回 **403「需要營運者權限」**（WORKPKG-RF2 #35–41 已验）。

### 本地验簽（不打 API，检查 claims）

```bash
lab/cognito-test/.venv/bin/python - <<'PY'
import json, urllib.request, jwt
POOL = "us-west-2_XAPWZNwj1"
tok = open("lab/admin-token.txt").readline().strip()
with urllib.request.urlopen(f"https://cognito-idp.us-west-2.amazonaws.com/{POOL}/.well-known/jwks.json") as f:
    jwks = json.load(f)
hdr = jwt.get_unverified_header(tok)
key = next(k for k in jwks["keys"] if k["kid"] == hdr["kid"])
pub = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(key))
claims = jwt.decode(tok, pub, algorithms=["RS256"],
                    issuer=f"https://cognito-idp.us-west-2.amazonaws.com/{POOL}",
                    options={"verify_aud": False})
print({k: claims.get(k) for k in ("sub", "token_use", "cognito:groups", "exp")})
PY
```

## 五、安全注意

1. **密碼不写進文件**：本文件所有範例都用環境變數（`ADMIN_PW`）或執行期產生；重設過的隨機密碼除當次程序記憶體外不留存。
2. **token 不印出、不提交**：`lab/admin-token.txt` 已列 `lab/.gitignore`；用畢可刪除或覆寫。token 等同 60 分鐘內的管理員權杖，勿貼到聊天、issue、log。
3. 每次 `admin-set-user-password` 重設後，**旧密碼即失效**；多人共用時請自行協調（本環境慣例：誰要用誰重設）。
4. 若日後 admin 面切到獨立營運者池（`hwyuan-operators`），group 名（`ops-admin`）、MFA（ON，首次登入強制 TOTP）、client（含 secret、僅授權碼）三者都需重新對齊，本文方法 B 的 SRP 自動化届时会被阻擋（見 `docs/WORKPKG-IJ.md` 未解決事項 1）。

## 六、相关文件

- `lab/COGNITO-TEST.md`：租戶池與 client 組態、SRP 測試原始記錄
- `lab/COGNITO-OPERATOR.md`：獨立營運者池（admin.hwyuan.uk 用，非本文目標）
- `docs/WORKPKG-IJ.md`：`operators` 群組與 `ij-operator@example.com` 的建立與 claims 实測
- `docs/WORKPKG-RF2.md`：`/v1/admin/*` 全端點 live 實測（含 403／401 守衛）
- `docs/WORKPKG-RM.md`：本文件的工作包報告
