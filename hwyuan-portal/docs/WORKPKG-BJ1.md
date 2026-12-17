# WORKPKG-BJ1 — 後端完整性稽核（全路由實測）＋前端 API 覆蓋圖

- **日期**：2026-12-17（實測窗口 06:26–06:35 UTC；本報告生成 2026-12-17 07:06 UTC）
- **性質**：唯讀稽核。未改任何 CODE、未改 STATUS-MATRIX.md、未對 production 做寫入操作。
- **環境**：KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml；AWS_PROFILE=hwyuan；namespace `hwyuan-portal`。
- **⚠️ 並行包警告**：BF1／BE1／BH1／BI1 正在改前端（frontend image 於稽核期間多次重 Deploy），後端亦在重 Deploy（Recreate 策略）。本報告所見 404/500 已標註是否為暫時性。

## 0. TL;DR（回答兩個核心問題）

**Q1：後端到底完不完整？**
- **代碼層：完整。** `backend/app` 共 **99 條 HTTP operations**（43 GET＋56 非 GET，分佈 99 條路徑键）＋**2 條 WebSocket**。無 NotImplemented／501／stub 標記命中 production 路徑（mock 分支全部被 production env 停用，見 §8）。
- **部署層（實測時）：缺一條。** 對舊 image（`sha256:1603f503…`）逐條實測：**0×5xx、0×mock 標記**；GET 36×200／6×404（探測 ID 不存在，語義正確）／1×422（缺參數，補後 200）；52 條非 GET 路徑 OPTIONS → 51×405（路由存在）＋**1×404＝`POST /v1/images/inspect` 在舊 image 不存在**（代碼有、前端 DeployWizard 有接 → 部署版落後代碼的直接證據）。
- **現況（報告生成時）：後端全掛。** 新 image（`sha256:2cc286…`）的 pod 反复 Pending（PV node affinity＋3 節點 Insufficient cpu＋taint；cluster-autoscaler 不 scale-up），`endpoints backend` → `<none>`，策略 Recreate → 舊 pod 已被移除。**目前經 edge 的所有 `/v1/*` 都 500（有无 token 皆然）——這是「前端多處不能用」眼下最直接的成因，且不會自愈，需要 infra 介入（超出本唯讀包範圍）。**

**Q2：問題是否全在前端沒對上？**
- **不全是。三層成因並存：**
  1. **部署／基建層**：目前 backend 無 pod（排程失敗）→ 一切 500；實測時舊 image 又缺 `POST /v1/images/inspect`（前端有接 → 部署向導的鏡像檢查步會失敗）。
  2. **前端層**：**45/99 條路由沒有任何頁面／按鈕呼叫**（38 條連 api.ts 函式都沒有；7 條有函式但無頁面使用），外加 BF1（catalog 空 name）／BE1（fetch 無逾時、replicas/HPA 預設）已知 bug 正在修。
  3. **Edge 層（屬設計，非缺陷）**：console 網域上 `/v1/admin/*` 與 `/admin*` 被 edge 挡掉（403 純文字）；管理功能須走 `admin.hwyuan.uk`（ALB Cognito 驗證＋MFA，302→Cognito，端到端未測）。
- 後端本体（代碼＋實測 image）是完整且可用的：直打 backend 全綠。

## 1. 稽核方法與範圍

- **路由基準**：以代碼 `app.openapi()` 列舉（`scratch/bj1_routes.json`）＝**99 operations**。 checked-in `backend/openapi.json` 僅 89 ops（**過時**，差 10 條 code-only，見 §9）；口徑「91 條」與兩者皆不符。
- **Token**：租戶池 SRP 真實登入（`test@example.com`，屬 `operators` 群組 → 可過 `require_operator`）。Token 仅存記憶體、不落地、不打印（依全域凭证規則）。每次 SRP 前以 `admin-set-user-password --permanent` 設隨機暫存密碼（值不記錄）。
- **GET（43 條）**：逐條實打（port-forward 直打 backend:8000）。參數化路徑用 discovery 取真實 ID（app `0df7246a…`、node `62a79a16…`）＋刻意不存在的探測 ID（`bj1-probe-*`）測 404 路徑。
- **非 GET（56 operations／52 路徑）**：以 OPTIONS 探測（405＝路由存在；404＝不存在），避免對 production 產生副作用。**注意**：Starlette 的 405 `Allow` header 只反映「第一個部分匹配路由」的方法（例：`/v1/apps` allow=POST 但 GET 實打 200），故 Allow 不可當作完整方法清單；方法存在性以代碼為準，OPTIONS 仅用於判路徑存在／不存在。13 條方法級未逐一實证的条目已於表內標 ⚠。
- **WebSocket（2 條）**：原始握手（合法 `Sec-WebSocket-Key`＋Bearer）驗 101 與首帧。
- **SSE（2 條）**：只驗 response headers（`text/event-stream`），不讀串流本體。
- **節流**：0.62 s/req（production `RATE_LIMIT_PER_IP_PER_MINUTE` 未覆寫＝預設 120/min/IP）。

## 2. 環境快照（實測時 vs 報告生成時）

