# WORKPKG-OE：hwyuan-site 未完 2 項（1.65／1.67）對照＋補缺口

> 日期：2026-12-16（Asia/Taipei，Wave 4）
> 任務來源：`STATUS-MATRIX.md`（第十一版）1.65、1.67 列；最新證據前包：WORKPKG-NV（第十一版整合）、WORKPKG-MW（18:20–18:40）、WORKPKG-AO、WORKPKG-KY、WORKPKG-KZ、WORKPKG-LA
> 範圍：`hwyuan-site/**`＋本檔。**未改 STATUS-MATRIX.md**；未 push、未 apply、未 kubectl；未寫入任何金鑰。
> 限制遵守：**Lab 已於 19:26 中斷——本輪純本機**（terraform fmt／validate、html-validate、CI step 重放、moto 排練），未依賴叢集／AWS；CloudFront／ACM 探測不再重複（MW 輪結論延續，避免對中斷 Lab 空探）。

## 一、逐項判定

### 1.65 S3＋CloudFront＋ACM —— 維持「部分」

DoD 逐項對照（`plan/docs/tasks.md` 1.65）：

| DoD 項目 | 判定 | 依據 |
|---|---|---|
| 私有 bucket（封鎖公開存取、加密、版本控制） | ✅ 程式碼完成 | `terraform/main.tf`：public access block 四項全 true、SSE AES256、versioning Enabled |
| OAC | ✅ 程式碼完成 | `aws_cloudfront_origin_access_control`（sigv4、always）＋bucket policy 僅允許该 distribution（`AWS:SourceArn` 條件） |
| CloudFront distribution（預設根物件、HTTPS 轉址、TLS 1.2、403／404→`/404.html`、回應標頭政策含 CSP 與 HSTS） | ✅ 程式碼完成 | `default_root_object="index.html"`、`redirect-to-https`、`TLSv1.2_2021`、兩個 custom_error_response、response_headers_policy 含 CSP＋HSTS preload |
| us-east-1 ACM 憑證 | ✅ 程式碼完成 | provider alias `aws.us_east_1`；DNS 驗證；刻意不含 `aws_acm_certificate_validation`（避免 apply 卡等 DNS）；驗證 CNAME 由 `outputs.acm_validation_records` 匯出 |
| Cloudflare 驗證 CNAME 與 `cloud` CNAME（僅 DNS） | ❌ 未做 | 需 Cloudflare 存取權，屬對外動作；CNAME 目標值要等 apply 後才有 |
| 直接用 S3 網址存取被拒 | ⚠️ 間接實證 | 程式碼層由 public access block＋OAC-only policy 強制；MW 輪已有帳號級匿名 403 間接證據；直測需 apply |
| `terraform fmt`／`validate` | ✅ | 本輪重跑（含 outputs.tf 變更後）：fmt exit 0、validate Success（v1.17.3） |

**本輪補缺口（純本機）：**

1. **README 回應標頭政策塊與 terraform 不一致（文件缺口）**——舊文為 `default-src 'none'; … base-uri 'none'`，缺 `script-src`／`connect-src 'none'`、HSTS preload、X-Frame-Options DENY、X-XSS-Protection。操作者若依舊文手動設定，會得到與程式碼不同（且較寬／缺項）的政策。已校準為與 `aws_cloudfront_response_headers_policy.site_security` **完全一致**並標註來源。
2. **`outputs.tf` 缺 `aws_region` 輸出**——deploy.yml 需要 `AWS_REGION` 變數（「與 Terraform 建立的 bucket 一致」），但此前無任何輸出提供其值。已新增 `output "aws_region"`。
3. fmt／validate 重跑通過（變更後）。

**未解（對外動作阻塞，維持部分之原因）**：Terraform apply（CloudFront 在 Lab AccessDenied，KY／MW 確認；Lab 中斷本輪未複測）、Cloudflare 驗證 CNAME＋`cloud` CNAME、ACM `cloud.hwyuan.uk` 新簽、「S3 網址被拒」直測。

### 1.67 自動部署 —— 維持「部分」

DoD 逐項對照（`plan/docs/tasks.md` 1.67）：

| DoD 項目 | 判定 | 依據 |
|---|---|---|
| push 到 main → GitHub Actions OIDC 取得 `gha-site-deploy` | ❌ 未做 | 未 push（範圍禁止）；OIDC 角色未建（Lab 禁建 IAM）；角色信任／權限政策文件已就緒（README） |
| `aws s3 sync --delete` → CloudFront 失效 | ✅ 本機排練（本輪復排練） | moto 5.2.7：29/29 檔上傳、HTML 短快取／資產長快取標頭正確、`--delete` 生效、invalidation `Completed` |
| 部署紀錄可在 Actions 查看 | ❌ 未做 | 需首次 push 後觀察 |
| PR 先跑 HTML 驗證與**連結檢查** | ✅（本輪補齊） | HTML 驗證既有且通過；**連結檢查此前缺失→本輪新增「內部連結檢查」step** |

**本輪補缺口（核心貢獻）：**

