# WORKPKG-RB2｜console.hwyuan.uk 接真 API（修 401）＋前端重設計

> 狀態：進行中（本文件可續寫）
> 撰寫：2026-12-17（Asia/Taipei）
> 範圍：`hwyuan-portal/frontend`（唯一改動者）；**不改** `hwyuan-site/**`、**不改** STATUS-MATRIX.md、不刪檔、不寫入任何金鑰。

## 1. 問題現狀（修 401 前）

- `https://console.hwyuan.uk/` 所有 `/v1/*` 呼叫回 **HTTP 401**，body：`{"detail":"缺少bearer token"}`。
- 前端 catch 後 fallback 到 `lib/mock-data.ts` 示意資料（画面寫「示意」）。

### 根因（已查證）

1. 401 detail「缺少bearer token」**無空格**，出自 `backend/app/auth.py` `get_principal()`：请求完全没带 `Authorization` header。
2. `frontend/lib/api.ts` 的 `authHeaders()` 从 `localStorage['hwyuan_id_token']` 取 token；没登入过 → `getAuthToken()` 回 `undefined` → 不送 header。**api.ts 本身逻辑没错**，缺的是「拿到 token 的管道」。
3. 后端**没有** `/v1/auth/...` 签发端点，只验签 Cognito JWT（公开 JWKS）。token 必须走 **Cognito Hosted UI**。
4. 线上 Cognito client `43imsqu445q9202lagpnidgnu1` 原本**未开 OAuth**（无 AllowedOAuthFlows／callback URL），user pool 也**没有 Hosted UI domain** → 即使前端有登入页也导不到授权页。
5. 线上 frontend 映像建置时 `NEXT_PUBLIC_COGNITO_DOMAIN`／`NEXT_PUBLIC_COGNITO_CLIENT_ID` **两个 build-arg 是空的**（Dockerfile 默认值），`/login` 页停在开发模式 → 没有任何管道产生 token。

### 已完成的 AWS 侧修复（线上、1.6a）

- User pool `us-west-2_XAPWZNwj1` 新增 Hosted UI domain：**`hwyuan-console`**（`https://hwyuan-console.auth.us-west-2.amazoncognito.com`，实测 login 页 302）。
- Client `43imsqu445q9202lagpnidgnu1` 更新：
  - `AllowedOAuthFlows=[code, implicit]`、`AllowedOAuthScopes=[openid, email, profile]`
  - Callback：`https://console.hwyuan.uk/login`；Logout：`https://console.hwyuan.uk/`
  - public client，**无 client secret**（符合前端 SPA 型态）。
- 登入 URL（implicit flow，前端 `lib/auth.ts` 既有实作从 URL fragment 取 `id_token`）：
  `https://hwyuan-console.auth.us-west-2.amazoncognito.com/login?client_id=43imsqu445q9202lagpnidgnu1&response_type=token&scope=openid&redirect_uri=https%3A%2F%2Fconsole.hwyuan.uk%2Flogin`

## 2. 前端修改清单（全部接真 API、去 mock、套设计语言）

### 设计系统落地（依据：`hwyuan-site/site/assets/site.css`，未修改该目录）

- **新增 `frontend/app/globals.css`**（397 行）：design tokens（`--paper #FFFFFF`／`--mist #F2F5F7`／`--rule #D6DEE4`／`--ink #15212C`／`--muted #5A6A77`／`--link #1B3FD1`／`--ok #0E7C57`；`--wrap 68rem`；`--radius 6px`；字级 16/20/28px＋clamp 主标）、元件 class（`.wrap`／`.btn`／`.btn--ghost`／`.top`／`.notice`／`.status`／`.dot`／`.rise`／`.mono`／`.login-shell`／`.login-card`／`.empty`／`.pagehead`）、`@font-face` 指向本地 `/fonts/martian-mono-*.woff2`（**不引入外部字型 CDN**）、`prefers-reduced-motion` 下不播动画。
- **新增 `frontend/public/fonts/`**：`martian-mono-400.woff2`、`martian-mono-600.woff2`、`OFL.txt`（自 hwyuan-site 复制）。
- `frontend/app/layout.tsx`：挂 `import './globals.css'`；metadata 去「（前端骨架，mock data）」。
- 全站批量色码映射：40 种旧 hex（Tailwind slate/blue/green/red/amber 系）→ 全部换成 CSS var；残留扫描 `remaining hex: {}`（零残留）。强调色仅 `--link` 蓝与 `--ok` 绿（`--ok` 只用于「执行中」状态灯）。

