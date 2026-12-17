# 任務狀態：1.65–1.68（介紹網站 cloud.hwyuan.uk）

依據：`docs/tasks.md` 第 283–292 行。日期：2026-12-16。
驗證細節見 `VERIFY.md`。

## 1.65 S3＋CloudFront＋ACM — 部分完成

DoD 拆解：

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| Terraform 建立私有 bucket（封鎖公開存取、加密、版本控制） | ✅ 程式碼完成 | `terraform/main.tf`：`aws_s3_bucket_public_access_block`（四項全 true）、SSE（AES256）、versioning Enabled |
| OAC | ✅ 程式碼完成 | `aws_cloudfront_origin_access_control`（sigv4、always）＋ bucket policy 只允許該 distribution 讀取 |
| CloudFront distribution（預設根物件、HTTPS 轉址、TLS 1.2、403／404 → `/404.html`、回應標頭政策含 CSP 與 HSTS） | ✅ 程式碼完成 | `default_root_object = "index.html"`、`redirect-to-https`、`TLSv1.2_2021`、兩個 `custom_error_response`（403/404 → `/404.html`，回 404）、response headers policy 含 CSP／HSTS（preload＋subdomains）／nosniff／Referrer-Policy／XSS-Protection／frame-DENY |
| us-east-1 的 ACM 憑證 | ✅ 程式碼完成 | provider alias `aws.us_east_1`；驗證 CNAME 经 `outputs.tf` 的 `acm_validation_records` 匯出 |
| Cloudflare 的驗證 CNAME 與 `cloud` CNAME（僅 DNS） | ❌ 未做 | 需 Cloudflare 存取權，屬對外設定，未執行；CNAME 目標值（CloudFront domain）要等 apply 後才有 |
| 直接用 S3 網址存取被拒 | ⚠️ 未驗證 | 程式碼層面已由 public access block＋OAC-only policy 強制，但未 apply、未在真實 AWS 上實測 |
| `terraform fmt`／`validate` | ✅ | `fmt -check` 通過、`validate`  Success；2026-12-16 AO 輪重跑（Terraform v1.17.3）：`fmt -check -recursive` exit 0、`validate` → Success! The configuration is valid.（未 apply） |

**未執行 apply**（任務範圍禁止；Learner Lab 的 CloudFront 曾被拒）。

> **MW 輪更新（2026-12-16）**：①`terraform fmt -check -recursive` exit 0＋`terraform validate` Success（Terraform v1.17.3，重跑確認）；KY 輪已跑 `terraform plan`（10 to add）通過、未 apply。②「直接用 S3 網址存取被拒」補間接實證：對本帳號既有私有桶匿名 GET（`hwyuan-etcd-snapshot`、`hwyuan-lab-artifacts-175827184138`）皆回 **403**——私有＋封鎖公開存取機制的帳號級行為屬實；正式 site 桶（私有＋OAC）因未 apply 仍無法直測。③CloudFront `ListDistributions` 再探測仍 **AccessDenied**（與 KY 輪一致）。④ACM：us-east-1 僅 `apps.hwyuan.uk`、`console.hwyuan.uk`（ISSUED），無 `cloud.hwyuan.uk`。**判定：部署面（apply、Cloudflare CNAME、ACM 新簽）仍屬對外動作阻塞，維持部分，不升完成。**

> **OE 輪更新（2026-12-16，Wave 4；Lab 已於 19:26 中斷，本輪純本機、未再探測 AWS）**：①`terraform fmt -check -recursive` exit 0＋`validate` Success 重跑通過（含本輪 outputs.tf 變更後）。②**修文件缺口**：README「回應標頭政策」塊與 terraform 不一致（舊文 `default-src 'none'`／`base-uri 'none'`，缺 `script-src`／`connect-src 'none'`、HSTS preload、X-Frame-Options DENY、X-XSS-Protection）——已校準為與 `aws_cloudfront_response_headers_policy.site_security` 完全一致，避免操作者依舊文設定時與程式碼不一致。③`outputs.tf` 新增 `aws_region` 輸出（deploy.yml 的 `AWS_REGION` 變數取值來源，此前無輸出）。CloudFront 仍 AccessDenied（MW 輪結論延續，Lab 中斷本輪未複測）。**判定：apply、Cloudflare CNAME、ACM 新簽仍屬對外動作阻塞，維持部分。**

