# 工作包 X：platform manifests（1.50／1.6／1.6a／1.6b）（2026-12-16）

> 任務：把 plan 中「未開始」的四個平台層項目做成 repo 內可建置的 Kubernetes manifests，並通過 `kubectl kustomize` 驗證。
> 範圍：只寫 `platform/metrics-server/`、`platform/alb-controller/`、`platform/traefik-admin/`、`platform/traefik-security/`（第四個目錄為本包自定名，承接 1.6b）、本檔。未改任何既有 platform 目錄、STATUS-MATRIX.md、docs/INDEX.md、docs/結案報告*。
> 環境限制：AWS Learner Lab 憑證已撤、叢集 API timeout——**本包未呼叫 aws CLI、未對叢集做任何操作**；只用 `helm template`（離線渲染）與 `kubectl kustomize`（不需叢集）。不申請外部帳號。
> 全域規則：繁體中文臺灣用字；secret 一律 placeholder，不寫入金鑰、密碼、權杖；不做對外動作。

## 一、四項狀態總表

| 任務 | 优先級 | 新目錄 | repo 內完成度 | 状态 |
|---|---|---|---|---|
| 1.50 metrics-server 與 HPA 驗證 | P1 | `platform/metrics-server/` | manifests 完成、kustomize 通過 | 部分（DoD 的 `kubectl top`／HPA 實測需叢集，【未 apply】） |
| 1.6 console ALB＋WAF | — | `platform/alb-controller/` | controller manifests＋console Ingress 範例完成、kustomize 通過 | 部分（WAF／listener 規則屬 Terraform 職責；【未 apply】） |
| 1.6a 營運後台 HTTPS 登入與 Traefik-admin | **P0** | `platform/traefik-admin/` | admin Ingress＋basicAuth／限流／chain middleware＋CRD 完成、kustomize 通過 | 部分（Cognito／ALB 規則／SSM 屬 repo 外；Traefik-admin 實例 Deployment 不在本包範圍；【未 apply】） |
| 1.6b 反向代理安全設定 | **P0** | `platform/traefik-security/` | headers／rateLimit／buffering／ipAllowList／chain middleware 完成、kustomize 通過 | 部分（TLS 最低版本、trustedIPs、dashboard 不對外等屬既有 `platform/traefik` 靜態配置，本包不得修改；【未 apply】） |

四項皆為「repo 端完成、未 apply」——符合工作包限制（不能連叢集）。DoD 中標 `[待實測]` 的項目（Kata Pod 用量、HPA 擴縮、OIDC 後台登入、securityheaders 檢查）全部依賴可用叢集與網路，本包無法執行。

## 二、逐項細節

### ① 1.50 metrics-server（`platform/metrics-server/`）

DoD 原文（tasks.md L250）：RKE2 內建 metrics-server 正常；Kata Pod 的 CPU／記憶體用量可由 `kubectl top` 取得 `[待實測]`；測試應用在壓測下由 HPA 擴縮。

- 檔案：`kustomization.yaml`、`manifests.yaml`、`values.yaml`
- 產生方式：`helm template` 離線渲染（chart `metrics-server` 3.14.0，app v0.9.0，helm repo `https://kubernetes-sigs.github.io/metrics-server/`），完整指令記錄於 `manifests.yaml` 檔頭註解，可重現。
- 渲染參數：`--namespace kube-system --set replicas=1 --set "args={--kubelet-insecure-tls}" --set resources.requests.cpu=100m --set resources.requests.memory=200Mi --set nodeSelector/tolerations（控制節點）--set apiService.insecureSkipTLSVerify=true`
- 資源內含（kustomize build 實測）：ServiceAccount×1、ClusterRole×2、ClusterRoleBinding×2、Role×0（RBAC 以 ClusterRole 表達）、RoleBinding×1、Service×1、Deployment×1、APIService×1 → DoD 要求的 Deployment／APIService／ServiceAccount／RBAC 四類齊全。
- `--kubelet-insecure-tls` notes：已寫入 `manifests.yaml` 檔頭與 `values.yaml`。【推定】理由：RKE2 kubelet 使用自有 CA，chart 預設不帶此 arg；lab 環境無可用憑證分發機制。**注意【不確定】**：RKE2 v1.37 是否內建 metrics-server 未連叢集確認；若已內建，apply 前須先確認同名 APIService `v1beta1.metrics.k8s.io` 衝突处理方式（停用其一）。
- replicas=1：DoD 未要求 HA，取 chart 預設；【推定】。

### ② 1.6 console ALB＋WAF（`platform/alb-controller/`）

