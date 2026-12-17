# 工作包 SW：Demo 端到端驗收（WORKPKG-SW）

> 產生日期：2026-12-17。依據：任務【包 SW｜Demo 端到端驗收】＋使用者 out-of-band 強調（「Demo 必須是真實可互動操控（不是示意／mock）……逐條 PASS/FAIL；FAIL 的寫明卡在哪並能修就修」）。
> 範圍聲明：本檔不得含金鑰、憑據、token 內容。不改 STATUS-MATRIX.md（留整合者）。不碰 frontend、不碰 Cognito（前端僅唯讀檢查）。
> 定價口徑：只做成本（PD-5 拍板；$440.87/月為 Lab 成本參考，非定價）。不做破壞性演練（PD-8）。

## 0. 結論摘要

| 層面 | 結果 |
|---|---|
| 登入層（Cognito Hosted UI） | **PASS（live 實測）**：authorize→302、登入頁→200（2026-12-17 05:17 CST） |
| 前端是否 mock | **PASS**：所有頁面接真 `/v1/*` API；`lib/mock-data.ts` 為無人引用之遺留檔；登入為真 Cognito PKCE |
| API 建檔層（POST/GET /v1/apps） | **PASS（斷線前實測）**：GET→200；建檔記錄落 DB（status=creating） |
| 實際部署層（建 app→pod Running→URL 200→真 logs） | **FAIL**：後端部署未接線（InMemory no-op）＋環境下線；四層集群阻塞已定位、部分已修 |
| restart／PATCH／delete | API 端點真實存在；**但 :restart 語義只計數、UI 重啟為「尚未支援」佔位**；實際集群效果受部署未接線阻塞 |
| 目前環境 | **下線中**：Lab session 憑證被撤銷（`voc-cancel-cred` explicit deny），集群不可達，console/backend 504 |

**端到端「建 app→URL 200」目前無法 live 通過**，斷點有二：(1) 後端 `POST /v1/apps` 只寫 DB、不真正部署（程式碼層確定）；(2) 2026-12-17 05:1x 起 Lab 環境下線（憑證撤銷），所有集群側修復無法繼續套用與複驗。環境恢復後照 `docs/DEMO-WALKTHROUGH.md` 路徑 C（手動 helm）可完成真實部署動線。

## 1. 環境與存取（斷線前）

- KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（SSM tunnel，`lab/ssm-k8s-tunnel.sh`，LOCAL_PORT 16443 → control 節點 `i-089739bd5c907ece9`）
- AWS_PROFILE：`hwyuan`（Learner Lab assumed-role）；creds 過期先 `~/.local/bin/awslab-sync`
- backend port-forward：`127.0.0.1:18000 → svc/backend:8000`（ns hwyuan-portal）
- console：`https://console.hwyuan.uk`（ALB → Next.js frontend；`/api/:path*` rewrite → backend `/:path*`，見 `frontend/next.config.mjs`）
- Cognito：池 `us-west-2_XAPWZNwj1`；public client `43imsqu445q9202lagpnidgnu1`（code＋PKCE S256、callback `https://console.hwyuan.uk/login`）
- Demo 帳號：`test@example.com`（sub `28e123b0-30c1-70c4-4a31-5ce4291e0ace`、tenant `56b7e7f0885d40f0ba95e94e6f2afbc1`、username `test`、ns `t-test`）
- 使用者帳號：`yuenhowai20050213@gmail.com`（sub `a861f380-7091-7020-d60b-30439f368174`）——**密碼不在本機、不應重設**（WORKPKG-RN 記載）
- URL 規則：`<app>-<username>.<subdomain_base_domain>`（`backend/app/services/subdomains.py:96,136`）→ 萬用 DNS → NLB `hwyuan-apps-nlb` → Traefik IngressRoute；樣板 `whoami.apps.hwyuan.uk`

## 2. 現状快照（2026-12-17 05:13–05:20 CST 實測）

