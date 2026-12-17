# WORKPKG-A — hwyuan-infra Terraform 共用資源模組收尾

> 日期：2026-12-16｜範圍：`hwyuan-infra/terraform/`（0.8、0.11–0.19a）
> 依據：`docs/WORK-BREAKDOWN-REMAIN.md` A 節、`docs/IAC-STATE.md`、`lab/AWS_RESOURCES.md`、`lab/RDS-STATE.md`
> 限制遵守：**未執行任何 apply／import／AWS 寫入操作**；只改程式碼預設值與命名，對齊 Lab 現況。

## 一、做了什麼

### 1. 盤點（程式碼 vs Lab 現況）

比對來源：`docs/IAC-STATE.md` 18 項資源表＋`lab/AWS_RESOURCES.md`＋`lab/RDS-STATE.md`。
重點差距（修訂前）：

| 資源 | Lab 現況 | 舊程式碼 | 處理 |
|---|---|---|---|
| ECR | `hwyuan-portal-backend`／`hwyuan-portal-frontend` 兩 repo，MUTABLE、AES256、scanOnPush | 單一 repo `hwyuan-portal`、IMMUTABLE、KMS | ✅ 已對齊 |
| SNS | 仅 `hwyuan-platform-alerts` 一個 topic | `platform-alerts`＋`abuse-alerts`（名稱不符、abuse 不存在） | ✅ 已對齊 |
| Cognito | 池 `hwyuan-tenants`；client `hwyuan-portal-client`、無 secret、純 SRP | 池 `hwyuan-tenant-users`；client `<name>-client`、OAuth code flow | ✅ 已對齊 |
| RDS | `hwyuan-portal-db`、postgres 18.3、db.t3.micro、20GB gp2、master `portal`、backup 1 天、subnet group `hwyuan-lab-db` | `hwyuan-postgres`、16、gp3、`dbadmin`、7 天、`<identifier>-subnet-group` | ✅ 已對齊 |
| S3 artifacts | `hwyuan-lab-artifacts-175827184138`（AES256、versioning、無 lifecycle） | 無對應（只有不存在的 `hwyuan-lab-logs`） | ✅ 新增可選 module（名稱含帳號 ID，以變數帶入） |
| GuardDuty／EventBridge | detector `88d13dd6...` ENABLED；rule `hwyuan-guardduty-to-sns` | modules 已存在但根模組 rule 名為 `-guardduty-alerts` | ✅ rule 名已對齊 `hwyuan-guardduty-to-sns` |

### 2. 程式碼修改清單

**modules/ecr/main.tf**
- `image_tag_mutability` 預設 `IMMUTABLE` → `MUTABLE`（Lab 現況；正式環境建議改回 IMMUTABLE）。
- 新增 `encryption_type` 變數（預設 `AES256`，Lab 現況；可選 KMS），取代寫死的 KMS。
- 修正 lifecycle policy description 與 countNumber 不一致（10 → 7）。

**modules/s3/main.tf**
- 新增 `sse_algorithm` 變數（預設 `aws:kms`；Lab artifacts 實例傳 `AES256`）。
- 新增 `enable_lifecycle_rule` 變數（預設 true；Lab artifacts import 時設 false，避免對既有 bucket 新增 lifecycle drift）。

**modules/cognito/main.tf**
- 新增 `client_name` 變數（預設 null → `<name>-client`；Lab 傳 `hwyuan-portal-client`）。
- 新增 `enable_oauth` 變數（預設 false，與 Lab 現況純 SRP client 一致；true 時才設定 OAuth code flow／callback／scopes）。

**modules/rds/main.tf**
- `engine_version` 預設 `16` → `18.3`（Lab 現況）。
- 新增 `storage_type` 變數（預設 `gp2`，Lab 現況；正式環境建議 gp3）。
- `master_username` 預設 `dbadmin` → `portal`（Lab 現況）。
- 新增 `db_subnet_group_name` 變數（Lab 傳 `hwyuan-lab-db`）。
- `backup_retention_period` 由寫死 7 改為變數（預設 1，Lab 現況）。

