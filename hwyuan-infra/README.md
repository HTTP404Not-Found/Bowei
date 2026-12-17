# hwyuan-infra — Terraform 基礎設施即程式碼

本 repo 存放 hwyuan 平台的 Terraform 程式碼（計畫 0.11–0.19a 與 STATUS-MATRIX 1.25）。
**目前僅完成程式碼基線與 `validate`，未執行 `plan` / `apply`**（Learner Lab 限制，見下方）。

---

## 目錄結構

```
hwyuan-infra/
├── README.md                    # 本檔
├── STATUS.md                    # 0.11–0.19a 逐條實作狀態（含未做項目）
├── STATUS-1.25.md               # 專屬節點 Launch Templates 交付紀錄
├── VERIFY.md                    # validate / fmt 驗證證據（指令與輸出）
├── .github/workflows/
│   └── terraform.yml            # CI：PR 跑 fmt/validate/tflint；push main 走 production 審核 apply
└── terraform/
    ├── lab/                     # 根模組（Learner Lab 適用；不含 IAM、不引用 network）
    │   ├── versions.tf          # terraform >= 1.5、provider aws ~> 5.0；S3 backend 留註解
    │   ├── variables.tf         # region、name_prefix、subnet_ids、db_*、dedicated_node_sg_ids
    │   ├── main.tf              # 引用 s3 / ecr / sns / cognito / rds / dedicated-node 模組
    │   └── outputs.tf
    └── modules/
        ├── network/             # VPC、子網、NAT、IGW、路由、Flow Logs、VPC endpoints（0.11–0.13）
        ├── ecr/                 # ECR repo：scan on push、IMMUTABLE、KMS、lifecycle（0.15）
        ├── s3/                  # S3 bucket：版本控制、SSE-KMS、封鎖公開存取、lifecycle（0.16）
        ├── sns/                 # SNS 告警主題（可加 email subscription）（0.19a）
        ├── cognito/             # Cognito 租戶池 + no-secret client（0.18）
        ├── rds/                 # RDS PostgreSQL 16、gp3、加密、private subnet、Secrets Manager（0.17）
        └── dedicated-node/      # Launch Templates：x86 / GPU / Graviton 三池（1.25）
```

## 模組 ↔ 任務對照

| 任務 | 位置 | 狀態 |
|---|---|---|
| 0.11 VPC 子網／NAT／路由 | `modules/network` | ✅ 程式碼完成（正式環境參考用） |
| 0.12 VPC endpoints | `modules/network` | ✅（`enable_vpc_endpoints` 可關閉） |
| 0.13 安全群組／NACL | `modules/network` | ⚠️ 部分（細規則未逐條對應） |
| 0.14／0.14a Route 53＋ACM | — | ❌ 未做（需 Cloudflare／DNS 操作） |
| 0.15 ECR | `modules/ecr` | ⚠️ 部分（pull-through 8 條規則未完成） |
| 0.16 S3 | `modules/s3` | ⚠️ 部分（根模組僅建 logs bucket） |
| 0.17 RDS PostgreSQL | `modules/rds` | ✅（Lab 預設單 AZ；正式環境 `multi_az=true`） |
| 0.18 Cognito | `modules/cognito` | ⚠️ 部分（Google 聯合登入、營運者池未做） |
| 0.19 IAM 節點角色 | — | ❌ Learner Lab 禁止（只能沿用 LabRole） |
| 0.19a SNS 告警 | `modules/sns` | ✅ |
| 1.25 專屬節點 Launch Templates | `modules/dedicated-node` | ✅（AMI／SG 變數 apply 前必須填入） |

## 怎麼 validate（本機，Learner Lab 環境）

一律使用 `-backend=false`（Lab 無 state bucket、不 apply）。Terraform 版本：1.17.3（`~/.local/bin`）。

```bash
# 根模組
cd terraform/lab
terraform init -backend=false -input=false
terraform validate

# 獨立驗證模組（以 network 為例）
cd terraform/modules/network
terraform init -backend=false -input=false
terraform validate

# 格式檢查（整個 repo）
cd terraform
terraform fmt -check -recursive
```

預期結果：`Success! The configuration is valid.`、退出碼 0。實際輸出與歷史問題（S3 lifecycle 缺 `filter{}`、`aws_region.current.name` 弃用警告）記錄於 `VERIFY.md`。

## 關於 apply（Learner Lab 限制）

**目前不執行 apply。** 依據 `_aws-preflight.md` 實測：

- `iam:CreateRole` / `iam:CreateUser` 為 implicitDeny → 任何 IAM 資源（0.9、0.19、IRSA）都建不了，根模組刻意不含 IAM。
- CloudFront 服務整體 AccessDenied → 不使用。
- 無 remote state backend、無正式 AWS 憑證 → `plan` / `apply` 僅在取得正式環境後進行。

正式環境上線步驟（CI 已預留，見 `.github/workflows/terraform.yml`）：

```bash
cd terraform/lab
terraform init                     # 需先取消 versions.tf 中 S3 backend 註解並填 bucket
terraform plan -out=tfplan
terraform apply tfplan
```

CI 行為：PR 只跑 `fmt -check` / `init` / `validate` / tflint（tflint 失敗不阻擋）；push 到 `main` 觸發 apply，但必須經 GitHub `production` environment 人工審核核准。目前 plan job 為 placeholder，AWS 認證方式（secrets 或 OIDC）尚未定案。

## 注意事項

- **不含任何金鑰或帳號 ID**：DB 密碼以 `sensitive` variable 傳入且無預設值；commit 前請再次確認。
- `terraform/lab/` 下已有 `.terraform/` 與 `.terraform.lock.hcl`（init 產物）；lock 檔可提交，`.terraform/` 目錄勿提交。
- `modules/network/` 是正式環境的完整 VPC 藍圖；Learner Lab 根模組使用 Lab 預設 VPC，故**未引用**它，改以 `subnet_ids` 變數帶入。
- `modules/rds` 的 `multi_az` 在 Lab 根模組預設 `false`（省成本），正式環境應改 `true`。
- `modules/s3` 根模組設定 `force_destroy = true` 僅供 Lab，正式環境應為 `false`。
- dedicated-node：apply 前**必須**填入各池 AMI（或改接 `data.aws_ami`）與 `dedicated_node_sg_ids`（egress 限 443/53）；模組已強制 IMDSv2、EBS 加密、無 public IP。
- 0.14（Route 53 委派）、0.14a（ACM）尚未實作，涉及 `hwyuan.uk` zone 實際操作，另行處理。