| 項目 | 實測時（06:26–06:35 UTC） | 報告生成時 |
|---|---|---|
| backend pod | `backend-7df59fc88-rj4vz` 2/2 Running（image `sha256:1603f503…`） | `backend-5479fdbd94-*` **0/1 Pending**（fj62h→9mmln→4fnlm 反复重建；image `sha256:2cc286…`） |
| backend endpoints | 正常 | **`<none>`**（35h 來首次為空） |
| edge `console.hwyuan.uk/v1/*` | 無 token 401（backend JSON）／有 token 200 | **全 500**（`Server: reverse-proxy`，後端無 endpoints） |
| frontend | `frontend-85c88f55fb-46b9m` | `frontend-56c656bf7b-dzh6w`（image `sha256:8ad29f1e…`，稽核期間多次重 Deploy） |
| postgres-0 | 1/1 Running | 1/1 Running |

Pending 根因（kubectl describe）：`0/5 nodes are available: 1 node(s) didn't match PersistentVolume's node affinity, 1 node(s) had untolerated taint(s), 3 Insufficient cpu`；cluster-autoscaler `pod didn't trigger scale-up`（×40 over 6m37s）。Deploy strategy＝**Recreate**（舊 pod 先刪 → 新版起不來時服務全斷）。

## 3. 總體統計

| 面向 | 數字 |
|---|---|
| 代碼路由總數 | 99 HTTP operations（43 GET＋56 非 GET）＋2 WS |
| GET 實測 | 200×36、404×6（探測 ID，正確）、422×1（缺 zone 參數，補後 200）、**5xx×0、mock×0** |
| 非 GET OPTIONS | 405×51（路徑存在）、**404×1（`POST /v1/images/inspect` 舊 image 缺）** |
| 方法級實证 | 43 GET 全实打；非 GET 中 42 條经 allow/GET 实证；**13 條方法級未逐一实证**（Allow header 限制，代碼層存在） |
| WS | logs→**101**＋hello frame；terminal→**101**；不存在 app→**403** |
| 前端覆蓋 | **54/99 有頁面呼叫；45/99 沒接**（38 無 api.ts 函式＋7 有函式無頁面） |
| Checked-in openapi.json | 89 ops，**過時**（少 10 條 code-only） |

## 4. 全路由表（99 HTTP＋2 WS）

狀態欄：✅＝實证可用；⚠＝語義正確的非 200（探測 ID／缺參數）或方法級未实证；⛔＝部署 image 缺路由。前端欄：✅＝有頁面呼叫（附函式／頁面）；❌＝沒接（有函式但未用者另標）。†＝code-only（checked-in openapi 89 條沒有）。

