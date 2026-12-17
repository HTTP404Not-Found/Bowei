# WORKPKG-RD｜Demo 四條動線現狀審計（唯讀）

- 日期：2026-12-17（Asia/Taipei）
- 範圍：① S3 介紹網站（cloud.hwyuan.uk）② Docker 部署→使用 ③ 反向代理 ④ 帳號管理
- 方法：K8s/AWS/CLI 實測 ＋ 端點 curl/dig/openssl 探測 ＋ 程式碼與 docs 交叉比對 ＋ DB 實查。全程唯讀，未修改任何資源。
- 環境：KUBECONFIG=lab/kubeconfig.yaml（5 nodes 全 Ready，v1.37.3+rke2r1）；AWS_PROFILE=hwyuan（account 175827184138，role voclabs）。

## 總判定

使用者說「全部都沒有」**不完全成立**。實際狀態是：**底層基礎設施大部分存在且部分可用，但四條動線各自斷在最後一哩**：

| 動線 | 現在能不能走 | 一句話結論 |
|---|---|---|
| ① 介紹網站 | ⚠️ 內容在、 publicly 不可達 | S3 website endpoint 已 200，但 cloud.hwyuan.uk 無 DNS、無 ingress； terraform（CloudFront）未 apply |
| ② 部署→使用 | ❌ 斷 | 401 只是表層；reconciler 是 memory 後端、ArgoCD 0 個 Application、backend 無 RBAC、DB 空 —— 建 app 永遠不會產生 pod |
| ③ 反向代理 | ⚠️ 部分可用 | Traefik+NLB+萬用 DNS 已通（whoami.apps 200），但 NLB 2/4 target 不健康、*.apps 憑證是自我簽章、admin 後端 service 不存在 |
| ④ 帳號管理 | ⚠️ 後端通、前端斷 | Cognito 池+hosted UI signup 可用；前端登入頁因 build-time 變數未注入而渲染成 dev-mode；無邀請功能；DB ephemeral |

---

## ① S3 介紹網站（cloud.hwyuan.uk）

### 現狀（能不能走：內容存在，網域名稱不可達）

**已存在：**
- `hwyuan-site/site/` 內容完整：index.html、architecture.html、status.html、status-report.html、404.html、assets/。
- S3 bucket `hwyuan-site-ky-175827184138`（us-west-2，2026-12-16 建立）：26 個物件、750,894 bytes；已設 website configuration（index/404）＋ public-read policy；無 public access block。
- Website endpoint 實測 **HTTP 200**：
  `http://hwyuan-site-ky-175827184138.s3-website-us-west-2.amazonaws.com/`（title「hwyuan Cloud｜把 Docker 映像變成網址」）。
- ns `site-demo`：pod `hwyuan-site`（nginx:1.27-alpine）Running；svc NodePort 80→30082。NodePort 從節點公網 IP 實測 200（34.209.25.114、44.247.53.84）。

**缺口：**
- `cloud.hwyuan.uk` **無任何 DNS 記錄**（dig A/CNAME 皆空；父網域 hwyuan.uk NS 在 Cloudflare，zone id 9e29dba065c1687ac5da88dca57c0ff2）。
- site-demo ns **無任何 ingress/ingressroute**（`kubectl get ingress,ingressroute -n site-demo` → No resources found）。
- `hwyuan-site/terraform/` **無 .tfstate → 未 apply**；其設計（私有 S3＋CloudFront OAC＋ACM）與實際 bucket（public read＋website config）**相反**，實際 bucket 应为手動/KY 輪建立（UNVERIFIED 來源）。
- ACM 無 cloud.hwyuan.uk 憑證；CloudFront `list-distributions` → AccessDenied（voclabs 權限）。
- `.github/workflows/deploy.yml` 的部署 Variables（SITE_DEPLOY_ROLE_ARN 等）皆 placeholder；IAM OIDC provider 未建 → CI/CD 路徑未就緒。

### 修法步驟（優先順序）

