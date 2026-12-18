# USER-JOURNEY-3-RERUN — PU3 重驗＋cloud.hwyuan.uk P0 查核

> 重驗日期：2026-12-18（Asia/Taipei）。方式：dig/openssl/curl（HTTP/TLS/DNS）＋唯讀 kubectl／AWS CLI。未改任何程式或部署。
> 對照文件：`USER-JOURNEY-3.md`（前次 PU3 報告）。

## 結論（一句話）

**前次 P0 指控「DNS 指到錯誤 NLB、站點完全不可用」只对了一半**：cloud.hwyuan.uk 的 DNS→NLB→Traefik 鏈路其实是通的，**HTTP（port 80）正常回 200 且內容正確**（zh-Hant-TW 首頁）；真正壞的是 **HTTPS（443）**——Traefik 上只登記了 `web`（80）entrypoint 的 IngressRoute，`websecure`（443）沒有對應路由、也没有任何 cloud.hwyuan.uk 憑證，所以 443 落到 Traefik 預設路由 → `TRAEFIK DEFAULT CERT`＋Go 預設 `404 page not found`。前次報告把「HTTPS 壞」誤診為「DNS 指錯地方」。其餘 PU3 項目重驗結果大致維持原判（詳見下表）。

## cloud.hwyuan.uk P0 查核（C-01／C-02）

### 實測鏈路

| 層 | 實測結果 |
|---|---|
| DNS | `hwyuan.uk`  zona 在 **Cloudflare**（NS：janet／luke.ns.cloudflare.com），不在本 AWS 帳號；AWS 內只有 `tcp/apps/node/internal.hwyuan.uk` 四個子 zone。`cloud.hwyuan.uk` CNAME → `hwyuan-apps-nlb-2afb41ee….elb.us-west-2.amazonaws.com`（54.149.126.20／32.184.216.21）。Cloudflare 記錄內容無法用 AWS profile 查看（無 CF API 憑證）。 |
| NLB | `hwyuan-apps-nlb`：80 → TG `hwyuan-traefik-80`（NodePort 30879）、443 → TG `hwyuan-traefik-443`（NodePort 30091），即**全部轉給 Traefik**。4 台 target，3 healthy／1 unhealthy（172.31.30.184）。 |
| Traefik 路由 | `site-demo/hwyuan-site-cloud` IngressRoute（2026-12-16T17:19:32Z 建立，非 gitops 管理、手動 kubectl apply）：`Host(cloud.hwyuan.uk)` → `hwyuan-site:80`，**只掛 `web`（:80）entrypoint**；另有 `Host(cloud.hwyuan.uk) && Path(/status)` 經 middleware `site-status-rewrite`（`^/status$` → `/status.html`）。`websecure` entrypoint 上**沒有** cloud.hwyuan.uk 的任何路由。 |
| HTTP :80 | `curl http://cloud.hwyuan.uk/` → **200 text/html**，內容為正確站點（`<html lang="zh-Hant-TW">`、title「hwyuan Cloud｜把 Docker 映像變成網址」，10,519 bytes）。`/status` → 200（rewrite 生效）。`/architecture` → 404（nginx 原版，見 C-04）。 |
| HTTPS :443 | `curl -k https://cloud.hwyuan.uk/` → **404 text/plain「404 page not found」**（Traefik 預設 404，非站點 nginx）。憑證：`subject=issuer=CN=TRAEFIK DEFAULT CERT`，SAN 為隨機容器 hostname（`d6b54d26….traefik.default`），有效期 2026-12-17～2027-12-17（Traefik pod 重啟後再生）。 |
| 憑證現況 | ACM（本帳號）只有 `apps/console/grafana.hwyuan.uk`，**沒有 cloud.hwyuan.uk**；cluster 內無 cert-manager／ClusterIssuer。對照：`cloud.apps.hwyuan.uk`（wildcard `*.apps` 路径）走同一 NLB→Traefik，**有有效 Let's Encrypt 憑證（`*.apps.hwyuan.uk`）、HTTPS 200 正常**——證明 NLB→Traefik→站點這條路本身沒問題，缺的只是 cloud.hwyuan.uk 在 443 的路由＋憑證。 |

### 判定