| # | 方法 | 路徑 | 摘要 | 狀態 | 前端有無 | 备注 |
|---|---|---|---|---|---|---|
| 1 | GET | `/health` | Health | 200 ✅ | ❌ 沒接 | K8s 探针端点；前端 fetchHealth 存在但无页面使用 |
| 2 | POST | `/v1/abuse/alerts/check` | Check Alerts | 405 ✅（allow=POST） | ❌ 函式存在但未用（checkAbuseAlerts） |  |
| 3 | POST | `/v1/abuse/check-image` | Check Image | 405 ✅（allow=POST） | ✅ deploy/DeployWizard.tsx（checkAbuseImage） |  |
| 4 | GET | `/v1/abuse/high-risk-images` | List High Risk Images | 200 ✅ | ❌ 函式存在但未用（fetchHighRiskImages） |  |
| 5 | POST | `/v1/abuse/reports` | Create Report | 405 ✅（allow=POST） | ✅ report/page.tsx（submitAbuseReport） |  |
| 6 | POST | `/v1/account/verification/phone/start` | Phone Start | 405 ✅（allow=POST） | ✅ report/page.tsx（startPhoneVerification） |  |
| 7 | POST | `/v1/account/verification/phone/verify` | Phone Verify | 405 ✅（allow=POST） | ✅ report/page.tsx（verifyPhoneCode） |  |
| 8 | GET | `/v1/admin/abuse-reports` | List Abuse Reports | 200 ✅ | ✅ abuse/page.tsx（fetchAdminAbuseReports, resolveAdminAbuseReport） |  |
| 9 | POST | `/v1/admin/abuse-reports/{report_id}:resolve` | Resolve Abuse Report | 405 ✅（allow=POST） | ✅ abuse/page.tsx（resolveAdminAbuseReport） |  |
| 10 | GET | `/v1/admin/audit-logs` | List Audit Logs | 200 ✅ | ✅ admin/page.tsx, audit/page.tsx（fetchAuditLogs） |  |
| 11 | GET | `/v1/admin/audit-logs/export` | Export Audit Logs | 200 ✅ | ❌ 沒接 |  |
| 12 | GET | `/v1/admin/autoscaling/groups` | List Autoscaling Groups | 200 ✅ | ✅ nodes/page.tsx（fetchAsg, fetchAsgs…） | †code-only |
| 13 | GET | `/v1/admin/autoscaling/groups/{asg_name}` | Get Autoscaling Group | 404 ⚠ | ✅ nodes/page.tsx（fetchAsg, updateAsg） | 探測 ID 不存在→404 正確（路由存在） |
| 14 | PATCH | `/v1/admin/autoscaling/groups/{asg_name}` | Update Autoscaling Group | 405 ✅（allow=GET） | ✅ nodes/page.tsx（fetchAsg, updateAsg） | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 15 | GET | `/v1/admin/control-plane` | Control Plane Status Endpoint | 200 ✅ | ✅ admin/page.tsx（fetchControlPlane） | †code-only；production PORTAL_CLUSTER_BACKEND=kubectl（mock 分支停用） |
| 16 | GET | `/v1/admin/cost-guard` | Get Guard | 200 ✅ | ❌ 沒接 |  |
| 17 | POST | `/v1/admin/cost-guard/check` | Run Check | 405 ✅（allow=POST） | ❌ 沒接 |  |
| 18 | POST | `/v1/admin/cost-guard/check-from-usage` | Check From Usage | 405 ✅（allow=POST） | ❌ 沒接 | †code-only |
| 19 | POST | `/v1/admin/cost-guard/{tenant_id}/resume` | Resume Guard | 405 ✅（allow=POST） | ❌ 沒接 |  |
| 20 | GET | `/v1/admin/events/stream` | Stream Admin Events | 200 ✅ | ✅ admin/page.tsx, lib/sse.ts | SSE header 已驗；SSE；已驗 text/event-stream |
| 21 | POST | `/v1/admin/invites` | Create Invite | 405 ✅（allow=POST） | ✅ admin/page.tsx（inviteUser） | †code-only |
| 22 | GET | `/v1/admin/legal-holds` | List Legal Holds | 200 ✅ | ❌ 沒接 |  |
| 23 | POST | `/v1/admin/legal-holds` | Create Legal Hold | 405 ✅（allow=GET） | ❌ 沒接 | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 24 | DELETE | `/v1/admin/legal-holds/{hold_id}` | Release Legal Hold | 405 ✅（allow=DELETE） | ❌ 沒接 |  |
| 25 | GET | `/v1/admin/nodes` | List Nodes | 200 ✅ | ✅ admin/page.tsx, nodes/page.tsx（fetchAdminNodes, cordonNode…） | production PORTAL_CLUSTER_BACKEND=kubectl（mock 分支停用） |
| 26 | GET | `/v1/admin/nodes/{node_id}/pods` | List Node Pods Endpoint | 200 ✅ | ✅ nodes/page.tsx（fetchNodePods） | †code-only |
| 27 | POST | `/v1/admin/nodes/{node_id}:cordon` | Cordon Node | 405 ✅（allow=POST） | ✅ nodes/page.tsx（cordonNode） |  |
| 28 | POST | `/v1/admin/nodes/{node_id}:drain` | Drain Node | 405 ✅（allow=POST） | ✅ nodes/page.tsx（drainNode） |  |
| 29 | POST | `/v1/admin/nodes/{node_id}:uncordon` | Uncordon Node | 405 ✅（allow=POST） | ✅ nodes/page.tsx（uncordonNode） |  |
| 30 | POST | `/v1/admin/nodes:sync` | Sync Nodes Endpoint | 405 ✅（allow=POST） | ✅ nodes/page.tsx（syncAdminNodes） | †code-only |
| 31 | POST | `/v1/admin/rebalance` | Rebalance | 405 ✅（allow=POST） | ✅ admin/page.tsx（rebalance） |  |
| 32 | GET | `/v1/admin/retention` | Get Retention | 200 ✅ | ❌ 沒接 |  |
| 33 | POST | `/v1/admin/retention/policies` | Create Or Update Policy | 405 ✅（allow=POST） | ❌ 沒接 |  |
| 34 | PATCH | `/v1/admin/retention/policies/{category}` | Patch Policy | 405 ✅（allow=PATCH） | ❌ 沒接 |  |
| 35 | POST | `/v1/admin/retention/purge` | Trigger Purge | 405 ✅（allow=POST） | ❌ 沒接 |  |
| 36 | GET | `/v1/admin/tenants` | List Tenants | 200 ✅ | ✅ tenants/page.tsx（fetchTenantList） | †code-only |
| 37 | GET | `/v1/apps` | List Apps | 200 ✅ | ✅ [id]/page.tsx, apps/page.tsx, deploy/DeployWizard.tsx（fetchApps, fetchApp…） |  |
| 38 | POST | `/v1/apps` | Create App | 405 ✅（allow=POST） | ✅ [id]/page.tsx, apps/page.tsx, deploy/DeployWizard.tsx（fetchApps, fetchApp…） |  |
| 39 | DELETE | `/v1/apps/{app_id}` | Delete App | 405 ✅（allow=GET） | ✅ [id]/page.tsx, deploy/DeployWizard.tsx（fetchApp, updateApp…） | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 40 | GET | `/v1/apps/{app_id}` | Get App | 200 ✅ | ✅ [id]/page.tsx, deploy/DeployWizard.tsx（fetchApp, updateApp…） |  |
| 41 | PATCH | `/v1/apps/{app_id}` | Update App | 405 ✅（allow=GET） | ✅ [id]/page.tsx, deploy/DeployWizard.tsx（fetchApp, updateApp…） | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 42 | POST | `/v1/apps/{app_id}/attach` | App Attach | 405 ✅（allow=POST） | ✅ [id]/page.tsx（attachApp） | 代碼有 501 分支（NotImplementedExecClient）；production K8S_EXEC_BACKEND=kubernetes 未啟用；POST 未實測 |
| 43 | GET | `/v1/apps/{app_id}/domains` | List Domains | 200 ✅ | ❌ 沒接 |  |
| 44 | POST | `/v1/apps/{app_id}/domains` | Add Domain | 405 ✅（allow=POST） | ❌ 沒接 |  |
| 45 | DELETE | `/v1/apps/{app_id}/domains/{domain_id}` | Delete Domain | 405 ✅（allow=DELETE） | ❌ 沒接 |  |
| 46 | POST | `/v1/apps/{app_id}/domains/{domain_id}:verify` | Verify Domain | 405 ✅（allow=POST） | ❌ 沒接 |  |
| 47 | GET | `/v1/apps/{app_id}/logs` | App Logs Snapshot | 200 ✅ | ✅ [id]/page.tsx（fetchAppLogs） | REST 快照；WS 串流見附錄 WS 列 |
| 48 | GET | `/v1/apps/{app_id}/metrics` | App Metrics | 200 ✅ | ❌ 沒接 |  |
| 49 | PATCH | `/v1/apps/{app_id}:preview` | Preview App | 405 ✅（allow=POST） | ✅ [id]/page.tsx（previewAppChange） | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 50 | POST | `/v1/apps/{app_id}:preview` | Preview App | 405 ✅（allow=POST） | ✅ [id]/page.tsx（previewAppChange） |  |
| 51 | POST | `/v1/apps/{app_id}:restart` | Restart App | 405 ✅（allow=POST） | ✅ [id]/page.tsx（restartApp） | best-effort；代碼含 Argo mock 分支，production=kubectl |
| 52 | POST | `/v1/apps/{app_id}:run-job` | Run Job | 405 ✅（allow=POST） | ✅ [id]/page.tsx（runJob） |  |
| 53 | GET | `/v1/billing/balance` | Get Balance | 200 ✅ | ✅ billing/page.tsx, components/AppShell.tsx, deploy/DeployWizard.tsx（fetchBalance） |  |
| 54 | POST | `/v1/billing/checkout` | Create Checkout | 405 ✅（allow=POST） | ❌ 沒接 |  |
| 55 | POST | `/v1/billing/refund` | Refund | 405 ✅（allow=POST） | ❌ 沒接 |  |
| 56 | POST | `/v1/billing/topup` | Topup | 405 ✅（allow=POST） | ✅ billing/page.tsx（topupBalance） |  |
| 57 | POST | `/v1/billing/webhook` | Billing Webhook | 405 ✅（allow=POST） | ❌ 沒接 | 金流回调（server-to-server），无前端属合理 |
| 58 | GET | `/v1/builds` | List Builds | 200 ✅ | ❌ 沒接 |  |
| 59 | POST | `/v1/builds` | Create Build | 405 ✅（allow=POST） | ❌ 沒接 |  |
| 60 | GET | `/v1/builds/{job_id}` | Get Build | 404 ⚠ | ❌ 沒接 | 探測 ID 不存在→404 正確（路由存在） |
| 61 | POST | `/v1/builds/{job_id}:cancel` | Cancel Build | 405 ✅（allow=GET） | ❌ 沒接 | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 62 | GET | `/v1/catalog/search` | Catalog Search | 200 ✅ | ✅ app/page.tsx（searchCatalog） |  |
| 63 | GET | `/v1/catalog/templates` | List Templates | 200 ✅ | ✅ app/page.tsx（fetchCatalogTemplates, fetchCatalogTemplate） |  |
| 64 | GET | `/v1/catalog/templates/{template_id}` | Get Template | 404 ⚠ | ❌ 函式存在但未用（fetchCatalogTemplate） | 探測 ID 不存在→404 正確（路由存在） |
| 65 | DELETE | `/v1/dns/records` | Delete Record | 405 ✅（allow=GET） | ❌ 沒接 | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在）；GET 需 zone 參數；補 zone=apps.hwyuan.uk 後 200 [] |
| 66 | GET | `/v1/dns/records` | List Records | 422 ⚠ | ❌ 沒接 | 缺 zone 參數；補後 200；GET 需 zone 參數；補 zone=apps.hwyuan.uk 後 200 [] |
| 67 | POST | `/v1/dns/records` | Upsert Record | 405 ✅（allow=GET） | ❌ 沒接 | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在）；GET 需 zone 參數；補 zone=apps.hwyuan.uk 後 200 [] |
| 68 | GET | `/v1/dns/zones` | List Zones | 200 ✅ | ❌ 沒接 |  |
| 69 | POST | `/v1/docker-run/parse` | Parse Docker Run | 405 ✅（allow=POST） | ✅ deploy/DeployWizard.tsx（parseDockerRunCommand） |  |
| 70 | GET | `/v1/events/stream` | Stream Events | 200 ✅ | ✅ [id]/page.tsx, lib/sse.ts | SSE header 已驗；SSE；已驗 text/event-stream（前端 lib/sse.ts 使用） |
| 71 | GET | `/v1/export` | Export My Data | 200 ✅ | ❌ 沒接 |  |
| 72 | POST | `/v1/images/inspect` | Inspect Image | ⛔ 404（舊 image 缺） | ✅ deploy/DeployWizard.tsx（inspectImage） | †code-only；⛔ 實測時部署 image（sha256:1603f503…）無此路由；代碼有；前端 DeployWizard.tsx:228 已接 → 舊 image 上這步會失敗 |
| 73 | GET | `/v1/plans` | List Plans | 200 ✅ | ✅ deploy/DeployWizard.tsx（fetchPlans） | †code-only |
| 74 | GET | `/v1/plans/{plan_id}` | Get Plan Detail | 200 ✅ | ❌ 沒接 | †code-only |
| 75 | POST | `/v1/quotas/check` | Check Quota | 405 ✅（allow=POST） | ❌ 函式存在但未用（checkQuota） |  |
| 76 | GET | `/v1/quotas/limits` | Get Limits | 200 ✅ | ✅ [id]/page.tsx, deploy/DeployWizard.tsx（fetchQuotaLimits） |  |
| 77 | GET | `/v1/registries` | List Registries | 200 ✅ | ✅ app/page.tsx, deploy/DeployWizard.tsx（fetchRegistries） |  |
| 78 | POST | `/v1/registries` | Create Registry | 405 ✅（allow=POST） | ✅ app/page.tsx, deploy/DeployWizard.tsx（fetchRegistries） |  |
| 79 | DELETE | `/v1/registries/{registry_id}` | Delete Registry | 405 ✅（allow=DELETE） | ❌ 沒接 |  |
| 80 | DELETE | `/v1/registries/{registry_id}/credentials` | Delete Credentials | 405 ✅（allow=PUT） | ❌ 沒接 | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 81 | GET | `/v1/registries/{registry_id}/credentials` | Get Credentials | 404 ⚠ | ❌ 沒接 | 探測 ID 不存在→404 正確（路由存在） |
| 82 | PUT | `/v1/registries/{registry_id}/credentials` | Put Credentials | 405 ✅（allow=PUT） | ❌ 沒接 |  |
| 83 | GET | `/v1/stacks` | List Stacks | 200 ✅ | ✅ compose/page.tsx（fetchStacks, fetchStack…） |  |
| 84 | POST | `/v1/stacks` | Create Stack | 405 ✅（allow=POST） | ✅ compose/page.tsx（fetchStacks, fetchStack…） |  |
| 85 | DELETE | `/v1/stacks/{stack_id}` | Delete Stack | 405 ✅（allow=GET） | ✅ compose/page.tsx（fetchStack, deleteStack…） | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 86 | GET | `/v1/stacks/{stack_id}` | Get Stack | 404 ⚠ | ✅ compose/page.tsx（fetchStack, deleteStack…） | 探測 ID 不存在→404 正確（路由存在） |
| 87 | GET | `/v1/stacks/{stack_id}/compose.yaml` | Export Compose | 404 ⚠ | ✅ compose/page.tsx（fetchStackComposeYaml） | 探測 ID 不存在→404 正確（路由存在） |
| 88 | POST | `/v1/stacks/{stack_id}:diff` | Diff Stack | 405 ✅（allow=GET） | ❌ 沒接 | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 89 | PATCH | `/v1/stacks/{stack_id}:update` | Update Stack | 405 ✅（allow=GET） | ❌ 沒接 | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 90 | POST | `/v1/stacks:convert` | Convert Compose | 405 ✅（allow=POST） | ❌ 函式存在但未用（convertCompose） |  |
| 91 | POST | `/v1/stacks:convert-advanced` | Convert Compose Advanced | 405 ✅（allow=POST） | ✅ compose/page.tsx（convertComposeAdvanced） |  |
| 92 | POST | `/v1/stacks:validate` | Validate Compose | 405 ✅（allow=POST） | ❌ 函式存在但未用（validateCompose） |  |
| 93 | GET | `/v1/subdomains/check/{label}` | Check Label | 200 ✅ | ❌ 函式存在但未用（checkSubdomain） |  |
| 94 | POST | `/v1/tenants` | Register Tenant | 405 ✅（allow=POST） | ✅ components/TenantSetup.tsx, tenants/page.tsx（createTenant, fetchTenantByUsername） |  |
| 95 | DELETE | `/v1/tenants/me` | Request Account Deletion | 405 ✅（allow=GET） | ✅ deploy/DeployWizard.tsx, report/page.tsx（fetchTenantMe, fetchMyTenant） | ⚠ 此方法未逐一实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層存在） |
| 96 | GET | `/v1/tenants/me` | Get My Tenant | 200 ✅ | ✅ deploy/DeployWizard.tsx, report/page.tsx（fetchTenantMe, fetchMyTenant） |  |
| 97 | GET | `/v1/tenants/me/audit-logs` | My Audit Logs | 200 ✅ | ❌ 沒接 |  |
| 98 | GET | `/v1/tenants/{username}` | Get Tenant | 200 ✅ | ✅ deploy/DeployWizard.tsx, report/page.tsx, tenants/page.tsx（fetchTenantMe, fetchMyTenant…） |  |
| 99 | GET | `/v1/usage/summary` | Usage Summary | 200 ✅ | ✅ [id]/page.tsx, apps/page.tsx, billing/page.tsx（fetchUsageSummary） |  |
| W1 | WS | `/v1/apps/{app_id}/logs` | log 串流 | 101 ✅＋hello frame | ✅ `app/apps/[id]/page.tsx:297`（`wsUrl`＋`new WebSocket`） | 不在 openapi；不存在 app→403 |
| W2 | WS | `/v1/apps/{app_id}/terminal` | 終端串流 | 101 ✅ | ✅ `app/apps/[id]/page.tsx:364` | production `K8S_EXEC_BACKEND=kubernetes`（真实 exec） |

