# 0.8 Terraform State Backend 設定指引（TFSTATE.md）

> 日期：2026-12-16｜範圍：`terraform/lab/` 的 state 後端
> 狀態：**bucket 已建立成功**（§7，WORKPKG-JB）；`versions.tf` backend 已正式啟用
> （WORKPKG-UA1，2026-12-17）。本文件為 S3 backend 的完整指引與驗證記錄。
> 【WORKPKG-UA2 2026-12-17】staging state 隔離已實測：`init -backend-config="key=hwyuan/staging/terraform.tfstate"`
> 下 state 為空、staging plan 37 to add（見 `envs/staging.tfvars` 註解與 docs/WORKPKG-UA2.md）。

## 1. 目標 state bucket

| 項目 | 值 |
|---|---|
| Bucket 名稱 | `hwyuan-tfstate-175827184138` |
| Region | `us-west-2`（與 `variables.tf` 的 `var.region` 一致） |
| 版本控制 | Enabled（state 誤改可回溯） |
| 預設加密 | SSE-S3（AES256），與既有 `hwyuan-lab-artifacts` bucket 一致 |
| Public Access Block | 四項全 true |
| Locking | Terraform ≥ 1.10 原生 S3 lockfile（`use_lockfile = true`，不需 DynamoDB） |

## 2. 建立指令（有權限環境執行）

```bash
export AWS_PROFILE=hwyuan

# 2.1 建 bucket（us-west-2 需 LocationConstraint）
aws s3api create-bucket \
  --bucket hwyuan-tfstate-175827184138 \
  --region us-west-2 \
  --create-bucket-configuration LocationConstraint=us-west-2

# 2.2 版本控制
aws s3api put-bucket-versioning \
  --bucket hwyuan-tfstate-175827184138 \
  --versioning-configuration Status=Enabled

# 2.3 預設加密 AES256
aws s3api put-bucket-encryption \
  --bucket hwyuan-tfstate-175827184138 \
  --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'

# 2.4 Public Access Block
aws s3api put-public-access-block \
  --bucket hwyuan-tfstate-175827184138 \
  --public-access-block-configuration \
  "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"
```

## 3. backend 設定範例（正式啟用時取代 `versions.tf` 的註解）

```hcl
  backend "s3" {
    bucket       = "hwyuan-tfstate-175827184138"
    key          = "hwyuan/lab/terraform.tfstate"
    region       = "us-west-2"          # 或 var.region（backend 內不可用 var，需寫死）
    use_lockfile = true                  # 需 Terraform >= 1.10
    encrypt      = true
  }
```

> ⚠️ backend 區塊內**不能使用變數**（`region = var.region` 無效），初始化時必須寫死字面值。
> 目前 `versions.tf` 註解範例中的 `region = var.region` 在取消註解前需改成實際 region 字串。

## 4. 初始化流程（bucket 建好後）

```bash
cd terraform/lab
terraform init                      # 取消 backend 註解後首次 init 會提示搬移 state
terraform plan -var-file=...        # 先 plan 收斂，再依 WORKPKG-A.md 順序 import
```

Learner Lab 驗證（不启用 backend）：`terraform init -backend=false` ＋ `terraform validate`。

## 5. Lab 過渡方案（無 S3 權限時的替代）

- **local state**：`terraform init`（預設 local backend），state 檔在 `terraform/lab/terraform.tfstate`；
  依 `IAC-STATE.md` 建議定期備份，正式環境再切 S3 backend。
- `WORKPKG-A.md` 既定順序不變：先改程式碼 → init state → import → plan 收斂。

## 6. 建立結果（2026-12-16）

❌ **bucket 建立失敗**：`s3:CreateBucket` 被 IAM explicit deny 擋下。

- 錯誤：`AccessDenied ... not authorized to perform: s3:CreateBucket ... with an explicit deny in an identity-based policy: arn:aws:iam::175827184138:policy/voc-cancel-cred`
- 已執行 `awslab-sync` 續憑證（新憑證 expires=2026-12-16T15:03:14+08:00）後重試，**同樣失敗** → 非憑證逾期問題。
- 另測既有 `hwyuan-lab-artifacts-175827184138` bucket：`HeadBucket` 403、`GetBucketVersioning` AccessDenied（同一 deny policy）→ 該 Learner Lab session 的 S3 操作已被全面封鎖。
- 結論：需在有 S3 權限的帳號（如永久帳號移轉後）重跑第 2 節指令。

## 7. 重試成功（2026-12-16，WORKPKG-JB）

✅ **bucket 已建立成功**：`voc-cancel-cred` 封鎖已解除，第 2 節四步指令全部執行完成並讀回驗證：

| 項目 | 實測結果 |
|---|---|
| Bucket `hwyuan-tfstate-175827184138` | ✅ 存在（`HeadBucket` OK，region us-west-2） |
| Versioning | ✅ `Enabled` |
| 預設加密 | ✅ SSE-S3（AES256） |
| Public Access Block | ✅ 四項全 `true` |
| DynamoDB lock table `hwyuan-tfstate-lock` | ✅ `ACTIVE`（LockID HASH、PAY_PER_REQUEST、us-west-2） |

**backend 端到端實測**（Terraform v1.17.3，`terraform init`＋`apply` 皆通過）：

1. `use_lockfile = true`（原生 lockfile，key `verify/workpkg-jb-lockfile/terraform.tfstate`）— init／apply 成功，lock 正常取得與釋放。
2. `dynamodb_table = "hwyuan-tfstate-lock"`（傳統 lock，key `verify/workpkg-jb-dynamodb/terraform.tfstate`）— init／apply 成功。

兩個 verify state 物件已實際写入 bucket（佐證讀寫權限；依「不得刪除」規則保留）。正式启用時 backend 範例見第 3 節（locking 二選一：`use_lockfile` 或 `dynamodb_table`）。

完整記錄見 `docs/WORKPKG-JB.md`。