### 去 mock（7 处 → 0 处）

| 档案 | 原 mock | 现况 |
|---|---|---|
| `app/page.tsx`（商店） | `TEMPLATES` fallback | `GET /v1/catalog/templates`／`/v1/catalog/search`／`GET /v1/registries`；401→登入提示、错误→错误提示、空分类→空状态 |
| `app/apps/page.tsx`（我的应用） | `APPS` fallback | `GET /v1/apps`＋`GET /v1/usage/summary`；loading／api／unauthorized／error 四态＋空状态 |
| `app/apps/[id]/page.tsx`（应用详情） | `APPS.find` fallback | `GET /v1/apps/{id}`；404→找不到、401→登入提示、其他→错误提示；栏位无资料一律「—」 |
| `app/deploy/DeployWizard.tsx` | `TEMPLATES`＋`MOCK_BALANCE=128.4` | 删除；余额 `GET /v1/billing/balance` 失败显示「—（未登入或无法取得）」 |
| `app/billing/page.tsx`（用量／账单） | `BALANCE` fallback | 余额／门槛失败显示「—」＋401 登入提示；usage 需登入 |
| `components/AppShell.tsx` | `BALANCE` | `fetchBalance()` 即时值，失败显示「—」 |
| `components/StatusBadge.tsx` | `STATUS_LABELS` | 标签内嵌，状态灯造型（running=绿、failed/suspended=warn、其余=灰） |

### 设计语言套用（重写档案）

- `components/AppShell.tsx`：NAV＝商店／我的应用／部署／Compose／用量与账单／檢舉濫用；营运者加 `/admin` 入口；账号由 `localStorage['hwyuan_id_token']` JWT payload 解出（`displayNameFromClaims`）；登出 `clearAuthToken()`。
- `components/AdminShell.tsx`：深色主题（`#0f172a`）→ 全站浅色 `top`／`top__inner` 版面。
- `components/TemplateCard.tsx`：CSS var 化；保留「详情」modal 与部署导流（`/deploy?image=…&step=2`）。
- `app/login/page.tsx`：Cognito Hosted UI 按钮（implicit flow）＋开发模式手贴 token 区（保留，仅 `APP_ENV!=production` 有用）；`login-shell`／`login-card rise`／`btn`／`notice` class 化。
- `app/page.tsx`（商店）：完整重写（见上表）。

### 验证（程式码层）

- `tsc --noEmit`：**0 错误**。
- `next build`（带 Cognito build args）：**BUILD_EXIT=0**，11 条路由全数编译通过（`/`、`/admin`、`/apps`、`/apps/[id]`、`/billing`、`/compose`、`/deploy`、`/login`、`/report`、`/_not-found`）。

## 3. 后端端点 → 前端页面对照表（依 `backend/openapi.json`，56 path）

