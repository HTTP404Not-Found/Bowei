# hwyuan Cloud 介紹網站（cloud.hwyuan.uk）

純靜態網站：HTML＋CSS，沒有 JavaScript，也不載入任何外部資源。放在私有 S3 bucket，經 CloudFront 提供 HTTPS。

## 檔案

```
site/                       ← 只有這個資料夾會上傳到 S3
  index.html                首頁
  architecture.html         架構圖頁（15 張圖）
  404.html                  找不到頁面（CloudFront 的 403／404 都導到這裡）
  robots.txt
  assets/
    site.css                全部樣式
    favicon.svg
    fonts/
      martian-mono-400.woff2   網址與程式碼用的等寬字型（OFL 授權）
      martian-mono-600.woff2
      OFL.txt                  字型授權
    diagrams/
      *.svg                 架構圖（由 tools/render_diagrams.py 產生）
      diagrams.css          每張圖的顯示寬度（同上，請勿手改）
diagrams/*.mmd              架構圖的 Mermaid 原始碼（不會上傳）
tools/
  render_diagrams.py        把 .mmd 轉成不靠 CSS 的 SVG
  package.json              固定 mermaid 版本
.github/workflows/deploy.yml  PR 檢查、main 自動部署
```

中文使用系統字型（PingFang TC、Noto Sans TC、微軟正黑體），所以不必下載大型中文字型檔。

## 本機預覽

```bash
python3 -m http.server 8000 --directory site
# 開啟 http://localhost:8000/
```

網頁用 `/assets/...` 這種從根目錄開始的路徑，所以要用上面的方式從 `site/` 目錄啟動，直接雙擊 HTML 檔會沒有樣式。

## 更新架構圖

`diagrams/*.mmd` 是從規劃文件（architecture.md、tasks.md、ui-plan.md）複製出來的，每個檔案第一行註明來源。改圖時兩邊一起改，然後重新產生 SVG：

```bash
npm install --prefix tools                       # 第一次才需要
pip install playwright && playwright install chromium
python3 tools/render_diagrams.py
```

腳本在 Chrome 裡用 Mermaid 畫圖，再把算出來的樣式寫成 SVG 屬性，刪掉 `<style>` 與 `style` 屬性。這樣 SVG 不受網站嚴格 CSP 影響，不必為了圖放寬 `style-src`。若輸出報告的 `mismatch`、`foreignObject` 或 `styleLeft` 不是 0，腳本會失敗，代表有圖仍依賴 CSS。

`architecture.html` 的標題、說明與分組是手寫的；新增或刪除圖時要同步修改這一頁。

產生的圖用系統字型（蘋方、Noto Sans TC、微軟正黑體）。在不同電腦產生，文字寬度可能差幾個像素；建議固定在同一台機器產生。

**這一頁是公開的。** 圖中有入口、連接埠與平台元件等內部細節，但沒有帳號 ID、IP 或金鑰。要撤下時，刪除 `site/architecture.html` 與 `site/assets/diagrams/`，並拿掉首頁導覽與頁尾的連結後重新部署。

## AWS 端設定（Terraform 建立）

| 項目 | 設定 |
|---|---|
| S3 bucket | 一般 bucket，**不要**開靜態網站託管；封鎖所有公開存取；預設加密；開啟版本控制 |
| Bucket policy | 只允許這個 CloudFront distribution 經 Origin Access Control 讀取（`AWS:SourceArn` 條件） |
| CloudFront 原點 | S3 REST 端點＋OAC |
| 預設根物件 | `index.html` |
| 錯誤頁 | 403 與 404 都回傳 `/404.html`，狀態碼 404 |
| 協定 | HTTP 轉 HTTPS；最低 TLS 1.2 |
| 壓縮 | 開啟（HTML、CSS、SVG 都會壓縮，15 張架構圖合計約 560 KB，gzip 後約 90 KB） |
| 憑證 | ACM，**必須建在 us-east-1**；驗證用的 CNAME 加在 Cloudflare |
| DNS | Cloudflare 上 `cloud` CNAME → CloudFront 網域，Proxy 設「僅 DNS」 |
| 回應標頭政策 | 見下方 |

回應標頭政策（Response headers policy；與 `terraform/main.tf` 的 `aws_cloudfront_response_headers_policy.site_security` 完全一致，OE 輪校準）：

```
Content-Security-Policy: default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'none'; base-uri 'self'; form-action 'none'; frame-ancestors 'none'
Strict-Transport-Security: max-age=31536000; includeSubDomains; preload
X-Content-Type-Options: nosniff
Referrer-Policy: strict-origin-when-cross-origin
X-Frame-Options: DENY
X-XSS-Protection: 1; mode=block
```

