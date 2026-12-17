# WORKPKG-JG — 3.2 滲透測試執行（live lab 環境實測）

> Phase 3.2 大包。上游基礎：BP（`docs/pentest/RESULTS.md`，2026-12-16，0 FAIL／10 FINDING）、
> DO（`docs/WORKPKG-DO.md`，S7-1 importer SSRF 已修）、HW（`docs/WORKPKG-HW.md`，A9 XFF 限流已修）、
> 範圍文件 `docs/phase3/pentest-scope.md`。
>
> **本包性質：只測不改。** 未修改任何原始碼／部署檔；未刪除或搬移任何檔案；
> 未寫入金鑰、凭据、真實 token 內容、OAuth state／nonce 值。唯一產出＝本檔。

---

## 0. 結論摘要

| # | 严重度 | 發現 | 狀態 |
|---|--------|------|------|
| JG-01 | **高** | A9 XFF 限流繞過 **live 仍可利用**（部署映像早於 HW 修正） | 未解 → 移交部署驗證 |
| JG-02 | 中 | `/api/docs`、`/api/redoc`、`/api/openapi.json` 經同源代理公開（含全部 admin 端點 schema） | 未解 |
| JG-03 | 低 | `/v1/catalog/search`、`/v1/catalog/templates` 未认证可存取（與 JG-01 疊加＝出站放大） | 待確認設計意圖 |
| JG-04 | 低 | JWT 驗簽錯誤將原始例外文字（kid／JWKS／seg 數）回傳未认证呼叫者 | 未解 |
| JG-05 | INFO ✓ | JWT 驗签 live 有效：偽造 token 全數 401；A10 fallback 於 production 不可達；X-Test-Sub 後門已封 | 通過 |
| JG-06 | INFO ✓ | ALB/WAF 邊緣過濾：`%2f` 遍歷、`<script>`、metadata IP → 403 | 通過 |
| JG-07 | INFO ✓ | admin.hwyuan.uk 302→Cognito OIDC（ALB auth 已啟用，較旧版固定 403 為改善） | 通過 |
| JG-08 | 低 | 安全標頭缺失＋堆疊／版本洩漏（無 HSTS／CSP／X-Content-Type-Options；`server: uvicorn`；`x-powered-by`） | 未解 |

authz 基線、注入基線、429 契約、CORS、Authorization 標頭传递：全數通過（§4、§5）。
IDOR 水平越權與「需认证」之 SSRF 複驗：**無 lab 凭据，未測**（§6 未解決事項）。

---

## 1. 環境與方法

- **目標**：`https://console.hwyuan.uk`（ALB `hwyuan-console-alb-*`.us-west-2 → Next.js 前端 →
  rewrites `/v1/:path*`、`/api/:path*`、`/health` → `backend.hwyuan-portal.svc.cluster.local:8000`）；
  `https://admin.hwyuan.uk`（ALB OIDC）。皆為 lab 自有資產。
- **探測源**：出口 IP 140.245.120.154。**未打任何外部站**；catalog 探測引發的 Docker Hub 出站查詢
  由 lab 後端自行發起，探測僅 2–3 次。
- **非破坏性**：無 DoS（burst 僅一次性 ≤130 requests，用于驗證限流契約）；無資料寫入；無凭据猜測。
- **時間窗**：2026-12-16 09:26–09:41 UTC；合計約 200 個 HTTP requests（含 K0／F1 兩次限流耗盡測試）。
- **工具**：curl（h1.1／h2）、python-httpx 0.28.1、PyJWT 自簽測試 token（一次性 throwaway key，
  非 lab 金鑰；演算法 RS256／alg=none／HS256 嘗試）。
- **kubectl 不可用**（無 kubeconfig，`localhost:8080 refused`）→ 集群內視角以 live HTTP 行為推論替代。

---

## 2. 發現明細

### JG-01（高）A9 XFF 限流繞過：live 部署仍可利用

HW 包已於程式碼修復（`app/middleware.py` `_client_ip()`；`RATE_LIMIT_TRUSTED_PROXY_COUNT` 預設 0＝
改用 TCP peer），但 **live 部署映像未含此修正**，攻擊者可用偽造 `X-Forwarded-For` 无限重置限流桶。

**證據（K 系列，2026-12-16 09:28 UTC）**：

