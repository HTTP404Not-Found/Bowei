# WORKPKG-KY：1.65 — S3 site bucket 建置＋CloudFront 再試（dry-run）

日期：2026-12-16。範圍：建 S3 bucket（真實 AWS，us-west-2）、`hwyuan-site/terraform/` plan（dry-run，未 apply）、本檔。未刪除或搬移任何檔案、未寫入任何金鑰。
任務來源：`STATUS-MATRIX.md` 1.65 列（S3＋CloudFront＋ACM，部分完成；CloudFront 在 Lab 被拒 AccessDenied）。

## 結論

| 項目 | 判定 | 說明 |
|---|---|---|
| S3 site bucket（static website） | ✅ **实际建置完成並上線驗證** | 新 bucket `hwyuan-site-ky-175827184138`（us-west-2），static website hosting 開啟、26 檔上传、website endpoint 全頁 200／不存在路徑 404 |
| CloudFront distribution | ❌ **再試仍被拒（維持 AccessDenied）** | `ListDistributions` 與 `CreateDistribution`（最小 probe config）皆回 AccessDenied；Learner Lab role 無 cloudfront 權限的事實未變 |
| Terraform dry-run | ✅ plan 通過 | `terraform plan`（`hwyuan-site/terraform/`）→ Plan: 10 to add, 0 to change, 0 to destroy；**未 apply** |
| ACM | ⚠️ 可 list、無 cloud.hwyuan.uk 憑證 | us-east-1 現有憑證僅 `apps.hwyuan.uk`、`console.hwyuan.uk`（皆 ISSUED）；`cloud.hwyuan.uk` 憑證需新簽＋DNS 驗證（Cloudflare 存取權，未做） |

## 證據

### 一、S3 static website bucket（真實建置）

- Bucket：`hwyuan-site-ky-175827184138`，region us-west-2（`create-bucket` 成功，ARN `arn:aws:s3:::hwyuan-site-ky-175827184138`）。
- 設定：
  - `put-bucket-website`：IndexDocument `index.html`、ErrorDocument `404.html`。
  - `delete-public-access-block`＋bucket policy 僅允許匿名 `s3:GetObject`（static website 必要；與 `hwyuan-site/terraform/main.tf` 的「私有＋OAC」設計不同，本 bucket 是 Lab 驗證用，非正式部署產物）。
  - Tags：`Project=hwyuan-site`、`ManagedBy=workpkg-ky`、`Purpose=static-website-test`。
- 上传：`aws s3 sync hwyuan-site/site/`（排除 *.png 截圖）→ 26 檔，733.3 KiB。
- Website endpoint 實測（`http://hwyuan-site-ky-175827184138.s3-website-us-west-2.amazonaws.com/`）：
  - `/`（index.html）200（10519 bytes，`lang="zh-Hant-TW"` 內容正確）、`/architecture.html` 200、`/status.html` 200、`/404.html` 200。
  - 不存在路徑 `/no-such-page` → **404**（ErrorDocument 生效）。
  - 資產：`assets/site.css` 200、`assets/diagrams/aws-overview.svg` 200、`assets/fonts/martian-mono-600.woff2` 200。
- Content-Type（head-object）：`index.html`→text/html、`site.css`→text/css、SVG→image/svg+xml、woff2→font/woff2、robots.txt→text/plain。全部正確。

### 二、CloudFront 再試（dry-run probe）

- `aws cloudfront list-distributions` → AccessDenied：`...not authorized to perform: cloudfront:ListDistributions because no identity-based policy allows...`（與 12-16 前輪記錄一致）。
- `aws cloudfront create-distribution`（最小 probe：單 origin 指向上述 website endpoint、`Enabled=false`、无 alias）→ AccessDenied：`...not authorized to perform: cloudfront:CreateDistribution on resource: arn:aws:cloudfront::175827184138:distribution/*...`。
- 判定：**CloudFront 部署面在 Learner Lab 仍不可行**（identity-based policy 無 cloudfront 任何 action）；正式 1.65 的 CloudFront 部分仍待正式環境 apply。程式碼面（`hwyuan-site/terraform/`）維持就緒。

### 三、Terraform dry-run

- `cd hwyuan-site/terraform && terraform init -backend=false && terraform plan`（Terraform v1.17.3）→ `Plan: 10 to add, 0 to change, 0 to destroy.`；outputs 含 `s3_bucket`、`cloudfront_distribution_id`、`cloudfront_domain_name`、`acm_certificate_arn`、`acm_validation_records`（cloud.hwyuan.uk DNS 驗證 CNAME）。
- **未執行 apply**（CloudFront／ACM 部分在 Lab 必被拒；且正式 apply 屬對外動作）。

### 四、ACM 現況

- `aws acm list-certificates --region us-east-1` 可讀：`apps.hwyuan.uk`（ISSUED）、`console.hwyuan.uk`（ISSUED）。無 `cloud.hwyuan.uk`／`*.hwyuan.uk` 憑證。
- 新簽憑證需 DNS 驗證（CNAME 建於 Cloudflare）→ 需 Cloudflare 存取權，本包範圍外，未做。

## 变更檔案清單

| 資源／檔案 | 動作 |
|---|---|
| S3 `hwyuan-site-ky-175827184138`（us-west-2） | **新建**（static website、26 檔、公開讀政策、tags） |
| `docs/WORKPKG-KY.md` | 本檔（新增） |
| `hwyuan-site/terraform/` | 未改檔；僅 `init -backend=false`＋`plan`（dry-run） |

## 未解決事項

1. **CloudFront**：Lab role 無任何 cloudfront action（List／Create 皆 AccessDenied）→ 正式 distribution 無法在 Lab 建；`hwyuan-site/terraform/` 的 CloudFront＋OAC＋ACM 部分待正式環境 apply。
2. **ACM `cloud.hwyuan.uk` 憑證**：需新簽（us-east-1）＋Cloudflare DNS 驗證 CNAME；需 Cloudflare 存取權。
3. **Cloudflare CNAME**（驗證 CNAME＋`cloud` CNAME 指向 CloudFront domain）：需 CloudFront apply 後才有目標值，且需 Cloudflare 存取權。
4. **本包 bucket 定位**：`hwyuan-site-ky-175827184138` 是公開讀的 Lab 驗證 bucket（static website endpoint），**不是**正式部署（正式設計為私有＋OAC，見 `terraform/main.tf`）；若不再需要可另行決定刪除（本包未刪，遵守「不得刪除」規則）。
5. **1.67 自動部署**：OIDC 角色、Actions push 仍未做（cloudfront 權限阻塞 invalidation 實測；S3 寫入角色亦屬 Lab 不可建之 IAM 范疇，前輪已記錄）。