網頁和架構圖都沒有 script、inline style 或外部資源，所以這組 CSP 不會擋到任何東西（已用同樣的標頭在 Chrome 實測，包含直接開啟 SVG）。之後若加入 JavaScript 或外部服務，要同步放寬 CSP。

## 部署

1. 在 GitHub repo 的 Settings → Variables 設定 `AWS_REGION`、`SITE_DEPLOY_ROLE_ARN`、`SITE_BUCKET`、`SITE_DISTRIBUTION_ID`。
2. 建立名為 `production` 的 environment（可加審核）。
3. push 到 `main`：先跑 HTML 驗證、「沒有外部資源」檢查與內部連結檢查（href／src／CSS url() 指向真實檔案、錨點存在），通過後上傳 S3 並清除 CloudFront 快取，並等待失效完成後 deploy job 才結束（時限內未完成時 job 會紅掉，Actions 上的部署紀錄如實呈現「舊快取是否真的清掉」）。

同一時間只允許一個 deploy 在跑（workflow 的 `concurrency: site-deploy`、`cancel-in-progress: false`），避免兩次 push 的 `s3 sync --delete` 互相踩踏。

HTML 快取 5 分鐘、CSS／字型／圖示／架構圖快取 7 天；每次部署都會清除快取，所以改 CSS 後不必等。

### OIDC 部署角色（gha-site-deploy）說明

`.github/workflows/deploy.yml` 的 `role-to-assume: ${{ vars.SITE_DEPLOY_ROLE_ARN }}` 是**placeholder**：角色本身不由本 repo 的 Terraform 建立（見 `terraform/outputs.tf` 的 `deploy_role_note` 輸出提示）。正式部署前需在 AWS 帳號手動建立，並把 ARN 填到 GitHub repo 的 Variables：

| 變數 | 內容 |
|---|---|
| `AWS_REGION` | S3 bucket 所在區域（與 Terraform 建立的 bucket 一致） |
| `SITE_DEPLOY_ROLE_ARN` | `gha-site-deploy` 角色 ARN（OIDC） |
| `SITE_BUCKET` | Terraform 輸出的 bucket 名稱 |
| `SITE_DISTRIBUTION_ID` | Terraform 輸出的 CloudFront distribution ID |

角色的兩份政策（建立時取代 placeholder 值；信任政策只認本 repo，權限最小化）：

```json
// 信任政策：只允許本 repo 的 main 分支經 GitHub OIDC  assume-role
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Federated": "arn:aws:iam::<ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com"},
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": {"token.actions.githubusercontent.com:aud": "sts.amazonaws.com"},
      "StringLike": {"token.actions.githubusercontent.com:sub": "repo:<ORG>/hwyuan-site:ref:refs/heads/main"}
    }
  }]
}
```

```json
// 權限政策：只能寫這個 bucket、只能對這個 distribution 建立失效
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow", "Action": ["s3:PutObject", "s3:DeleteObject"], "Resource": "arn:aws:s3:::<SITE_BUCKET>/*"},
    {"Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": "arn:aws:s3:::<SITE_BUCKET>"},
    {"Effect": "Allow", "Action": "cloudfront:CreateInvalidation", "Resource": "arn:aws:cloudfront::<ACCOUNT_ID>:distribution/<DISTRIBUTION_ID>"}
  ]
}
```

`<ACCOUNT_ID>`、`<ORG>`、`<SITE_BUCKET>`、`<DISTRIBUTION_ID>` 是佔位符，apply Terraform 後由 `outputs.tf` 取得實際值填入。**本 repo 不含任何金鑰**；GitHub OIDC federated 登入，不需要長期憑證。

### 本機模擬步驟（deploy workflow 演練，2026-12-16 已跑過）