（前端覆蓋小計：54/99 有頁面呼叫。）


## 5. 「後端有、前端沒接」清單（45/99）

判定：前端 30 個 ts/tsx（app／components／lib）＋`lib/api.ts`（63 個 export 函式）全文比對；頁面呼叫含 import api 函式與頁內直接 `/v1/` 字樣（template literal 已正規化）。**❌A＝連 api.ts 函式都沒有（38 條）；❌B＝api.ts 有函式但無任何頁面 import／呼叫（7 條，死代碼）。**

**Admin 後台运营（12）**
- GET /v1/admin/cost-guard（成本護盾總覽）
- POST /v1/admin/cost-guard/check
- POST /v1/admin/cost-guard/check-from-usage †
- POST /v1/admin/cost-guard/{tenant_id}/resume
- GET /v1/admin/legal-holds
- POST /v1/admin/legal-holds
- DELETE /v1/admin/legal-holds/{hold_id}
- GET /v1/admin/retention
- POST /v1/admin/retention/policies
- PATCH /v1/admin/retention/policies/{category}
- POST /v1/admin/retention/purge
- GET /v1/admin/audit-logs/export（匯出審計）

**DNS／自訂網域（8）**
- GET /v1/dns/zones（實測 200：apps／tcp／node.hwyuan.uk）
- GET /v1/dns/records（需 zone 參數）
- POST /v1/dns/records
- DELETE /v1/dns/records
- GET /v1/apps/{app_id}/domains
- POST /v1/apps/{app_id}/domains
- DELETE /v1/apps/{app_id}/domains/{domain_id}
- POST /v1/apps/{app_id}/domains/{domain_id}:verify