- **C-01「DNS 指到錯誤 NLB、用戶完全進不了網站」→ 部分不實（下修）**。DNS→apps NLB→Traefik→hwyuan-site 是現有基建中合法的鏈路，HTTP 完全可用；前次報告用 port-forward 測站點本體、用 HTTPS 測公開入口，誤把「443 無路由」当成「DNS 指錯」。真正問題：**443 無 IngressRoute＋無憑證**。
- **C-02「憑證是 TRAEFIK DEFAULT CERT」→ 屬實**，但根因同上：443 沒有 cloud.hwyuan.uk 路由，Traefik 用預設自簽憑證回應任意 SNI。
- 設計文件（`docs/ARCHITECTURE.md`、`hwyuan-site/terraform/`、架構圖 `public-entrypoints.svg`）記載 cloud.hwyuan.uk 應走 **CloudFront＋私有 S3＋ACM（OAC）**；該 terraform 存在但似未部署（ACM 無對應憑證、CloudFront API 無權限列出、DNS 也未指向 CloudFront）。即「 originally 該指向哪里」＝CloudFront（設計稿）；「現在實際指向」＝apps NLB→Traefik（僅 80 可用）。

### 根因（何時、何因）

1. IngressRoute `hwyuan-site-cloud` 於 **2026-12-16 17:19 UTC** 手動 apply（`last-applied-configuration` annotation、无 gitops 對應檔——`hwyuan-gitops` grep `cloud.hwyuan.uk` 零命中），只写了 `web` entrypoint；`websecure` 路由與憑證从未配置。
2. Cloudflare 端 `cloud.hwyuan.uk` CNAME 指向 apps NLB（变更史無 Cloudflare API 存取，無法查何时改的；AWS Route53 無此記錄，可排除 Route53 变更）。
3. 設計上的 CloudFront 方案（terraform）未落地，過渡方案（NLB→Traefik:80）又漏做 TLS。

### 建議修法（依優先級）

| 優先 | 做法 | 說明 |
|---|---|---|
| **P1（本項）** | 補 443：在 `site-demo` 加 `websecure` entrypoint 的 IngressRoute（`Host(cloud.hwyuan.uk)` → hwyuan-site:80）＋TLS 憑證。最省路：仿照 `*.apps.hwyuan.uk` 的 LE 憑證方式核發 cloud.hwyuan.uk 憑證（Traefik ACME resolver 或 cert-manager），或簽 ACM 憑證後以 Secret 挂入。 | 不動 DNS、不動 NLB，純 k8s 層修補；修完 HTTPS 即與 cloud.apps 同level。 |
| P2 | 若要走設計稿方案：套用 `hwyuan-site/terraform`（S3＋CloudFront＋OAC＋us-east-1 ACM），再把 Cloudflare CNAME 改指 CloudFront。 | 符合 ARCHITECTURE.md；但需要 Cloudflare API 存取與 CloudFront 權限，工程較大。 |
| P3 | 把 site-demo 的 IngressRoute／Middleware 收編進 `hwyuan-gitops`。 | 消除手動 apply 漂移（這次误诊部分源于叢集狀態無 git 真相）。 |

## 其餘 PU3 項目重驗（原報告 vs 重驗）