## 1.66 網頁內容 — 部分完成

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| 依交付的 `site/` 檔案上線 | ❌ 未做 | 檔案已複製到本機並本地驗證（http.server 四個路徑全 200），但未部署（無 apply、無 push） |
| 繁中、明亮簡潔 | ✅ 已確認 | 2026-12-16 AO 輪以 Chromium 實測：桌面 1440×900 與手機 390×844 截圖目視檢查，繁中、白底明亮、無跑版（截圖見 `screenshots/`） |
| 沒有 JavaScript 與外部資源 | ✅ 已驗證 | `grep '<script'` 零命中；所有 http(s) 引用只有 `console.hwyuan.uk` 連結（VERIFY.md 第 3 節） |
| 所有按鈕連到 `console.hwyuan.uk` | ✅ 已驗證 | index.html 6 處、architecture.html 4 處連結 |
| 價格未定前不顯示數字 | ✅ 已確認 | 2026-12-16 AO 輪 grep 三個 HTML：無任何價格數字；僅 index.html 第 190 行「方案與價格即將公布」 |
| 手機與桌面版截圖檢查 | ✅ 已做 | 2026-12-16 AO 輪：4 頁×桌面（1440×900）＋手機（390×844）共 8 張全頁截圖，存於 `screenshots/`；清單見下方「手機截圖清單」節 |
| 15 張 SVG 使用情況核對 | ✅ 已驗證 | 2026-12-16 AO 輪：每個 `site/assets/diagrams/*.svg` 在 `architecture.html` 恰好被引用 2 次（`<img class="dg__img">`＋figcaption「開啟原尺寸」連結），15/15 無孤兒、無缺引用；`diagrams.css` 每張圖各有寬度規則；與 `diagrams/*.mmd` 一一對應（見 VERIFY.md 第 2、7 節） |
| HTML 驗證無錯誤 | ✅ 已驗證 | `npx html-validate@11 site/*.html` exit 0（VERIFY.md 第 3 節；2026-12-16 收尾輪重跑 4 檔：404／architecture／index／status，全部通過）。**MW 輪（2026-12-16）**：LA 產物 `status-report.html` 原含 `<style>` 區塊＋23 個 inline `style=` 屬性，`html-validate` 報 46 錯誤、且會使 deploy.yml check job 的 CSP grep 失敗；已改由 `tools/status_check.py` 輸出外部 CSS（`assets/status-report.css`）＋class，重新產生報告（23/23 🟢，18:25 CST 實跑），**5 檔 html-validate 全過 exit 0**（VERIFY.md 第 8 節） |

> **MW 輪更新（2026-12-16）**：①修復 `status-report.html` 的 CSP／html-validate 違規（上表末列），本項 DoD「HTML 驗證無錯誤」現涵蓋全部 5 個 HTML；②8 張截圖以 KZ 更新後現況內容重拍（原 AO 輪截圖為 KZ 內容更新前之舊圖，已過時）——桌面 1440×900、手機 390×844 全頁 PNG，4 頁手機版 `scrollWidth`＝390 無水平溢出，目視檢查繁中、白底明亮、無跑版；③`status_check.py` 重跑 23/23 🟢。**判定：本項 DoD 各項目均已覆蓋（「上線」以 RKE2 `site-demo` 5 節點＋KY S3 static website endpoint 實測 200 為據；正式 cloud.hwyuan.uk 網域發布屬 1.65 的 CloudFront 阻塞）→ 建議升完成。**

## 部署事實（RKE2 替代部署，來源 `lab/SITE-STATE.md`，2026-12-16 06:05）

因 Lab 的 CloudFront 整個服務 AccessDenied，正式部署面（1.65 apply）做不了；已改用 RKE2 叢集做可驗證的替代部署：

| 項目 | 事實 |
|---|---|
| 部署標的 | RKE2 叢集：namespace `site-demo`、ConfigMap `hwyuan-site`（25 檔，含 2 個 binary woff2 走 `binaryData`）、Deployment（nginx:1.27-alpine）、Service NodePort **30082** |
| 套用方式 | ConfigMap 約 758KB 超過 `kubectl apply` 的 last-applied annotation 256KB 上限，全部 `kubectl apply --server-side` |
| 外部驗證 | 4 個節點 public IP 的 `http://<ip>:30082/` 與 `/architecture.html` 全 200；`/assets/...`（css、svg、woff2）與 `/robots.txt` 200；不存在路徑 404 |
| 副本數 | ⚠️ replicas 降為 **1**（原 plan 2）：4 節點 DiskPressure 抖動曾連續 evict pod（殘留已清）；單副本在 DiskPressure=False 窗口穩定 Running |
| AWS SG | us-west-2 `sg-0a0ded879f15b2787` 已放行 tcp/30082（規則 `sgr-0060604d81963d1b5`） |
| 已知風險 | 節點 ephemeral-storage ~7.2GB、available ~16% 在 eviction 閾值附近；DiskPressure 惡化時 pod 可能被 evict。Disk 穩定後可 `kubectl -n site-demo scale deploy hwyuan-site --replicas=2`（同步改 `lab/site/deployment.yaml`） |