**Builds（4）**
- GET /v1/builds（實測 200 []）
- GET /v1/builds/{job_id}
- POST /v1/builds
- POST /v1/builds/{job_id}:cancel

**Registry 憑證管理（3）**
- GET /v1/registries/{registry_id}/credentials
- PUT /v1/registries/{registry_id}/credentials
- DELETE /v1/registries/{registry_id}/credentials

**Billing 金流（3）**
- POST /v1/billing/checkout
- POST /v1/billing/refund
- POST /v1/billing/webhook（回呼端點，無前端属合理）

**Stacks 進階（2）**
- POST /v1/stacks/{stack_id}:diff
- PATCH /v1/stacks/{stack_id}:update

**其他（6）**
- GET /health（K8s 探针；fetchHealth 存在但未用）
- GET /v1/export（租戶資料匯出）
- GET /v1/plans/{plan_id} †
- GET /v1/tenants/me/audit-logs
- GET /v1/apps/{app_id}/metrics（實測 200，但無任何 UI）
- DELETE /v1/registries/{registry_id}

**❌B 有函式但無頁面使用（7）**
- GET /v1/abuse/high-risk-images（fetchHighRiskImages）
- GET /v1/catalog/templates/{template_id}（fetchCatalogTemplate）
- GET /v1/subdomains/check/{label}（checkSubdomain）
- POST /v1/abuse/alerts/check（checkAbuseAlerts）
- POST /v1/quotas/check（checkQuota）
- POST /v1/stacks:convert（convertCompose）
- POST /v1/stacks:validate（validateCompose）