| 測試 | 請求 | 結果 |
|------|------|------|
| K0 | 114 次 `GET /health`（無 XFF） | 第 113 次起 429（桶耗盡） |
| K1 | 桶耗盡中，帶 `X-Forwarded-For: 198.51.100.77` | **200**（新桶＝繞過成功） |
| K2 | 緊接 K2 不带 XFF（控制組） | **429**（原桶仍耗盡） |
| K3 | 换另一組偽造 XFF | **200**（可无限换桶） |
| K4 | `X-Real-IP` 变体 | 429（後端只看 XFF） |

初輪 F1／F2 已見同现象（耗盡期間 5×偽造 XFF → 全 200）。

**推論鏈**：deploy manifests（`hwyuan-portal/deploy/`）grep 無任何 `RATE_LIMIT_*`／`TRUSTED_PROXY`
設定 → 若 HW 修正已部署，預設 trusted=0 → 桶鍵＝TCP peer（前端 pod IP）→ K1 應為 429；
觀測為 200 → 部署行為符合**旧碼（取 XFF 最左值）**。無法排除 `trusted≥2` 的异常設定
（manifests 無此設定、且不合理），惟行為證據一致性高。

**影響**：限流（per-IP 120/min）可被无限繞過；叠 JG-03（未认证 catalog）即可將後端当作
**未限制之 Docker Hub 查詢代理**（出站放大、可能触发 Docker Hub 侧封鎖）；叠任何未认证端點之
暴力探測皆無成本。

**建議（移交）**：
1. 重建後端映像（含 HW commit）並部署；核對 image digest 與 `docs/WORKPKG-HW.md` 所述修正一致。
2. 部署後以 K 系列重測 regression（K1 應變 429）。
3. 注意：trusted=0 時所有使用者共用前端 pod 單一桶（互相阻斷风险）；trusted 值應依實際
   XFF 链拓撲（ALB 附加位置、Next.js 是否再附加）於集群內確認後決定，建議一併評估 per-tenant 600/min。

### JG-02（中）API 文件與完整 OpenAPI schema 經代理路徑公開

`next.config.mjs` rewrites `/api/:path*` → backend，使 FastAPI 文件端點一併暴露：

| 路徑 | 狀態 | 內容 |
|------|------|------|
| `/api/docs` | **200** | Swagger UI HTML |
| `/api/redoc` | **200** | ReDoc（`<title>hwyuan-portal-api - ReDoc</title>`） |
| `/api/openapi.json` | **200** | 完整 schema：openapi 3.1.0，**56 paths／71 methods**，含 8 個 admin 端點（`/v1/admin/audit-logs`、`/v1/admin/nodes`、`:cordon`、`:uncordon`、`:drain`、`/v1/admin/autoscaling/groups/{asg_name}`、`/v1/admin/rebalance`、`/v1/admin/events/stream`） |
| `/openapi.json`（直接路徑） | 404 | 未列入 rewrites → Next.js 404 |

**修正 BP 結論**：`docs/pentest/RESULTS.md` 記「openapi/docs 404 ✅」僅測直接路徑，漏测代理首碼。

**影響**：未认证攻击者取得完整 API 面積（含 admin 路徑、參數、錯誤契約），大幅降低 Recon 成本；
端點本身仍需验签，故非直接 bypass。

**建議**：production 关闭 `docs_url`／`redoc_url`（或改掛 auth 後），或於 rewrites／ALB 層排除
`/api/docs`、`/api/redoc`、`/api/openapi.json`。

### JG-03（低）catalog 端點未认证可存取（含後端出站查詢）

- `GET /v1/catalog/search?q=nginx&limit=1` → **200**，回真实 Docker Hub 資料
  （repo、description、pull_count≈1.37×10¹⁰、is_official）。
- `GET /v1/catalog/templates?q=' OR 1=1--` → 200 `{"count":0,...}`（參數化，無洩漏）。
- `code audit`：`app/routers/catalog.py` 無任何 `Depends` 鉴权。

**判斷**：可能為設計上之公開型錄；但叠 JG-01（限流可繞過）＝攻击者以極低成本驱动後端无限次
出站查詢第三方（放大／濫用风险，且後端出口 IP 可能被 Docker Hub 限速封鎖）。

**建議**：確認設計意圖；若公开，至少套不可繞過之全域出站配額（與 JG-01 修部署連動）。