**lab/main.tf（根模組）**
- ECR：拆為 `module.ecr_backend`／`module.ecr_frontend`，名稱對齊 Lab 兩 repo。
- SNS：`sns_alerts` 名改 `${name_prefix}-platform-alerts`；`sns_abuse` 加 `count = var.enable_abuse_alerts ? 1 : 0`（預設 false，Lab 無此 topic）。
- Cognito：池名改 `hwyuan-tenants`、client 名 `hwyuan-portal-client`、不走 OAuth。
- RDS：identifier 改 `hwyuan-portal-db`、subnet group 名 `hwyuan-lab-db`、新增傳入 `vpc_security_group_ids`。
- S3：新增 `module.s3_artifacts`（count 依 `var.artifacts_bucket_name`；AES256、無 lifecycle）。bucket 名稱含帳號 ID，**不寫死於程式碼**，以變數帶入。

**lab/variables.tf**：新增 `db_security_group_ids`、`artifacts_bucket_name`、`enable_abuse_alerts`。

**lab/outputs.tf**：ECR 輸出拆為 backend／frontend；`sns_abuse_alerts_arn`、`s3_artifacts_bucket` 改用 `try(...)`（count 為 0 時輸出 null）。

**lab/security.tf**：EventBridge rule 名改 `${name_prefix}-guardduty-to-sns`（對齊 Lab 既有 rule）。

### 3. Validate 結果（實際執行，2026-12-16）

指令：`terraform fmt -recursive` → 各目錄 `terraform init -backend=false -input=false` → `terraform validate`。
Terraform v1.17.3、provider hashicorp/aws v5.100.0。

| 目錄 | init | validate |
|---|---|---|
| `terraform/lab`（根模組） | exit 0 | **Success! The configuration is valid.（exit 0）** |
| `modules/network` | exit 0 | Success!（exit 0） |
| `modules/ecr` | exit 0 | Success!（exit 0） |
| `modules/s3` | exit 0 | Success!（exit 0） |
| `modules/sns` | exit 0 | Success!（exit 0） |
| `modules/cognito` | exit 0 | Success!（exit 0） |
| `modules/rds` | exit 0 | Success!（exit 0） |
| `modules/dedicated-node` | exit 0 | Success!（exit 0） |
| `modules/guardduty` | exit 0 | Success!（exit 0） |
| `modules/eventbridge` | exit 0 | Success!（exit 0） |

`terraform fmt -check -recursive`（lab＋全部 modules）：通過，無輸出。

过程中間修正過兩個錯誤（已修復並重跑通過）：
1. rds 模組變數 description 內含 `${identifier}` 被 Terraform 視為 interpolation → 改為純文字。
2. 根模組新增 module 後需重跑 `terraform init` 安裝模組。

## 二、Terraform 對照表與 import 指令範例（**只寫不執行**）

> 前提：目前**無任何 tfstate**（0.8 僅完成 backend 註解預備）。所有 import 前必須先：
> ① 初始化 state（正式環境 S3 backend；Lab 過渡可用 local state）；② 填入對應 tfvars
> （`subnet_ids`、`db_security_group_ids`、`artifacts_bucket_name` 等，皆無預設值或預設空）；
> ③ 先 `terraform plan` 確認是「no-op / 仅新增」而非 destroy+create，再 import。
> 順序不可顛倒：先改程式碼（本次已完成）→ init state → import → plan 收斂。

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
cd hwyuan-infra/terraform/lab
terraform init   # 正式環境需先取消 versions.tf 中 backend "s3" 註解並填 bucket

# --- 0.16 S3 artifacts bucket（先設 var.artifacts_bucket_name = "hwyuan-lab-artifacts-175827184138"）---
terraform import 'module.s3_artifacts[0].aws_s3_bucket.this' hwyuan-lab-artifacts-175827184138
terraform import 'module.s3_artifacts[0].aws_s3_bucket_versioning.this' hwyuan-lab-artifacts-175827184138
terraform import 'module.s3_artifacts[0].aws_s3_bucket_server_side_encryption_configuration.this' hwyuan-lab-artifacts-175827184138
terraform import 'module.s3_artifacts[0].aws_s3_bucket_public_access_block.this' hwyuan-lab-artifacts-175827184138
# 注意：enable_lifecycle_rule=false，不會 import lifecycle（Lab 現況也無）

# --- 0.15 ECR ---
terraform import 'module.ecr_backend.aws_ecr_repository.this' hwyuan-portal-backend
terraform import 'module.ecr_frontend.aws_ecr_repository.this' hwyuan-portal-frontend
# 注意：modules/ecr 含 aws_ecr_lifecycle_policy.this，Lab repo 現況無 lifecycle policy；
# import 後 plan 會顯示「新增 lifecycle policy」（additive，不破壞既有映像），可接受或移除該資源。

