# 驗證紀錄（hwyuan-site 複製與內容檢查）

日期：2026-12-16。所有指令在 `/home/ubuntu/hwyuan/hwyuan-site/` 執行（另註者除外）。

## 1. 來源複製完整性

來源：`/home/ubuntu/.hermes/profiles/mian/cache/scratch/hwyuan-plan/hwyuan-cloud-plan-v0.11/hwyuan-site/`

```
$ cp -a <來源>/. /home/ubuntu/hwyuan/hwyuan-site/
COPY_OK
$ diff -rq <來源> /home/ubuntu/hwyuan/hwyuan-site
DIFF_CLEAN
```

`diff -rq` 無任何差異（本文件與 `terraform/`、`.gitignore` 的 `.terraform/` 行、`STATUS.md` 為本次新增，見第 5 節）。

## 2. SVG 特性圖檢查（任務 1.68 相關）

```
$ ls site/assets/diagrams/*.svg | wc -l
15
```

SVG 數量 = **15**，與 `diagrams/*.mmd` 的 15 個檔案一一對應：

```
$ fail=0; for f in site/assets/diagrams/*.svg; do n=$(basename "$f" .svg); [ -f "diagrams/$n.mmd" ] || { echo "缺少 $n.mmd"; fail=1; }; done; echo done
done   （全部 svg 都有對應 mmd）
```

禁止模式檢查（三個 grep 均無輸出，即零命中）：

```
$ grep -l '<style' site/assets/diagrams/*.svg        # 無輸出
$ grep -l ' style=' site/assets/diagrams/*.svg       # 無輸出
$ grep -l 'foreignObject' site/assets/diagrams/*.svg # 無輸出
```

## 3. HTML 檢查（任務 1.66 相關）

無 `<script`：

```
$ grep -n '<script' site/index.html site/architecture.html
（無輸出，grep exit 1）
```

外部資源引用：所有 `http(s)` 的 `src`/`href` 只有指向 `console.hwyuan.uk` 的連結，無任何外部 css/js/圖片/字型載入：

```
$ grep -nEo '(src|href)="https?://[^"]*"' site/index.html site/architecture.html | grep -v 'console.hwyuan.uk'
（無輸出，grep exit 1）

$ grep -nEo '(src|href)="https?://[^"]*"' site/index.html site/architecture.html
site/index.html:34:href="https://console.hwyuan.uk/"
site/index.html:35:href="https://console.hwyuan.uk/"
site/index.html:60:href="https://console.hwyuan.uk/"
site/index.html:106:href="https://console.hwyuan.uk/"
site/index.html:197:href="https://console.hwyuan.uk/"
site/index.html:207:href="https://console.hwyuan.uk/"
site/architecture.html:34:href="https://console.hwyuan.uk/"
site/architecture.html:35:href="https://console.hwyuan.uk/"
site/architecture.html:305:href="https://console.hwyuan.uk/"
site/architecture.html:315:href="https://console.hwyuan.uk/"
```

首頁導覽與頁尾都有 architecture.html 連結：

```
$ grep -n 'architecture.html' site/index.html
31:        <a href="/architecture.html">架構圖</a>
163:        <p class="security__more"><a href="/architecture.html#g-isolation">看隔離與安全的架構圖</a></p>
206:        <a href="/architecture.html">架構圖</a>
```

HTML 驗證（與 `.github/workflows/deploy.yml` 的 check job 同一指令）：

```
$ npx --yes html-validate@11 site/*.html
site/404.html site/architecture.html site/index.html   （exit 0，無錯誤）
```

## 4. HTTP server 實測

```
$ cd site && python3 -m http.server 8765 &   # 背景執行
$ curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/               → 200
$ curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/architecture.html → 200
$ curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/404.html       → 200
$ curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/robots.txt     → 200
$ kill <server pid>   # server 已關閉（returncode -15，即 SIGTERM 正常結束）
```

## 5. Terraform（任務 1.65，只寫不 apply）

`terraform/` 為本次新增（來源沒有）。`terraform` 版本可用於 `/home/ubuntu/.local/bin/terraform`。

```
$ cd terraform
$ terraform fmt -recursive        # 格式化 main.tf、outputs.tf（exit 0）
$ terraform fmt -check -recursive # FMT_OK（exit 0，格式一致）
$ terraform init -backend=false   # exit 0（下載 aws、random provider）
$ terraform validate
Success! The configuration is valid.   （exit 0）
```