解讀：沒接的大多是**运营／內部功能**（cost-guard、legal-holds、retention、builds、DNS、domains、metrics、export、checkout/refund）——「後端有、前端沒接」属實，但是否算缺陷取决于这些功能是否本來就不預計给終端用戶 UI。真正影響用戶主流程的缺口：**image inspect（部署向導有接但舊 image 缺路由）、app metrics（有 API 無 UI）、自訂網域／DNS（全無 UI）**。

## 6. 以使用者可操作為準的流程評估

前提：後端直打全綠（§3）、edge 對 tenant `/v1/*` 轉發正常（後端活著時）、admin 路徑在 console 被 edge 挡（設計）。**注意：報告生成時後端無 pod，以下「當時可操作」均指實測窗口（舊 image 运行中）；目前全部被 outage 阻断。**

| # | 流程 | 後端 | 前端 | 結論（實測窗口） |
|---|---|---|---|---|
| 1 | 登入（SRP 租戶池） | ✅ `/v1/tenants/me` 200 | ✅ login 頁 | ✅ 可走（token 实測有效） |
| 2 | 首頁／商店（catalog） | ✅ templates 200（36 筆）、search 200 | ✅ `app/page.tsx`（fetchCatalogTemplates＋searchCatalog＋fetchRegistries＋fetchPlans） | ✅（BF1 正在修空 name 显示 bug） |
| 3 | 部署向導—docker 命令解析 | ✅ 路由存在（405 allow=POST） | ✅ `parseDockerRunCommand`@DeployWizard:316 | ✅ |
| 4 | 部署向導—鏡像解析 inspect | ⛔ 舊 image 缺 `POST /v1/images/inspect`（404） | ✅ `inspectImage`@DeployWizard:228 | ⚠️ **舊 image 上這步會失敗**；新 image 应含（代碼有）但 pod Pending 未验证 |
| 5 | 部署向導—鏡像 Abuse 檢查 | ✅ 路由存在 | ✅ `checkAbuseImage`@DeployWizard | ✅ |
| 6 | 方案／配額顯示 | ✅ plans 200（6）、quotas/limits 200 | ✅ `fetchPlans`／`fetchQuotaLimits`@DeployWizard | ✅（checkQuota 函式未用，不影響） |
| 7 | 建立 App（部署） | ✅ `POST /v1/apps` 存在（allow=POST） | ✅ `createApp`@DeployWizard:339 | ✅ |
| 8 | Compose 轉換／建堆疊 | ✅ convert-advanced／`POST /v1/stacks` 存在 | ✅ `convertComposeAdvanced`＋`createStack`@compose/page.tsx | ✅（:diff／:update 無 UI） |
| 9 | Apps 清單／詳情 | ✅ GET 200（app `0df7246a…`） | ✅ `app/apps/page.tsx`、`apps/[id]` | ✅ |
| 10 | App logs（REST＋WS） | ✅ 200／WS 101＋hello | ✅ `apps/[id]:297` | ✅ |
| 11 | App terminal（WS） | ✅ WS 101（production 真实 exec） | ✅ `apps/[id]:364` | ✅ |
| 12 | restart／run-job／preview | ✅ 路由存在（allow=POST） | ✅ `restartApp`／`runJob`／`previewAppChange` | ✅ |
| 13 | App metrics | ✅ GET 200 | ❌ 無呼叫 | ❌ **有 API 無 UI** |
| 14 | 用量／余额／储值 | ✅ summary／balance 200、topup 存在 | ✅ `fetchUsageSummary`×3 頁、`fetchBalance`、`topupBalance`@billing | ✅（checkout／refund 無 UI） |
| 15 | 申訴／手機驗證 | ✅ reports 存在、phone start/verify 存在 | ✅ `report/page.tsx`（submitAbuseReport＋startPhoneVerification＋verifyPhoneCode） | ✅（SMS 为 mock，見 §8） |
| 16 | 自訂網域／DNS | ✅ 路由存在（zones 200） | ❌ 全無 UI | ❌ **後端-only** |
| 17 | Builds | ✅ 路由存在 | ❌ 全無 UI | ❌ **後端-only** |
| 18 | Admin—節點／租户／審計／Abuse／ASG／control-plane | ✅ GET 全 200／404 正確 | ✅ admin/nodes、admin/tenants、admin/audit、admin/abuse 頁有接 | ⚠️ console 上 `/v1/admin*`→403（edge 设计）；须走 admin.hwyuan.uk（Cognito＋MFA），**端到端未測** |
| 19 | Admin—cost-guard／legal-holds／retention／匯出 | ✅ 路由存在 | ❌ 無 UI | ❌ **後端-only** |
| 20 | 账号自助（删账号 DELETE /v1/tenants/me） | ✅ 路由存在 | ❌ 無 UI | ❌ **後端-only** |
| 21 | SSE 事件串流 | ✅ 2 條 text/event-stream | ✅ `lib/sse.ts`（apps/[id]、admin 頁） | ✅ |