# --- 0.19a SNS ---
terraform import 'module.sns_alerts.aws_sns_topic.this' arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts
# abuse-alerts：Lab 不存在，保持 enable_abuse_alerts=false（不 import、不建立）

# --- 0.18 Cognito ---
terraform import 'module.cognito_tenant.aws_cognito_user_pool.this' us-west-2_XAPWZNwj1
terraform import 'module.cognito_tenant.aws_cognito_user_pool_client.this' 43imsqu445q9202lagpnidgnu1
# 注意：import 後 plan 可能顯示 password_policy／schema 等屬性 drift（Lab 池為 CLI 建立，
# 設定未逐項核對），需逐項確認後決定以程式碼為準或調整模組。

# --- 0.17 RDS ---
terraform import 'module.rds.aws_db_subnet_group.this' hwyuan-lab-db
terraform import 'module.rds.aws_db_instance.this' hwyuan-portal-db
# 注意：var.subnet_ids 需填 default VPC 的 4 個 subnet（跨 us-west-2a/b/c/d）；
# module 寫死 db_name="hwyuan"、storage_encrypted=true、backup window 未設——
# 與 Lab 實況可能有 drift（RDS-STATE.md 未記錄 db_name 與加密狀態），import 後以 plan 確認。

# --- 1.48 GuardDuty + EventBridge（先設 var.enable_guardduty=true）---
terraform import 'module.guardduty[0].aws_guardduty_detector.this' 88d13dd62ff72675ee4a503777faf6d6
terraform import 'module.eventbridge_guardduty[0].aws_cloudwatch_event_rule.guardduty' hwyuan-guardduty-to-sns
# EventBridge target 與 SNS topic policy 為 Terraform-only 附加資源，plan 顯示新增即可。
```

## 三、還剩什麼（未解決事項）

1. **0.8 state bootstrap**：backend 配置仍為註解（`lab/versions.tf`）；選定 backend（S3 bucket＋lockfile）與初始化 state 需實際操作，本次範圍禁止 apply，未做。
2. **import 全部未執行**：僅交付指令範例；實際 import 需 state 就绪＋tfvars 填入＋plan 確認後進行（建议下一工作包或使用者核准後執行）。
3. **EC2×4、Security Group（sg-0a0ded879f15b2787）仍未 IaC 化**：modules/ 無 EC2／獨立 SG 模組（IAC-STATE 建議項），超出本工作包「共用資源模組收尾」範圍，列後續。
4. **0.18 殘留**：Google 聯合登入【待確認】、營運者帳號池（MFA＋client secret）未做（模組預留擴充點）。
5. **0.15 殘留**：8 條 pull-through cache rules 與 repository creation template 未完成（上游憑證需存 Secrets Manager）。
6. **RDS import drift 不確定項**：db_name、storage_encrypted、backup window、parameter group 與 Lab 實況是否一致未逐項核對（RDS-STATE.md 未記錄），import 後需 plan 確認。
7. **公網 IP 非 EIP**：Lab EC2 公網 IP 為自動配發，SG 6443 白名單綁定特定 IP，重開 instance 即失效——IaC 重構時需正視（非本包可解）。
8. **並行工作包注意**：`terraform/dns/`（工作包 B）已由另一 agent 建立；本次 `fmt -recursive` 曾格式化其 `variables.tf`／`versions.tf`（僅格式，無語意變更）。本包未驗證 dns 目錄。
9. **0.9 GitHub OIDC**：Lab `iam:CreateRole` implicitDeny，維持「正式環境任務」标记，未寫程式碼。

## 四、驗收對照

- ✅ `terraform validate` 退出碼 0：根模組＋9 個模組全部 Success（見上表）。
- ✅ 本檔（`docs/WORKPKG-A.md`）存在。
- ✅ 未 apply、未改 AWS 資源、未寫入金鑰或帳號 ID 於程式碼（帳號 ID 僅出現在本文件與 import 範例，與 IAC-STATE.md 一致）。
- ✅ `hwyuan-infra/STATUS.md` 已更新 0.x 狀態（見該檔 2026-12-16 工作包 A 修訂）。