過程中修正過兩個問題：distribution 對 bucket policy 的 `depends_on` 造成循環參照（已移除）；ACM 驗證資源改用 `domain_validation_options` 並以 outputs 匯出 CNAME（避免 apply 卡等 DNS）。

**未執行 `terraform apply`**（對外動作，且 Learner Lab 的 CloudFront 曾被拒）。

`.gitignore` 新增一行 `.terraform/`（terraform init 的產物目錄）。

## 6. 本次新增檔案

- `terraform/main.tf`、`terraform/variables.tf`、`terraform/outputs.tf`
- `terraform/.terraform/`、`terraform/.terraform.lock.hcl`（init 產物；lock 檔建議隨 repo 提交）
- `VERIFY.md`（本檔）、`STATUS.md`
- `.gitignore` 加 `.terraform/` 一行

除上述之外，與來源完全一致（見第 1 節 `diff -rq`）。

## 7. AO 收尾輪驗證（2026-12-16，Wave 2）

### 7.1 Terraform 重跑（1.65，未 apply）

```
$ terraform fmt -check -recursive   → exit 0（FMT_OK）
$ terraform validate                → Success! The configuration is valid.（Terraform v1.17.3）
```

### 7.2 HTML 驗證重跑（1.66）

```
$ npx --yes html-validate@11 site/*.html   → exit 0（404／architecture／index／status 四檔全過）
```

### 7.3 mmd ↔ 規劃文件逐圖比對（1.68）

程式化比對（去掉 mmd 首行 `%% 來源` 註解、忽略_blank行差異後逐行 diff）：

| 來源文件 | 圖數 | 結果 |
|---|---|---|
| `plan/docs/architecture.md` | 12（aws-overview、image-routing、deploy-from-store、tenant-isolation、dedicated-node-lifecycle、platform-cicd、shared-pool-autoscaling、control-node-recovery、nodes-and-allocation、rebalancing、public-entrypoints、deploy-compose） | 全部 IDENTICAL |
| `plan/docs/ui-plan.md` | 2（console-navigation、app-states） | 全部 IDENTICAL |
| `plan/docs/tasks.md` | 1（build-phases） | IDENTICAL |

**15/15 與規劃文件完全一致，0 差異。**

### 7.4 SVG 使用情況核對（1.66）

每個 `site/assets/diagrams/*.svg` 在 `architecture.html` 的引用次數：15 個檔皆為 **2**（`<img class="dg__img" src=...>` ＋ figcaption「開啟原尺寸」連到原尺寸 SVG）；無未被引用的 SVG、無引用了不存在的 SVG。`diagrams.css` 15 條 `#dg-*` 寬度規則齊全（與 deploy.yml check job 的對應檢查同一邏輯，本機跑過 exit 0）。

### 7.5 截圖與手機實測（1.66／1.68）

- 8 張全頁截圖（4 頁 × 桌面 1440×900／手機 390×844）存於 `screenshots/`，清單見 `STATUS.md`「手機截圖清單」節。
- 手機 390px：四個頁面 `document.documentElement.scrollWidth` 皆＝390（無水平溢出）；架構頁 16/16 張圖 lazy 載入成功；15 個 `.dg__scroll` 中 14 個可水平捲動（`dedicated-node-lifecycle` 原圖 419px 窄於視口，無需捲動屬正常）。
- 價格檢查：三個 HTML grep 無任何價格數字，僅 index.html:190「方案與價格即將公布」。

### 7.6 deploy workflow 本機演練（1.67）

用 moto（v5.2.7，`/tmp/motoenv` venv）模擬 S3／CloudFront，重放 deploy.yml 的指令：26 檔上傳、HTML `max-age=300`＋`text/html; charset=utf-8`、資產 `max-age=604800`、`--delete` 移除多餘物件、`create-invalidation` 回 `Status: Completed`。完整步驟與「無法本地模擬部分」（OIDC assume-role、production environment、Actions 紀錄）見 `README.md`「本機模擬步驟」節。**未 push、未碰真實 AWS。**

### 7.7 本輪新增／修改檔案

- 新增：`screenshots/`（8 張 PNG）
- 修改：`README.md`（OIDC 角色說明＋本機模擬步驟兩節）、`STATUS.md`（1.65–1.68 狀態更新＋手機截圖清單）、`.github/workflows/deploy.yml`（頭部註解指向 README 說明）、`VERIFY.md`（本節）
- 未改：`site/` 內容、`terraform/` 程式碼、`diagrams/`

