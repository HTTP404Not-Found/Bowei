# DEMO-WALKTHROUGH — hwyuan Cloud 平台 Demo 操作手冊（2026-12-17 實況版）

> 更新：2026-12-17（包 X3 改寫；前版為 2026-12-16 05:23 SW 初版 159 行）。
> 本手冊反映当日集群與後端**即時實測**（curl／kubectl／backend 日志／live JS chunk／真 token SRP 链路）。
> 與舊版矛盾處以本檔實測為準；各節標明證據來源。
>
> **紅線：本檔不得含金鑰、憑據、token 內容。** 所有帳號密碼由整合者線下提供；操作範例一律用變數或檔案引用，勿把 token／密碼貼進任何文件、shell history 或截圖。

---

## 0. 環境狀態（2026-12-17 實測快照）

### 0.1 公開入口

| URL | 實測 | 說明 |
|---|---|---|
| `https://console.hwyuan.uk/` | 200 | 首頁／商店（`GET /api/v1/catalog/templates` → 200，36 個模板，公開免登入） |
| `https://console.hwyuan.uk/login` | 200 | 登入頁（Cognito Code＋PKCE S256） |
| `https://console.hwyuan.uk/api/health` | 200 | 後端健康檢查。⚠️ `/api/healthz` → **404**、`/openapi.json` → **404**，文件與腳本勿引用 |
| `https://console.hwyuan.uk/deploy`・`/apps`・`/billing` | 200 | 主應用页面 |
| `https://admin.hwyuan.uk/` | 302 | → Cognito operators 池 Hosted UI（**設計行為**，見 §3.1） |
| `https://console.hwyuan.uk/admin*` | 403 | **設計性阻擋**（ALB W1 規則＋Traefik `console-admin-deny` middleware）→ admin 操作一律走 `admin.hwyuan.uk` |
| `https://cloud.hwyuan.uk/`（HTTPS） | **404** | ⚠️ 已知問題：憑證為 Traefik 預設（subject/issuer 均 `CN=TRAEIK DEFAULT CERT`），websecure 未掛自訂憑證；Demo 勿承諾 HTTPS |
| `http://cloud.hwyuan.uk/`・`http://cloud.hwyuan.uk/status` | 200 | Cloud 官網＋動態狀態頁（HTTP 可用；狀態頁資料由 CronJob 每 5 分鐘更新） |
| `https://whoami.apps.hwyuan.uk/` | 200 | `*.apps.hwyuan.uk` 萬用子網域＋真 LE 憑證（有效至 2027-03-16）的 live 範例 |

### 0.2 後端真接線狀態（12-17 實測 deploy env）

六項真 backend **全部接線**（`kubectl -n hwyuan-portal get deploy backend -o yaml` 實測）：

| 環境變數 | 值 | 影響 |
|---|---|---|
| `ARGOCD_BACKEND` | `direct` | `/deploy` 建 app → 真部署（非只寫 DB） |
| `K8S_EXEC_BACKEND` | `kubernetes` | terminal／attach → 真 exec（`k8s_exec_real.py` 已在 running image） |
| `K8S_APP_OPS_BACKEND` | `kubectl` | `:restart` 真 rollout restart、`:run-job` 真 Job |
| `K8S_LOG_BACKEND` | `kubectl` | logs → 真 pod 日志串流 |
| `COGNITO_ADMIN_BACKEND` | `boto3` | admin invites → 真 Cognito `admin_create_user` |
| `NODE_SYNC_ENABLED` | `true` | admin 節點狀態真同步 |

Images：backend `sha256:7ef5ebe5…`（tag `v3-20261217-r4`）；frontend `sha256:0b95203a…`（Next.js 15.1.6）；ALB 中繼 `lab-amd64-v10`＝`sha256:3b88eb8b…`。

### 0.3 Lab 環境維護（集群不可達時）

