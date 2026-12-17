# WORKPKG-JB：0.8 Terraform State Bootstrap（重試成功）

> 日期：2026-12-16｜範圍：建 S3 state bucket＋DynamoDB lock table＋backend 範例
> 依據：`docs/WORKPKG-DG.md`（前次失敗記錄）、`hwyuan-infra/terraform/lab/TFSTATE.md`（bootstrap 指引）、`STATUS-MATRIX.md` 0.8 列
> 限制遵守：未刪除或搬移任何檔案（TFSTATE.md 僅 append 第 7 節）；未改任何 terraform 檔（`versions.tf` backend 維持註解）；未寫入任何金鑰。

## 結論

1. **S3 state bucket `hwyuan-tfstate-175827184138` 建立成功**（us-west-2）。WORKPKG-DG 時期的 `voc-cancel-cred` explicit deny 已解除，本次 `create-bucket` 一次成功，TFSTATE.md 第 2 節加固四步（versioning／AES256／public block）全部完成並讀回驗證。
2. **DynamoDB lock table `hwyuan-tfstate-lock` 建立成功**（LockID HASH、PAY_PER_REQUEST），狀態 ACTIVE——傳統 locking 路徑也可用。
3. **backend 範例已端到端實測**（Terraform v1.17.3）：`use_lockfile = true` 與 `dynamodb_table` 兩種設定各完成一次 `terraform init`＋`apply`，state 物件實際寫入 bucket、lock 正常取得與釋放。
4. 0.8 列的「未實際建立 state bucket」阻塞已解除；state 初始化與 import（WORKPKG-A 既定順序）可接續執行。

## 證據

環境：`AWS_PROFILE=hwyuan`（assumed-role `voclabs`，account `175827184138`），region `us-west-2`；`sts get-caller-identity` 通過。

- 建 bucket：
  ```
  aws s3api create-bucket --bucket hwyuan-tfstate-175827184138 --region us-west-2 \
    --create-bucket-configuration LocationConstraint=us-west-2
  → {"Location":"http://hwyuan-tfstate-175827184138.s3.amazonaws.com/","BucketArn":"arn:aws:s3:::hwyuan-tfstate-175827184138"}
  ```
- 讀回驗證（全部通過）：
  - `head-bucket` → OK（BucketRegion `us-west-2`）
  - `get-bucket-versioning` → `Status: Enabled`
  - `get-bucket-encryption` → `SSEAlgorithm: AES256`
  - `get-public-access-block` → 四項全 `true`
  - `list-objects-v2` → 可列出（含下方兩個 verify 物件）
- DynamoDB lock table：
  ```
  aws dynamodb create-table --table-name hwyuan-tfstate-lock ... --billing-mode PAY_PER_REQUEST
  → TableStatus: CREATING → describe-table 讀回 ACTIVE（ItemCount 0）
  ```
- backend 端到端實測（scratch 目錄，空 root module）：
  - 測試 1（`use_lockfile = true`，key `verify/workpkg-jb-lockfile/terraform.tfstate`）：`terraform init`＋`apply` 成功，输出含「Releasing state lock」。
  - 測試 2（`dynamodb_table = "hwyuan-tfstate-lock"`，key `verify/workpkg-jb-dynamodb/terraform.tfstate`）：`terraform init`＋`apply` 成功。
  - `list-objects-v2` 實見兩個 verify state 物件（各 181 bytes）→ bucket 讀寫權限雙向佐證。verify 物件依「不得刪除」規則保留。
- 交付檔案：
  - ✅ 新增 `docs/WORKPKG-JB.md`（本檔）
  - ✅ append `hwyuan-infra/terraform/lab/TFSTATE.md` 第 7 節（成功記錄＋實測結果；原第 1–6 節未改）
  - ❌ 未改 `versions.tf` 或其他 terraform 檔（backend 維持註解，與 WORKPKG-DG 決定一致）
  - ❌ 未刪除／搬移任何檔案

### backend 範例（正式啟用時取代 `versions.tf` 註解，locking 二選一）

```hcl
  # 方案 A：Terraform ≥ 1.10 原生 lockfile（TFSTATE.md 第 3 節原規劃）
  backend "s3" {
    bucket       = "hwyuan-tfstate-175827184138"
    key          = "hwyuan/lab/terraform.tfstate"
    region       = "us-west-2"   # backend 內不可用 var，需寫死字面值
    use_lockfile = true
    encrypt      = true
  }

  # 方案 B：傳統 DynamoDB lock（本次已建 table，兩者皆實測可用）
  backend "s3" {
    bucket         = "hwyuan-tfstate-175827184138"
    key            = "hwyuan/lab/terraform.tfstate"
    region         = "us-west-2"
    dynamodb_table = "hwyuan-tfstate-lock"
    encrypt        = true
  }
```

## 未解決事項

1. **backend 未启用**：`versions.tf` 的 backend 區塊仍為註解（Learner Lab 不 apply 的既定限制，且本包不改 terraform 檔）；启用時照上方範例，注意 `region` 必須寫死字串。
2. **state 初始化與 import 待執行**：bucket 就緒後，依 `docs/WORKPKG-A.md` 既定順序（init state → import → plan 收斂）為後續工作包。
3. **`STATUS-MATRIX.md` 0.8 列更新**：「未實際建立 state bucket」已過時，請矩陣維護者回填本包結果（本包未改矩陣檔）。
4. **verify 物件保留**：bucket 內 `verify/workpkg-jb-lockfile/`、`verify/workpkg-jb-dynamodb/` 兩個 state 物件為驗證證據，依規則未刪除；後續Cleanup 工作包可一併評估。
5. **Learner Lab 生命週期風險**：本次憑證為 vocLabs assumed-role；若 session 回收或政策再度封鎖 S3，state 寫入會中斷——正式環境應移轉至永久帳號（TFSTATE.md 第 6 節原評估仍有效）。