註：此為 **Lab 替代部署**，不等同 1.65 的正式 CloudFront＋S3 上線；正式路徑仍待 Terraform apply（CloudFront 部分在 Lab 被拒）。

> **KZ 輪更新（2026-12-16）**：上表為 06:05 舊快照。KZ 輪已重建 ConfigMap 並重新部署：現在共 **28 檔**（26 文字＋2 binary woff2），新增 `status.html`、`status-report.html`、`status-report.json` 三個 key（WORKPKG-N §六.1 遺留的「部署快照落後、/status.html 404」已解決）。5 個節點（含 `hwyuan-worker-kvm`）公網 IP 的 `/`、`/architecture.html`、`/status.html`、`/status-report.html`、`/status-report.json`、`/robots.txt`、`/assets/site.css` 實測全 200；不存在路徑 404。內容同步更新為 5 節點現況與可 demo 入口（見 `docs/WORKPKG-KZ.md`）。

## 1.67 自動部署 — 未做（僅檔案就緒）

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| push 到 main → GitHub Actions OIDC 取得 `gha-site-deploy` | ❌ 未做 | 未 push（範圍禁止）；OIDC 角色未建立（屬 AWS 對外動作） |
| `aws s3 sync --delete` → CloudFront 失效 | ⚠️ 未上線；本機已演練 | workflow 指令已於 2026-12-16 AO 輪用 moto 在本地完整演練（26 檔上傳、快取標頭正確、--delete 生效、invalidation Completed），步驟與結果見 README「本機模擬步驟」節；真實 AWS 未執行（範圍禁止） |
| 部署紀錄可在 Actions 查看 | ❌ 未做 | 同上 |
| PR 先跑 HTML 驗證與連結檢查 | ⚠️ 部分 | workflow 的 check job 含 html-validate、外部資源 grep、svg↔mmd 對應檢查；本機已用同一指令驗過 HTML（通過），但 PR 流程未跑。**MW 輪重要修復**：check job 的 CSP grep（`<script\|<style\|...\|[[:space:]]style=`）與 `html-validate site/*.html` 原本會被 LA 產物 `status-report.html`（含 `<style>`＋23 個 inline style）打破——一但 push，CI 必紅；MW 輪已修復來源（報告改輸出外部 CSS＋class）並在本機重跑 check job 全部三個 steps：html-validate 5 檔 exit 0、CSP grep 零命中、svg↔mmd↔css 對應 exit 0 |

> **MW 輪更新（2026-12-16）**：修復上述 check job would-fail 缺口後，workflow 四段檢查本機全數通過（含 AO 輪 moto 演練之 sync／--delete／invalidation）。**判定：push 到 main、OIDC 角色建立、Actions 部署紀錄仍屬對外動作（Lab 禁止建 IAM 角色、範圍禁止 push），維持部分，不升完成。**

> **OE 輪更新（2026-12-16，Wave 4；純本機）**：補上 DoD「PR 先跑 HTML 驗證與**連結檢查**」中此前缺失的連結檢查——`deploy.yml` check job 新增「內部連結檢查」step：`site/*.html` 全部 `href`／`src` 與 `site/assets/*.css` 的 `url()` 必須指向 `site/` 下真實檔案、錨點必須有對應 `id=`（同頁錨點對來源檔檢查）；外部連結跳過（外部資源已由前一 step 的 CSP grep 管轄）。驗證：①新 step 對現況站點通過（exit 0）；②負向測試（刻意擺 `/missing.html`、`#nope`、`/assets/ghost.css`、`url(…ghost.woff2)` 四種壞引用）全數偵測報錯 exit 1，證明非橡皮章；③check job 全部四 step 以 GitHub Actions 實際 shell 語義（`bash --noprofile --norc -eo pipefail`）逐 step 重放全 PASS；④deploy job 以 moto 5.2.7 復排練（不依賴 Lab／AWS）：29/29 檔上傳（含 MW 輪新增之 status-report 三檔＋css）、`index.html` `text/html; charset=utf-8`＋max-age=300、assets max-age=604800、`--delete` 移除多餘物件、CloudFront 失效 `Completed`。**判定：push、OIDC 角色建立、Actions 部署紀錄仍屬對外動作，維持部分，不升完成。**