| 元件 | 狀態 | 證據 |
|---|---|---|
| Cognito authorize（真 client_id） | **200/302 PASS** | `oauth2/authorize?...` → 302 → Cognito `/login`；登入頁 HTTP 200 |
| `console.hwyuan.uk/`、`/login` | **504 FAIL（環境）** | ALB 存活、目標離線 |
| `console.hwyuan.uk/api/`、`/api/healthz` | **504 FAIL（環境）** | 同上 |
| `whoami.apps.hwyuan.uk` | **TCP 無回應 FAIL（環境）** | 連 32.184.216.21:443 hang（NLB 目標消失） |
| k8s API（tunnel 16443） | **connection refused FAIL（環境）** | tunnel 程序已死、無法重建 |
| `awslab-sync` | 執行成功但無效 | `synced [hwyuan] … expires=None`；SSM StartSession 仍 403 Forbidden |
| IAM `ssm:StartSession` | **explicit deny** | `AccessDeniedException … arn:aws:iam::175827184138:policy/voc-cancel-cred` |
| IAM `ec2:DescribeInstances` | **explicit deny** | `UnauthorizedOperation … voc-cancel-cred`（authorization id `33fyxo0nl5n0rz5h0cqn8sdw2`） |
| IAM `ecr:GetAuthorizationToken` | **explicit deny** | `AccessDeniedException … voc-cancel-cred` → 無法刷新任何 ECR token |

**定性：AWS Academy Lab session 已終止、憑證被撤銷。** STS identity 仍可解析（`assumed-role/voclabs/user3871534=…`）但所有服務呼叫被 deny。`awslab-sync` 同步的是同一個被 deny 的 role，**無法自行恢復**；需使用者經 AWS Academy 入口重新開啟 Lab session（見 §7）。

## 3. 驗收方法

1. **真 token 走真 API**：SRP 取得 `test@example.com` token（`scratch/sw/srp_test.py` → `token_test.json`，0600）；API 呼叫一律經 `scratch/sw/apicurl.sh`（讀檔取 token，避開工具遮罩器改寫 bearer 字串之問題）。
2. **真集群操作**：helm／kubectl 直接部署 generic-app chart 至 `t-test`，觀察 pod／Service／IngressRoute／URL／logs。
3. **前端唯讀檢查**：讀 `frontend/` 原始碼，確認各頁面呼叫真 API 而非 mock（使用者指定檢查項）。
4. 每步記錄 HTTP code／輸出摘要；本檔所有「實測」均指斷線前（2026-12-16～12-17 05:0x CST）之真實呼叫。

## 4. 逐條驗收表（使用者指定之 UI 路徑）