## 8. MW 對照輪驗證（2026-12-16，Wave 3）

### 8.1 status-report.html CSP／html-validate 修復（1.66／1.67）

- 問題：LA 產物 `site/status-report.html` 含 1 個 `<style>` 區塊＋23 個 inline `style=` 屬性（`status_check.py` 舊版輸出）。`npx html-validate@11 site/*.html` 報 **46 errors**（attr-quotes＋no-inline-style）；deploy.yml check job 的 CSP grep（`<script|<style|...|[[:space:]]style=`）亦會命中 → 一但 push，CI 必紅。
- 修復：`tools/status_check.py` 的 `render_html()` 改為輸出 `<link rel="stylesheet" href="/assets/status-report.css">`＋語義 class（`st-ok`／`st-degraded`／`st-down`／`err`）；新增 `site/assets/status-report.css`（承載原 `<style>` 內容＋狀態色 class）。
- 重跑報告：`status_check.py --json-out site/status-report.json --html-out site/status-report.html` → **23/23 🟢**（2026-12-16 18:25 CST 實跑，exit 0）。
- 驗證：`html-validate@11 site/*.html`（5 檔：404／architecture／index／status-report／status）→ **exit 0**；check job CSP grep → **零命中**；svg↔mmd↔css 對應檢查 → **exit 0**；`status_check.py` 通過 `ast.parse` 語法檢查。

### 8.2 正式 CSP 標頭實測（1.68「正式 CSP 下沒有被擋的資源」）

- 方法：本機 HTTP server serve `site/`，回應標頭採 terraform `aws_cloudfront_response_headers_policy.site_security` 之**完全相同值**——CSP `default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'none'; base-uri 'self'; form-action 'none'; frame-ancestors 'none'`＋HSTS（preload＋subdomains）＋nosniff＋Referrer-Policy＋X-Frame-Options DENY。
- 瀏覽器：Chromium（Playwright headless），桌面 1440×900＋手機 390×844 双視口，載入全部 5 頁（index／architecture／status／status-report／404），慢速捲動觸發 lazy-load 後檢查。
- 結果：**CSP console 違規 0、requestfailed 0**；架構頁 16/16 張圖（15 SVG＋favicon）`complete` 且 `naturalWidth>0`（broken＝0）；其余頁圖片全載入；5 頁全 200。
- 判定：相同標頭下無任何資源被 CSP 擋下；真實 CloudFront 環境之複驗仍待 1.65 apply（等價驗證已做）。

### 8.3 截圖重拍（1.66）

- AO 輪 8 張截圖為 KZ 內容更新前之舊圖；MW 輪以現況內容重拍全部 8 張（同名覆蓋，`screenshots/`）：桌面 1440×900（dsf 1）、手機 390×844（dsf 2），全頁 PNG，18:33–18:34 CST。
- 檢查：手機 4 頁 `document.documentElement.scrollWidth`＝390（無水平溢出）；目視（含 vision 核對 mobile-status）繁中、白底明亮、無跑版；status 頁含「5 個節點」「示範入口（2026-12-16 實測）」新節。

### 8.4 1.65 部署面補證（唯讀探測）

- `terraform fmt -check -recursive` → exit 0；`terraform validate` → Success!（Terraform v1.17.3）。未 apply。
- 私有桶匿名存取間接實證：`https://hwyuan-etcd-snapshot.s3.us-west-2.amazonaws.com/`（list）→ **403**；`.../probe-nonexistent`（object GET）→ **403**；`hwyuan-lab-artifacts-175827184138` → **403**。KY 公開讀桶 `hwyuan-site-ky-175827184138` 之 `index.html` 匿名 GET → 200（該桶為 static website 設計，公開讀屬預期）。
- CloudFront：`aws cloudfront list-distributions` → **AccessDenied**（與 KY 輪一致，Lab role 無 cloudfront action）。

### 8.5 本輪新增／修改檔案

- 修改：`tools/status_check.py`（render_html 改外部 CSS＋class）、`site/status-report.html`＋`site/status-report.json`（重跑產物）、`STATUS.md`（1.65–1.68 各表 MW 註記＋總結 MW 條目）、`VERIFY.md`（本節）、`screenshots/`（8 張重拍覆蓋）
- 新增：`site/assets/status-report.css`、`docs/WORKPKG-MW.md`（repo 層）
- 未動：`site/` 四個手寫 HTML、`diagrams/`、`terraform/` 程式碼、`.github/workflows/`、`lab/`