| 后端端点 | 前端页面 | 状态 |
|---|---|---|
| `GET /health` | —（运维用） | n/a |
| `GET /v1/catalog/templates`、`GET /v1/catalog/search` | `/`（商店） | ✅ 已接 |
| `POST /v1/apps`、`GET /v1/apps`、`GET/PATCH/DELETE /v1/apps/{id}` | `/deploy`（精灵）、`/apps`、`/apps/[id]` | ✅ 已接 |
| `GET /v1/apps/{id}/logs`、WS logs／terminal、`POST /v1/apps/{id}/attach` | `/apps/[id]`（日誌／終端／attach 页签） | ✅ 已接 |
| `POST /v1/apps/{id}/domains`、`GET/DELETE …/domains/{id}`、`:verify` | `/apps/[id]`（网域部分）／独立网域管理页 | ⚠️ 详情页有、独立页未建（RB3 候选） |
| `POST /v1/apps/{id}:preview`、PATCH（HPA／rebalance） | `/apps/[id]`（扩缩与资源页签） | ✅ 已接 |
| `GET /v1/usage/summary`、`GET /v1/quotas/limits`、`POST /v1/quotas/check` | `/billing`、`/apps`、`/apps/[id]` | ✅ 已接 |
| `GET /v1/billing/balance`、`POST /v1/billing/topup`、`:checkout`／`:refund`／`:webhook` | `/billing` | ✅ 余额／储值已接；checkout/refund/webhook 未建页 |
| `GET /v1/dns/zones`、`GET/POST/DELETE /v1/dns/records` | 网域管理页 | ❌ 未建（优先序第 4，RB3 候选） |
| `GET,POST /v1/registries`、`DELETE …/{id}`、`PUT/GET/DELETE …/{id}/credentials` | 商店页下拉（读）；登录表独立页 | ⚠️ 部分（凭据管理未建） |
| `GET,POST /v1/builds`、`GET …/{job_id}`、`:cancel` | — | ❌ 未建（RB3 候选） |
| `POST /v1/abuse/reports`、`/v1/abuse/check-image`、`GET /v1/abuse/high-risk-images` | `/report`（檢舉濫用） | ✅ 已接（既有页） |
| `GET /v1/admin/nodes`、`:cordon/:drain/:uncordon`、`POST /v1/admin/rebalance`、`GET /v1/admin/audit-logs`、`GET /v1/admin/events/stream`、`GET,PATCH /v1/admin/autoscaling/groups/{asg}` | `/admin` | ✅ 已接（既有页，本轮改浅色版面） |
| `GET,POST /v1/stacks`、`GET/DELETE …/{id}`、`compose.yaml`、`:diff`／`:update`、`/v1/stacks:convert*`、`:validate` | `/compose`、`/deploy` | ✅ 已接（既有页） |
| `GET /v1/subdomains/check/{label}` | `/deploy` 步骤 2 | ✅ 已接 |
| `POST /v1/tenants`、`GET/DELETE /v1/tenants/me`、`GET /v1/tenants/{username}` | 设定页 | ❌ 未建（优先序外，RB3 候选） |
| `POST /v1/account/verification/phone/start`／`:verify` | — | ❌ 未建 |
| `GET /v1/export` | `/billing` 汇出（前端组 CSV 替代） | ⚠️ 未直接接 |
| `POST /v1/abuse/alerts/check` | — | ❌ 未建（运维用） |

## 4. 部署與驗證（✅ 已完成，2026-12-17 01:20）

- **映像已建置完成（01:11）**：`hwyuan-portal-frontend:rb2-20261217`＝`sha256:facd3f8e47669bb294561d1903861ac533218dda9606a0260d93b5badce1752b`（amd64，本地）。已驗證映像內 login chunk 含 `hwyuan-console.auth.us-west-2.amazoncognito.com`（Cognito build args 有烘进去）。
- **部署完成（01:19–01:20，详见 §6）**：憑證恢復後 ECR push 成功（`:rb2-20261217`＋`:latest` 同 digest）、`set image`＋rollout 完成、線上驗證通過。
- 线上现况（01:15 实测，部署前）：`/`→200（旧映像）、`/v1/apps`→401 `{"detail":"缺少bearer token"}`（后端正常、无 token 的预期行为）、`/login`→200、`/apps`→200。01:05 曾短暂 502/504，01:15 已自行恢复（疑与并行 rg1 backend 部署有关，非本工作包所致）。
- curl 端到端验证：**通過**（結果见 §6）。

## 5. 已知限制／瓶頸（2026-12-17 01:10 實測）

### 部署受阻：AWS Academy Lab 憑證已到期撤銷

1. **Lab session 憑證 01:00:21 過期**（`~/.local/state/awsacademy/creds.json` fetched_at 00:00、expiration 01:00:21）。`awslab-sync` 重跑後仍是同一組已過期憑證；無自動刷新程序在跑。
2. **SSM tunnel 無法重建**：`lab/ssm-k8s-tunnel.sh restart` → `ssm:StartSession` 被 `voc-cancel-cred` policy **explicit deny** → kubectl（127.0.0.1:16443）不通 → **無法 patch deployment／rollout／看 pod 狀態**。
3. **ECR push 失敗（403 Forbidden）**：`ecr:GetAuthorizationToken` 同样被 explicit deny；既有的 docker login token 也已被撤銷失效（實測 push `lab-amd64-v7` 回 403）→ **映像無法推送上 ECR**。
4. **線上升級為 502/504**（01:05 實測 `https://console.hwyuan.uk/` 與 `/v1/apps` 皆 504）：ALB 後端 target 不健康；因 kubectl 不通無法診斷（疑似並行的 backend rg1 部署或節點問題，非本工作包改動所致——本工作包尚未動線上的任何东西）。