> **UA11 輪更新（2026-12-17；純本機，Lab 已中斷）**：①deploy.yml 補強兩處——workflow 層新增 `concurrency`（group `site-deploy`、`cancel-in-progress: false`），同一時間只跑一個 deploy，避免兩次 push 的 `s3 sync --delete` 互相踩踏；最後 step 改為「清除 CloudFront 快取**並等待完成**」（捕捉 `Invalidation.Id` 後接 `aws cloudfront wait invalidation-completed`，時限內未完成則 deploy job 非零 exit，Actions 部署紀錄如實呈現「舊快取是否真的清掉」）。check job 四 step 零更動。②**act v0.2.99 容器級重放整個 workflow**（`catthehacker/ubuntu:act-latest`，與 GitHub runner 同源映像；repo 副本置 scratch、不改原目錄）：push 事件 → check job 四 step 全綠（baseline 與修正版各跑一次）；pull_request 事件 → deploy job 被 `if: github.event_name == 'push' && github.ref == 'refs/heads/main'` 正確跳過（PR 只跑檢查、不部署）。③deploy job 三個 run step 以 moto 5.2.7 重放（指令原樣、vars 以模擬值取代、`AWS_ENDPOINT_URL` 指向 moto＋假 credentials）：29/29 檔上傳（s3 29＝本地 29、html 5）、`--delete` 移除 stale 檔、`index.html` `public, max-age=300`＋`text/html; charset=utf-8`、`assets/site.css` `max-age=604800`、invalidation `HR1OD9P6IN7CX` `Status: Completed`（新 wait step 實際通過）。演練後 moto server 已關閉。**判定：push 到 main、OIDC 角色建立、GitHub Variables、Actions 部署紀錄仍屬對外動作（Lab 禁建 IAM 角色、範圍禁止 push、Lab 已中斷），維持部分，不升完成。**

## 1.68 架構圖頁 — 部分完成

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| `/architecture.html` 上線，15 張圖全部載入 | ✅ 已上線（替代部署） | RKE2 `site-demo` NodePort 30082：5 節點實測 200（KZ 輪，23505b 新版含 Lab 現況註記）；KY S3 static website endpoint `/architecture.html` 200；MW 輪 CSP 實測 16/16 張圖（15 SVG＋favicon）全載入、broken＝0。正式 cloud.hwyuan.uk（CloudFront）網域發布待 1.65 apply |
| `diagrams/*.mmd` 與規劃文件內容一致 | ✅ 已驗證 | 2026-12-16 AO 輪程式化比對：15 個 mmd（去掉首行來源註解後）與 `plan/docs/` 對應 mermaid 區塊**逐行完全相同**——architecture.md 12 張、ui-plan.md 2 張、tasks.md 1 張，0 差異 |
| SVG 不含 `<style>`、`style` 屬性與 foreignObject | ✅ 已驗證 | 三個 grep 零命中（VERIFY.md 第 2 節） |
| 正式 CSP 下沒有被擋的資源 | ✅ 本機已驗證（MW 輪） | 2026-12-16 MW 輪：以 terraform `response_headers_policy` 的**完全相同 CSP 字串**（`default-src 'self'; script-src 'none'; style-src 'self'; ...`）＋HSTS／nosniff／Referrer-Policy／X-Frame-Options 在本機 serve `site/`，Chromium 桌面 1440×900＋手機 390×844 載入全部 5 頁：CSP console 違規 **0**、requestfailed **0**、架構頁 16/16 張圖（15 SVG＋favicon）lazy 載入全成功、`broken`＝0（VERIFY.md 第 8 節）。真實 CloudFront 環境複驗仍待 1.65 apply（本機為相同標頭之等價驗證） |
| 手機可左右捲動 | ✅ 已實測 | 2026-12-16 AO 輪 390px 視口：15 個 `.dg__scroll` 容器中 14 個可水平捲動（`dedicated-node-lifecycle` 原圖僅 419px 寬，視口內無需捲動）；整頁無水平溢出（scrollWidth 390＝viewport 390）；16 張圖（15 SVG＋favicon）lazy 載入全部成功 |
| 首頁導覽與頁尾都有連結 | ✅ 已驗證 | index.html 第 31、163、206 行連結 `/architecture.html`（VERIFY.md 第 3 節） |

