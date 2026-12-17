# WORKPKG-JH：0.16 S3 buckets 補建（etcd-snapshot／loki／irsa-oidc）

日期：2026-12-16
範圍：以 `aws s3api` 補建 matrix 0.16 列「未逐一建」的三顆 bucket＋本檔。
憑証：`AWS_PROFILE=hwyuan`（Learner Lab voclabs role，账号 175827184138，us-west-2）；全程未寫入任何金鑰。
限制遵守：未刪除或搬移任何檔案；未執行 terraform apply／plan；未建立 IAM role。

## 結論摘要

| 項目 | 狀態 |
|---|---|
| `hwyuan-etcd-snapshot` bucket | ✅ 已建並驗證（versioning＋AES256＋PAB 全鎖＋lifecycle 30 天） |
| `hwyuan-loki` bucket | ✅ 已建並驗證（versioning＋AES256＋PAB 全鎖＋lifecycle 90 天） |
| `hwyuan-irsa-oidc` bucket | ✅ 已建並驗證（versioning＋AES256＋PAB 全鎖、無 lifecycle；公開 OIDC discovery policy 未套用，見下文差異說明） |
| 物件寫入讀回實測 | ✅ `hwyuan-etcd-snapshot` 上傳 19 bytes probe 物件、head-object 確認 SSE=AES256、刪除成功 |
| Terraform state 收編 | ❌ 未做（CLI 建立；import 建議見下文，未執行） |

## 執行方式

1. `aws sts get-caller-identity` 確認凭証可用（account 175827184138）。
2. `aws s3api create-bucket --bucket <name> --create-bucket-configuration LocationConstraint=us-west-2`
   - 第一次未帶 LocationConstraint 時回 `IllegalLocationConstraintException`（3 顆皆同）；
     補上明確 LocationConstraint 後 3 顆全部成功（此為該步驟第 2 次嘗試，未達 3 次停手上限）。
3. 逐顆套用（與 `terraform/modules/s3/` 資源對應）：
   - `put-bucket-versioning` → Enabled
   - `put-bucket-encryption` → AES256（對齊 Lab 慣例：既有 `hwyuan-lab-artifacts-175827184138` 即 AES256、`BucketKeyEnabled=false`）
   - `put-public-access-block` → 四項全 true
   - `put-bucket-lifecycle-configuration` → rule `expire-old-objects`（filter 全物件）：expiration 天數、noncurrent 90 天、abort multipart 7 天（與 module 預設一致）
   - `put-bucket-tagging` → `Project=hwyuan`＋`Purpose=<用途>`（與 module tags 一致）

## 三顆 bucket 明細（2026-12-16 09:1x UTC 實測讀回）

| Bucket | ARN | Purpose tag | Versioning | 加密 | PAB | Lifecycle |
|---|---|---|---|---|---|---|
| `hwyuan-etcd-snapshot` | `arn:aws:s3:::hwyuan-etcd-snapshot` | etcd-snapshot | Enabled | AES256（BucketKey false） | 全 true | expiration 30 天／noncurrent 90 天／multipart 7 天 |
| `hwyuan-loki` | `arn:aws:s3:::hwyuan-loki` | loki | Enabled | AES256（BucketKey false） | 全 true | expiration 90 天／noncurrent 90 天／multipart 7 天 |
| `hwyuan-irsa-oidc` | `arn:aws:s3:::hwyuan-irsa-oidc` | irsa-oidc | Enabled | AES256（BucketKey false） | 全 true | 無（discovery 文件不可過期，對齊 module `enable_lifecycle_rule=false`） |

桶名取自 `terraform/lab/main.tf` 的 `${var.name_prefix}-…`（`name_prefix` 預設 `hwyuan`），
與 WORKPKG-AI 已寫好的 Terraform 程式碼命名一致，future import 或 apply 不會產生命名分歧。

## 證據（物件 round-trip）

```
aws s3 cp jh-probe.txt s3://hwyuan-etcd-snapshot/jh-probe.txt   → Completed 19 Bytes/19 Bytes
aws s3api head-object … jh-probe.txt →
  LastModified: Wed, 16 Dec 2026 09:19:54 GMT
  ContentLength: 19
  ServerSideEncryption: AES256
aws s3 rm …                                                   → delete ok
```

probe 物件已删除（versioning Enabled 下留下 delete marker，屬預期）。