1. **P0（最快，5 分鐘，純 DNS）**：Cloudflare 為 hwyuan.uk 加 CNAME `cloud` → `hwyuan-site-ky-175827184138.s3-website-us-west-2.amazonaws.com`。注意：S3 website endpoint 不支援自訂網域 HTTPS；若 Cloudflare proxy 開啟（橘雲）可用 Flexible SSL 在边缘提供 HTTPS，否則只能 http。環境無 Cloudflare API token（僅 `hwyuan-infra/terraform/dns/import.sh` 引用變數名），需人工到 Cloudflare dashboard 操作。
2. **P1（過渡，集群內）**：利用**已存在**的 `*.apps.hwyuan.uk` 萬用 DNS（Route53 ALIAS → NLB → Traefik，實測 whoami.apps 200），新增一條 IngressRoute/Ingress host `site.apps.hwyuan.uk` 指向 site-demo 的 svc。斷點：Traefik 現用自我簽章憑證（見③），瀏覽器會警告；要正式憑證需先解決③的 TLS。注意 `cloud.hwyuan.uk` 不是 `apps.hwyuan.uk` 的子網域，萬用記錄**不覆蓋** cloud.hwyuan.uk，此選項只能放在 *.apps 下。
3. **P2（正式，被阻塞）**：apply `hwyuan-site/terraform/`（CloudFront＋OAC＋ACM）。阻塞點：(a) voclabs role 對 cloudfront 無權限（list 已 AccessDenied）；(b) ACM DNS 驗證需寫 Cloudflare 記錄（無 token）。需換有權限的 credentials ＋ Cloudflare API token。
4. **P3**：補 IAM OIDC provider ＋ 填 deploy.yml Variables，打通 GitHub Actions 自動部署。

---

## ② Docker 部署→使用

### 完整路徑與斷點

預期鏈路：前端商店（console.hwyuan.uk）→ Cognito 登入取 token → `POST /v1/apps` → backend 寫 DB＋分配 subdomain → `app_reconciler.sync_app()` → ArgoCD Application → GitOps repo → K8s Deployment → pod Running → IngressRoute/DNS → HTTP 200。

**逐環實測：**

| 環節 | 狀態 | 證據 |
|---|---|---|
| 前端可達 | ✅ | console.hwyuan.uk → 200（ALB → console-tg-http:30090）；同源代理正常：`/api/health`→200、`/api/v1/apps`→401 |
| 登入取 token | ❌ **斷點 A** | 前端 login 頁存在但渲染成 **dev-mode（貼 token）**：頁面無任何 amazoncognito 引用。原因：Cognito 設定是 **build-time ARG**（frontend/Dockerfile:18-20 `NEXT_PUBLIC_COGNITO_DOMAIN/CLIENT_ID/SCOPES`），部署的 image 未注入（deploy env 只有 BACKEND_URL；repo 內無任何 build script 傳這些 ARG） |
| 後端驗 token | ✅（設計如此） | `/v1/apps` 無 token → 401「缺少bearer token」；`auth.py:85-105` 的 X-Test-Sub fallback 僅 APP_ENV≠production，現為 production → **401 是正確行為，不是 bug** |
| 建 app 寫 DB | ⚠️ | `POST /v1/apps`（apps.py:163）→ allocate_subdomain → sync_app。但 DB 是 **ephemeral sqlite**（`DATABASE_URL=sqlite:////tmp/dev.db`）；實查：22 tables、**tenants=[]、apps=[]**（完全空） |
| Reconciler | ❌ **斷點 B** | backend deployment **未設 `ARGOCD_BACKEND`** → 預設 memory 後端 → 不会建立任何真實 ArgoCD Application |
| ArgoCD | ❌ **斷點 C** | `kubectl get applications.argoproj.io -A` → **0 個**；argocd-cm `repositories` 空；argocd-server 無 ingress；gitops repo 內無 tenant app manifests |
| RBAC | ❌ **斷點 D** | `kubectl auth can-i create applications.argoproj.io --as system:serviceaccount:hwyuan-portal:default` → **no**；無 portal clusterrolebinding → 即使切 kubectl backend 也建不了 Application |
| DNS/路由 | ⚠️ | `*.apps.hwyuan.uk` 萬用 ALIAS 已存在（→NLB），subdomain 理論上可解析；但 `services/subdomains.py` **只寫 DB**，無任何 k8s ingress/DNS 寫入；dns router 存在但 `ROUTE53_BACKEND` 未設 → in-memory |
| 手動對照組 | ✅ | demo/test-app 的 whoami 手動部署後，whoami.apps.hwyuan.uk → 200（含 IngressRoute）→ 證明「pod→Traefik→公網」下半段是通的 |

**結論：401 不是唯一斷路，甚至不是主要斷路。** 主要斷路是部署執行鏈整段缺失（B/C/D）＋前端拿不到 token（A）＋DB 不持久。

### 修法步驟（優先順序）