- AWS Lab creds 每 3–4 小時過期 → `~/.local/bin/awslab-sync` 刷新。
- SSM tunnel：`bash lab/ssm-k8s-tunnel.sh restart`（`status` 查看）；kubeconfig：`lab/kubeconfig.yaml`；`AWS_PROFILE=hwyuan`、region `us-west-2`、account `175827184138`。
- 遇 `ImagePullBackOff`／ECR 403 → 刷新 `t-test/ecr-pull` secret 并 patch serviceaccount default（12-17 實測：该 secret 已於 2026-12-16T19:58:14Z 重建過一次）。
- 12-17 09:2x–09:3x CST 曾Brief 擾動：SSM tunnel process 死亡（`TargetNotConnected`）＋公网 ALB 502/504 → 依 `awslab-sync`＋`ssm-k8s-tunnel.sh restart` 处置後公网复测 **200/200/200**（5 節點全 Ready、無數據丟失）。Lab 侧此事件会复发 → Demo 中若遇 502，先照本節处置再繼續。
- 集群：RKE2 v1.37.3+rke2r1、5 節點（control 16.147.49.51、worker-1 54.184.57.55、worker-2 34.212.27.127、worker-3 44.243.159.68、worker-kvm 184.35.219.188）。

### 0.4 Demo 前檢查清單（約 15 分鐘）

1. `awslab-sync`＋SSM tunnel OK → `kubectl get nodes`（5 節點 Ready）。
2. `curl https://console.hwyuan.uk/api/health` → 200。
3. 登入 smoke：Hosted UI 登入 → 回站 → DevTools sessionStorage 有 `hwyuan_id_token`。
4. （选用路徑 B）重跑 `srp_test.py` 取 token（注意 §2.1 警告）。
5. （選用）清理 t-test 殘留 app（見 §5.6），避免 Demo 畫面混淆。

---

## 1. 路徑 A：瀏覽器主流程（console.hwyuan.uk）— 建議 Demo 動線

> Demo 帳號：`test@example.com`（租戶池 `us-west-2_XAPWZNwj1`、public client `43imsqu445q9202lagpnidgnu1`、callback `https://console.hwyuan.uk/login`）。密碼由整合者線下提供；註冊／邀請域名白名單僅 `@asia.edu.tw`／`@live.asia.edu.tw`。
>
> ⚠️ **若 Demo 前跑過 `srp_test.py`**：test 帳號密碼已被重設為隨機值（僅存在腳本記憶體、不可 recovery）→ Hosted UI 將無法登入。需要瀏覽器登入 Demo 時，先以 `aws cognito-idp admin-set-user-password --username 28e123b0-30c1-70c4-4a31-5ce4291e0ace --permanent` 重設為已知密碼（密碼線下提供、勿寫入文件）。**切勿對使用者本人帳號（yuenhowai20050213@gmail.com）做任何重設。**

### A1 登入