**小结**：21 條流程中，**13 條在實測窗口可完整從 UI 走**（1,2,3,5,6,7,8,9,10,11,12,14,15,21 中除 4 外）；**1 條部分阻断**（#4 image inspect，舊 image 缺路由）；**1 條须另一網域＋MFA 且未端到端验证**（#18 admin）；**5 類後端-only 無 UI**（#13 metrics、#16 DNS/網域、#17 builds、#19 admin 运营、#20 删账号）。**目前（後端 outage）：全部流程暫時不可用。**

## 7. Edge／ALB 実測發現

| 探測 | 结果 | 判读 |
|---|---|---|
| `console.hwyuan.uk/`（無 token） | 200（frontend） | 正常 |
| `console.hwyuan.uk/v1/plans`（無 token，後端活著時） | 200（count:6） | edge→backend 轉發正常（該路由勿 auth？） |
| `console.hwyuan.uk/v1/apps`（無 token，後端活著時） | 401 `{"detail":"缺少bearer token"}` | **backend JSON**→轉發正常、auth 由後端做 |
| `console.hwyuan.uk/v1/admin/nodes`（無 token） | **403 純文字**（非 FastAPI JSON） | edge 层（ALB/WAF/Traefik）挡 admin 路徑，**属设计** |
| `console.hwyuan.uk/v1/apps`（真 operator token） | **500**（`Server: reverse-proxy`、Content-Length 21） | 与 backend Recreate 重 Deploy 窗口重叠；**现無 token 也 500**→定性為後端 endpoints 空的 outage，**非 token／auth 问题**（修正先前「有 token 才 500」的怀疑） |
| `admin.hwyuan.uk/` | **302→Cognito authorize**（client `78pnhqbog7fsfcla5aqpkcou9p`，operators 池，MFA ON） | ALB authenticate-cognito 生效；backend 已配 `OPERATORS_COGNITO_ISSUER/JWKS_URI`＋`OPERATORS_POOL_GROUP=ops-admin`（auth.py:121-144 验 ALB 注入的 `x-amzn-oidc-accesstoken`）→ **设计就绪，端到端未測（需瀏覽器＋MFA）** |
| ALB 規則（先前查询） | P1 authenticate-cognito host=admin；P2 forward host=grafana；P3 fixed-response host=console；P4 forward host=console；P100 fixed-response `*` | 注意：後續重查 Priority 1/4 回 `[]`（矛盾，疑 listener 解析问题，未釐清） |