1. **P0**：重建 frontend image，帶 `--build-arg NEXT_PUBLIC_COGNITO_DOMAIN=https://hwyuan-console.auth.us-west-2.amazoncognito.com NEXT_PUBLIC_COGNITO_CLIENT_ID=43imsqu445q9202lagpnidgnu1 NEXT_PUBLIC_COGNITO_SCOPES=openid+email+profile`（client 已存在、callback https://console.hwyuan.uk/login、implicit flow、AllowAdminCreateUserOnly=false → signup 可用）。login/page.tsx 程式碼已支援，只差變數。
2. **P1**：打通 reconciler：(a) 建 ArgoCD repository＋tenant app manifests；(b) backend SA 補 RBAC（create/get applications.argoproj.io）；(c) 設 `ARGOCD_BACKEND=kubectl`（或 kubernetes）＋ `ARGOCD_REPO_URL`。
3. **P2**：DB 持久化（sqlite → PVC 或換 PostgreSQL），否則重啟即丟所有 tenant/app 資料。
4. **P3**：subdomain 落地：設 `ROUTE53_BACKEND=boto3`（main.py lifespan 已支援）＋ 在 reconcile 流程建立 per-app IngressRoute（目前完全沒有這段程式碼）。

---

## ③ 反向代理

### 現狀（部分可用）

**已存在且可用：**
- Traefik v3.8.2 ×2 pods Running（helm traefik-43.3.0），entrypoints web=:8000 / websecure=:8443。
- **Route53 `*.apps.hwyuan.uk` 萬用記錄已存在**：A ALIAS → `hwyuan-apps-nlb-2afb41ee0a1b3723`（手動建的 NLB，TCP 80/443 → NodePort 30879/30091）。
- 有路由的 host（實測）：
  - `whoami.apps.hwyuan.uk` → IngressRoute（test-app）→ **200** ✅
  - `cert-demo.apps.hwyuan.uk`、`nginx-alice.apps.hwyuan.uk`、`jf-live.apps.hwyuan.uk` → IngressRoute 存在
  - `console.hwyuan.uk` → ALB → console-tg-http:30090（前端）→ 200，憑證正確 ✅
  - `admin.hwyuan.uk` → ALB rule `authenticate-cognito`（operators 池）→ 302 到 hosted UI ✅（ALB 層）
  - `grafana.hwyuan.uk` → ALB → monitoring ingress → 200（`-k`）⚠️

**斷點：**
1. **NLB target 2/4 不健康**：traefik-80/443 與 admin-tg 的 target 中，172.31.0.41、172.31.30.184 unhealthy（FailedHealthChecks）。根因已定案：traefik svc `externalTrafficPolicy=Local` ＋ traefik pods 只在 ip-172-31-6-23、ip-172-31-38-199 兩節點 → 無 pod 的節點健康檢查必失敗。（功能上仍可用，NLB 會避開 unhealthy target，但冗餘度差。）
2. **traefik svc EXTERNAL-IP `<pending>`**：rke2 CCM service-lb-controller 停用、無 external AWS LB controller → NLB/ALB 全是手動建（lab/NLB-DNS-TEST.md 工作包 BN 記錄）。`kubectl apply` 一個 LoadBalancer svc 永遠不會拿到 ELB。
3. **TLS 全面缺口**：traefik ns 無任何 TLS secret、無 cert-manager → `*.apps` 出示 **TRAEFIK DEFAULT CERT**（自我簽章，openssl 實測）。ACM `apps.hwyuan.uk` 憑證（e7a46fb9）**SAN=null，不含 `*.apps` 萬用** → 就算匯入也覆蓋不了子網域；需重簽含 `*.apps.hwyuan.uk` SAN 的憑證（terraform tfvars.example 原本 desired 有萬用，實際簽出來沒有）。
4. **admin 動線後半段斷**：admin Ingress backend 指向 `traefik-admin:8443`，但 **`traefik-admin` service 不存在**（traefik ns 只有 traefik＋web-redirect-blackhole）；gitops 註記該 Deployment「不在工作包範圍內／placeholder」。ALB Cognito 通過後無後端可達。
5. **grafana 憑證不符**：出示 console.hwyuan.uk 憑證（SAN 只有 console＋admin），curl 不加 `-k` → TLS 驗證失敗 000。
6. `hwyuan-portal`、`site-demo` ns 無任何 ingress。

### 修法步驟（優先順序）