## 與 Terraform 程式碼（WORKPKG-AI）的差異說明

1. **加密演算法**：`modules/s3` 的 `sse_algorithm` 預設為 `aws:kms`，但 etcd／loki 兩個 instance
   未覆蓋；本包以 CLI 建採 **AES256**，理由：(a) Lab 慣例（artifacts bucket 為 AES256）；
   (b) Learner Lab 對 KMS 使用 Permissions 未確認，避免 apply 階段失敗。
   **若後續 import，需在 `lab/main.tf` 兩 instance 補 `sse_algorithm = "AES256"`，否則會產生 encryption drift。**
2. **IRSA bucket 未套用 public OIDC discovery policy**：`terraform/lab` 的 `module.s3_irsa_oidc`
   預設 `enable_irsa_oidc_bucket = false`（Lab `iam:CreateRole` 被拒、IRSA 不可行）。本包僅補建
   bucket 本體，PublicAccessBlock 維持全鎖、**未**掛「僅公開 `/.well-known/openid-configuration`
   與 `keys.json`」的 bucket policy——Lab 無 OIDC provider／role，discovery 文件永遠不會存在，
   先開公開面只增加暴露面無收益。正式環境啟用 IRSA 時由 Terraform（`enable_irsa_oidc_bucket=true`
   ＋ `enable_public_oidc_discovery=true`）接管即可。
3. **CLI 建立、無 state**：三顆 bucket 不在任何 terraform state 內。若日後要收編（未執行，僅建議位址）：
   ```
   terraform import 'module.s3_etcd_snapshot[0].aws_s3_bucket.this' hwyuan-etcd-snapshot
   terraform import 'module.s3_loki[0].aws_s3_bucket.this' hwyuan-loki
   terraform import 'module.s3_irsa_oidc[0].aws_s3_bucket.this' hwyuan-irsa-oidc
   ```
   （count 式 module 收編需先確認 state 内 module index；irsa instance 需先设 `enable_irsa_oidc_bucket=true`。）

## DoD 對照（matrix 0.16「etcd 快照／Loki／IRSA 等 bucket 未逐一建」）

| DoD 項目 | 狀態 |
|---|---|
| etcd 快照 bucket 建立 | ✅ `hwyuan-etcd-snapshot`（30 天 retention；WORKPKG-BA 的單次快照當時上傳至 artifacts bucket，見未解決事項 #2） |
| Loki bucket 建立 | ✅ `hwyuan-loki`（90 天） |
| IRSA bucket 建立 | ✅ `hwyuan-irsa-oidc`（本體；discovery policy 依 Lab 限制未套用，見差異說明 #2） |
| `hwyuan-lab-logs` bucket | ❌ 未建（matrix 同列提及、根模組 Terraform-only；不屬本包任務清單，留待後續） |

## 未解決事項

1. `hwyuan-lab-logs` 仍未建（matrix 0.16 列的另一個 Terraform-only bucket；不屬本包任務範圍）。
2. WORKPKG-BA 的 etcd 快照上傳目標是 `hwyuan-lab-artifacts-175827184138`（當時唯一可用桶）；
   現在 `hwyuan-etcd-snapshot` 已就位，後續 cron 應改指本桶（屬控制節點變更，未在本包執行）。
3. `hwyuan-loki` 已建但尚無 Loki 部署寫入（Loki 部署屬 GitOps／平台工作包範圍）。
4. 三顆 bucket 未收編進 Terraform state（import 建議見上，未執行）。
5. encryption 若正式環境要改 `aws:kms`＋bucket key，需先確認 Lab／正式帳號的 KMS 使用許可權。

## 產出檔案

- `docs/WORKPKG-JH.md`（本檔）
- `hwyuan-infra/STATUS.md` 0.16 列回填（標注 WORKPKG-JH）

## 使用指令（重現／查驗）

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2
aws s3 ls                                            # 应见 5 顆：artifacts、velero、etcd-snapshot、loki、irsa-oidc
aws s3api get-bucket-versioning   --bucket hwyuan-etcd-snapshot
aws s3api get-bucket-encryption   --bucket hwyuan-loki
aws s3api get-public-access-block --bucket hwyuan-irsa-oidc
aws s3api get-bucket-lifecycle-configuration --bucket hwyuan-etcd-snapshot
aws s3api get-bucket-tagging      --bucket hwyuan-irsa-oidc
```