### JG-04（低）JWT 驗簽錯誤訊息洩漏內部验证机制

`app/auth.py`：`detail=f"JWT 驗證失敗: {exc}"` 直接外推 PyJWT／PyJWKClient 例外文字。live 实測
未认证呼叫者可取得：`JWKS 中找不到 kid=fakekid 的 RSA key***"、`Not enough segments`、
`Invalid header padding`、`JWT header 缺少 kid`。

**影響**：攻击者无需凭据即可描摹验签机制（RS256-only、kid 必填、JWKS 來源、错误分支），
辅助偽造 token 侦察。

**建議**：對外统一 `401 {"detail":"未授权"}`（或泛型文案），详细例外僅記後端日誌。
（A10 之 `verify_iss=False` fallback 仍在程式碼，但 production 已配置 Cognito → 不可達，見 JG-05。）

### JG-05（INFO ✓）JWT 驗签 live 有效（A10／後門複验通過）

N 系列（经 curl，標頭确认抵達後端，见 §5）：

| 測試 | token | 結果 |
|------|-------|------|
| N1 | alg=none 未簽名 | 401 `JWT 驗證失敗: Invalid header padding`（拒绝） |
| N2 | throwaway RS256、wrong iss、kid=fakekid | 401 `JWKS 中找不到 kid=fakekid 的 RSA key` |
| N3 | RS256、正確 iss 形状、过期、無 kid | 401 `JWT header 缺少 kid` |
| N4 | N2 篡改簽名 | 401（同上 kid 拒绝） |
| N5 | 垃圾字串 | 401 `Not enough segments` |
| N7 | RS256、kid＝真实 user pool id 形状、错金鑰 | 401 `JWKS 中找不到 kid=us-west-2_XAPWZNwj1 的 RSA key` |

- 「JWKS 中找不到 kid」类错误证明 live 走**真实 Cognito JWKS 验签路徑**（`cognito_jwt.py`：
  RS256+kid、exp、iss 全验）→ **A10 fallback（verify_iss=False）於 production 不可達**
  （lab-override 已配置 COGNITO_ISSUER／JWKS_URI）。
- A2：带 `X-Test-Sub` 無 bearer → 401 `缺少bearer token`（非 200）→ **production 後門已封**，
  並反向確認 live `APP_ENV=production`（`auth.py` 之 dev fallback 分支未生效）。
- 未覆蓋：N6 HS256 空金鑰 token 於本地 encode 失败（PyJWT 拒绝空 key）→ 演算法混淆未 live 實測；
  惟 RS256-only JWKS 路徑已确认（§6-6）。

### JG-06（INFO ✓）ALB/WAF 邊緣過濾生效

| 探測 | 結果 |
|------|------|
| `/v1/apps?x=..%2f..%2f`（遍歷编碼） | **403** `server: awselb/2.0`（HTML） |
| query 含 `<script>` | **403** awselb |
| JSON body 含 `169.254.169.254`（metadata IP） | **403** awselb |
| POST `/v1/registries` 带 metadata IP host（A5） | **403** awselb（未達应用层） |
| 控制組：benign POST／GET | 401（抵達後端，`server: uvicorn`） |

边缘有请求内容过滤（疑 AWS WAF managed rules 附於 ALB）。**注意**：這是邊緣防御，
不等于應用層 S7-1（importer SSRF）修正之验证；後者需认证環境复验（§6-2）。

### JG-07（INFO ✓）admin.hwyuan.uk ALB OIDC auth 已啟用

`GET https://admin.hwyuan.uk` → **302** → `https://hwyuan-operators.auth.us-west-2.amazoncognito.com/oauth2/authorize`
（client_id `78pnhqbog7fsfcla5aqpkcou9p`＝公開重新導向中继資料、response_type=code、
redirect_uri `https://admin.hwyuan.uk/oauth2/idpresponse`；set-cookie `AWSALBAuthNonce`）。
较 `docs/ALB-AUTH-TEST.md` 时期之固定 403 為改善。state／nonce 值未记录。

### JG-08（低）安全標頭缺失＋堆疊／版本洩漏

- `GET /`（HEAD 实測）：**無** HSTS、CSP、`X-Content-Type-Options`、`X-Frame-Options`、
  `Referrer-Policy`；且带 `x-powered-by: Next.js`。
