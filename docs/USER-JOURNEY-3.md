# USER-JOURNEY-3 — 用戶旅程 C：公開網站／狀態頁／公開入口／架構頁／console 主導航

> 檢查日期：2026-12-18（Asia/Taipei）。方式：curl（HTTP/TLS/DNS）＋ 實際瀏覽器（console.hwyuan.uk 12 個路由、Cognito、Grafana）＋ 唯讀 kubectl／port-forward 觀測。
> 原則：只讀，未改任何程式或部署。
> 範圍：cloud.hwyuan.uk（首頁／architecture／status）、console 未登入行為、主導航每頁、admin.hwyuan.uk、grafana.hwyuan.uk、繁中使用字。

## 結論（一句話）

**公開入口 cloud.hwyuan.uk 完全不可用（P0：DNS 指到錯誤的 NLB＋憑證是 Traefik 預設自簽憑證），console 本體反而健康**——12 個主路由全部正常渲染、無卡載入；但「介紹網站」外部連結指向無 DNS 記錄的 www.hwyuan.uk（死鏈），狀態頁「27/27 🟢」掩蓋了 20 個 NodePort 探測全超時的事實。

## 問題總表

| 編號 | 檢查項 | 結果 | 分級 | 描述 | 證據 |
|---|---|---|---|---|---|
| C-01 | cloud.hwyuan.uk 首頁／architecture／status 可達性 | **FAIL** | **P0** | 公開網域 DNS（CNAME）指向 `hwyuan-apps-nlb`（應用 NLB），不是 site 部署位置；三個路由全部回 Go 預設 `404 page not found`（text/plain）。站點實際部署在 `site-demo/hwyuan-site`（NodePort 30082，pod Running，`/` 回 200），公開入口與部署位置錯開，用戶完全進不了介紹網站。 | `curl https://cloud.hwyuan.uk/` → 404；`getent hosts cloud.hwyuan.uk` → 54.149.126.20／32.184.216.21（`hwyuan-apps-nlb-...elb.amazonaws.com`）；port-forward 站點本體 `/` → 200（zh-Hant-TW 首頁） |
| C-02 | cloud.hwyuan.uk TLS 憑證 | **FAIL** | **P0** | 憑證為 `CN=TRAEFIK DEFAULT CERT` 自簽憑證，SAN 是隨機容器hostname（`fd499317....traefik.default`），不含 cloud.hwyuan.uk → 瀏覽器必顯示憑證警告。即使修好路由，憑證仍是錯的。 | `openssl s_client -connect cloud.hwyuan.uk:443` → subject/issuer 均 `CN = TRAEFIK DEFAULT CERT`；curl 預設報 `SSL certificate problem: self-signed certificate` |
| C-03 | console 外链「介紹網站」「了解平台」 | **FAIL** | **P1** | console footer「介紹網站」與 /login「了解平台」均指向 `https://www.hwyuan.uk/`，但 **www.hwyuan.uk 無 DNS 記錄**（apex hwyuan.uk 亦無）→ 死鏈，主要對外入口點過去是「找不到主機」。 | `getent hosts www.hwyuan.uk` → 無記錄；`curl https://www.hwyuan.uk/` → `(6) Could not resolve host`；連結實測自 DOM：`a[href]` = `https://www.hwyuan.uk/` |
| C-04 | /status、/architecture 美觀 URL | **FAIL** | **P1** | 站點 nginx 只認 `/status.html`、`/architecture.html`（`location /` 無 try_files/rewrite）→ 任務與用戶直覺的 `/status`、`/architecture` 回 **nginx 原版 404**；本地有 `404.html` 品牌頁但 nginx `error_page` 被註解掉，404 無品牌樣式。 | port-forward 實測：`/status` → 404（nginx/1.27.5 原版）、`/status.html` → 200；`/architecture` → 404、`/architecture.html` → 200；nginx conf `#error_page 404 /404.html;` 被註解 |
| C-05 | 狀態頁「27/27 🟢」真實性 | **FAIL** | **P1** | 狀態頁宣稱「🟢 Operational｜健康 27／非預期 0／不可達 0（共 27）」，但 **20 個 NodePort 探測全部 15 秒超時**（HTTP ERR），仍被標 🟢「如設計」；且探測用的節點公網 IP（44.255.78.177、34.210.13.1、35.165.176.222、184.36.72.83、44.243.71.111）與当前叢集不符——叢集 2 天前重建、现有 6 節點、worker EXTERNAL-IP 為 `<none>`，頁面仍用舊 5 節點佈局。「全綠」不代表 NodePort 實際可達。全頁只有 🟢，無黃無紅。 | `/status.html` 內容：每列 NodePort 均「🟢 如設計｜HTTP ERR｜15xxx ms｜URLError: timed out」；`kubectl get nodes -o wide` → 6 節點、worker EXTERNAL-IP `<none>`、control 44.247.27.229 |
| C-06 | 未登入時主路由是否導向 /login | **FAIL（预期不符）** | **P1** | 未登入存取 `/`、`/apps`、`/deploy`、`/compose`、`/domains`、`/builds`、`/registries`、`/usage`、`/billing`、`/account`、`/report` 全部直接 200 渲染（頁內以「登入後查看…」文案提示），**沒有任何路由級 302 到 /login**；`/admin` 回**裸文字「403 Forbidden」**（無品牌頁、無說明）。資料未外洩（內容有 gate），但與「主路由導向登入」的設計預期不一致，且 403 體驗差。是否為缺陷需 owner 確認。 | curl 未登入實測：11 路由全 200、`/admin` → 403（body 僅 `403 Forbidden`）；瀏覽器目視各頁皆渲染完整导航與登入 CTA |
| C-07 | 架構頁內容過時（節點數） | FAIL | P2 | 架構頁「Lab 現況註記（2026-12-16）」仍寫「5 個節點——3 台 terraform 管理工作節點＋1 台手動 Kata/KVM 節點」；当前實為 **6 節點**（1 control＋5 worker，其中 1 台僅數小時新、README 記載 2 台 drained/cordon）。日期與節點數均過時。（未發現「四節點」「尚未 push」字樣。） | `/architecture.html` 文字；`kubectl get nodes` → 6 節點；README.md「現 6 節點」 |
| C-08 | 狀態頁簡體字殘留 | FAIL | P2 | 狀態頁繁中頁面混入簡體／中國用語：「叢集**内**的」「**服務器端**渲染」「NLB **应用**路由」「repo **内**」「**静态**設計基準」。首頁與架構頁無此問題。 | `/status.html` 全文扫描：内×2、应×1、态×1 等；對照 `index.html`/`architecture.html` 無簡體字 |
| C-09 | 登入流程（console → Cognito） | PASS（部分驗證） | — | /login「用學校信箱登入」按鈕正確觸發 Cognito PKCE 流程（`hwyuan-console.auth.us-west-2.amazoncognito.com`，S256），Cognito Sign-in 頁正常載入。**無憑證，無法驗證完整登入**（不猜測帳密）。登入文案限制「@asia.edu.tw 或 @live.asia.edu.tw 學校信箱」，實際 Cognito 註冊政策未能驗證。 | 瀏覽器點擊實測 → location 轉入 Cognito `/login?...code_challenge_method=S256`；title「🐴 Signin」 |
| C-10 | admin.hwyuan.uk | PASS（部分驗證） | — | `/` → 302 導向 Cognito OAuth（`hwyuan-operators.auth...`，符合設計）；跟隨轉址後 Cognito 頁 200 載入（title「Signin」）。**無營運憑證，無法驗證登入**；頁面註記「營運人員登入時需要多重驗證」。 | `curl -w %{redirect_url}` → 302 Cognito authorize；`-L` → 200 |
| C-11 | grafana.hwyuan.uk | PASS（部分驗證） | — | `/` → 302 `/login`；登入頁正常載入（Grafana 13.4.0，`/api/health` database ok）；API 需鉴权（`/api/org`、`/api/search` → 401，匿名開啟已關閉，属安全行為）。**無憑證無法驗證登入**。 | curl 實測；`/api/health` → `{"database":"ok","version":"13.4.0"}` |
| C-12 | console 主導航 12 頁可開性 | **PASS** | — | `/`、`/login`、`/apps`、`/deploy`、`/compose`、`/domains`、`/builds`、`/registries`、`/usage`、`/billing`、`/account`、`/report` 全部 200 且完整渲染，**無一直「載入中」、無 404/500**。（/compose 的「載入」是範例按鈕文字，非載入狀態。）未登入無 token 時各頁降级为「登入後查看」提示，無報錯橫幅。 | 瀏覽器逐頁實測 innerText＋HTTP code；`/usage` 日期區間「2026-12-01 至 2026-12-17（UTC）」正常 |
| C-13 | 登入／Cognito／Grafana 介面語言 | FAIL | P2 | 平台本體繁中，但 Cognito 登入頁與 Grafana 皆**全英文**（「Sign in with your email and password」、Grafana `lang="en-US"`），用戶旅程中語言不一致。 | Cognito 頁 innerText；`curl grafana/login` → `<html lang="en-US">` |
| C-14 | /login 預覽區文字 | FAIL | P2 | 登入頁 hero 預覽「https:// blog 應用 **-wai** 帳號 .apps.hwyuan.uk」——`-wai` 為硬編碼範例帳號名，語意破碎（應為可替换的範例佔位）。 | /login innerText 實測 |
| C-15 | site pod 穩定性 | 觀察 | P2 | `site-demo/hwyuan-site` pod 已重啟 **8 次**（最近一次 98 分钟前），虽当前 Running，稳定性值得留意。 | `kubectl get pods -n site-demo` → `1/1 Running 8 (98m ago) 34h` |
| C-16 | whoami 404 洩漏內部資訊 | FAIL | P2 | `whoami.apps.hwyuan.uk/<任意路徑>` 的 404 頁洩漏 pod hostname、cluster IP、RemoteAddr（whoami 預設行為）。屬 demo 應用，風險低但對外可见。 | `curl .../nonexistent` → `Hostname: whoami-7b6f5d49bb-fsmc2 / IP: 10.42.5.66 ...` |
| C-17 | 架構頁／首頁 a11y 與用字 | PASS（微瑕） | — | 兩頁 `lang="zh-Hant-TW"`、有「跳到主要內容」skip link、正文無英文殘留；架構頁 16 張圖 15 張有 alt（1 張缺）。SVG 圖無 `<title>` 元素（螢幕阅读器不讀圖內文字）。 | DOM 掃描：alt 15/16；`<svg>...<title>` 0 個 |
| C-18 | 首頁內容時效性 | PASS | — | 首頁無節點數、無「尚未 push」等過時敘述、無簡體字；內部連結一致使用 `.html`（與實際部署相符）。hero 的「執行中 2 個副本」為展示文案，可接受。 | `/`（站點本體）全文扫描：節點數/日期/簡體字 0 命中 |
| C-19 | console 后端 API | PASS | — | `/api/` 308→`/api` 200 `{"status":"ok"}`；`/healthz` 200 `{"status":"ok"}`（與 docs/FINAL-URLS.md 記載一致）。 | curl 實測 |

