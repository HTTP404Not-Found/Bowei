# WORKPKG-TB：admin.hwyuan.uk 認證後 404 修復＋真資料後台接線（2026-12-17）

## 症狀（承接 WORKPKG-TA）
ALB authenticate-cognito 全流程成功（登入、TOTP、callback、code exchange）後，
請求經 `hwyuan-admin-tg`（NodePort 30091 → traefik websecure）打到後端，回
`404 page not found`（Go net/http 風格）。使用者另回報「/admin UI 完全不能用、
打開跳回 Hosted UI」。

## 根因①：Traefik 路由指向不存在的 placeholder Service
原 `platform/traefik-admin/admin-ingress.yaml` 的 backend 是
`traefik-admin:8443`——values.yaml 標【推定】的「獨立 Traefik-admin 實例」
**從未部署**（Service 不存在）。Traefik 對 `admin.hwyuan.uk` 建了 router 但無
有效 backend → 預設 404。

### 修法：IngressRoute 直路由真正的 admin 後端
admin 主控的真身在 `hwyuan-portal/frontend`（`/admin` 營運總覽頁，
AdminShell 即為 admin.hwyuan.uk 版面）。新增
`platform/traefik-admin/admin-ingressroute.yaml`（取代 admin-ingress.yaml）：

| 路徑 | 去向 | 說明 |
|---|---|---|
| `/` | Middleware `admin-root-rewrite`（replacePath → `/admin`）→ frontend:3000 | 根路徑直接 200 營運總覽（非 302，方便 curl 驗証） |
| `/v1/*` | backend:8000 | admin 頁同源呼叫的營運 API（frontend `lib/api.ts` API_BASE 預設空＝同源） |
| 其余 | frontend:3000 | `/admin` 本頁、`/_next/*` 靜態資源 |

資源落在 `hwyuan-portal` ns（IngressRoute 的 Service 引用须同 ns），由
`platform-traefik-admin` App 管理。認証分層：主路徑＝ALB authenticate-cognito
（Cognito＋MFA）；Traefik 側 admin-chain（basicAuth）第二層**不挂**在本路由
（htpasswd 用户與 ALB 流程独立，挂上會讓認證完成後再吃一層 401）。

## 根因②：「跳回 Hosted UI」查証結果＝非 bug（未登入時的設計行為）
- ALB rule（priority 1，host admin.hwyuan.uk）：authenticate-cognito
  SessionTimeout=86400、OnUnauthenticatedRequest=authenticate → forward
  hwyuan-admin-tg。Cognito client `78pnhqbog7fsfcla5aqpkcou9p` callback
  `https://admin.hwyuan.uk/oauth2/idpresponse` 完全吻合。無 cookie loop 證據。
- 浏览器実測：未登入開 `/admin` → 302 → Cognito authorize（參數正確）＝
  **設計行為**（FINAL-URLS.md：「302 導向 Cognito，符合 WORKPKG-BH 設計」）。
- `/oauth2/idpresponse` 由 ALB 自己處理（bare GET 回 401 awselb），**不進
  traefik**，無路由冲突。
- frontend `/admin` 頁**無 client-side auth guard**（不會自動跳 /login）；
  console 頁（/、/apps、/billing）只顯示「前往登入」連結、不自動 redirect。
  → 前端無 redirect loop 來源。若仍見 loop，需瀏覽器 console/network 記録。

## 根因③：「完全不能用／mock 資料」＝backend 要租戶池 token，admin 用户只有 ALB session
backend `/v1/admin/*`（require_operator）验的是**租戶池**
（us-west-2_XAPWZNwj1，group `operators`）的 Bearer token；admin.hwyuan.uk 的
用户只有 **operators 池**（hwyuan-operators，group `ops-admin`）的 ALB session。
frontend 映像 build 時 `NEXT_PUBLIC_COGNITO_*` 為空（bundle 無 domain/client id）
→ 登入頁僅 dev 模式（貼 token）→ sessionStorage 無 token → `/v1/admin/*` 回
401 → 頁面 fallback 到 mock 資料。

### 修法（選項 c：ALB token 中繼）
ALB authenticate-cognito 通過後會注入 `x-amzn-oidc-accesstoken`（operators 池
access token，含 cognito:groups）。backend `app/auth.py` 新增中繼验簽路徑：
- 無 Bearer 时改验 `x-amzn-oidc-accesstoken`：operators 池 JWKS（RS256+iss+exp，
  verify_aud=False）；偽造 header 因验簽失敗一律 401（泛型「未授權」，JG-04）。
- operators 池組 `ops-admin`（env `OPERATORS_POOL_GROUP`）命中 → 映射進
  `operator_group`（`operators`）→ require_operator 通過。
- 新 env（gitops backend.yaml）：`OPERATORS_COGNITO_ISSUER`／
  `OPERATORS_COGNITO_JWKS_URI`（us-west-2_zc4kk53iw）、`OPERATORS_POOL_GROUP=ops-admin`。
  未配置時中繼路徑自動關閉（向後相容）。
- 安全：token 须 Cognito 公鑰验簽通过（ operators 池 MfaConfiguration=ON，
  持有 token＝已過 MFA）；非 production 的 X-Test-Sub 路徑不受影響。

映像：`hwyuan-portal-backend:lab-amd64-v10`
＝`@sha256:3b88eb8b734111b16c72459493d8ad439d1a672569981b2a25209eaffbb318f3`
（流程見 lab/BACKEND-REDEPLOY.md；image digest 釘在 gitops platform/portal/backend.yaml，
selfHeal 下不可只 kubectl set image）。

