# WORKPKG-MW：hwyuan-site 未完 4 項（1.65／1.66／1.67／1.68）對照最新證據＋補缺口

> 日期：2026-12-16（Asia/Taipei，驗證時窗 18:20–18:40 CST）
> 任務來源：`STATUS-MATRIX.md` 1.65–1.68 列；最新證據前包：WORKPKG-AO（收尾）、KY（S3 bucket＋CloudFront 再試）、KZ（內容更新＋重部署）、LA（status_check 工具）
> 範圍：`hwyuan-site/**`（可寫）＋本檔。**未改 STATUS-MATRIX.md**；未 push、未 apply、未執行 kubectl 變更；未寫入任何金鑰；未刪除或搬移檔案（截圖為同名覆蓋重拍，屬更新非刪除）。
> 限制遵守：AWS 僅唯讀探測（list-distributions、匿名 curl、list buckets）；CloudFront 探測失敗 1 次即止（結果與 KY 輪記載一致，非新阻塞）。

## 一、結論

| 任務 | STATUS-MATRIX 現況 | 最新證據對照 | 本輪判定 |
|---|---|---|---|
| 1.65 S3＋CloudFront＋ACM | 部分 | KY 已建真實 S3 桶＋terraform plan 通過；CloudFront 仍 AccessDenied；ACM 無 cloud.hwyuan.uk 憑證 | **維持部分**（部署面屬對外動作阻塞：apply、Cloudflare CNAME、ACM 新簽皆不可行）；本輪補私有桶匿名 403 間接實證＋fmt/validate 重跑 |
| 1.66 網頁內容 | 部分 | AO 補齊截圖／SVG／價格；KZ 更新內容並重部署（5 節點全 200）；**但 LA 產物 status-report.html 打破 html-validate 與 check job** | **建議升完成**：修復 status-report.html CSP 違規（本輪）、截圖以 KZ 後現況重拍、5 檔 html-validate 全過——DoD 各項目均已覆蓋 |
| 1.67 自動部署 | 部分 | AO 完成 OIDC 文件＋moto 演練；workflow 檔就緒；**check job 原會被 status-report.html 打破（push 即 CI 必紅）** | **維持部分**（push、OIDC 角色、Actions 紀錄屬對外動作）；本輪修復 check job would-fail 缺口，check job 三 step 本機全過 |
| 1.68 架構圖頁 | 部分 | AO 完成 mmd↔規劃 15/15＋手機捲動；**「正式 CSP 下沒有被擋的資源」原屬未驗證** | **建議升完成**：本輪以 terraform 相同 CSP＋安全標頭本機實測 5 頁×2 視口，0 違規、0 失敗請求、16/16 圖載入 |

## 二、本輪發現並修復的缺口（核心貢獻）

### 2.1 CI 必紅缺口（影響 1.66「HTML 驗證無錯誤」＋1.67「PR 先跑 HTML 驗證」）

- **發現**：`npx html-validate@11 site/*.html` 對 LA 產物 `site/status-report.html` 報 **46 errors**（1 個 `<style>` 區塊＋23 個 inline `style=` 屬性，attr-quotes＋no-inline-style）；deploy.yml check job 的 CSP grep `<script|<style|<foreignObject|...|[[:space:]]style=` 亦命中同一檔。KZ 輪明載「status-report.html 屬 LA 產物、不屬本包驗證範圍，未動」——故該檔自始未過 check job 同款檢查；**一但 push 到 main，CI 必紅**，1.67 的「PR 先跑 HTML 驗證與連結檢查」形同破損。
- **修復**（只動 `hwyuan-site/**`）：
  - `tools/status_check.py`：`render_html()` 不再輸出 `<style>` 區塊與 inline style，改輸出 `<link rel="stylesheet" href="/assets/status-report.css">`＋語義 class（`st-ok`／`st-degraded`／`st-down`／`err`）。
  - 新增 `site/assets/status-report.css`：承載原樣式＋狀態色（外部 CSS 是 CSP `style-src 'self'` 下唯一允許路徑，與網站其他頁面一致）。
  - 重跑 `status_check.py --json-out site/status-report.json --html-out site/status-report.html`：23/23 🟢（18:25 CST）。
- **驗證**：html-validate 5 檔 exit 0；check job CSP grep 零命中（含新 CSS 檔本身——首版 CSS 註解含 `<style>` 字樣被 grep 命中，已改文字描述）；svg↔mmd↔css 對應檢查 exit 0；`ast.parse` 語法檢查通過。

### 2.2 正式 CSP 實測缺口（影響 1.68「正式 CSP 下沒有被擋的資源」）