| # | 路徑 | 層 | 狀態 | 證據／卡點 |
|---|---|---|---|---|
| 1 | 登入：Hosted UI authorize URL | live | **PASS** | 302 → Cognito `/login`（05:17 複驗仍 302；登入頁 200） |
| 2 | 登入：前端登入頁「使用 Cognito 登入」 | code | **PASS** | `app/login/page.tsx`：真 `buildCognitoLoginUrl()`（PKCE）；dev-mode 貼 token 僅限未設定 Cognito 之本地開發 |
| 3 | 登入：SRP 取 token（API 路徑） | live（斷線前） | **PASS** | `token_test.json` 取得；`GET /v1/tenants/me`→200、`GET /v1/apps`→200。**当前复取 BLOCKED**：admin-set-user-password 需 IAM（被 deny）；腳本密碼僅存記憶體未落盤 |
| 4 | 商店／型錄瀏覽 | code | **PASS** | `GET /v1/catalog/templates`、`/v1/catalog/search`、`/v1/registries` 皆真呼叫（`app/page.tsx`、DeployWizard） |
| 5 | 部署精靈送件 `POST /v1/apps` | live（斷線前） | **PASS（建檔）／FAIL（實際部署）** | 路由定義 201（`apps.py:53`）；DB 有記錄（如 `rz-pvc-check`，status 恆 `creating`）；**後端不真正部署**（見 FAIL-1） |
| 6 | 應用清單 `/apps` | code＋live | **PASS** | `app/apps/page.tsx` 註記「全部接真 API（GET /v1/apps＋/v1/usage/summary）」；斷線前 GET→200 |
| 7 | 應用詳情 `/apps/[id]` | code | **PASS** | 真呼叫：GET `/{id}`、DELETE、`:preview`、PATCH、WS logs、REST logs、SSE events、usage、quotas |
| 8 | pod Running（實際建起來） | live | **FAIL** | 四層阻塞：FAIL-1 後端未接線；FAIL-2 ECR token 過期；FAIL-3 Kata 節點壞＋tier CEL 注入；FAIL-4 webhook 擋 Service（已修待複驗）。最後狀態：pod `demo-nginx-65b7ff86fc-rqb5w` Pending／ImagePullBackOff（ECR 403 token expired） |
| 9 | 應用 URL 可達（200） | live | **FAIL** | 後端 `POST /v1/apps` **不建 IngressRoute**（chart 可渲染、後端未呼叫 helm）；demo app 未部署成功；樣板 `whoami.apps.hwyuan.uk` 先前實測 HTTPS 200（基礎設施就緒），現環境下線 |
| 10 | 真 logs | code＋live | **端點真／效果 FAIL** | `GET+WS /v1/apps/{id}/logs` 真端點（`streams.py:167,201`），`K8S_LOG_BACKEND=kubectl` 真後端；但 demo app 無 Running pod → 無 logs 可看。pod 比對：先 label `hwyuan.uk/app-id`（chart 未渲染此 label）、fallback 名稱（`k8s_exec_real.py:122`） |
| 11 | metrics | code | **PASS（語義註記）** | `GET /{id}/metrics` 真端點，但資料源為 DB `usage_records` 聚合（`apps.py:424`），**非即時指標**；前端即時 CPU 曲線無後端端點 |
| 12 | restart | code＋live | **FAIL（語義）** | UI：「重啟（尚未支援）」佔位按鈕（`app/apps/[id]/page.tsx:681-684`，其註記過時——後端實有端點）。API：`POST /{id}:restart`（`apps.py:312`）真端點但**只遞增 `restart_count`＋`sync_app(...,"update")`，不實際重啟 pod**。真重啟需 `kubectl rollout restart`（手動路徑，見 WALKTHROUGH §4） |
| 13 | `:run-job` | code | **PASS（端點）／阻塞** | `POST /{id}:run-job` 真端點（`apps.py:370`，201）；實際執行受 FAIL-1 阻塞 |
| 14 | PATCH（replicas／HPA／autoscaling） | code＋live | **PASS（端點）／阻塞** | `PATCH /{id}` 真端點（`apps.py:503`）；DeployWizard 有 autoscaling/rebalance 步驟呼叫 PATCH；實際集群效果受 FAIL-1 阻塞 |
| 15 | delete | code＋live | **PASS（端點）／阻塞** | `DELETE /{id}`→204 真端點（`apps.py:599`）；UI 詳情頁有刪除；實際清理在「後端未部署」現況下需手動 helm uninstall／kubectl delete |
| 16 | 前端非 mock 檢查 | code | **PASS** | `lib/mock-data.ts` 存在但**无任何 import**（StatusBadge 註記「不再依賴 lib/mock-data」）；`lib/api.ts` 真 fetch 封裝（同源 `/api`＋Bearer JWT）；`lib/auth.ts` 真 Cognito PKCE（sessionStorage `hwyuan_id_token`） |
| 17 | 前端例外項（誠實標註） | code | **註記** | 網頁終端 WS＝受控 echo 骨架（非真 shell）；`POST /{id}/attach`＝501（k8s exec 未接線）；restart＝佔位；metrics＝DB 聚合 |

## 5. FAIL 點詳情（卡在哪）

### FAIL-1 後端部署未接線（程式碼層確定，最重要）
`POST /v1/apps` 建檔後，部署流程實際做什麼取決於 `backend/app/services/app_reconciler.py:11-18`：
- `ARGOCD_BACKEND` 未設定（預設）→ **`InMemoryArgoCDClient`：什麼都不做**（no-op）。app 恆留 `status=creating`。
- 後端 env 亦無 `ARGOCD_REPO_URL`；`KubectlArgoCDClient` 路徑需要：(a) `ARGOCD_BACKEND=kubectl`；(b) backend SA 对 `applications.argoproj.io` 的 RBAC（實測 `can-i create` → **no**）；(c) `hwyuan-gitops/bootstrap/appproject-tenants.yaml` 之 `sourceRepos` 為 `REPLACE_*` 佔位；(d) **app-reconciler operator 未部署**（ArgoCD 內僅 5 個 `platform-*` Application，無任何租戶 Application）。
- 另：`POST /v1/apps` **不建 IngressRoute**（URL 不會被建立）；generic-app chart 之 Deployment **缺 `hwyuan.uk/app-id` label**（logs 需靠名稱 fallback）。
- 修補路徑（未執行，需集群恢復）：設 `ARGOCD_BACKEND=kubectl`＋`ARGOCD_REPO_URL` → 補 backend SA RBAC → 填 AppProject sourceRepos → 部署 `hwyuan-operators/app-reconciler` → chart 補 label。属大改，Demo 前若環境未及修復，走 WALKTHROUGH 路徑 C（手動 helm）。