| 編號 | 原報告 | 重驗結果 | 判定變化 |
|---|---|---|---|
| C-01 | P0：DNS 指錯、完全不可用 | **部分不實**：HTTP 200 內容正確；HTTPS 404＋預設憑證屬實（根因是 443 無路由，非 DNS） | P0 → **P1**（HTTPS-only 故障，HTTP 可用） |
| C-02 | P0：TRAEFIK DEFAULT CERT | **屬實**（SAN 隨機 hostname、不含 cloud.hwyuan.uk）；根因同 C-01 | 併入上項 P1 |
| C-03 | P1：www.hwyuan.uk 死鏈 | **屬實**：Cloudflare NS 直接回 NXDOMAIN（www 與 status.hwyuan.uk 皆無記錄）；console `/login` 仍連結 `https://www.hwyuan.uk`；`getent`／`curl` 均解析失敗 | 維持 P1 |
| C-04 | P1：/status、/architecture 404 | **部分改善**：`/status` 現回 **200**（IngressRoute middleware `site-status-rewrite` 已生效）；`/architecture` 仍 **404**（nginx/1.27.5 原版頁，無品牌 404） | P1 → P2（僅剩 /architecture＋無品牌錯誤頁） |
| C-05 | P1：狀態頁 27/27 誤導 | **屬實**：頁面仍「健康 27／共 27」、🟢×28、**20 筆 HTTP ERR／timed out**；探測 IP（44.255.78.177、34.210.13.1、35.165.176.222、184.36.72.83、44.243.71.111）與現叢集不符（現 6 節點、worker 無公網 IP，control 44.247.27.229） | 維持 P1 |
| C-06 | P1：未登入不跳轉＋裸 403 | **屬實**：12 主路由未登入全 200、`/admin` 裸文字 `403 Forbidden` | 維持 P1 |
| C-07 | P2：架構頁節點數過時 | **屬實**：頁面仍「（2026-12-16）5 個節點——3 台 terraform 管理工作節點」；實測 `kubectl get nodes` ＝ **6 節點**（1 control＋5 worker，1 台僅 ~4h） | 維持 P2 |
| C-08 | P2：狀態頁簡體字 | **屬實**：`内的`、`服務器端渲染`、`NLB 应用路由`、`静态設計基準` 仍在（前次列「内×2」，本次實測「内的」×1，其餘同） | 維持 P2 |
| C-09 | 登入流程部分驗證 | 未重驗（無憑證，不猜測帳密） | 不變 |
| C-10 | admin 302→Cognito | **屬實**：`/` → 302 `hwyuan-operators.auth.us-west-2.amazoncognito.com/oauth2/authorize` | 維持 PASS |
| C-11 | grafana 302→/login | **屬實**：`/` → 302 `/login` | 維持 PASS |
| C-12 | console 12 路由全通 | **屬實**：`/ /login /apps /deploy /compose /domains /builds /registries /usage /billing /account /report` 全 200；`/api`、`/healthz` 回 `{"status":"ok"}` | 維持 PASS |
| C-13 | C-14 | 未重驗（語言一致性／登入頁文案，前次已記錄，本次未觸及） | 不變 |
| C-15 | site pod 重啟 8 次 | **屬實且持續**：`hwyuan-site-7467b5799b-tlpbl` 1/1 Running、**8 次重啟（最近 127m 前）**、age 34h；另 Traefik 主 pod 也有 6 次重啟 | 維持 P2 觀察 |
| C-16 | whoami 404 洩漏 | **屬實**：`whoami.apps.hwyuan.uk/nonexistent` → 洩漏 Hostname／IP／RemoteAddr | 維持 P2 |
| C-17~C-19 | a11y／首頁時效／API | C-19 重驗屬實（`/api`、`/healthz` ok）；C-17／C-18 未重驗 | 不變 |

## 分級統計（重驗後）

- **P1：3**（cloud HTTPS 443 無路由＋無憑證【原 P0 下修】、www.hwyuan.uk 死鏈、狀態頁 27/27 誤導＋舊節點 IP、未登入不跳轉＋裸 403 → 共 4 項）
  - 實際列計：C-01/C-02 併項（P1）、C-03（P1）、C-05（P1）、C-06（P1）＝ **P1×4**
- **P2：6**（C-04 剩 /architecture 404、C-07、C-08、C-13、C-14、C-15、C-16 → 列計 P2×6～7）
- **PASS／不變：C-09~C-12、C-17~C-19**

## 未驗證項

- Cloudflare zone 內 `cloud.hwyuan.uk` 記錄的变更史（無 CF API 憑證）。
- CloudFront 是否曾部署（`cloudfront:ListDistributions` 無權限，AccessDenied）。
- Cognito／Grafana 完整登入（無憑證）。

## 一句話給 owner

cloud.hwyuan.uk 不是「DNS 指錯」——是 **Traefik 443 缺 cloud.hwyuan.uk 路由與憑證**；補一條 `websecure` IngressRoute＋憑證（P1）即可讓 HTTPS 與 cloud.apps.hwyuan.uk 同級可用，long-term 再决定是否落地 terraform 的 CloudFront 設計。
