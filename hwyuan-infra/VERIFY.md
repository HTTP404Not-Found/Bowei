# VERIFY — Terraform 驗證紀錄

- 日期：2026-12-16（Asia/Taipei）
- Terraform 版本：1.17.3（`~/.local/bin`）
- Provider：hashicorp/aws v5.100.0（`terraform init` 自動安裝，下載成功，無錯誤）
- 一律 `terraform init -backend=false`（Learner Lab 不 apply、無 state bucket）

## 根模組 `terraform/lab/`

指令與實際輸出：

```
$ cd terraform/lab && terraform init -backend=false -input=false
Initializing provider plugins...
- Finding hashicorp/aws versions matching "~> 5.0"...
- Installing hashicorp/aws v5.100.0...
- Installed hashicorp/aws v5.100.0 (signed by HashiCorp)
Terraform has been successfully initialized!

$ terraform validate
Success! The configuration is valid.

退出碼：0
```

（第一次 validate 曾出現 warning：`aws_s3_bucket_lification_configuration` 規則缺
`filter`/`prefix`；已在 `modules/s3/main.tf` 補上 `filter {}`，重跑後為純 `Success!`，無 warning。）

## 模組 `terraform/modules/network/`（獨立驗證）

```
$ cd terraform/modules/network && terraform init -backend=false -input=false && terraform validate
Success! The configuration is valid.

退出碼：0
```

（第一次有 deprecation warning：`data.aws_region.current.name` 已弃用，
已改為 `.region`，重跑後無警告。驗證後已刪除模組內的 `.terraform/` 與 lock 檔，
避免誤提交。）

## terraform fmt

```
$ terraform fmt -recursive
```

首次執行時格式化 3 個檔（lab/main.tf、modules/network/main.tf、modules/rds/main.tf），
之後重跑無輸出（全部已格式化）。

## 結論

- `terraform validate` 退出碼 0（根模組與 network 模組皆然）。
- Provider 下載成功，無錯誤需要記錄。
- 未執行 `terraform plan` / `apply`（Learner Lab 無憑證有效性保證，且任務不要求）。