## 9. OE 對照輪驗證（2026-12-16，Wave 4；任務 1.65／1.67）

> Lab 已於 19:26 中斷——本節全部為**純本機**驗證，未依賴叢集／AWS（無 apply、無 push、無 kubectl、無真實 API 呼叫；CloudFront／ACM 狀態沿用 MW 輪結論）。

### 9.1 基線重跑（修改前）

| 檢查 | 結果 |
|---|---|
| `terraform fmt -check -recursive` | exit 0 |
| `terraform validate` | Success! The configuration is valid. |
| `npx --yes html-validate@11 site/*.html`（5 檔） | exit 0 |
| check job CSP grep（`<script\|<style\|<foreignObject\|外部 src/href\|[[:space:]]style=`） | 零命中 |
| check job svg↔mmd↔css 對應檢查 | exit 0 |

### 9.2 新增「內部連結檢查」step（1.67 DoD「連結檢查」缺口）

- **正對**：對現況 `site/` 執行新 step → **exit 0**（所有 href／src／CSS url() 指向真實檔案、錨點 id 存在）。
- **負向**：於暫目錄刻意擺四種壞引用——`/missing.html`（缺檔）、`#nope`（缺錨點）、`/assets/ghost.css`（缺 CSS）、`url("/assets/fonts/ghost.woff2")`（缺字型）→ **四種全數偵測報錯、exit 1**（證明檢查非橡皮章）。
- **check job 全 step 重放**：以 GitHub Actions 實際 shell 語義 `bash --noprofile --norc -eo pipefail` 逐 step 執行 → HTML 驗證／CSP grep／內部連結檢查／svg 對應 **4/4 PASS**。
- deploy.yml YAML 語法通過 `yaml.safe_load`；check job step 順序：checkout→HTML 驗證→CSP grep→**內部連結檢查（新）**→svg 對應。

### 9.3 deploy job 本機排練重跑（moto 5.2.7，不依賴 Lab／AWS）

| 項目 | 結果 |
|---|---|
| 上傳檔案數 | 本地 29＝遠端 29（**MATCH=True**，含 MW 輪新增 status-report 三檔＋css） |
| `index.html` 標頭 | `text/html; charset=utf-8`＋`public, max-age=300` |
| `assets/site.css`／`assets/status-report.css` | `text/css`＋`public, max-age=604800` |
| `--delete` | 多餘 `stale-oe.txt` 被移除（**DELETE_OK**） |
| CloudFront 失效 | `Status: Completed` |

### 9.4 文件／輸出修正（1.65）

- README「回應標頭政策」塊校準為與 `aws_cloudfront_response_headers_policy.site_security` 完全一致（CSP `default-src 'self'; script-src 'none'; … connect-src 'none'; base-uri 'self'; …`、HSTS preload、X-Frame-Options DENY、X-XSS-Protection）；部署步驟文字補「內部連結檢查」。
- `outputs.tf` 新增 `aws_region` 輸出（`AWS_REGION` 變數取值來源）。
- 變更後重跑 `terraform fmt -check -recursive` exit 0＋`validate` Success。

### 9.5 本輪新增／修改檔案

- 修改：`.github/workflows/deploy.yml`（新增內部連結檢查 step）、`README.md`（回應標頭政策校準＋部署步驟）、`terraform/outputs.tf`（新增 aws_region 輸出）、`STATUS.md`（1.65／1.67 OE 註記＋總結 OE 條目）、`VERIFY.md`（本節）
- 新增：`docs/WORKPKG-OE.md`（repo 層）
- 未動：`site/` 全部 HTML／CSS／SVG／字型、`diagrams/`、`terraform/main.tf`／`variables.tf`、`tools/`、`lab/`、`STATUS-MATRIX.md`

## 10. UA11 自動部署演練驗證（2026-12-17；任務 1.67）

> Lab 已中斷——本節全部為**純本機**驗證：無 push、無真實 AWS 呼叫、無 IAM 操作。工具：act v0.2.99（本機安裝）、moto 5.2.7（`/tmp/motoenv`）、aws-cli 1.46.1。演練用 repo 副本、抽取 step 與腳本置於 `~/.hermes/profiles/mian/cache/scratch/ua11/`（repo 外，不影響本目錄）。

### 10.1 deploy.yml 補強（本輪修改；check job 零更動）

