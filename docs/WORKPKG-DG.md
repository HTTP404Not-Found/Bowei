# WORKPKG-DG：0.8 Terraform State Bootstrap

> 日期：2026-12-16｜範圍：建 S3 state bucket ＋ backend 設定指引
> 依據：`docs/WORKPKG-A.md`（0.8 未做項）、`hwyuan-infra/terraform/lab/versions.tf`（backend 註解）、`docs/IAC-STATE.md`
> 限制遵守：未改任何 terraform 檔（backend 保持註解、未 enable）；未刪除或搬移任何檔案；同一步驟失敗 3 次即停手。

## 結論

1. **S3 state bucket `hwyuan-tfstate-175827184138` 建立失敗**（IAM explicit deny，非凭證問題），已依規則在 3 次嘗試後停手；失敗原因與完整錯誤記錄於 `lab/TFSTATE.md` 第 6 節。
2. **後端段設定指引已完成**：新增 `hwyuan-infra/terraform/lab/TFSTATE.md`，含建 bucket 四步指令（create＋versioning＋AES256＋PublicAccessBlock）、backend HCL 範例（`use_lockfile`，TF ≥ 1.10）、init 流程與 local state 過渡方案。
3. 重要發現：目前 Learner Lab session（`voc-cancel-cred` policy）的 **S3 操作已被全面封鎖**（連既有 artifacts bucket 的讀取都是 AccessDenied），因此「建桶」這一步在 Lab 內無法完成，需等有 S3 權限的環境（如永久帳號）再執行。

## 證據

- 憑證有效：`aws sts get-caller-identity` 回傳 account `175827184138`（vocLabs assumed-role）。
- `aws s3api create-bucket --bucket hwyuan-tfstate-175827184138 --region us-west-2 --create-bucket-configuration LocationConstraint=us-west-2`：
  ```
  AccessDenied: ... not authorized to perform: s3:CreateBucket ...
  with an explicit deny in an identity-based policy: arn:aws:iam::175827184138:policy/voc-cancel-cred
  ```
- `awslab-sync` 續憑證成功（expires=2026-12-16T15:03:14+08:00）後重試 create-bucket，**錯誤相同** → 排除憑證逾期。
- 第三次嘗試（規則上限）後停手；另以 `head-bucket`／`get-bucket-versioning` 測試既有 `hwyuan-lab-artifacts-175827184138`，同樣被 deny（HeadBucket 403），確認是 policy 層全面封鎖 S3，而非單一名稱或單一排錯。
- 交付檔案：
  - ✅ 新增 `hwyuan-infra/terraform/lab/TFSTATE.md`（backend 設定指引＋失敗記錄）
  - ✅ 新增 `docs/WORKPKG-DG.md`（本檔）
  - ❌ 未改 `versions.tf` 或其他 terraform 檔（`backend` 維持註解）
  - ❌ 未刪除／搬移任何檔案
- 未寫入任何金鑰；帳號 ID 僅出現於文件與 bucket 命名（與 `IAC-STATE.md` 慣例一致）。

## 未解決事項

1. **bucket 未建立**：需在具 S3 權限的環境重跑 `lab/TFSTATE.md` 第 2 節指令（create＋versioning＋AES256＋public block 四步）。
2. **backend 未启用**：bucket 建好後，取消 `versions.tf` 註解前需把 `region = var.region` 改成字串 `"us-west-2"`（backend 區塊不支援變數），再 `terraform init`。
3. **state 初始化與 import 仍待執行**：依 `WORKPKG-A.md` 既定順序（init state → import → plan 收斂），属後續工作包。
4. **Learner Lab S3 全面封鎖**（`voc-cancel-cred`）：Lab 內任何 S3 操作（含既有 bucket 讀取）皆不可行；若_lab_ 政策後續解除，可回收本工作包重跑建桶步骤。
5. local state 過渡方案（`TFSTATE.md` 第 5 節）若被採用，需另行安排 state 備份機制。