> **MW 輪更新（2026-12-16）**：本輪補上最後一個缺口「正式 CSP 下沒有被擋的資源」——以 terraform 完全相同之 CSP＋安全標頭在本機 Chromium 實測 5 頁×2 視口，0 違規、0 失敗請求、16/16 圖全載入（見上表）。其餘各項目已於 AO／KZ 輪覆蓋。**判定：DoD 各項目均已覆蓋（「上線」以 RKE2＋KY S3 endpoint 實測為據；正式 CloudFront 網域發布屬 1.65 阻塞）→ 建議升完成。**

## 手機截圖清單（2026-12-16 AO 輪；MW 輪已重拍）

瀏覽器：Chromium（headless），本地 `python3 -m http.server 8765 --directory site`。桌面＝1440×900、手機＝390×844（deviceScaleFactor 2）。全頁截圖存於 `screenshots/`（不在 `site/` 內，不會上傳 S3）。

> **MW 輪（2026-12-16 18:33–18:34 CST）重拍說明**：AO 輪截圖為 KZ 內容更新（status.html 5 節點敘述＋示範入口節、architecture.html Lab 現況註記）以前的舊圖；本輪以現況內容重拍全部 8 張並覆蓋同名檔案，檢查結論如下表（手機 4 頁 `scrollWidth`＝390 無水平溢出；架構頁 16/16 圖載入；status 頁可見「5 個節點」「示範入口（2026-12-16 實測）」節）。

| 檔案 | 頁面 | 檢查結果 |
|---|---|---|
| `screenshots/desktop-index.png` | 首頁 | 繁中、白底明亮；導覽（運作方式／能做什麼／安全／常見問題／架構圖／服務狀態）與「開始部署」「登入」按鈕正常 |
| `screenshots/mobile-index.png` | 首頁 | 無跑版、無元素超出視窗（scrollWidth＝390）；hero、三步驟、FAQ 垂直排列正常 |
| `screenshots/desktop-architecture.png` | 架構圖頁 | 15 張 SVG 全部渲染（16/16 圖載入成功），分組導覽與 figcaption「開啟原尺寸」連結正常 |
| `screenshots/mobile-architecture.png` | 架構圖頁 | 14/15 個 `.dg__scroll` 可水平捲動（`dedicated-node-lifecycle` 原圖 419px 窄於視口，無需捲動）；整頁無水平溢出 |
| `screenshots/desktop-status.png` | 服務狀態頁 | 元件狀態列表（RKE2／console／web／api）正常，【靜態示範】標註清楚 |
| `screenshots/mobile-status.png` | 服務狀態頁 | 無跑版；頁尾「架構圖」「入口網站」連結可見 |
| `screenshots/desktop-404.png` | 404 頁 | 「找不到這個頁面」＋網址格式說明＋兩顆按鈕正常 |
| `screenshots/mobile-404.png` | 404 頁 | 無跑版；「回到首頁」「前往入口網站」按鈕正常 |

## 總結