- 開 `https://console.hwyuan.uk/` → 200 首頁（模板卡片商店）。
- 點「使用 Cognito 登入」→ `/login` → 跳轉 Hosted UI（code＋PKCE S256）。
- 輸入 Demo 帳號 → 成功後回首頁／`/apps`，呈現已登入狀態。
- 機制：callback `https://console.hwyuan.uk/login?code=*** → 前端換 token → 存 sessionStorage `hwyuan_id_token`。
- 常見錯誤：
  - Hosted UI「Incorrect username or password」→ 密碼被 `srp_test.py` 重設過（見上警告）。
  - 登入後 API 叫 401 `{"detail":"缺少bearer token"}` → token 未存／已過期 → 重新登入。
  - id token 效期短（數小時）→ Demo 中途過期：API 401、WS 握手 403 → 重新登入即可。

### A2 租戶建立（僅首次登入需要）

- 若 `GET /api/v1/tenants/me` → 404「租戶尚未建立」→ 页面出現租戶設定卡（TenantSetup）→ 一鍵 `POST /api/v1/tenants` → **201**（建立 namespace `t-<username>`）。
- test 帳號實測（12-17）：已有租戶 → `GET /api/v1/tenants/me` **200**（tenant `56b7e7f0885d40f0ba95e94e6f2afbc1`、namespace `t-test`、`quota_apps` 5、`trust_level` `new`）→ 可跳過此步。
- 注意：新租戶（`trust_level=new`）選 dedicated 方案 → **403**（`requires_verification`，需人工審核）→ Demo 用 shared 方案。

### A3 `/apps` 清單

- 預期畫面：app 清單（狀態字樣 `creating`／`running`／`stopped`）；`GET /api/v1/apps` → **200**。
- 12-17 實測：test 租戶內有 1 個殘留 app `rz-pvc-check`（status `creating`、pod 已不在、`restart_count` 4）→ 屬 V4 測試殘留（§5.6），**Demo 請建新 app**。

### A4 `/deploy` 部署精靈（選方案）

- 預期畫面：6 張方案卡（`GET /api/v1/plans` → **200**，公開免 token）：`shared-mini`（新帳號默认）、`shared-std`、`shared-pro`、`dedicated-linux`、`dedicated-gpu`、`dedicated-win2022`；`price_cents=null` → UI 顯示「方案价格待定案」（PD-5 拍板：只做成本口徑，$440.87/月為 Lab 成本參考、非定價；付款流程畫面明示「尚未開發」＝A14）。
- 填 app 名稱＋映像（或貼 docker run 命令）：
  - `POST /api/v1/docker-run/parse` → 解析 docker run 命令。⚠️ **body 必須含 `command` 欄位**；只送 `image` → **422**（12-17 實測）。
  - `POST /api/v1/abuse/check-image` → **200**（映像安全檢查，12-17 實測）。
- 已驗證可部署映像（V1b E2E 實測；**以 digest 引用**，ECR 內該映像為 OCI single manifest、勿用未上傳之 index digest）：
  `175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:fce2b71d84902b403d4049ba71a7d04131a6f22e9d3229bca6bbd9e9bb367b3e`
- 送出 → `POST /api/v1/apps` → **201**（status `creating`；自動配 subdomain `<app名>-test.apps.hwyuan.uk`）。
- 常見錯誤：未知方案 → 422；超配额（5 個）→ 422；dedicated＋新租戶 → 403。
- ⚠️ **app 名勿沿用 `v1b-e2e`／`v1b-e2e-b`**（其 subdomain 處於 IN_RECOVERY 30 天冷卻、至 2027-01-16）；也避免與已刪除 app 同名重建（§5.5）。

### A5 等 pod（真部署 — V1b E2E 12-17 實測端到端）

- `POST` 201 後，後端經 ArgoCD direct 建 Deployment＋Service＋IngressRoute → pod Running（一般 1–3 分鐘，依映像拉取／排程而定）。
- 觀察：`GET /api/v1/apps/{id}` → **200**（status `creating` → `running`）；或 `kubectl -n t-test get pods -w`。
- E2E 證據（WORKPKG-V1b）：`POST /v1/apps` → 201（1s）→ pod Running → URL 200 → logs 200 → `DELETE` 204 → 資源清除（`deploy_gone=True`／`ingressroute_gone=True`）；pytest **781 passed**。

### A6 存取 URL

- 規則：`https://<app名>-<username>.apps.hwyuan.uk`（實測樣例 `v1b-e2e-b-test.apps.hwyuan.uk`）。
- 鏈路：萬用 DNS `*.apps.hwyuan.uk` → NLB `hwyuan-apps-nlb` → Traefik（TLS `apps-hwyuan-uk-tls`）→ **真 LE 憑證 `*.apps.hwyuan.uk`（有效至 2027-03-16）**，瀏覽器顯示有效憑證。
- 預期：`curl` → **200**（nginx welcome page）。
- live 範例：`https://whoami.apps.hwyuan.uk/` → 200。
- 常見錯誤：404 → pod 未就绪或 IngressRoute 尚未建好（稍候重試）；503 → `kubectl -n traefik logs` 查；已刪 app 的 subdomain → 404（DNS 仍解析）。

### A7 詳情頁 — Logs（真日志串流，WS）

