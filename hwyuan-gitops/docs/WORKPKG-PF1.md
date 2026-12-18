# WORKPKG-PF1：修 cloud.hwyuan.uk HTTPS（websecure 路由＋LE 憑證）＋/architecture＋console 死鏈＋狀態頁誠實化

日期：2026-12-18（台北） commits：`c127487`（cert-manager）、`838d7ea`（site-cloud）、`41813b1`（issuer 修正）
狀態：**全部完成並驗證（§7）**

## 1. 背景與根因（來自 PU3R）

`docs/USER-JOURNEY-3-RERUN.md`（PU3R）發現：

- `http://cloud.hwyuan.uk/` → 200、正確 zh-Hant-TW 站點（DNS→hwyuan-apps-nlb→Traefik→site-demo 全鏈路正常）。
- **真問題**：`site-demo/hwyuan-site-cloud` IngressRoute（12-16 手動 apply、gitops 無對應檔）只掛 `web:80`；**443 無路由無憑證** → Traefik 回預設 404＋`TRAEFIK DEFAULT CERT`。
- 對照：`cloud.apps.hwyuan.uk` 走同一 NLB、有有效 LE wildcard 憑證（`*.apps.hwyuan.uk`，secret `apps-hwyuan-uk-tls`）、200。該憑證不涵蓋 apex `cloud.hwyuan.uk`，須新簽。
- 次要問題：`/architecture` 404（只有 `/architecture.html`）；console footer「介紹網站」／「了解平台」指 `www.hwyuan.uk`（NXDOMAIN）；狀態頁 27/27 🟢 但 20 筆 NodePort 探測超時＋節點 IP 過時；簡體字殘留；架構頁寫 5 節點（實為 6）。

## 2. HTTPS 修正：cert-manager（gitops）＋Certificate＋websecure 路由

### 2.1 cert-manager v1.22.0 經 gitops 安裝

新增 `platform/cert-manager/`：

- `cert-manager.yaml`：官方 v1.22.0 manifest（self-contained：6 CRD＋Namespace＋controller／cainjector／webhook）。
- `kustomization.yaml`：只引用官方主 manifest＋`issuer.yaml`。
- **坑①**：官方另有 `crds.yaml` 與主 manifest 各含相同 6 個 CRD，兩個都掛會使 kustomize 報
  `may not add resource with an already registered id: …challenges.acme.cert-manager.io`。
  解法：移除 `cert-manager.crds.yaml`，只用 self-contained 主 manifest。

ApplicationSet `platform`（directories `platform/*`）自動生成 Application `platform-cert-manager`（automated prune＋selfHeal）。

### 2.2 ClusterIssuer `letsencrypt-prod`（HTTP01）

`platform/cert-manager/issuer.yaml`：ACME prod（`acme-v02.api.letsencrypt.org`）、solver＝`http01.ingress.ingressClassName: traefik`。

- 不用 DNS01：本帳號 Route53 無 `hwyuan.uk` apex zone（只有 apps／tcp／node／internal 子 zone），無從建 `_acme-challenge.cloud.hwyuan.uk` TXT。
- **坑②**：原本設 `email: noemail@example.com`，LE 回
  `400 invalidContact: contact email has forbidden domain "example.com"` → ClusterIssuer Ready=False。
  解法：**移除 email 欄位**（無 contact 不影響簽發，只是沒有到期警告邮件；與既有 lego account 空 email 一致）。修正後 ACME account 註冊成功、Ready=True。
- 前置驗證：建暫定 probe Ingress（`pf1-provider-probe`，class traefik、Host `pf1probe.hwyuan.uk`）經 NLB 實測，確認 Traefik 的 kubernetesIngress provider 作用中（HTTP01 solver 的 Ingress 可被路由），驗證後刪除 probe。

### 2.3 site-demo 入口層收編 gitops：`platform/site-cloud/`

ApplicationSet 生成 `platform-site-cloud`（Synced／Healthy）。7 檔：