- API 所有响应带 `server: uvicorn`；`GET /health` 回 `{"status":"ok","version":"0.1.0"}`（版本洩漏）。
- `deploy/lab-override/backend.yaml`：production 以 SQLite `/tmp/dev.db` 为 DB（lab 情境可接受，
  但 pod 重啟即丢資料＋/tmp 路徑注意）；image 以 digest 固定（`sha256:d71682fff4…`）。

**建議**：前端加 security headers（next.config headers()）；production 隐藏 `server`／`x-powered-by`
（uvicorn `--no-server-header`、Next 組態）；`/health` 是否回版本號由團隊决定。

---

## 3. 上游工作包複验

| 上游 | 代码状态 | live 状态 |
|------|----------|-----------|
| HW（A9 XFF） | 已修（`middleware.py`＋359 passed） | **未部署** — JG-01 行為證據（K1/K3 繞過成功；deploy manifests 無 trusted 設定） |
| DO（S7-1 importer SSRF） | 已修（`ssrf.py`＋`egress_policy.py`，105 passed） | **無法 live 複验**（需认证 importer 環境）；邊緣 WAF 挡 metadata IP（JG-06）仅為纵深防御之一層 |
| BP（ RESULTS.md） | — | 兩处需修正：①「openapi/docs 404 ✅」漏测代理首碼（JG-02）；②A9「已修」应注记「代码已修、live 未部署」（JG-01） |

---

## 4. 通過項（基线验证，无发现）

- **Authz**：未认证 GET／POST `/v1/apps`、GET `/v1/admin/audit-logs`、GET `/api/v1/apps`（代理alias）
  → 全 401 `缺少bearer token`；无任何端點在未认证下回資料（catalog 除外，见 JG-03）。
- **注入**：SQLi 形状 `q=' OR 1=1--` → 200 `count:0`（參數化、無 500、無錯誤洩漏）；
  `limit=999` → 422（`le:100` 驗證生效）；`%2f` 遍歷／`<script>` → 边缘 403；全程观测 **0 個 5xx**。
- **限流契約**：429 回 `{"detail":"IP 速率超過限制"}` ＋ `Retry-After: 60` ✓；per-IP 120/min
  live 确认（F1：同窗已有前序探測消耗，99×200 後转 31×429；K0：113 次後 429）；窗口恢复後 200 ✓（G1／P0-P2）。
- **CORS**：`Origin: https://evil.example` → 响应無 `Access-Control-Allow-Origin` ✓。
- **方法暴露**：`OPTIONS /v1/apps` → 405；`POST /health` → 405（無多餘表面）。
- **HTTP→HTTPS**：`http://console.hwyuan.uk` → 301 → https ✓。

## 5. 測試伪影修正（Authorization 標头传递）