不碰真實 AWS、不 push 的情況下，用 [moto](https://docs.getmoto.org/) 在本地模擬 S3 與 CloudFront API，驗證 deploy job 的每一步指令：

```bash
# 1. 準備 moto（任何 venv 皆可）
python3 -m venv /tmp/motoenv && /tmp/motoenv/bin/pip install 'moto[server]'

# 2. 啟動 moto server（模擬 S3／CloudFront endpoint）
/tmp/motoenv/bin/python -m moto.server -p 5000 -H 127.0.0.1 &

# 3. 假 credentials＋endpoint-url（OIDC assume-role 無法本地模擬，見下方注意事項）
export PATH=$HOME/.local/bin:$PATH
export AWS_ACCESS_KEY_ID=*** AWS_SECRET_ACCESS_KEY=*** AWS_DEFAULT_REGION=us-east-1
EP="--endpoint-url=http://127.0.0.1:5000"
aws $EP s3 mb s3://hwyuan-site-sim

# 4. 重放 deploy.yml 的兩條 sync（只加 endpoint-url，其餘參數原樣）
aws $EP s3 sync site/ s3://hwyuan-site-sim/ --delete --exclude "*.html" --cache-control "public, max-age=604800"
aws $EP s3 sync site/ s3://hwyuan-site-sim/ --delete --exclude "*" --include "*.html" \
  --content-type "text/html; charset=utf-8" --cache-control "public, max-age=300"

# 5. 驗證：物件數應等於 find site -type f | wc -l；標頭應為
#    index.html → text/html; charset=utf-8 + max-age=300
#    assets/*   → max-age=604800
aws $EP s3api head-object --bucket hwyuan-site-sim --key index.html --query '{CT:ContentType,CC:CacheControl}'

# 6. --delete 行為：多放一個物件再 sync，應被刪除
echo test | aws $EP s3 cp - s3://hwyuan-site-sim/stale.txt
aws $EP s3 sync site/ s3://hwyuan-site-sim/ --delete --exclude "*.html"   # 應出現 delete: .../stale.txt

# 7. CloudFront 失效（moto 需先建 distribution，真實環境跳過此步）
DID=$(aws $EP cloudfront create-distribution --distribution-config '{"CallerReference":"sim","Comment":"sim","Origins":{"Quantity":1,"Items":[{"Id":"o","DomainName":"hwyuan-site-sim.s3.amazonaws.com","S3OriginConfig":{"OriginAccessIdentity":""}}]},"DefaultCacheBehavior":{"TargetOriginId":"o","ViewerProtocolPolicy":"redirect-to-https","ForwardedValues":{"QueryString":false,"Cookies":{"Forward":"none"}}},"Enabled":true}' --query 'Distribution.Id' --output text)
aws $EP cloudfront create-invalidation --distribution-id "$DID" --paths '/*'

# 8. 清理
aws $EP s3 rm s3://hwyuan-site-sim/ --recursive && aws $EP s3 rb s3://hwyuan-site-sim
kill %1
```

2026-12-16 演練結果：26 檔全數上傳、HTML／資產快取標頭正確、`--delete` 移除多餘物件、invalidation 回 `Status: Completed`。check job 的兩段檢查（外部資源 grep、svg↔mmd↔html↔css 對應）也已用同一指令在本機跑過，全數通過。

> **UA11 輪更新（2026-12-17）**：deploy.yml 補強兩處——①workflow 層 `concurrency`（group `site-deploy`、`cancel-in-progress: false`），同一時間只跑一個 deploy，避免兩次 push 的 `s3 sync --delete` 互相踩踏；②最後 step 改為「清除 CloudFront 快取**並等待完成**」（捕捉 `Invalidation.Id` 後接 `aws cloudfront wait invalidation-completed`，時限內未完成則 deploy job 紅掉，Actions 部署紀錄如實呈現「舊快取是否真的清掉」）。並以 act v0.2.99 在本地容器（`catthehacker/ubuntu:act-latest`，與 GitHub runner 同源）重放整個 workflow：push 事件 → check job 四 step 全綠；pull_request 事件 → deploy job 被 `if: github.event_name == 'push' && github.ref == 'refs/heads/main'` 正確跳過（PR 只檢查、不部署）。deploy job 三個 run step 另以 moto 5.2.7 重放（指令原樣、含新 wait step）：29/29 檔上傳、`--delete` 移除 stale、HTML `max-age=300`／資產 `max-age=604800`、invalidation `Completed`。細節見 `VERIFY.md` 第 10 節與 `docs/WORKPKG-UA11.md`（repo 外）。

**無法本地模擬的部分**：OIDC `sts:AssumeRoleWithWebIdentity`（需真實 GitHub OIDC provider）、`production` environment 審核、Actions 部署紀錄。這些只能在首次 push 到 main 後於 GitHub Actions 觀察。

## 要改的地方

- **平台名稱**：目前暫定「hwyuan Cloud」，出現在兩個 HTML 的 `<title>`、頂部品牌與 `og:title`。
- **網址**：若不用 `cloud.hwyuan.uk`，改 `index.html` 的 `og:url`，以及 Terraform 的網域變數。
- **價格**：目前常見問題只寫「方案與價格即將公布」，定價後再加入。
- 所有「開始部署」「登入」按鈕都連到 `https://console.hwyuan.uk/`。