- `ingressroute-websecure.yaml`（**新**）：`hwyuan-site-cloud-secure`、`entryPoints: [websecure]`、
  2 條 route（`Host(cloud.hwyuan.uk) && Path(/status)` → mw `site-status-rewrite`；catch-all → `hwyuan-site:80`）、`tls.secretName: cloud-hwyuan-uk-tls`。
- `certificate.yaml`（**新**）：`Certificate/cloud-hwyuan-uk`（issuerRef `letsencrypt-prod`、dnsNames `[cloud.hwyuan.uk]`）→ 簽出 secret `cloud-hwyuan-uk-tls`。
- `ingressroute-web.yaml`／`ingressroute-cloud-apps.yaml`／`middleware-site-status-rewrite.yaml`：收編既有手動 apply 資源（spec 與 live 一致，無漂移）。
- `configmap-nginx.yaml`：`hwyuan-site-nginx` 的 `default.conf`（見 §3）。
- **不收編** deploy／svc／cm `hwyuan-site`／cronjob：cm 每 5 分鐘被 CronJob `hwyuan-status-check` 改寫，收編會使 ArgoCD selfHeal 與 CronJob 互相覆寫。

### 2.4 簽發與驗證

Certificate 建立後約 1 分鐘簽發成功（order `valid`）：

- secret `cloud-hwyuan-uk-tls`（kubernetes.io/tls，2 鍵）。
- `curl -I https://cloud.hwyuan.uk/` → **HTTP/2 200**；憑證 `CN=cloud.hwyuan.uk`、issuer `Let's Encrypt CN=YR2`、有效期 2026-12-17～2027-03-17。

## 3. /architecture 404 修正（nginx try_files）

依任務指定走 nginx 路線（非 Traefik middleware）：

- `platform/site-cloud/configmap-nginx.yaml`：`location / { try_files $uri $uri.html =404; }`＋`error_page 404 /404.html;` —— 無副檔名 `/architecture` 回退到 `/architecture.html`。
  - 注意：初稿曾寫 `location ~* \.html$ { internal; }` 與未使用的 `$no_trailing`，那會使所有 .html 無法直接瀏覽，已於重寫時移除。
- **坑③（上線後發現的回歸）**：`try_files $uri $uri.html =404` 對根路徑 `/` 會落空回 404——try_files 把根目錄當目錄（非檔案）處理、不觸發 `index` 模組。修正：加 `location = / { try_files /index.html =404; }` 精確回退；cm 更新後需 `kubectl rollout restart`（subPath 掛載不會自動更新）。
- 掛載方式（**手動 patch、不在 gitops**）：
  `kubectl patch deploy hwyuan-site -n site-demo --type=json` 新增 volume `nginx-conf`（cm `hwyuan-site-nginx`）→ `/etc/nginx/conf.d/default.conf`（subPath），並對 `site` volume 的 items 補 `assets__status-report.css` 鍵。
  - 不收編 gitops 的原因：deploy 本體不在 gitops（§2.3）；**pod 重建後此 mount 會遺失，需重跑此 patch**（或日後將 deploy 收編 gitops）。
- 驗證：`http://cloud.hwyuan.uk/architecture` 與 `https://cloud.hwyuan.uk/architecture` 皆 200。
- 差異說明：既有 `/status` 用 Traefik middleware `site-status-rewrite`；`/architecture` 用 nginx try_files（任務指定）。兩者共存無衝突（middleware 在 Traefik 層先接管，其餘路徑落 nginx）。

## 4. console 死鏈（2 處）

全 repo grep（排除 node_modules／.next）僅 2 處 `www.hwyuan.uk`，皆已改指 `https://cloud.hwyuan.uk`：

- `hwyuan-portal/frontend/components/AppShell.tsx:130`「介紹網站」
- `hwyuan-portal/frontend/app/login/page.tsx:144`「了解平台」