- 點 app → `/apps/{id}` → Logs 面板。
- WS 路徑：`wss://console.hwyuan.uk/v1/apps/{id}/logs?tail=100&follow=true&token=***（前端 `wsUrl()` 把 id token 放 query；後端 `_bearer_from_websocket` 同時支援 header 與 query，源码 streams.py:92–112）。
- **12-17 實測（經 console 網域＋真 token）**：backend 日志記 `"WebSocket /v1/apps/…/logs" [accepted]`＋`connection open`，hello 幀送達 → **瀏覽器路徑可用**。
- 預期幀序：`{"type":"hello","app_id":…}` → `{"type":"log","timestamp":…,"line":…,"stream":…}`×N → `{"type":"stream_end","reason":"eof"|"closed"}` → close（源碼 streams.py:201–253；Query `tail` 默认 100、上限 5000；`follow` 默认 true）。
- HTTP snapshot 替代：`GET /api/v1/apps/{id}/logs` → **200** `{count,lines}`（pod 不在 → `count` 0，12-17 實測）。
- 常見錯誤：**握手 HTTP 403** → token 過期／無效（後端在 `accept()` 前 close，Starlette 以 403 拒絕握手）→ 重新登入；連線建立後的 close code（如 4403 forbidden）。
- 註：`next.config.mjs` 內「rewrites 不代理 WebSocket」註解與實測矛盾——WS 走 `/v1/*` 直達後端、不经 Next rewrite → **以實測為準**。

### A8 詳情頁 — Terminal（真 exec，WS）

- WS 路徑：`wss://console.hwyuan.uk/v1/apps/{id}/terminal?cols=80&rows=24&token=***
- 預期：hello 幀顯示 `exec=kubernetes`（V4 E2E 實測 PASS：pod `rz-pvc-check-…` 真 exec）；連線後指令在 pod 內真實執行（如 `echo hwyuan-v4-ok`）。
- 前提：**pod 须 Running**（pod 已不在的 app 無法 exec）→ Demo 用 A4–A6 新部署的 app。
- 證據链：V4 E2E 以直連 `ws://127.0.0.1:18000` 驗證真 exec；console 網域代理路徑與 A7 同機制（同一 `_authorize`＋`accept`，真 token 實測 `[accepted]`）。
- 常見錯誤：403 握手 → token 過期；無 pod／非 interactive → 連線錯誤或 close 幀。

### A9 詳情頁 — 重啟（`:restart` 真重建）

- 點「重啟」→ `POST /api/v1/apps/{id}:restart` → **200**。
- 12-17 實況：**真 rollout restart**（V4 實測：pod UID 變更→新 pod 建立、`restart_count`+1；`rz-pvc-check` 現為 `restart_count` 4、`last_restarted_at` 2026-12-16T23:33:28Z）。
- ⚠️ 舊手冊「只遞增 restart_count、不真重建」**已過時** → 以實測為準（`K8S_APP_OPS_BACKEND=kubectl`）。
- 預期畫面：按鈕進入處理狀態 → pod 名稱變化、短暂後狀態回 `running`（页面 90s 輪詢）。

### A10 詳情頁 — Run Job（`:run-job` 真 Job）

- 输入框（placeholder「echo hwyuan-v4-ok」）填指令 → `POST /api/v1/apps/{id}:run-job` → **201**。
- 建真 Job（V4 實測：`jobrun-f3e69212…` pod Succeeded；页面 90s 輪詢顯示結果）。
- 觀察：`kubectl -n t-test get pods | grep jobrun` → `Completed`。
- 注意：Job 拉映像用 `t-test/ecr-pull`（env `K8S_JOB_PULL_SECRET`）；遇 ImagePullBackOff → 刷新 secret（§0.3）。

### A11 詳情頁 — 縮放／預覽／Metrics／刪除

- `PATCH /api/v1/apps/{id}`（改 replicas）→ **200**（舊版手冊實測；本輪未復驗）。
- `GET /api/v1/apps/{id}/preview` → 已部署回 **200**（含 URL）；**未部署 → 404**（12-17 實測：`rz-pvc-check` 為 creating 態 → 404）。
- `GET /api/v1/apps/{id}/metrics` → **200**（DB `usage_records` 聚合、非即時監控，見 §5.7）。
- `DELETE /api/v1/apps/{id}` → **204**；Deployment＋IngressRoute 一併清除（V1b 實測）。
- ⚠️ 刪除後：subdomain 進入 **IN_RECOVERY 30 天冷卻**（例：`v1b-e2e-b-test` → 至 2027-01-16），期間同名 label 不可用 → **Demo 用新 app 名**。
- 常見錯誤：刪除後立即同名重建 → **500**（V1b 三檔修復未 rebuild 進映像，§5.5）。

---

## 2. 路徑 B：API／腳本流程（展示 HTTP code）

### 2.1 取 token

- **(a) 瀏覽器**：DevTools → Application → Session Storage → `hwyuan_id_token`（複製值；勿落地文件、勿貼聊天室）。
- **(b) 腳本**：`python3 ~/.hermes/profiles/mian/cache/scratch/sw/srp_test.py`
  - 真 Cognito SRP 認證（依賴 `pycognito`＋`pyjwt[crypto]`，已裝於 agent venv）。
  - ⚠️ **會重設 `test@example.com` 密碼為隨機值**（僅記憶體、不印出、不可 recovery）→ 影響 A1 瀏覽器登入（見 §1 警告）。
  - ⚠️ **會把 token 寫入 `~/.hermes/profiles/mian/cache/scratch/sw/token_test.json`（权限 0600、內容不印出）**——舊版手冊「不寫下明文」敘述不精確，依 12-17 腳本源碼修正；**Demo 後請刪除此檔**。
  - 🚫 **切勿對使用者本人帳號執行任何重設操作。**
- token 效期短（數小時）→ 過期就重跑腳本或重新登入。

### 2.2 基底 URL

- 公網：`https://console.hwyuan.uk/api`（Next rewrite → 後端 `/v1/*`）。
- 或 port-forward：`kubectl -n hwyuan-portal port-forward svc/backend 18000:8000` → `http://127.0.0.1:18000`。
- 下表 code 除標「公開」外，均為 12-17 以真 token 經 console 網域實測。

### 2.3 步驟表（12-17 實測）

| # | 請求 | 預期 | 12-17 實測 | 備註 |
|---|---|---|---|---|
| 1 | `GET /api/health` | 200 | 200 | `healthz`／`openapi.json` → 404，勿用 |
| 2 | `GET /api/v1/tenants/me` | 200 | 200 | test：ns `t-test`、quota 5、trust_level `new`；無租戶 → 404「租戶尚未建立」 |
| 3 | `GET /api/v1/plans` | 200（count=6） | 200 | **公開**免 token |
| 4 | `GET /api/v1/catalog/templates` | 200（count=36） | 200 | 公開 |
| 5 | `GET /api/v1/apps` | 200 | 200（1 筆殘留） | 無 token → 401 `{"detail":"缺少bearer token"}` |
| 6 | `POST /api/v1/apps`（image 用 `fce2b71d…` digest） | 201 | V1b E2E 201 | status `creating`；未知方案／超配额 → 422；dedicated＋新租戶 → 403 |
| 7 | `GET /api/v1/apps/{id}` | 200 | 200 | `rz-pvc-check`：status creating、restart_count 4 |
| 8 | `GET /api/v1/apps/{id}/logs` | 200 | 200 | `{count,lines}`；pod 不在 → count 0 |
| 9 | `GET /api/v1/apps/{id}/metrics` | 200 | 200 | DB 聚合 |
| 10 | `GET /api/v1/apps/{id}/preview` | 已部署 200 | **404** | 未部署（creating）→ 404 實測 |
| 11 | `PATCH /api/v1/apps/{id}`（replicas） | 200 | 舊版實測 | 本輪未復驗 |
| 12 | `POST /api/v1/apps/{id}:restart` | 200 | V4 實測 | 真 rollout restart |
| 13 | `POST /api/v1/apps/{id}:run-job` | 201 | V4 實測 | 真 Job Succeeded |
| 14 | `POST /v1/apps/{id}/attach` | 見 §5.4 | 本輪未復驗 | interactive 200 真 exec；非 interactive 400；pod 不在 404 |
| 15 | `DELETE /api/v1/apps/{id}` | 204 | V1b 實測 | 資源清除 |
| 16 | `GET /api/v1/subdomains/check/{name}` | 200 | 200（available） | **公開**；路徑參數形式（query 形式 `?name=` → 404） |
| 17 | `POST /api/v1/docker-run/parse` | 200 | **422** | body 须含 `command` 欄位；只送 image → 422 實測 |
| 18 | `POST /api/v1/abuse/check-image` | 200 | 200 | 映像安全检查 |
| 19 | `GET /api/v1/usage/summary` | 200 | 200 | 期間聚合 |
| 20 | `GET /api/v1/registries` | 200 | 200 `[]` | 目前無自訂 registry |

### 2.4 常見錯誤速查

- **401** `{"detail":"缺少bearer token"}` → token 缺少／過期。
- **403** → `console/admin*` 路徑（設計性）或 dedicated＋新租戶。
- **404** → `/api/healthz`、`/openapi.json`、W3 三端點（§3.4）、preview（未部署）。
- **405** → `GET /api/v1/admin/rebalance`、`GET /api/v1/admin/invites`（皆 POST-only）。
- **422** → 參數驗證失敗（未知方案、缺 `command` 欄位、`timeout`>300）。
- **WS 握手 403** → token 過期／無效（`accept()` 前 close）。
- **500** → 刪除後同名重建 app（V1b 修復未進映像，§5.5）。

---

## 3. admin.hwyuan.uk — 營運者 5 頁（真路由真 API）

### 3.1 入口與登入

- `https://admin.hwyuan.uk/` → **302** → Cognito operators 池 Hosted UI（池 `hwyuan-operators`／`us-west-2_zc4kk53iw`、client `78pnhqbog7fsfcla5aqpkcou9p`、MFA ON、群組 `ops-admin`、callback `https://admin.hwyuan.uk/oauth2/idpresponse`）。
- 營運者帳號：**由整合者線下提供**（须属 `ops-admin` 群組；本檔不含明文帳號）。
- 登入後落地 `/admin`。
- ⚠️ `console.hwyuan.uk/admin*` → **403 設計性阻擋**（ALB W1 Pri3 規則＋Traefik `console-admin-deny` middleware，覆盖 `/admin`、`/api/v1/admin`、`/v1/admin` 三路径）→ admin Demo 只走 `admin.hwyuan.uk`。
- ALB 侧：token 中繼驗證 operators JWKS → 注入身分（`OPERATORS_COGNITO_ISSUER`／`OPERATORS_COGNITO_JWKS_URI`／`OPERATORS_POOL_GROUP`）。

### 3.2 五頁總覽

| 頁面 | 路由 | 主要 API（12-17 無 token 實測；带營運者 token 應 200，V3 實測） | 預期畫面／注意 |
|---|---|---|---|
| 總覽 | `/admin` | `nodes` 401（存在）；`invites` 405（POST-only）；`events/stream` 401；`audit-logs` 401；`rebalance` 405（POST-only）；`control-plane` **404** | ⚠️ 控制面区块為**固定示意文字**（UA10-B5 缺口；原文「以上為固定示意文字、非即時數據，不得作為營運決策依據；集群控制面實際狀態以 kubectl get nodes（control-plane 角色）為準」）；`control-plane`／`events/stream` 404 → 页面显示錯誤態（catch 顯示「（status）message」或「未知錯誤」，**不崩潰**） |
| 節點 | `/admin/nodes` | `GET /v1/admin/nodes` 401→200（5 節點真用量：ip-172-31-0-41｜603m｜3386MiB｜27 pods 等）；`POST /v1/admin/nodes:sync` → 200 `{created:0,updated:5,removed:0,node_count:5}` | 節點表（名称/IP/CPU/記憶體/pods）＋同步按鈕（真同步；`NODE_SYNC_ENABLED=true` 另有週期同步）；⚠️ 页面另打 `nodes/{id}/pods` 與 `autoscaling/groups/` → **404（W3 未部署）→ 错误態** |
| 租戶 | `/admin/tenants` | `GET /v1/admin/tenants` 401（存在） | 租戶清單（username／namespace／trust_level／配額） |
| 濫用 | `/admin/abuse` | `GET /v1/admin/abuse-reports` 401（存在） | 濫用举报清單＋resolve（`POST …/{id}:resolve`） |
| 稽核 | `/admin/audit` | `GET /v1/admin/audit-logs` 401（存在） | 稽核日志表（action 含 `app.attach` 等） |

### 3.3 Invites（真 Cognito — V5 實測）

- `POST /v1/admin/invites` `{"email":"someone@asia.edu.tw", …}` → **201** `{backend:"boto3"}`（真 Cognito `admin_create_user`）。
- 重複邀請 → **400**；`@gmail.com` 等非白名單 → **400**（白名單 `@asia.edu.tw`／`@live.asia.edu.tw`，PreSignUp Lambda 對 `admin_create_user` 同样生效）。
- 被邀請者收到 Cognito 簡訊／郵件（OTP `delivery="mock"`，見 §5.11）。

### 3.4 W3 缺口（誠實標注）

- `GET /v1/admin/control-plane` → **404**；`GET /v1/admin/nodes/{id}/pods` → **404**；`GET /v1/admin/autoscaling/groups`（裸列表）→ **404**（12-17 三度復驗；alembic `b7d2e9f4a1c6` 未進 running image）。
- `autoscaling/groups/{id}` 有路由（無 token → 401）。
- 影響：總覽控制面区块為固定示意文字；節點页 pod 明細／autoscaling 显示錯誤態 → **Demo 話術：說明為已知缺口（UA10-B5／W3），營運決策以 `kubectl` 為準。**

---

## 4. cloud.hwyuan.uk 與 *.apps 萬用子網域

### 4.1 cloud.hwyuan.uk（Cloud 官網／狀態页）

- ⚠️ **HTTPS → 404**（12-17 多輪實測）：憑證為 Traefik 預設（subject／issuer 均 `CN=TRAEIK DEFAULT CERT`）→ websecure 路由未掛自訂憑證；**Demo 勿承諾 HTTPS**（RI 舊記錄之 HTTPS 200 已失效）。
- `http://cloud.hwyuan.uk/` → **200**（title「hwyuan Cloud｜把 Docker 映像變成网址」，10,519 bytes）。
- `http://cloud.hwyuan.uk/status` → **200** 動態狀態（CronJob `hwyuan-status-check` 每 5 分鐘 → ConfigMap `hwyuan-site` → `site-status-rewrite` middleware）。
- 待修：websecure 掛 LE 憑證。

### 4.2 *.apps.hwyuan.uk（App 萬用子網域）

- 真 LE 憑證 `*.apps.hwyuan.uk`（有效至 **2027-03-16**；RH1／RI）。
- 萬用 DNS `*.apps` → NLB `hwyuan-apps-nlb`（whoami 實測解析 32.184.216.21）→ Traefik（TLS `apps-hwyuan-uk-tls`）。
- live 範例：`whoami.apps.hwyuan.uk` → 200；已刪 app 的 subdomain（`v1b-e2e-b-test.apps`）→ 404（DNS 仍解析 54.188.250.23）。
- App URL 規則：`<app名>-<username>.apps.hwyuan.uk`。

### 4.3 URL 速查

| 用途 | URL | 實測 |
|---|---|---|
| 使用者 console | `https://console.hwyuan.uk/` | 200 |
| 登入 | `https://console.hwyuan.uk/login` | 200 |
| 健康檢查 | `https://console.hwyuan.uk/api/health` | 200 |
| 營運者 console | `https://admin.hwyuan.uk/` | 302→Hosted UI |
| Cloud 官網 | `http://cloud.hwyuan.uk/`（HTTPS 404） | 200 |
| 動態狀態 | `http://cloud.hwyuan.uk/status` | 200 |
| App 範例 | `https://whoami.apps.hwyuan.uk/` | 200 |
| Cognito authorize（租戶池） | client `43imsqu445q9202lagpnidgnu1` → 302 | live 已验证 |

---

## 5. 已知限制與常見錯誤（Demo 話術，誠實）

1. **SMS OTP** `delivery="mock"`（不真送簡訊）。
2. **付款流程**畫面明示「尚未開發」（A14 拍板）；定價只做成本口徑（PD-5：$440.87/月為 Lab 成本參考、非定價）。
3. **W3 三端點 404**（`control-plane`／`nodes/{id}/pods`／`autoscaling/groups` 裸列表）→ admin 總覽控制面為固定示意文字、節點页部分区块錯誤態（§3.4）。
4. **attach**：Query `container`／`command`（空白分隔）／`timeout`（默认 30.0、≤300）；非 interactive app → **400**；live `K8S_EXEC_BACKEND=kubernetes` → 真 exec **200** `{exit_code,timed_out,stdout,stderr}`（源码＋image＋env 已證接線；**本輪未以真 token live 復驗**——V4 E2E terminal 已 PASS、console 網域代理路徑與 A7 同機制實測 `[accepted]`）；mock → 501（live 不存在）；pod 不在 → 404；WS 失敗 → 502；kubeconfig 缺失 → 503；`accept()` 前失敗 → 握手 403；稽核 action＝`app.attach`。
5. **V1b 三檔修復未 rebuild 進映像**：DELETE 後同名重建 → **500**（SQLite naive datetime × aware `now()` → TypeError；`_as_naive_utc()` 修复在 `7ef5ebe5` 之前的原始碼、未進 running image）；subdomain IN_RECOVERY 30 天（`v1b-e2e`／`v1b-e2e-b` 至 2027-01-16）→ Demo 用新 app 名。
6. **殘留清理**：`rz-pvc-check`（V4 測試殘留：status creating、pod 已不在、restart_count 4 → preview 404／logs count 0 属正常）；`demo-nginx`（t-test 手動 helm 殘留：先前 CrashLoopBackOff—映像程序 exit 0＋Always 重啟策略；本輪 `-l app=demo-nginx` 查不到 pod，Demo 前 `kubectl -n t-test get pods` 再確認）→ 兩者皆非 Demo 對象。
7. **metrics** 為 DB `usage_records` 聚合、非即時監控。
8. **Kata RuntimeClass** 僅 `ip-172-31-6-23` 拒排 → 一律 crun；W6 Sysbox 與 `whoami:80` 不相容。
9. **git-source PVC** repo 被 RC4 覆寫（commit `29faeab` 待併入）→ git-source 部署类型受影响（一般 Demo 不需要）。
10. `/openapi.json`、`/api/healthz` → 404（文件與腳本勿引用）。
11. **`srp_test.py`** 會落地 `token_test.json`（0600）＋重設 test 帳號密碼（隨機、不可 recovery）→ Demo 後刪檔；需瀏覽器登入 Demo 时先重設已知密碼（§1 警告）。
12. **id token 效期短** → Demo 中途過期：API 401、WS 握手 403 → 重新登入／重跑腳本。
13. **Lab creds 3–4 小時過期** → `awslab-sync`＋SSM tunnel（§0.3）。
14. `hwyuan-portal/` 非 git repo → 代码变更追踪依赖 gitops repo commits。

---

## 6. 路徑 C：手動 helm 保底（一般不需要）

> `POST /v1/apps` 已真部署（V1b 實測端到端）→ 路徑 C 僅作為集群資源異常時的保底手段。

### C1 前置確認
- ns `t-test` 存在；tier 标签已移除（#174）；6 個 elbv2 webhook `failurePolicy=Ignore`（#176）。

### C2 刷新 `ecr-pull` secret
- 12-17 實測：`t-test/ecr-pull` 已於 2026-12-16T19:58:14Z 重建；若再遇 ImagePullBackOff／403 → 依 V1b／SW 方式刷新＋patch serviceaccount default。

### C3 helm install（generic-app chart）
```bash
helm install demo-nginx /home/ubuntu/hwyuan/hwyuan-charts/charts/generic-app -n t-test \
  --set mode=service \
  --set image.repository=175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx \
  --set image.digest=sha256:fce2b71d84902b403d4049ba71a7d04131a6f22e9d3229bca6bbd9e9bb367b3e \
  --set ports[0].containerPort=80 \
  --set hostname=demo-nginx-test.apps.hwyuan.uk \
  --set ingressRoute.entryPoints[0]=websecure \
  --set resources.requests.cpu=25m --set resources.limits.cpu=100m \
  --set resources.requests.memory=64Mi --set resources.limits.memory=128Mi
```
- 預期：`STATUS: deployed`；若見 `runtimeClassName: kata` → 移除 tier 标签（§5.8）。

### C4 URL 驗證
- `kubectl -n t-test get svc,ingressroute`；`curl -sk https://demo-nginx-test.apps.hwyuan.uk` → 200。
- 鏈路：`*.apps` → NLB `hwyuan-apps-nlb` → Traefik TLS `apps-hwyuan-uk-tls`；404／503 → `kubectl -n traefik logs`。

### C5 清理
- `helm -n t-test uninstall demo-nginx`；`kubectl delete ns sched-probe-tmp`（若存在；WORKPKG-SW §7）。

---

## 附：Demo 日快速清單

- [ ] `awslab-sync`＋SSM tunnel OK → `kubectl get nodes`（5 節點）
- [ ] `console.hwyuan.uk/api/health` → 200
- [ ] 登入 smoke（Hosted UI → sessionStorage `hwyuan_id_token`）
- [ ] （路徑 B）`srp_test.py` token → `GET /api/v1/apps` → 200
- [ ] （完整流程約 5 分鐘）新 app 用 V1b 映像 → 201 → 等 running → URL 200 → logs → restart 200 → run-job 201 → delete 204
- [ ] `admin.hwyuan.uk` 登入 → 5 頁巡覽（說明：控制面固定示意文字、節點页錯誤態、invites 白名單）
- [ ] `cloud.hwyuan.uk` **HTTP** 狀態页 200（HTTPS 404 為已知問題、如實說明）
- [ ] Demo 後：刪除 `…/scratch/sw/token_test.json`