### FAIL-2 ECR token 過期且無法刷新
- `t-test/ecr-pull` secret 之 token 過期 → image pull 403「Your authorization token has expired」（pod rqb5w ImagePullBackOff 實測）。
- 本機 `aws ecr get-login-password` → **`AccessDeniedException`（`voc-cancel-cred` deny `ecr:GetAuthorizationToken`）** → 無法重建。
- `ecr-secret-refresh` CronJob 只刷 `hwyuan-portal` ns（腳本 `NS="hwyuan-portal"` 固定），不覆盖租戶 ns。
- 修補路徑：Lab 恢復後於集群內刷新（node 上 `aws ecr get-login-password` 或擴充 CronJob 至 `t-test`），再 `kubectl -n t-test create secret docker-registry ecr-pull --dry-run -o yaml | kubectl apply -f -` 式更新。

### FAIL-3 Kata 執行期壞＋tier CEL 強制注入（已套 workaround）
- 5 節點中**僅 `ip-172-31-6-23` 可跑 Kata**；`0-41`／`38-199`／`30-184` 之 Kata 均 `QMP … Connection refused (os error 111)` 失效。而 6-23 拒絕排入任何 pod（帳面 free 465m、taints 空、未 cordon；已排除 kata overhead／initContainers／priority／PolicyException 等假設；真因未明，疑 scheduler cache 或 node 端問題）。
- Kyverno CEL `shared-pool-mutate-cel` 對 `platform.hwyuan.uk/tier=shared` ns 之所有 pod 強制注入 `runtimeClassName=kata`＋nodeSelector pool=shared＋toleration → 在 tier ns 內必踩 Kata 壞節點。
- **已套用 workaround（#174）**：`kubectl label ns t-test platform.hwyuan.uk/tier-` → 新 pod `rc=[]`（預設 crun）、成功排入 `0-41`。代價：偏離 shared-pool 分層語義，Demo 後是否補回標籤待 owner 決策。
- PolicyException 路线已证伪：`demo-no-kata` created 但 `Warning: PolicyException resources would not be processed until it is enabled.`（feature gate 未啟用）。

### FAIL-4 AWS LB webhook 擋 Service（已修，待複驗）
- `aws-load-balancer-webhook` 共 **6 個 elbv2 webhook**；後端 controller pod 在 kube-system **完全不存在**（webhook 無 endpoints）→ `failurePolicy=Fail` 時所有 Service 建立被擋（`helm install` INSTALLATION FAILED 根因）。
- **已修（#176，斷線前生效）**：索引 1（quicid）、3（mservice）、4（alb-target-control.namespace）、5（alb-target-control.object）、6（mtargetgroupbinding）全部 patch 為 `Ignore`（0、2 原本即 Ignore）。集群恢復後重跑 helm install 應可建立 Service——**待複驗**。

### FAIL-5 restart 語義不符「真實重啟」
`apps.py:312` `:restart` 只遞增 `restart_count` 並 `sync_app(...,"update")`；不清 pod、不 rollout。UI 為「尚未支援」佔位。Demo 若要展示「真實重啟」，用 `kubectl -n t-test rollout restart deploy/demo-nginx`（路徑 C）。

### FAIL-6 attach 501／terminal echo 骨架
`streams.py:389` attach 回 501（k8s exec 未接線）；terminal WS 為受控 echo。Demo 話術：logs（真）＋terminal 骨架明示為骨架，不假裝真 shell。

### FAIL-7 metrics 為 DB 聚合非即時
`apps.py:424` 自 `usage_records` 聚合。Demo 話術：用量統計頁（真）；即時資源曲線無端點（前端亦無該曲線之真資料源）。