1. **DoD「連結檢查」缺口**——check job 原僅有 html-validate、外部資源 grep、svg↔mmd↔css 對應，無任何連結檢查；「PR 先跑 HTML 驗證與連結檢查」只覆盖一半。新增 step：`site/*.html` 全部 `href`／`src` 與 `site/assets/*.css` 的 `url()` 必須指向 `site/` 下真實檔案；錨點必須有對應 `id=`（同頁錨點對來源檔檢查、跨頁錨點對目標檔檢查）；`https://`／`http://`／`mailto:`／`data:` 跳過（外部資源已由前一 step 的 CSP grep 管轄，外部导航連結如 `console.hwyuan.uk` 属 DoD 1.66 要求、不视为失效）。
2. **驗證**：
   - 正向：現況站點 exit 0（5 HTML、3 CSS、15 SVG、2 woff2、全部錨點有效）。
   - 負向：暫目錄刻意擺 `/missing.html`、`#nope`、`/assets/ghost.css`、`url(/assets/fonts/ghost.woff2)` 四種壞引用——**全數偵測報錯 exit 1**（非橡皮章）。
   - check job 全四 step 以 GitHub Actions 實際 shell 語義（`bash --noprofile --norc -eo pipefail`）逐 step 重放：**4/4 PASS**；YAML 通過 `yaml.safe_load`。
   - deploy job 以 moto 5.2.7 復排練（README 步驟原樣重放）：LOCAL=REMOTE=**29**（含 MW 輪新增之 status-report 三檔＋`status-report.css`）、`index.html` `text/html; charset=utf-8`＋max-age=300、assets max-age=604800、`--delete` 移除 `stale-oe.txt`、CloudFront 失效 `Completed`。
3. README 部署步驟文字同步補「內部連結檢查」。

**未解（對外動作阻塞，維持部分之原因）**：push 到 main、`gha-site-deploy` OIDC 角色建立、GitHub Variables、`production` environment、Actions 部署紀錄。

## 二、變更檔案清單

| 檔案 | 動作 |
|---|---|
| `hwyuan-site/.github/workflows/deploy.yml` | 修改（check job 新增「內部連結檢查」step） |
| `hwyuan-site/README.md` | 修改（回應標頭政策塊校準為與 terraform 一致；部署步驟補連結檢查） |
| `hwyuan-site/terraform/outputs.tf` | 修改（新增 `aws_region` 輸出） |
| `hwyuan-site/STATUS.md` | 修改（1.65／1.67 OE 註記＋總結 OE 條目，只插入不刪舊字） |
| `hwyuan-site/VERIFY.md` | 修改（新增第 9 節「OE 對照輪驗證」9.1–9.5） |
| `docs/WORKPKG-OE.md` | 本檔（新增） |

未動：`site/` 全部 HTML／CSS／SVG／字型、`diagrams/`、`terraform/main.tf`／`variables.tf`、`tools/`、`lab/`、`screenshots/`、`STATUS-MATRIX.md`。

## 三、驗證總表（全數通過）

| 檢查 | 結果 |
|---|---|
| `terraform fmt -check -recursive`（變更後重跑） | exit 0 |
| `terraform validate`（變更後重跑） | Success |
| `npx html-validate@11 site/*.html`（5 檔） | exit 0 |
| check job CSP grep | 零命中 |
| 新「內部連結檢查」step（正向） | exit 0 |
| 新「內部連結檢查」step（負向，四種壞引用） | 全偵測、exit 1 |
| check job 全 step 重放（`bash -eo pipefail`） | 4/4 PASS |
| deploy.yml YAML 語法 | safe_load OK |
| moto 排練：檔案數 | 29/29 MATCH |
| moto 排練：快取標頭／--delete／invalidation | 正確／DELETE_OK／Completed |

## 四、未解決事項（皆屬對外動作，維持既有阻塞判定）

1. **1.65**：Terraform apply、Cloudflare 驗證 CNAME＋`cloud` CNAME、ACM `cloud.hwyuan.uk` 新簽、「S3 網址被拒」直測——需正式環境／Cloudflare 存取權；CloudFront 在 Lab AccessDenied（KY／MW 確認，Lab 已中斷本輪未複測）。
2. **1.67**：push 到 main、`gha-site-deploy` OIDC 角色建立、GitHub Variables、Actions 部署紀錄——Lab 禁建 IAM 角色＋範圍禁止 push。
3. **部署同步（承 MW §五.3）**：RKE2 `site-demo` ConfigMap 仍是 KZ 輪 28 檔版本；`site/` 現為 29 檔（`status-report.css` 等）——下次重建 ConfigMap 時需納入（本輪無 kubectl 變更；未納入僅影響線上 `/status-report.html` 樣式，內容仍可讀）。
4. KY 公開讀驗證桶 `hwyuan-site-ky-175827184138` 留存與否待 owner 決定（承 MW §五.4）。

## 五、邊界聲明

- 本包只改 `hwyuan-site/**`（deploy.yml、README.md、outputs.tf、STATUS.md、VERIFY.md）並新增本檔；**未改 STATUS-MATRIX.md**。
- 未 push、未 apply、未 kubectl、未寫入任何金鑰／token／連線字串。
- Lab 已於 19:26 中斷：本輪純本機驗證，未依賴叢集／AWS。
- 繁體中文台灣用字。