### 已完成、只差部署的部分

- 前端程式碼全部改完：`tsc --noEmit` 0 錯誤、`next build` BUILD_EXIT=0（11 路由）。
- 新映像建置中（build3，含 Cognito build args＋全部去 mock＋新設計），完成後本地即有 `hwyuan-portal-frontend:rb2-20261217`（amd64）。

### 恢復步驟（憑證修復後照做）

1. 使用者在 AWS Academy portal 重新啟動 Lab session → 跑 `awslab-sync` 更新憑證。
2. `cd /home/ubuntu/hwyuan/lab && ./ssm-k8s-tunnel.sh start` → `kubectl -n hwyuan-portal get pods` 確認通。
3. `aws ecr get-login-password` 重新 docker login → `docker push ...:rb2-20261217`（＋`:latest`）。
4. `kubectl -n hwyuan-portal set image deploy/<frontend-deploy> <container>=175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:rb2-20261217` → `rollout status`。
5. 驗證：`curl https://console.hwyuan.uk/v1/apps` 應回 401 `{"detail":"缺少bearer token"}`（無 token 時的預期行為，代表已連到真後端）；瀏覽器走 `/login` → Cognito Hosted UI → 回調後 `/v1/apps` 帶 Bearer 應回真資料。
6. 顺带诊断 502/504（先確認 backend pod 狀態；若與 rg1 部署有關需 coordination）。

### 其他限制

1. `api.hwyuan.uk` 無 DNS → 前端必須走同源（`NEXT_PUBLIC_API_BASE=''`＋next.config rewrites）。
2. 后端无每日费用明细／交易纪录／低额门槛 PATCH 端点 → `/billing` 该区块维持「尚未支援」说明（非 mock）。
3. 网域管理／registries 凭据管理／builds／tenants 设定独立页未建（优先序第 4 以后，建议列 RB3）。
4. `/compose`、`/report`、`/admin` 三页已完成色码映射（新 palette）＋build 通过，但尚未逐页 class 化（结构沿用旧版）；视觉与其余页面一致性略差，列为 RB3 收尾项。

## 6. 部署結果（2026-12-17 01:20，RJ）

憑證恢復（`aws sts get-caller-identity` OK、kubectl 通、5 nodes Ready）後依 §5 恢復步驟執行，全部完成：

1. **ECR push**：`aws ecr get-login-password` 重新登入成功 → push `hwyuan-portal-frontend:rb2-20261217`＋`:latest`，两者 digest 均為 `sha256:facd3f8e4766…badce1752b`（與本地映像一致）。
2. **Deployment 更新**：`kubectl -n hwyuan-portal set image deployment/frontend frontend=…:rb2-20261217` → `rollout status` 成功（新 pod `frontend-d44fcff89-bgth9`，containerStatuses imageID 確認＝`sha256:facd3f8e4766…`）。僅改 frontend deployment，未動其他資源。
3. **線上驗證（01:20 實測）**：
   - `https://console.hwyuan.uk/` → 200（新版 HTML，zh-Hant、新 chunk）。
   - `/login` → 200，页面含 Cognito Hosted UI 网域 `hwyuan-console.auth.us-west-2.amazoncognito.com`（implicit flow 導流已烘入）；`/login`、`/apps` 页面 HTML 皆不再出現「缺少 bearer token」字樣（grep 計數 0）→ 無 token 時前端導向 `/login`（client-side），不再直接顯示 401。
   - `/v1/apps` 無 token → 401 `{"detail":"缺少bearer token"}`（后端预期行为，代表已連到真後端）。
   - **真實 token 驗證**：依 RD 做法（`lab/cognito-test/srp_auth.py`：admin-set 隨機密碼 → pycognito SRP → 租戶池 `us-west-2_XAPWZNwj1`／client `43imsqu…` 取 id_token）→ 帶 `Authorization: Bearer` 打 `/v1/apps` **不再回 401**，改回 404 `{"detail":"租戶尚未建立"}`（該測試用戶尚未建租戶，屬資料面；JWT 驗章與認證已通過）。token 未輸出、用後即刪。
4. **502/504 診斷（§5 第 6 點）**：已自行消失；backend pod（rg1 版）Running，无需 further action。

**結論：RB2 前端已上線，401「缺少 bearer token」問題解除（無 token → 導向 Cognito 登入；有 token → 通過認證）。**