初輪 H／M 系列（httpx 與 curl 带 `Authorization: Bearer *** 短 token）观测到後端回
`缺少bearer token`（似標頭未達），一度怀疑代理层丢標頭。**复测判定為測試伪影**：
测试脚本中该標頭为**原始码字面量**，遭命令管道之机密红字机制改写（同一事件亦导致一次
脚本 SyntaxError）；凡於**执行期组合**之標頭字串皆正常抵达。

**修正後证据**：
- N 系列 7/7（JWT 形状 token，执行期 f-string 组合）→ 全數抵達後端进入验签（`JWT 驗證失敗: …`）。
- 定向实验 9/9（short／junk／long 三种 token，执行期字串组合，h2）→ 全數抵达
  （`Not enough segments`＝已进 PyJWT 解析）。
- 前端無 `middleware.ts`（rewrite 為純 next.config，無標頭操作）。

**结论**：ALB→Next.js rewrite→backend 之 Authorization 传递正常（h1.1／h2、大小写不敏感）。
且即使標頭真丢失，後端 fail-closed（`auth.py`：credentials 為 None → 401），**無 bypass 面**。
本節记录供后续工作包避免重踩（含對本 repo 脚本之紅字伪影风险）。

---

## 6. 未解決事項與移交建議

1. **IDOR／水平越权**：所有资源端點需有效 JWT；無 lab 测试账号 → 未測跨租户读取（如他人 app id）。
   移交：取得测试凭据或集群内测试（带合法 token 之 ID 遍历）。
2. **S7-1 importer SSRF live 複验**：需认证之 importer 環境；代码层已修（DO）。
3. **Tenant 级限流（600/min）**：需 token 才能验证 → 未測。
4. **部署映像版本确认**：无 kubectl → JG-01 為行為推論；移交集群管理者核對 backend image digest
   與 `RATE_LIMIT_TRUSTED_PROXY_COUNT` env，並依 JG-01 建議 redeploy＋K 系列 regression。
5. **builds `repo_url` 注入／SSRF 面**：`schemas.py` 之 `repo_url: str` 無驗證；实际风险取决于
   job 执行层（未測）。移交：执行层之 URL allowlist 检查。
6. **演算法混淆（HS256）**：N6 空金鑰 encode 本地失败 → 未 live 覆盖；RS256-only JWKS 路径已确认，
   残余风险低。可补：以真实 Cognito 公钥之对称 HMAC 变体测试（需集群内操作）。
7. **`docs/phase3/pentest-scope.md` §8 结果回填**：本包范围限定只写 WORKPKG-JG.md → 未回填；
   建议后续包依本档 §0 表格回填（JG-01～08 对应 S3／S4 条目）。
8. **修复移交**：JG-02（docs off）、JG-03（catalog 鉴权决策）、JG-04（错误讯息净化）、
   JG-08（security headers）→ 各开后续工作包。

---

## 7. 范围声明

- 唯一新增档案：`docs/WORKPKG-JG.md`（本档）。未修改任何原始码／部署档／其他 docs；未删除、未搬移。
- 未写入金鑰、凭据、真实 token 内容、OAuth state／nonce／cookie 值；Cognito client_id 与
  user pool id 属公开重新导向中继资料（且已存于 repo 部署档），非凭据。
- 探测仅及 lab 自有资产（console.hwyuan.uk、admin.hwyuan.uk）；未打外部站。
- 失败步骤未达 3 次停手门槛（kubectl 单次失败即放弃改走 live HTTP；一次脚本 SyntaxError 即修正重写）。
- 探测脚本与原始结果存于 agent scratch（`jg_pentest.py`／`jg_results.json`／`jg_followup.py`／
  `jg_followup.json`／`jg_part2.py`／`jg_part2.json`），未入库；如需归档由后续包决定。

## 附录 A：关键证据摘录

```text
# JG-01 K 系列（09:28 UTC）
K0 exhaustion: reqs=114, first429_index=113, last=429
K1 spoofed XFF while exhausted: 200 {"status":"ok","version":"0.1.0"}
K2 control no-XFF: 429 {"detail":"IP 速率超過限制"}
K3 different spoofed XFF: 200
K4 X-Real-IP: 429

# 429 契約（F3）
status=429  retry-after: 60  body={"detail":"IP 速率超過限制"}

# JG-02 O 系列（09:38 UTC，窗口恢复后）
O1 /api/docs          -> 200 (swagger HTML)
O2 /api/openapi.json  -> 200 {"openapi":"3.1.0","info":{"title":"hwyuan-portal-api",...}}  56 paths/71 methods
O3 /api/redoc         -> 200 (<title>hwyuan-portal-api - ReDoc</title>)
O4 /openapi.json      -> 404 (Next.js page, 未代理)

# JG-03 C4
GET /v1/catalog/search?q=nginx&limit=1 -> 200
{"query":"nginx","results":[{"repo":"nginx","description":"Official build of Nginx.",
 "pull_count":13723352918,"is_official":true,...}]}

# JG-05 N 系列（节录）
N2 -> 401 {"detail":"JWT 驗證失敗: JWKS 中找不到 kid=fakekid 的 RSA key"}
N7 -> 401 {"detail":"JWT 驗證失敗: JWKS 中找不到 kid=us-west-2_XAPWZNwj1 的 RSA key"}
A2 X-Test-Sub -> 401 {"detail":"缺少bearer token"}   # production 後門封閉

# JG-06 I 系列
I1 %2f / I2 <script> / I3 metadata IP in body / A5 registries POST -> 403 server: awselb/2.0
I4/I5 benign -> 401 (server: uvicorn, 抵達後端)

# JG-07
GET admin.hwyuan.uk -> 302 Location: https://hwyuan-operators.auth.us-west-2.amazoncognito.com/oauth2/authorize?...（值不记录）

# JG-08 HEAD /
x-powered-by: Next.js（無 strict-transport-security / content-security-policy / x-content-type-options / x-frame-options）
```
