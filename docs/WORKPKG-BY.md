# WORKPKG-BY — 1.6b Traefik-security apply ＋ 1.6a ALB Cognito 驗證 preflight

日期：2026-12-16。帳號 175827184138、Profile `hwyuan`、region us-west-2。
KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`。
關聯：`docs/WORKPKG-BH.md`（ALB/WAF 建置）、`platform/traefik-security/`（本包 apply）。

## 結論摘要

### 1.6b：traefik-security manifests 已 apply（5/5）

`kubectl apply -k platform/traefik-security/` 成功，traefik namespace 內建立五個 Middleware：

| Middleware | 類型 | 內容 |
|---|---|---|
| `console-security-headers` | headers | HSTS 1 年＋includeSubdomains＋forceSTSHeader、CSP（保守起始值）、frameDeny＋X-Frame-Options DENY、nosniff、XSS filter、referrer-policy、Server 覆寫為 `reverse-proxy` |
| `console-rate-limit` | rateLimit | average=100、burst=200（【推定】值）、ipStrategy depth=1 |
| `console-request-size` | buffering | maxRequestBody 10 MiB、memRequestBody 2 MiB（【推定】值） |
| `console-chain` | chain | security-headers → rate-limit → request-size |
| `admin-ip-allowlist` | ipAllowList | `10.0.0.0/8`（placeholder VPC CIDR，上線前須替換實際值）、rejectStatusCode 403 |

**修正一處 manifest bug**（已直接修檔，非刪除）：`middlewares.yaml` 之 `console-chain` 原以字串列表寫
`middlewares:`，但集群 CRD（traefik v3.8 schema）要求物件格式；已改為 `- name: console-xxx`。
第一次 apply 時 chain 報 invalid，修正後重 apply 成功。其餘四個一次通過。

### 1.6b：如何套到 console/admin ingress

- 目前 console.hwyuan.uk 流量路徑為 **ALB → NodePort 30090（hwyuan-portal/frontend）直連**，
  尚未經 Traefik，因此 middleware 暫時「已部署但未攔截任何流量」。
- traefik namespace 之 LoadBalancer service 仍 **pending**（BN 包處理 NLB 中），Ingress 資源目前為 0 筆。
- 套用方式（待 traefik LB/入口就緒後）：
  1. console：在 traefik（或前端）Ingress 加 annotation
     `traefik.ingress.kubernetes.io/router.middlewares: traefik-console-chain@kubernetescrd`
     （範例檔 `platform/traefik-security/console-ingress-example.yaml`，backend service 名為 placeholder，
     實際為 `hwyuan-portal/frontend:30090` 或 `backend:8000`，启用前須定案）。
  2. admin：Traefik-admin 上線後，其 admin ingress 加
     `traefik-admin-ip-allowlist@kubernetescrd`（或 chain＋allowlist 組合），
     並把 `sourceRange` 從 10.0.0.0/8 placeholder 換成實際來源（如办公网 IP／WAF 回源 CIDR，【待確認】）。
  3. 注意：ALB rate-based rule（2000/5min）與 Traefik rateLimit 為兩層獨立限制，數值不同属正常。

### 1.6a：Cognito 前置檢查 — **全部就緒，但 ALB rule 未改**

- 營運者 pool：`hwyuan-operators`（`us-west-2_zc4kk53iw`）**已存在**（BV 已建，MFA pool）。
- App client `hwyuan-admin-client`（ClientId `78pnhqbog7fsfcla5aqpkcou9p`）describe 結果：
  - **ClientSecret：已有**（`15s8l…` 開頭，此處不記錄全值；ALB authenticate-cognito 需求已满足）
  - AllowedOAuthFlows：`code`（auth code flow）✓
  - CallbackURLs：`https://admin.hwyuan.uk/oauth2/idpresponse` ✓
  - Scopes：email、openid、profile ✓
  - ExplicitAuthFlows：ALLOW_USER_SRP_AUTH、ALLOW_REFRESH_TOKEN_AUTH
  - **本包未修改任何 client**（已符合 ALB authenticate-cognito 全部前置條件）。
- **ALB admin rule 維持 403 佔位，未改 authenticate-cognito**。原因：
  - `traefik-admin` namespace **不存在**；traefik LB service 仍 pending；
    admin 驗證通過後無可轉送目標（forward target 無所 attaches）。
  - 依工作包指示「若 Traefik-admin 未部署，先停在這裡並記錄」——故未硬做。
  - ALB rule 現況：Priority 1、host `admin.hwyuan.uk` → fixed-response 403
    （rule ARN `…/listener-rule/…/1075301fa2b1c4ee`，未動）。
- **待 BN（Traefik-admin 上線）後的接續步驟**（已驗證前置齊備，可直接執行）：
  1. 建 TG 指向 Traefik-admin 入口（NodePort 或 IP target）。
  2. `aws elbv2 create-rule --listener-arn …/af181349baa8cc0f --priority 1 …` 之替代做法：
     先 delete 现有 403 rule（1075301fa2b1c4ee），再建
     `--actions Type=authenticate-cognito,UserPool=arn:aws:cognito-idp:us-west-2:175827184138:userpool/us-west-2_zc4kk53iw,AuthenticationRequestConfig.{ClientId=78pnhqbog7fsfcla5aqpkcou9p,ClientSecret=<執行時填入,SessionTimeout=…},OnUnauthenticatedRequest=authenticate},Type=forward,TargetGroupArn=<新TG>`
     ＋ `--conditions Field=host-header,Values=admin.hwyuan.uk`。
     【注意】ClientSecret 於建立時传入、不寫入任何文件；若 secret 遺失需 regenerate。
  3. 驗 `curl -sI https://admin.hwyuan.uk` 應 302 → cognito authorize（而非 403）。

## 驗證證據

- `kubectl get middleware -n traefik -o name` → 5 筆全部存在（apply 後實測）。
- Traefik pod 日誌：無 middleware 相關錯誤（仅有其他包之 test-app/bk121a ingress 錯誤，与本包无关）。
- `aws cognito-idp describe-user-pool-client`（us-west-2_zc4kk53iw／78pnhqbog7fsfcla5aqpkcou9p）→
  secret 有、callback 正確、code flow。
- `aws elbv2 describe-rules`（listener af181349baa8cc0f）→ 仅 1 条 non-default rule：admin 403（未动）。
- `curl -sI https://console.hwyuan.uk` → **HTTP/2 200**（apply 後複驗，未受影響）。
- `curl -sI https://admin.hwyuan.uk` → **HTTP/2 403**（佔位 rule 仍生效，server: awselb/2.0）。

## 未解決事項

1. ALB admin rule → authenticate-cognito：阻塞於 Traefik-admin 未部署（BN 包）。前置（pool/client/secret/callback）已全備。
2. `admin-ip-allowlist` 之 `10.0.0.0/8` 為 placeholder，實際來源 CIDR【待確認】。
3. console ingress 套用 chain：阻塞於 traefik LB pending＋console-ingress-example 之 backend service 名未定案。
4. CSP 數值為【推定】起始值，需依 Next.js 前端實際資源（如外部字體/CDN）調整。
5. rate-limit/buffering 數值皆【推定】，上線後依流量調整。

## 修改檔案

- `hwyuan-gitops/platform/traefik-security/middlewares.yaml`：console-chain 之 middlewares 改为物件格式（CRD schema 要求）。
- 新增 `docs/WORKPKG-BY.md`（本檔）、`lab/ALB-AUTH-TEST.md`。