1. **P0**：traefik svc `externalTrafficPolicy: Local → Cluster`（或把 traefik 改成跨全部 5 節點）→ NLB target 全綠。一行 patch。
2. **P1**：TLS：重簽 ACM 憑證含 `*.apps.hwyuan.uk` SAN（或改裝 cert-manager＋Let's Encrypt DNS-01，Route53 zone 就在本帳號）→ 建 TLS secret 給 Traefik。同時補 grafana.hwyuan.uk 的憑碼（SAN 或獨立憑證）。
3. **P2**：admin 動線：要嘛建 traefik-admin Deployment/Service（hostNetwork 8443，gitops 已有 Ingress＋middleware），要嘛把 admin Ingress backend 改指主 traefik。
4. **P3**：文件化「NLB/ALB 為手動產物」的事實，或引入 AWS Load Balancer Controller 讓 svc 自动管理（大哉問，非 demo 必需）。

---

## ④ 帳號管理

### 現狀（後端通、前端斷）

**已存在：**
- Cognito 兩池：`hwyuan-tenants`（hosted UI domain `hwyuan-console.auth.us-west-2.amazoncognito.com`；5 個使用者全 CONFIRMED；client `43imsqu445q9202lagpnidgnu1`，code＋implicit，callback `https://console.hwyuan.uk/login`）；`hwyuan-operators`（1 個使用者；client `78pnhqbog7fsfcla5aqpkcou9p`，供 ALB admin 用）。
- Hosted UI 實測：`/login` → 302 → **200**；`/signup` → **200**；`AllowAdminCreateUserOnly=false` → **自助註冊可用**。
- 前端**有登入頁**（`app/login/page.tsx`，含 Cognito implicit flow 程式碼＋dev-mode 貼 token 後備）。
- Backend JWT 驗簽已接（auth.py：JWKS verifier、require_operator）；`POST /v1/tenants` = first-login 建租戶（綁 cognito_sub，含 username 重複/已建租戶錯誤處理）。
- ALB `admin.hwyuan.uk` 層 authenticate-cognito 正常（302 → operators hosted UI）。

**缺口：**
1. **前端拿不到 Cognito 設定**（同②斷點 A）：login 頁實際渲染 dev-mode，使用者無法從 UI 注册/登入 → 「帳號管理」對終端使用者等於不存在。
2. **無邀請功能**：backend＋frontend grep 無 invite；現有使用者靠手動 `aws cognito-idp admin-create-user`（lab/COGNITO-TEST.md:31）。
3. **API 無 `/v1/auth` 類端點**：23 個 router 全為資源型（/v1/tenants、/v1/apps、/v1/account/verification…）；認證完全委由 Cognito（JWT bearer）＋ALB OAuth，**這是設計現狀，不算缺陷**，但文件應明示。
4. **DB ephemeral 且空**：sqlite /tmp/dev.db，tenants=[] → 就算登入成功，first-login 建租戶的資料重啟即丟。
5. Cognito 池由 terraform/手動建立，IAM OIDC provider 未建（無 IRSA）→ backend 用匿名 credentials 打 Cognito（lab 環境可接受，正式環境是問題）。

### 修法步驟（優先順序）

1. **P0**：同②P0 —— frontend image 注入 `NEXT_PUBLIC_COGNITO_*` 後重建，登入/注册動線即通（hosted UI 已就緒）。
2. **P1**：DB 持久化（同②P2），確保 tenant 註冊資料存活。
3. **P2**：若 demo 需要「邀請」：要嘛用 Cognito 原生 admin-create-user＋invitation（一行 CLI），要嘛在 backend 加邀請端點（新的工作包）。
4. **P3**：文件註明「認證 = Cognito JWT，無 /v1/auth 端點」的架構決策，避免下一個稽核者誤判。

---

## 跨動線備註

- **UNVERIFIED 事項**：S3 bucket 建立來源（terraform 無 state 且設定相反）；CloudFront 是否完全不存在（list 被拒）；Cloudflare NS 委派細節（無 API token 直查，但 whoami.apps 解析成功推定已設）；ALB Cognito 登入成功後的完整 admin 鏈（traefik-admin svc 已確認缺失，推論不可達但未實測登入後行為）；test-app/whoami 一個 Error pod（17 restarts）原因未查。
- **凭據安全**：本報告不含任何 token/secret；Cognito client ID 為 public client 公開值。
- 相關文件：lab/NLB-DNS-TEST.md（工作包 BN）、lab/COGNITO-TEST.md、docs/NEXT-ACTIONS.md §16（P1 #17/#18 未做）、hwyuan-site/STATUS.md（cloud.hwyuan.uk 發布屬 1.65 阻塞）。