DoD 原文（tasks.md L110）：`console.hwyuan.uk` → ALB（ACM）→ 工作節點 console entrypoint → 控制節點 console；`/api/*` 去前綴轉 portal-api；ALB listener 規則與 Traefik 都拒絕 `/admin*`、`/api/v1/admin/*`；WAF 管理規則與速率規則啟用；租戶子網域無法經 ALB 存取 console。

- 檔案：`kustomization.yaml`、`manifests.yaml`、`values.yaml`、`console-ingress-example.yaml`（範例預設不啟用，與 velero 慣例一致）
- 產生方式：`helm template eks/aws-load-balancer-controller`（chart 3.8.0）＋`--include-crds`（必要：不加時 0 個 CRD，缺 `ingressclassparams.elbv2.k8s.aws`／`targetgroupbindings.elbv2.k8s.aws` 會導致 apply 失敗）。完整指令記錄於 `manifests.yaml` 檔頭。
- 資源內含（kustomize build 實測）：CRD×7（3 個 elbv2 + 3 個 Gateway API + 1 個 gateway 相關；Gateway API CRD 本專案未用，保留原因【推定】：chart 預設一併渲染，刪除需改渲染流程）、ServiceAccount×1、RBAC×4、Service×1、Deployment×1、IngressClassParams×1、IngressClass×1（`alb`）、MutatingWebhookConfiguration×1、ValidatingWebhookConfiguration×1。
- IRSA：ServiceAccount annotation `eks.amazonaws.com/role-arn: arn:aws:iam::REPLACE_ACCOUNT_ID:role/hwyuan-alb-controller`（placeholder，實際部署前替換）；另加 `hwyuan.uk/task: "1.6"` 標記。
- region `us-west-2`：【推定】，依據 `platform/velero/values.yaml` 記載之 lab region。clusterName 用 `REPLACE_CLUSTER_NAME` placeholder（repo 內無權威值；注意 `platform/cluster-autoscaler/manifests.yaml:165` 仍是 chart 預設 `eu-west-1`，屬既有目錄問題，本包不得修改，僅記錄）。
- **webhook Secret 已剔除**：chart 渲染會產生 `Secret/aws-load-balancer-tls`（含 `tls.key`），依「不寫入金鑰」規則自 `manifests.yaml` 移除（kustomize build 實測 `kind: Secret` 數量＝0、無任何 PRIVATE KEY 字樣）。【不確定】剔除後 webhook 是否仍能起：chart 在 `enableCertManager: false` 時需要該 Secret 提供 serving cert；實際部署應改 `enableCertManager: true`（需 cert-manager）或由維運端以 Secret 注入，已在 `values.yaml` 註明。
- console Ingress 範例（`console-ingress-example.yaml`，【未 apply】【推定】）：`kubernetes.io/ingress.class: alb`＋`alb.ingress.kubernetes.io/scheme: internet-facing`＋`target-type: ip`＋`group.name: hwyuan-console`＋`listen-ports: [{port: 443, protocol: HTTPS}]`；規则：`console.hwyuan.uk` → `/api`（PathType Prefix，service `portal-api`:8000）、`/`（service `console-frontend`:80）；`ssl-redirect: "true"`。service 名稱為 placeholder，底定後取消 kustomization 註解啟用。
- **repo 邊界（Terraform 職責，不在本包）**【推定，依據 architecture.md L44】：ALB listener 規則、`authenticate-cognito`、WAF WebACL（管理規則＋速率規則）、ACM 憑證、Cognito 帳號池。WAF 具體建議（【推定】，供 Terraform 側參照）：WebACL 加 `RateLimitStatement`（如 2000 req/5min per IP）、管理規則拒絕含 `\/admin`、`\/api\/v1\/admin` 路徑（RuleAction allow＋scope-down 規則或 AWS Managed Rules 組合，細節不確定）、只允許 Cloudflare/既有入口来源【待確認】。
- DoD「租戶子網域無法經 ALB 存取 console」：本範例 Ingress 只綁 `console.hwyuan.uk` host rule，未列租萬用網域；是否另需 listener 預設規則取捨屬 Terraform 側，【不確定】。

### ③ 1.6a 營運後台 HTTPS 登入與 Traefik-admin（`platform/traefik-admin/`）

DoD 原文（tasks.md L112）：Traefik-admin 以 hostNetwork 在控制節點監聽 8443（自簽憑證），SG 只允許 ALB；ALB `admin.hwyuan.uk` 先 `authenticate-cognito`（營運者帳號池）再以 HTTPS 轉送；未登入導向登入頁、租戶帳號登入不了；後台提供營運畫面、`/api/v1/admin/*`、Argo CD、Grafana（各自 OIDC `[待實測]`）；kubectl 只能經 SSM（MFA）＋CloudTrail。