| 補強 | 內容 | 理由 |
|---|---|---|
| `concurrency` | workflow 層 `group: site-deploy`、`cancel-in-progress: false` | 同一時間只跑一個 deploy，避免兩次 push 的 `s3 sync --delete` 互相踩踏 |
| 失效等待 step | 「清除 CloudFront 快取」→「清除 CloudFront 快取並等待完成」：`--query 'Invalidation.Id' --output text` 捕捉 ID＋`aws cloudfront wait invalidation-completed` | 原 step 建立失效即報成功；等待後 deploy job 狀態如實呈現「舊快取是否真的清掉」 |

YAML 通過 `yaml.safe_load`（jobs＝check／deploy、concurrency 存在、deploy 5 steps）；資產快取 `max-age=604800` 等原有參數零更動。

### 10.2 act 容器級重放（GitHub Actions 同源容器）

- 工具：act v0.2.99（arm64），映像 `catthehacker/ubuntu:act-latest`；repo 副本 git init（baseline `5731f1c`、修正版 `febab81`，置 scratch）；push／pull_request 事件以 `--eventpath` 注入。
- **RUN A（push → main）**：check job 四 step 全綠——HTML 驗證（2.7s）、CSP grep（0.09s）、內部連結檢查（0.20s）、架構圖對應（0.26s）→ `🏁 Job succeeded`。baseline 與修正版 workflow 各跑一次，皆通過。
- **RUN B（pull_request）**：check job 執行通過；**deploy job 未執行**——`if: github.event_name == 'push' && github.ref == 'refs/heads/main'` 對 PR 事件為假，deploy 被正確跳過（PR 只跑檢查、不部署，符合 DoD「PR 先跑 HTML 驗證與連結檢查」）。
- deploy job 的 `configure-aws-credentials@v4`（OIDC）與 `environment: production` 無法在 act 本地重放（見 10.4 缺口）。

### 10.3 deploy job moto 重放（修正版指令原樣、vars 以模擬值取代）

| 項目 | 結果 |
|---|---|
| 執行方式 | 自修正版 deploy.yml 抽取三個 run step（`deploy_step01–03.sh`），`${{ vars.* }}` 取代為模擬值，`AWS_ENDPOINT_URL=http://127.0.0.1:5000`＋假 credentials，`bash --noprofile --norc -eo pipefail` 逐 step 執行 |
| step01 資產 sync | PASS（24 檔上傳；`delete: stale-ua11.txt` 出現，--delete 生效） |
| step02 HTML sync | PASS（5 檔：404／architecture／index／status／status-report） |
| step03 失效＋等待 | PASS（`create-invalidation` → `HR1OD9P6IN7CX`；`wait invalidation-completed` 通過；`get_invalidation` → `Status: Completed`） |
| 物件總數 | s3 29 ＝ `site/` 本地 29（html 5） |
| 快取標頭 | `index.html` → `public, max-age=300`＋`text/html; charset=utf-8`；`assets/site.css` → `public, max-age=604800` |
| 清理 | moto server 已關閉（bucket 為記憶體狀態，隨 server 消失，無殘留） |

### 10.4 缺口（屬對外動作，本地無法補）

1. **push 到 main**：本目錄非 git repo、範圍禁止 push → 無法觸發真實 Actions。
2. **OIDC 角色 `gha-site-deploy`**：需真實 AWS IAM 操作（Lab 禁止建角色，且 Lab 已中斷）；`sts:AssumeRoleWithWebIdentity` 需真實 GitHub OIDC provider，本地無法模擬（角色政策文件已備於 README）。
3. **GitHub Variables**（`AWS_REGION`／`SITE_DEPLOY_ROLE_ARN`／`SITE_BUCKET`／`SITE_DISTRIBUTION_ID`）：需 repo 設定權限；實際值來自 terraform apply 輸出（apply 亦屬對外動作）。
4. **Actions 部署紀錄**：需上述 1＋2＋3 完成後才可觀察。
5. **`production` environment 審核**：需 GitHub repo 設定。

### 10.5 本輪新增／修改檔案

- 修改：`.github/workflows/deploy.yml`（concurrency＋失效等待 step）、`README.md`（部署節＋本機模擬節 UA11 註記）、`STATUS.md`（1.67 UA11 註記＋總結條目）、`VERIFY.md`（本節）
- 新增：`docs/WORKPKG-UA11.md`（repo 外，`/home/ubuntu/hwyuan/docs/`）
- 未動：`site/` 全部內容、`diagrams/`、`terraform/`、`tools/`、`lab/`、`STATUS-MATRIX.md`、任何真實 AWS／GitHub 資源