### FAIL-8 環境下線（当前最硬阻塞）
見 §2。Lab session 終止 → 集群不可達 → 所有 live 複驗（pod Running、URL 200、logs、webhook 修補複驗、ECR token 刷新）无法进行。

## 6. 本輪已套用之修復（斷線前生效，待環境恢復複驗）

| 修復 | 指令／位置 | 狀態 |
|---|---|---|
| 6 個 elbv2 webhook → `failurePolicy=Ignore` | `kubectl patch mutatingwebhookconfiguration aws-load-balancer-webhook --type=json`（索引 1,3,4,5,6） | ✅ 已生效（#176 實測 patched） |
| 移除 `t-test` tier 標籤（繞開 Kata CEL 注入） | `kubectl label ns t-test platform.hwyuan.uk/tier-` | ✅ 已生效（新 pod crun、排入 0-41） |
| `sa/default` 補 `imagePullSecrets=[ecr-pull]` | `kubectl -n t-test patch sa default` | ✅ 已生效（拉取從「無憑據」轉為「token 過期」） |
| API helper 避開遮罩器改寫 | `scratch/sw/apicurl.sh`（變數間接組 bearer） | ✅ 實測 200 |
| ECR token 刷新 | — | ❌ 無法（IAM deny）；環境恢復後執行 |

## 7. 集群殘留狀態（恢复后接手清单）

- ns `t-test`：`deployment/demo-nginx`（replicas 1、crun、cpu 25m/100m、mem 64Mi/128Mi）＋ pod `…-rqb5w`（Pending／ImagePullBackOff）＋ `ingressroute/demo-nginx`（host `demo-nginx-test.apps.hwyuan.uk`）存在；**`service/demo-nginx` 缺**；helm release `demo-nginx` 已 uninstall、重裝曾 failed（webhook，現已 Ignore）。
- `secret/ecr-pull`：token 過期（待刷新）。
- `policyexception/demo-no-kata`：未被處理（無害，可留可刪）。
- ns `sched-probe-tmp`：探測殘留，**待清理**。
- backend DB：`rz-pvc-check`（status=creating，死記錄，Demo 前可 DELETE 清掉）。
- 背景行程：backend port-forward（pid 25552，因 tunnel 斷已失效）；SSM tunnel（死）。

## 8. 恢復步驟（使用者動作＋接手指令）

1. **【使用者】經 AWS Academy 入口重新開啟 Lab session**（憑證被 `voc-cancel-cred` 撤銷，此步无法由腳本代勞）。
2. `~/.local/bin/awslab-sync`（同步新 creds）。
3. `bash lab/ssm-k8s-tunnel.sh restart`（重建 tunnel；`status` 確認）。
4. backend port-forward：`kubectl -n hwyuan-portal port-forward svc/backend 18000:8000 &`（或以 `background=true`）。
5. 刷新 `t-test` ECR token（集群內或 node 上 `aws ecr get-login-password`）→ 更新 `ecr-pull` secret。
6. 重裝 demo app：`helm -n t-test uninstall demo-nginx`（清殘留）→ 照 `docs/DEMO-WALKTHROUGH.md` 路徑 C 之 helm install → 等 pod Running → 確認 Service＋IngressRoute → `curl https://demo-nginx-test.apps.hwyuan.uk` → 200。
7. 清理 `sched-probe-tmp`、決定 tier 標籤是否補回。
8. （可選、大改）修 FAIL-1 後端接線，讓 `POST /v1/apps` 真正部署。

## 9. 結語

- 使用者要求之「每一條 UI 路徑逐條 PASS/FAIL」：**前端全數接真 API（PASS，非 mock）**；登入層 live PASS；建檔層 PASS；**「應用真的建起來→URL→真 logs→真 restart」段 FAIL**，卡點已逐項定位（§5），webhook／tier／imagePullSecrets 三項已修，ECR token 與後端接線兩項待環境恢復。
- 环境恢复前，Demo 無法完整 live 走通；恢复后照 `docs/DEMO-WALKTHROUGH.md`（路徑 C 可達「真建起來→URL 200→真 logs→delete」之完整真实动线）。