- 檔案：`kustomization.yaml`、`middlewares-crd.yaml`、`middlewares.yaml`、`admin-ingress.yaml`、`values.yaml`
- CRD：`traefik.io_middlewares`（取自 traefik chart 43.3.0 之 `crds/traefik.io_middlewares.yaml`，原檔未修改，僅加檔頭註解）。原因：既有 `platform/traefik/manifests.yaml` 不含任何 CRD；【不確定】叢集是否已由其他方式具備此 CRD。若已存在，apply 同名同內容 CRD 為冪等。**此份為 repo 內唯一副本**，`traefik-security` 共用（需先同步本 App 或手動確認 CRD 存在）。
- middleware（`middlewares.yaml`）：
  - `admin-basic-auth`：`basicAuth.secret: admin-basic-auth`（placeholder，指向外部 htpasswd Secret，**密碼不入 Git**；建立方式 `htpasswd -n admin > users.htpasswd`＋`kubectl create secret generic` 已寫註解，【推定】）
  - `admin-rate-limit`：average 30／burst 60／`ipStrategy.depth: 1`（【推定】，DoD：admin 較嚴格）
  - `admin-chain`：basicAuth → rateLimit → `console-security-headers`（跨 App 引用，定義於 traefik-security）
- `admin-ingress.yaml`：Ingress `admin.hwyuan.uk`，annotation `router.entrypoints: websecure`＋`router.middlewares: traefik-admin-chain@kubernetescrd`，backend `traefik-admin`:8443（【推定】placeholder Service）。
- **範圍限制（明文記錄於檔案註解）**：
  - Traefik-admin 獨立實例（hostNetwork 8443＋自簽憑證＋SG）之 Deployment 不在本工作包範圍；本包只提供路由與 auth 防線。【推定】
  - ALB `admin.hwyuan.uk` listener、`authenticate-cognito`、Cognito 帳號池、SSM／IAM Identity Center、CloudTrail → Terraform／AWS 側職責，不在本 repo。
  - 若 admin 路由改由主 traefik 實例承接，需依實際部署調整 entryPoints/service（檔案內已註明）。

### ④ 1.6b 反向代理安全設定（`platform/traefik-security/`）

DoD 原文（tasks.md L114）：依 architecture〈介面定義 16〉設定 TLS 政策、來源 IP 信任範圍、限流、console 的 HSTS／CSP／Cookie、移除平台版本標頭、請求大小與逾時；Traefik dashboard 與 ping 不對外；以 securityheaders 類工具檢查 console 得到預期結果。

- 檔案：`kustomization.yaml`、`middlewares.yaml`、`console-ingress-example.yaml`（範例預設不啟用）、`values.yaml`
- CRD schema 已實查（`traefik.io_middlewares` v1alpha1，Traefik v3.8 世代）：**本版本無 `securityHeaders` middleware**（舊名已移除）；HSTS／CSP／`X-Content-Type-Options` 等一律以 `headers` middleware 表達。`headers` 可用子鍵含 `stsSeconds`、`stsPreload`、`stsIncludeSubdomains`、`forceSTSHeader`、`contentSecurityPolicy`、`contentTypeNosniff`、`frameDeny`、`customFrameOptionsValue`、`customResponseHeaders`、`browserXssFilter`、`referrerPolicy` 等。
- middleware（`middlewares.yaml`，全部【未 apply】）：
  - `console-security-headers`：HSTS（`stsSeconds: 31536000`、`stsIncludeSubdomains`、`forceSTSHeader`）、CSP（保守起始值，【推定】：`default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`）、`frameDeny: true`＋`customFrameOptionsValue: DENY`、`contentTypeNosniff: true`、`browserXssFilter: true`、`referrerPolicy: strict-origin-when-cross-origin`、`customResponseHeaders.Server: reverse-proxy`
  - `console-rate-limit`：average 100／burst 200／`ipStrategy.depth: 1`（【推定】；DoD 之 WAF 速率規則另由 Terraform 設定）
  - `console-request-size`：`buffering.maxRequestBodyBytes: 10485760`（10 MiB）、`memRequestBodyBytes: 2097152`（【推定】）
  - `console-chain`：headers → rateLimit → requestSize
  - `admin-ip-allowlist`：`ipAllowList.sourceRange: [10.0.0.0/8]`（【推定】placeholder VPC CIDR，上線前替換；DoD「可加 WAF IP 白名單」標【待確認】）