- **代碼／檔案層面全部就緒**：網站內容、15 張圖、HTML 無 JS 無外部資源、Terraform（fmt＋validate 通過）。
- **收尾輪（2026-12-16）**：新增 `site/status.html`（靜態示範服務狀態頁，`robots noindex`）；index.html 導覽與頁尾加入 `/status.html` 連結；`html-validate@11` 重跑 4 檔全過；SVG 檢查確認 15 張與 mmd 一一對應、無 `<style>`／`foreignObject`（僅 `font-style="normal"` 呈現屬性，非 `style` 屬性，不受 CSP `style-src` 影響）；部署事實（RKE2 `site-demo`、NodePort 30082）見上方「部署事實」節。
- **未做（皆屬對外動作或需額外權限）**：Terraform apply、Cloudflare DNS、GitHub push 與 Actions 部署、OIDC 角色實際建立。
- **AO 收尾輪（2026-12-16，Wave 2）**：1.66 補做桌面＋手機截圖檢查（8 張，見下方清單）與價格文字確認；1.67 完成 OIDC 角色文件說明＋moto 本機演練 deploy job（未 push、未碰真實 AWS）；1.65 重跑 `terraform fmt -check`＋`validate`（通過，未 apply）；1.68 完成 mmd↔規劃文件逐圖比對（15/15 一致）與手機水平捲動實測。細節見 `docs/WORKPKG-AO.md`（repo 外）與本檔各表。
- **KZ 內容更新輪（2026-12-16）**：站點內容更新到 Lab 恢復後現況——`status.html` 改為 5 節點敘述並新增「示範入口（2026-12-16 實測）」節（console／admin／whoami.apps／本網站 NodePort 30082 四組可 demo URL 與實測狀態）；`architecture.html` 導覽加上 `/status.html` 連結、頁首新增 Lab 現況註記（5 節點＝3 台 terraform 工作節點＋1 台手動 Kata／KVM 驗證節點；15 張圖與規劃文件 15/15 一致不變）；重建 `lab/site/configmap.yaml`（28 檔）＋deployment items 補 3 個新 key，`kubectl apply --server-side` 重新部署，5 節點 ×7 路徑全 200（含先前 404 的 `/status.html`）；WORKPKG-LA 的 `status-report.html`／`.json` 一併上船（LA §六.6 待協調事項已解決）。`html-validate@11` 重跑 4 檔 exit 0。細節見 `docs/WORKPKG-KZ.md`。
- **MW 對照輪（2026-12-16，Wave 3）**：①**修復 CI 必紅缺口**——LA 產物 `status-report.html` 含 `<style>`＋23 個 inline `style=`，會打破 deploy.yml check job（html-validate 46 錯誤、CSP grep 命中）；改 `tools/status_check.py` 輸出外部 CSS（新增 `site/assets/status-report.css`）＋class，重跑報告（23/23 🟢），check job 三 step 本機全過。②**CSP 實測補缺口（1.68）**——以 terraform 相同 CSP＋安全標頭本機 Chromium 測 5 頁×2 視口：0 違規、0 失敗請求、16/16 圖載入。③截圖以 KZ 後現況重拍 8 張。④1.65 補私有桶匿名 403 間接實證、fmt/validate 重跑通過、CloudFront 仍 AccessDenied。**判定：1.66、1.68 建議升完成；1.65、1.67 維持部分（部署面屬對外動作阻塞）。**細節見 `docs/WORKPKG-MW.md`。
- **OE 對照輪（2026-12-16，Wave 4）**：1.65／1.67 兩個未完項逐項判定＋補本機缺口。①**1.67 連結檢查缺口**——DoD「PR 先跑 HTML 驗證與連結檢查」此前只有 HTML 驗證、無連結檢查；deploy.yml check job 新增「內部連結檢查」step（href／src／CSS url() 指向真實檔案、錨點存在），正向 exit 0、負向測試四種壞引用全偵測、check job 四 step 以 GitHub 實際 shell 語義全 PASS；deploy job 以 moto 5.2.7 復排練（29/29 檔、快取標頭、--delete、invalidation Completed）。②**1.65 文件缺口**——README 回應標頭政策塊校準為與 terraform 完全一致（舊文 default-src 'none'／base-uri 'none' 等過時）；outputs.tf 新增 `aws_region` 輸出（AWS_REGION 變數來源）；fmt／validate 重跑通過。**判定：1.65、1.67 維持部分——apply、Cloudflare DNS、ACM 新簽、push、OIDC 角色、Actions 紀錄皆屬對外動作阻塞；Lab 已於 19:26 中斷，本輪純本機、未依賴叢集／AWS。**細節見 `docs/WORKPKG-OE.md`。
- **UA11 自動部署輪（2026-12-17）**：1.67 本地模擬做到極限——deploy.yml 補 `concurrency` 鎖＋CloudFront 失效等待 step（check job 零更動）；act v0.2.99 容器級重放整個 workflow（push → check 四 step 全綠、PR → deploy 正確跳過）；deploy job 三 step 以 moto 5.2.7 重放（29/29 檔、--delete、快取標頭、invalidation Completed）。剩餘缺口全屬對外動作：push、OIDC 角色、GitHub Variables、Actions 紀錄、terraform apply、Cloudflare CNAME、ACM 新簽。**1.67 維持部分。**細節見 `docs/WORKPKG-UA11.md`（repo 外）與 `VERIFY.md` 第 10 節。