## 分級統計

- **P0：2**（C-01 公開網域路由錯、C-02 憑證錯誤）
- **P1：4**（C-03 死鏈、C-04 美觀 URL 404、C-05 狀態頁誤導性全綠、C-06 無登入導向＋裸 403）
- **P2：7**（C-07 節點數過時、C-08 簡體字、C-13 語言不一致、C-14 預覽文字、C-15 pod 重啟、C-16 404 洩漏、C-17 a11y 微瑕）
- **PASS／部分驗證通過：7**（C-09、C-10、C-11 部分驗證；C-12、C-17、C-18、C-19 通過）

## 用戶視角的實際體驗摘要

1. 用戶拿到 cloud.hwyuan.uk → **瀏覽器憑證警告＋404**，完全進不去（P0×2 疊加）。
2. 改走 console.hwyuan.uk → 商店、部署精靈、Compose、我的應用等 12 頁**全部正常**，繁中、無卡載入；未登入各頁顯示「登入後查看」而非跳轉登入頁。
3. 點「了解平台／介紹網站」→ **www.hwyuan.uk 解析失敗**，死鏈。
4. 點登入 → Cognito 英文登入頁正常（限學校信箱；無憑證無法走完）。
5. 看狀態頁（若站點可達）→ 「27/27 🟢」但 20 個 NodePort 實際全超時，且節點清單是舊的。

## 未驗證項（需憑證，未猜測）

- Cognito 完整登入（console 租戶端、admin 營運端）與 MFA 流程。
- Grafana 登入後儀表板內容。
- 登入頁宣稱的「@asia.edu.tw／@live.asia.edu.tw 信箱」是否為 Cognito 實際註冊限制。