## GitOps／交付過程（含坑）
- commits：`238e0e0`（traefik-admin IngressRoute 取代 placeholder Ingress）、
  `4522954`（backend v10 image＋OPERATORS_* env）。
- 交付：本地 commit → push `lab/rc4-git/hwyuan-gitops.git`（bare）→
  `tar | kubectl exec` 投递 git-daemon pod（RC4 紅線：pod 内 repo 唯讀）。
- **坑①**：首次 tar 投递覆盖了 pod 内 repo 檔案擁有者（ubuntu:root，原為
  init container 的 root:root）→ git daemon（root）触发 `dubious ownership`
  拒绝服务 → Argo repo-server 抓不到新 commit（卡 1dd139b）。修法：
  `chown -R root:root /git/hwyuan-gitops.git`；投递tar 加 `--owner=0 --group=0`。
- **坑②**：repo-server 对 traefik-admin 的 GenerateManifest timeout（cache miss
  後渲染超時）→ 重啟 repo-server pod 後恢复。
- Argo 結果：`platform-traefik-admin` IngressRoute＋Middleware **Synced**（已收編，
  selfHeal 保護）；剩 `Namespace/traefik` OutOfSync＝platform-traefik 與
  platform-traefik-admin 共享宣告的既有漂移噪音（非本包引入）。
  `platform-portal` Synced，backend v10 rollout 完成。
- 旧 `ingress admin`（ns traefik，placeholder backend）已删除，Argo prune 收斂。

## 验証（実測）
| 項 | 結果 |
|---|---|
| traefik 層 `/`（Host: admin.hwyuan.uk） | **200**，14.6KB，含「營運：節點與容器分配總覽」 |
| traefik 層 `/admin` | **200**（與 `/` 同頁，僅 CSP nonce 異） |
| traefik 層 `/v1/admin/nodes` | **401**（無 token 時正確拒绝；ALB 認証後带中繼 header 即 200） |
| ALB 前門 `https://admin.hwyuan.uk/admin` | **302** → Cognito authorize（client/callback/state 正確） |
| backend `/health` | **200**（v10 pod Running） |
| backend 無 token `/v1/admin/nodes` | **401**「缺少bearer token」 |
| backend 偽造 `x-amzn-oidc-accesstoken` | **401**「未授權」（验簽拒绝，泛型 detail） |
| pod 内 operators 池 JWKS 可達 | **200**（2 keys） |
| grafana.hwyuan.uk（同 traefik） | 302 正常，未受影響 |
| 未知 host | 404 traefik 預設（正確） |

**待用户/TA 実測（正路徑 E2E）**：浏览器開 https://admin.hwyuan.uk/admin →
Cognito＋MFA 登入 → 应見**真資料**營運總覽（ALB 注入的 token 由 backend v10
验簽；不再 fallback mock）。若仍有問題，請附瀏覽器 network 記録（特别是
`/v1/admin/nodes` 的狀態碼與 response）。

## 下一步（建議独立工作包：frontend tabs 真資料化）
AdminShell 的 4 個 tab（節點總覽／租戶／濫用處理／稽核）現皆為
`<Link href="/admin">` **死連結**（全部指回同一頁）。要「全部接真 API＋空狀態」：
1. tab 拆成真实路由（如 `/admin`、`/admin/tenants`、`/admin/abuse`、
   `/admin/audit`）或頁内 tab 切換；IngressRoute 无需改（host 全捕）。
2. 接線：節點總覽 `GET /v1/admin/nodes`（已通）；租戶 `GET /v1/tenants…`；
   濫用 `GET /v1/abuse/reports`（router abuse.py 已存在）；稽核
   `GET /v1/admin/audit-logs`；營運 rebalance/cordon/drain（admin.py）。
   需逐項确认後端端點与權限（require_operator）。
3. 移除 mock fallback → 空狀態元件（「尚無資料」），API 錯誤显式提示。
4. frontend 重建：若要頁内 Cognito 登入流（選項 a），需 build args
   `NEXT_PUBLIC_COGNITO_DOMAIN=hwyuan-operators.auth.us-west-2.amazoncognito.com`、
   `NEXT_PUBLIC_COGNITO_CLIENT_ID=78pnhqbog7fsfcla5aqpkcou9p` ＋ Cognito client
   加 callback `https://admin.hwyuan.uk/login`；但選 c（本包已做）下**不需要**
   frontend 登入流，ALB session 即夠。
5. tsc/build → 映像（frontend ECR repo）→ rollout → 真 token 验 200。

## 修改檔案
| 檔 | 變更 |
|---|---|
| `lab/rc4-git/work/platform/traefik-admin/admin-ingressroute.yaml` | 新增（IngressRoute＋replacePath Middleware） |
| `lab/rc4-git/work/platform/traefik-admin/admin-ingress.yaml` | 删除（placeholder） |
| `lab/rc4-git/work/platform/traefik-admin/kustomization.yaml` | 換挂 admin-ingressroute.yaml |
| `lab/rc4-git/work/platform/traefik-admin/values.yaml` | service 註解更新（真 backend） |
| `lab/rc4-git/work/platform/portal/backend.yaml` | image v10 digest＋OPERATORS_* env×3 |
| `hwyuan-portal/backend/app/auth.py` | ALB 中繼验簽路徑（_get_operators_verifier＋get_principal） |
| `hwyuan-gitops/platform/traefik-admin/*`、`platform/portal/backend.yaml` | mirror 同步 |
| `hwyuan-portal/lab/…`（映像） | ECR `hwyuan-portal-backend:lab-amd64-v10` |