`PortEditor.tsx` 未碰（PA4 修改中）。以 `scripts/build-frontend.sh pf1-20261218` 重建映像
（含 3 個 Cognito build-arg）推 ECR，`kubectl set image` 部署（rollout 完成）。
login 頁實測：`www.hwyuan.uk` ×0、`cloud.hwyuan.uk` ×1（「了解平台」連結）、`尚未設定 Cognito` ×0。
注意：映像自 05:35 的工作樹建置（共享樹，含當前在樹上的其他包變更）；若其他包其後又改前端源碼，需由該包自行重建部署。

## 5. 狀態頁誠實化

重寫 `hwyuan-site/tools/status_check.py`／`status_cron.py`（cm `hwyuan-status-tools` 已同步更新）：

- **端點數 23→31**：5 個網域端點＋6 節點×4 NodePort＋2 個 LB DNS 直連。
- **expect_down 不再算 🟢 健康**：不可達且 expect_down → `⚪ 如設計（不對外）`（新增 `by_design` 計數）；總結顯示 `健康 X／如設計 X／不對外 X／非預期 X／不可達 X`。NodePort 24 筆因 SG 不開放 0.0.0.0/0（WORKPKG-BZ4／CL1）全數歸「不對外」。
- **節點 IP 更新**：`resolve_nodes()` 優先查 EC2（有 AWS CLI 時）；`_NODES_FALLBACK` 更新為 6 節點（新增 `hwyuan-worker-kvm-2` 35.90.107.92）。CronJob pod 無 AWS CLI，走 fallback。
- **簡體字修正**：兩腳本所有輸出文字轉繁體；新增 CSS class `.dot--muted`（site.css）、`.st-bydesign`（status-report.css）供「如設計」中性灰顯示（CSP `style-src 'self'` 約束下不輸出 inline style）。
- 實測（手動 job `pf1-manual-run`）：**健康 2／如設計 5／不對外 24／非預期 0／不可達 0**；live `/status` 顯示相同；三產物簡體嫌疑字 0。
- repo 基線 `site/status.html`、`site/status-report.html`、`site/status-report.json` 已由 cm 回寫（舊版備份至 scratch/pf1-backup）。

## 6. 架構頁節點數

`hwyuan-site/site/architecture.html:46`：「實際為 5 個節點……另有 1 台 Kata／KVM」→
「實際為 6 個節點（含 1 台控制節點）……另有 2 台手動啟動的 Kata／KVM 驗證節點（hwyuan-worker-kvm、hwyuan-worker-kvm-2）」，日期更新 2026-12-18。

## 7. 驗證匯總

| 項目 | 結果 |
|---|---|
| `curl https://cloud.hwyuan.uk/` | 200＋LE 憑證（YR2、CN=cloud.hwyuan.uk、～2027-03-17）✅ |
| `/architecture`（http／https） | 200／200 ✅ |
| `/status`（https） | 200，總結 `健康 2／如設計 5／不對外 24／非預期 0／不可達 0` ✅ |
| `/assets/status-report.css` | 200 ✅ |
| 簡體字殘留（狀態頁三產物） | 0 ✅ |
| cert-manager | 3 pods Running；ClusterIssuer Ready=True（ACME account registered）✅ |
| ArgoCD | `platform-cert-manager`、`platform-site-cloud` 皆 Synced／Healthy ✅ |
| Certificate | Ready=True、secret `cloud-hwyuan-uk-tls` ✅ |
| console 死鏈 | 原始碼已修＋映像 `pf1-20261218` 已部署；login 頁 `www.hwyuan.uk`×0 ✅ |

## 8. 遺留問題與觀察

- cm `hwyuan-site` 的 deploy items 引用 `assets__fonts__martian-mono-400/600.woff2` 但 cm 缺該二鍵（字型 404 fallback）；字型檔在 repo 存在，可補入（PU3R 未標記，本包未處理）。
- deploy 的 nginx mount 為手動 patch（§3），pod 重建會遺失。
- site pod 歷史 8 次重啟（PU3R C-15）根因未查。
- ACME 無 contact email：沒有到期警告邮件；cert-manager 於到期前 30 天自動續約，Lab 無需人工介入。
- NodePort 外部不可達為如設計（SG 不開放 0.0.0.0/0），狀態頁誠實顯示「如設計（不對外）」。