- 原狀態：⚠️ 未驗證（CSP 寫在 terraform、本機無真實 CloudFront 可測）。
- 本輪：以 terraform `aws_cloudfront_response_headers_policy.site_security` 之**完全相同標頭值**（CSP `default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'none'; base-uri 'self'; form-action 'none'; frame-ancestors 'none'`＋HSTS preload＋nosniff＋Referrer-Policy＋X-Frame-Options DENY）本機 serve `site/`，Chromium 桌面 1440×900＋手機 390×844 載入全部 5 頁（含 lazy-load 慢速捲動觸發）：**CSP console 違規 0、requestfailed 0、架構頁 16/16 圖（15 SVG＋favicon）全載入 broken＝0、5 頁全 200**。
- 判定：相同標頭等價驗證通過；真實 CloudFront 複驗仍待 1.65 apply（如實標註，不誇大）。

### 2.3 截圖過時缺口（影響 1.66「手機與桌面版截圖檢查」證據時效）

- AO 輪 8 張截圖為 KZ 內容更新（status.html 5 節點敘述＋示範入口節、architecture.html Lab 現況註記）**之前**的舊圖。
- 本輪以現況內容重拍全部 8 張（同名覆蓋 `screenshots/`，18:33–18:34 CST）：手機 4 頁 `scrollWidth`＝390 無水平溢出；vision 核對 mobile-status 含「5 個節點」「示範入口（2026-12-16 實測）」新節、繁中白底無跑版。

### 2.4 1.65 部署面補證（唯讀，不改判定）

- `terraform fmt -check -recursive` exit 0＋`validate` Success（v1.17.3，重跑確認；KY 輪 plan 10 to add 已記錄）。
- 「直接用 S3 網址存取被拒」補間接實證：私有桶 `hwyuan-etcd-snapshot` 匿名 list／object GET 皆 **403**、`hwyuan-lab-artifacts-175827184138` 匿名 list **403**（正式 site 桶私有＋OAC 未 apply，無法直測，如實標註）。
- CloudFront `ListDistributions` 再探測仍 **AccessDenied**（與 KY 一致）；ACM us-east-1 無 `cloud.hwyuan.uk` 憑證（KY 已記錄）。

## 三、驗證總表（全數通過）

| 檢查 | 結果 |
|---|---|
| `npx html-validate@11 site/*.html`（5 檔） | exit 0 |
| deploy.yml check job CSP grep | 零命中 |
| deploy.yml check job svg↔mmd↔css 對應 | exit 0 |
| `status_check.py` 重跑（23 端點） | 23/23 🟢，exit 0 |
| CSP 標頭實測（5 頁×2 視口，Chromium） | 0 違規、0 失敗請求、16/16 圖載入 |
| `terraform fmt -check -recursive`／`validate` | exit 0／Success |
| 私有桶匿名存取探測 | 403（被拒，符合預期） |
| RKE2 site-demo 5 節點 `:30082/` curl | 全 200（本輪開工時複驗） |
| 手機截圖 scrollWidth | 4 頁皆 390（無水平溢出） |

## 四、變更檔案清單

| 檔案 | 動作 |
|---|---|
| `hwyuan-site/tools/status_check.py` | 修改（render_html：外部 CSS＋class，移除 `<style>`／inline style） |
| `hwyuan-site/site/assets/status-report.css` | **新增**（報告頁樣式） |
| `hwyuan-site/site/status-report.html`／`.json` | 重跑覆蓋（23/23 🟢，18:25 CST） |
| `hwyuan-site/screenshots/`（8 張 PNG） | 同名覆蓋重拍（KZ 後現況內容） |
| `hwyuan-site/STATUS.md` | 1.65–1.68 各表插入 MW 註記＋截圖清單重拍說明＋總結 MW 條目（只插入、不刪舊字） |
| `hwyuan-site/VERIFY.md` | 新增第 8 節「MW 對照輪驗證」（8.1–8.5） |
| `docs/WORKPKG-MW.md` | 本檔（新增） |

未動：`site/` 四個手寫 HTML、`diagrams/`、`terraform/` 程式碼、`.github/workflows/`、`lab/`、`STATUS-MATRIX.md`。

## 五、未解決事項（皆屬對外動作，維持既有阻塞判定）

1. **1.65**：Terraform apply（CloudFront 在 Lab AccessDenied，KY 復測確認）、Cloudflare 驗證 CNAME＋`cloud` CNAME、ACM `cloud.hwyuan.uk` 新簽——需正式環境／Cloudflare 存取權。
2. **1.67**：push 到 main、`gha-site-deploy` OIDC 角色建立、GitHub Variables、Actions 部署紀錄——Lab 禁建 IAM 角色＋範圍禁止 push。
3. **部署同步**：RKE2 `site-demo` ConfigMap 仍是 KZ 輪的 28 檔版本；本輪 `status-report.html`／`.json` 已更新、新增 `status-report.css`（29 檔）——**下次重建 ConfigMap 時需納入**（本輪範圍未含 kubectl 變更；不納入則線上 `/status-report.html` 的樣式連結 404、僅影響該頁美觀，內容仍可讀）。
4. KY 公開讀驗證桶 `hwyuan-site-ky-175827184138` 留存與否待 owner 決定（KY §未解事項 #4）。
5. 節點 DiskPressure 風險延續：site-demo replicas 仍為 1（KZ §未解事項 #4）。