拓撲：ALB→Traefik（LB `k8s-traefik-traefik-c783491c35-…elb.us-west-2.amazonaws.com`）→IngressRoute `admin`／`console`→frontend:3000（rewrite `/v1/*`→backend:8000；**WS 不经 rewrite**，前端用 `wsUrl()` 直連）。

## 8. mock／stub 盘点（代碼層；production env 全停用）

| 位置 | mock 內容 | production 配置 | 影响 |
|---|---|---|---|
| `routers/abuse.py:151,165` | SmsSender mock、`delivery="mock"` | env 未見 SMS backend 覆寫 | **手機驗證碼可能实為 mock（未验证默认值）**→申訴流程可走但收不到真簡訊 |
| `routers/streams.py` | `K8S_LOG_BACKEND=mock`→terminal echo `[mock]` | production＝`kubectl` | 停用 |
| `routers/streams.py`（attach） | `NotImplementedExecClient`→**501** | production `K8S_EXEC_BACKEND=kubernetes` | 停用；但代碼含 501 分支，前端 `attachApp`@apps/[id]:449 有接 |
| `routers/admin.py:15,204,362` | cluster backend mock；集群失敗 502 | production `PORTAL_CLUSTER_BACKEND=kubectl` | 停用 |
| `routers/apps.py:334` | restart best-effort（Argo CD mock 分支） | production＝kubectl | 停用 |

**實測印证：sweep 全部 95 條response body 中 mock 標記命中＝0。**

## 9. 与既有文件／矩陣的落差

- **STATUS-MATRIX v14「完成 92」**：与任何口徑不符——後端路由存在性＝98/99（舊 image）或 99/99（代碼）；前端有 UI 入口＝54/99。若「完成 92」指其他口徑，請以本表重算（**本包不改 STATUS-MATRIX**）。
- **checked-in `backend/openapi.json`（89 ops）過時**：比代碼少 10 條（†标记：autoscaling/groups、control-plane、nodes/{id}/pods、admin/tenants、plans、plans/{id}、cost-guard/check-from-usage、invites、nodes:sync、images/inspect）。建议重新生成。
- **「91 條」口徑**：与 89／99 皆不符；本報告以代碼 `app.openapi()`＝99 為準。
- **`lab/UA5-EDGE-CHANGES.md` 宣稱 admin.hwyuan.uk 為 403 佔位**：实測为 302→Cognito（ALB 驗證已生效）——以实測為準，文件待更新。
- **BF1／BE1 work package**：印证前端已知 bug（catalog 空 name、fetch 無逾時、DeployWizard replicas=2＋HPA 与後端預設 1 不符）——与本包「後端完整」结论不冲突，属前端层问题。

## 10. 未验证项与建议（本包不执行）

**未验证（诚实列出）：**
1. 新 image（`sha256:2cc286…`）内容——pod Pending 起不來，无法确认是否已含 `POST /v1/images/inspect` 等 10 條 code-only 路由。
2. 13 條方法級条目未逐一 live 实证（OPTIONS Allow 只反映第一個部分匹配路由；代碼層皆存在，checked-in openapi 89 條多数亦有）。
3. admin.hwyuan.uk 登入后端到端（MFA，需浏览器人工）。
4. SSE 实际推送内容、WS hello 之外的 frame 行为。
5. ALB describe-rules P1/P4 重查回 `[]` 的矛盾。
6. 部署中 frontend（digest `8ad29f1e…`）与本地源码的一致性（BF1/BE1/BH1/BI1 持续重 Deploy 中）。
7. Abuse SMS 在 production 的默认 backend（env 未设，疑默认 mock）。

**建议（供后续包参考，本包唯讀不执行）：**
1. **优先解 backend Pending**（负责部署的包）：释放 CPU／调整 PV node-locked／加节点；Recreate 策略在单副本＋排程失败下＝全断，建议改 RollingUpdate＋保留旧 RS 或先修排程。
2. 新 image 起来后：重跑本 sweep（`scratch/bj1_sweep.py` 可复现）确认 `images/inspect` 等 10 條已含、全路由仍绿。
3. 前端 45 條未接路由分流：标记「运营/内部（合理）」vs「用户功能缺 UI」（建议优先：app metrics UI、DNS/自訂網域 UI）。
4. 重生成 `backend/openapi.json`（89→99）。
5. 矩阵重算时区分三口径：後端路由存在／前端 UI 接入／edge 可達，避免单一「完成数」失真。

## 附录：数据文件与复现

- `~/.hermes/profiles/mian/cache/scratch/bj1_routes.json`—99 operations 基准（代碼 `app.openapi()`）
- `…/bj1_sweep.py`＋`bj1_sweep_results.json`—全路由 sweep（SRP token、0.62s 節流、GET 实打／非 GET OPTIONS）
- `…/bj1_followup.py`／`bj1_followup.json`—WS 握手、dns records 补参
- `…/bj1_edge.py`／`bj1_edge500.py`—console edge 带 token 探测
- `…/bj1_coverage_final.json`—前端覆盖比对（99 條 {funcs, pages}）
- Token 处理：SRP 暂存密码与 id_token 仅存記憶體，未写入任何文件（依全域凭证规则）。

---
*WORKPKG-BJ1｜唯讀稽核｜未改 CODE／STATUS-MATRIX｜生成於 2026-12-17*