- 「移除平台 Server 版本標頭」之限制（明文記錄）：Traefik OSS 的 headers middleware **無法刪除**後端返回之標頭，只能覆寫/新增；後端自身之 Server 標頭須由應用層移除。【不確定】後端是否自帶 Server 標頭（未實測）。此處以覆寫 `Server: reverse-proxy` 处理。
- 「來源 IP 信任範圍」「TLS 最低版本」「dashboard/ping 不對外」「請求逾時」：屬 Traefik entryPoint 靜態配置與既有 `platform/traefik`（本包不得修改）或服務層配置，middleware 無法表達；已在 `values.yaml` 之 `notCovered` 段逐項記錄。既有 `platform/traefik` 現況：`ingressRoute.dashboard.enabled: false`（dashboard 未對外路由）、`--ping=true` 仅 listens 在內部 port【不確定】是否有外部入口，需 3.1a 暴露掃描確認。
- Cookie `__Host-`／`Secure`／`SameSite=Lax`：由應用層設定（architecture.md L548），非 proxy middleware 職責，已記錄。
- `console-ingress-example.yaml`：`console.hwyuan.uk` 套用 `traefik-console-chain@kubernetescrd` 之範例，service 為 placeholder（`portal-api`:8000、`console-frontend`:80，【推定】）。

## 三、驗證輸出（`PATH=$HOME/.local/bin`，2026-12-16）

指令：`kubectl kustomize platform/<dir>`（離線，不需叢集）

| 目錄 | exit | 輸出行數 | 資源清點 | Secret | 金鑰 material |
|---|---|---|---|---|---|
| `metrics-server` | 0 | 249 | SA1／ClusterRole2／CRB2／RB1／Svc1／Deploy1／APIService1 | 0 | 無 |
| `alb-controller` | 0 | 4991 | CRD7／SA1／Role1／ClusterRole1／RB1／CRB1／Svc1／Deploy1／ICP1／IC1／MWC1／VWC1 | 0 | 無 |
| `traefik-admin` | 0 | 2099 | CRD1／Ingress1／Middleware3 | 0 | 無（CRD 描述文字提及 `tls.key` 名稱為字面量，非實際金鑰；已逐行核對） |
| `traefik-security` | 0 | 66 | Middleware5 | 0 | 無 |

- 範例檔啟用測試：將 `alb-controller/console-ingress-example.yaml`、`traefik-security/console-ingress-example.yaml` 加入 kustomization 後 build 亦 exit=0（臨時目錄，未動 repo）。
- 关键行抽查：`metrics-server` 輸出含 `- --kubelet-insecure-tls`（L177）、`kind: APIService`（L231）、`insecureSkipTLSVerify: true`（L243）；`alb-controller` 輸出含 `REPLACE_ACCOUNT_ID`×1、`REPLACE_CLUSTER_NAME`×1。
- helm 渲染（產生 manifests 用）：`helm template` 全部 exit=0；`helm version` v4.3.3+gcd79a89；chart：metrics-server 3.14.0（app v0.9.0）、aws-load-balancer-controller 3.8.0、traefik 43.3.0（僅取 crds）。
- 未執行：`kubectl apply`、`aws` CLI、任何叢集呼叫（環境限制）。

## 四、未解決事項（交接给後续工作包／維運）

1. 全部四項【未 apply】：需可用叢集後逐個 `kubectl apply -k`（或等 Argo CD ApplicationSet 收編 `platform/*`），並依序確認：CRD 先行（traefik-admin）→ metrics-server → alb-controller → traefik-security。
2. RKE2 是否內建 metrics-server、同名 APIService 衝突處理：【不確定】，apply 前必查。
3. alb-controller webhook cert：剔除 `aws-load-balancer-tls` Secret 後，實際部署需 `enableCertManager: true` 或外部注入 Secret（【不確定】chart 在無 Secret 時的行為）。
4. `REPLACE_ACCOUNT_ID`／`REPLACE_CLUSTER_NAME`／`portal-api`／`console-frontend`／`traefik-admin` Service 名稱、VPC CIDR、CSP 與限流數值：皆為 placeholder／【推定】，上線前替換。
5. Terraform 側缺口（repo 外）：ALB listener 規則、`authenticate-cognito`、WAF WebACL、ACM、Cognito 帳號池、Traefik-admin hostNetwork Deployment 與 SG。
6. 既有 `platform/traefik` 問題（本包不得修改，僅記錄）：缺 CRD、缺 console entrypoint 30090、nodeSelector 指向控制節點與 1.5 DoD「DaemonSet 在工作節點」不符、`cluster-autoscaler/manifests.yaml:165` region 仍為 `eu-west-1`。
7. DoD 實測項（Kata `kubectl top`、HPA 擴縮、OIDC 後台、securityheaders 掃描、SSM/CloudTrail）：全部依賴可用環境，維持 `[待實測]`。
8. ApplicationSet 收編：新目錄符合 `platform/*` generator 慣例，但 lab 無 ArgoCD，實際同步行為【不確定】。
