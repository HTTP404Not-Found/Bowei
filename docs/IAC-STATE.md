# IAC-STATE — 實際 AWS 資源 vs Terraform 程式碼比對

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 更新時間：2026-12-16｜帳號：175827184138｜Region：us-west-2｜Profile：hwyuan
> 實際資源來源：`lab/AWS_RESOURCES.md`、`lab/DEPLOY_STATE.md`、`lab/RDS-STATE.md`、`lab/APPLY_STATE.md`、`lab/SITE-STATE.md`、`lab/IMAGES.md`、`docs/abuse-baseline.md`
> Terraform 來源：`hwyuan-infra/terraform/lab/`（根模組）＋ `hwyuan-infra/terraform/modules/`（s3、ecr、sns、cognito、rds、network）

## 重要前提

- **Terraform 從未 apply**：`terraform/lab/` 下無任何 `.tfstate`／`.terraform.tfstate`，僅有 `.terraform/` provider 快取與 lock 檔。根模組註解明言「0.11–0.19a 程式碼基線；不要求 apply」。
- 因此**所有實際資源都是 CLI 手工建立**，與 Terraform 程式碼之間**沒有任何 import 對應**；下表「Terraform 對應」指的是程式碼中是否有定義該資源的區塊（含命名／參數差異），而非 state 已接管。
- Learner Lab 限制：不能建 IAM role、無 CloudFront、預設 VPC 已存在（故根模組刻意不含 IAM、不引用 network 模組）。

## 一比對表

| # | 資源 | 目前實際值（ID／ARN） | 實際來源文件 | Terraform 是否有對應 | 差距 |
|---|------|----------------------|--------------|----------------------|------|
| 1 | EC2 control | `i-089739bd5c907ece9`（hwyuan-control，us-west-2c，公網 44.247.27.229） | DEPLOY_STATE.md | ❌ 無（modules/ 無 EC2 模組；network 模組註明「此處不含 EC2」） | 完全未 IaC 化；建議新增 `modules/ec2`（Launch Template + userdata）後 `terraform import` 或重建 |
| 2 | EC2 worker-1 | `i-0be8fe69d3ce5fab2`（us-west-2a，184.35.35.55） | DEPLOY_STATE.md | ❌ 無 | 同上 |
| 3 | EC2 worker-2 | `i-09ea8faaf36422b4e`（us-west-2b，44.243.34.0） | DEPLOY_STATE.md | ❌ 無 | 同上 |
| 4 | EC2 worker-3 | `i-0e7dea754142475b3`（us-west-2c，34.221.146.47） | DEPLOY_STATE.md | ❌ 無 | 同上 |
| 5 | Security Group | `sg-0a0ded879f15b2787`（hwyuan-lab-sg；含 sgr-0397b48b11220551e:30081、sgr-0835ef03c8c6d3dc1:30090、sgr-0060604d81963d1b5:30082、6443/9345 限 140.245.120.154/32） | DEPLOY_STATE.md、APPLY_STATE.md、SITE-STATE.md | ⚠️ 部分：`modules/network/main.tf` 有 SG/NACL 設計（0.13），但根模組不引用，且無 `aws_security_group` 資源程式碼 | 實際 SG 為 CLI `create-security-group` + 屢次 `authorize-security-group-ingress` 堆疊；建議寫 `modules/security-group` 並以 `terraform import 'module.sg.this[0]' sg-0a0ded879f15b2787` 接管，規則一次收斂 |
| 6 | S3 bucket（artifacts） | `hwyuan-lab-artifacts-175827184138`<br>`arn:aws:s3:::hwyuan-lab-artifacts-175827184138`（versioning Enabled、SSE-S3 AES256、public block 全 true） | AWS_RESOURCES.md | ⚠️ 有模組但不同資源：`module "s3_logs"` 建的是 `hwyuan-lab-logs`（SSE-KMS + lifecycle）；artifacts bucket 無對應程式碼 | 命名與加密方式皆不一致（實際 AES256 vs 程式碼 aws:kms）；若要用 TF 接管需先改模組參數再 import，或承認兩桶並存 |
| 7 | ECR repo（backend） | `arn:aws:ecr:us-west-2:175827184138:repository/hwyuan-portal-backend`（scanOnPush=true；已推 latest/arm64、lab-amd64） | AWS_RESOURCES.md、IMAGES.md、APPLY_STATE.md | ⚠️ 命名不符：`module "ecr"` 只建單一 repo `hwyuan-portal`（`${name_prefix}-portal`），且預設 IMMUTABLE + KMS + lifecycle policy | 實際是 backend／frontend 兩 repo、MUTABLE、AES256；需把模組改成可 count/for_each 兩 repo 後 import，並核對 immutability（改 IMMUTABLE 會擋既有 tag 推送） |
| 8 | ECR repo（frontend） | `arn:aws:ecr:us-west-2:175827184138:repository/hwyuan-portal-frontend`（scanOnPush=true；lab-slim 為部署用） | 同上 | ⚠️ 同上（同一模組差距） | 同上 |
| 9 | SNS topic（platform alerts） | `arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts` | AWS_RESOURCES.md | ⚠️ 名稱不符：`module "sns_alerts"` 建的是裸名 `platform-alerts`（無 hwyuan- 前綴）；另有 `sns_abuse`（abuse-alerts）**實際不存在** | 直接 import 會名稱衝突；需把模組 name 改為 `hwyuan-platform-alerts`，並決定 abuse-alerts 是真建還是刪除程式碼 |
| 10 | Cognito user pool | `hwyuan-tenants`／`us-west-2_XAPWZNwj1`<br>`arn:aws:cognito-idp:us-west-2:175827184138:userpool/us-west-2_XAPWZNwj1` | AWS_RESOURCES.md | ⚠️ 名稱不符：`module "cognito_tenant"` 建 `hwyuan-tenant-users` | import 需 `terraform import ... us-west-2_XAPWZNwj1`；另實際 client 用 SRP auth flows，程式碼 client 是 OAuth code flow + callback_urls，兩者設定不同需擇一 |
| 11 | Cognito app client | `hwyuan-portal-client`／ClientId `43imsqu445q9202lagpnidgnu1`（無 secret；ALLOW_USER_SRP_AUTH + ALLOW_REFRESH_TOKEN_AUTH） | AWS_RESOURCES.md | ⚠️ 模組會建 `${name}-client`（即 `hwyuan-tenant-users-client`）且含 OAuth flows | 名稱與 auth 模式雙重差距；import：`terraform import module.cognito_tenant.aws_cognito_user_pool_client.this 43imsqu445q9202lagpnidgnu1`（先改模組參數） |
| 12 | RDS PostgreSQL | identifier `hwyuan-portal-db`，endpoint `hwyuan-portal-db.ceq66laflodq.us-west-2.rds.amazonaws.com:5432`（postgres 18.3、db.t3.micro、20GB gp2、private、master `portal`、密碼由 AWS 管理、backup 1 天、subnet group `hwyuan-lab-db`） | RDS-STATE.md | ⚠️ 多處不符：`module "rds"` identifier=`hwyuan-postgres`、engine 16、gp3、backup 7 天、master `dbadmin`、subnet group 名 `<identifier>-subnet-group` | 實際與程式碼在 identifier、版本、storage type、備份、帳號名、subnet group 名全部不同；建議先改模組對齊實際值（engine_version="18.3"、storage_type="gp2"、master_username="portal"、manage_master_user_password=true 已一致）再 import DB instance + subnet group |
| 13 | GuardDuty detector | `88d13dd62ff72675ee4a503777faf6d6`（Status ENABLED，8 個資料來源 Enable） | abuse-baseline.md §3.1 | ❌ 無（terraform 無 guardduty 資源） | 需新增 `resource "aws_guardduty_detector"`（enable=true）後 `terraform import aws_guardduty_detector.this 88d13dd62ff72675ee4a503777faf6d6` |
| 14 | EventBridge rule | `hwyuan-guardduty-to-sns`<br>`arn:aws:events:us-west-2:175827184138:rule/hwyuan-guardduty-to-sns`（ENABLED，target → platform-alerts SNS） | abuse-baseline.md §3.2 | ❌ 無 | 需新增 `aws_cloudwatch_event_rule` + `aws_cloudwatch_event_target` 後 import（rule 本體可用 rule name import） |
| 15 | EIP（Elastic IP） | ❌ **無 EIP**：4 台 EC2 的公網 IP（44.247.27.229 等）均为 Learner Lab 自動配發、instance 停止即釋放 | DEPLOY_STATE.md | ❌ 無（也不建議：Lab 不給 EIP 關聯控制） | 非差距，僅釐清：tls-san／SG 6443 白名單引用的公網 IP 不固定，重開 instance 會失效——這是目前 IaC 化的最大執行面風險 |
| 16 | VPC | `vpc-054b65e2735f9464e`（default VPC，含 4 個 default subnet） | DEPLOY_STATE.md、RDS-STATE.md | ⚠️ 僅参考：`modules/network` 建全新 VPC（10.70.0.0/16），根模組不引用 | 實際用 default VPC，程式碼的自建 VPC 不適用 Lab；正式環境才需要 |
| 17 | IAM（LabRole / LabInstanceProfile） | `LabInstanceProfile`（4 台 EC2 沿用；Learner Lab 預置） | DEPLOY_STATE.md | ❌ 刻意不含（根模組註明 Lab 不能建 IAM role） | 無差距——設計如此；正式環境需在具權限帳號重建 |
| 18 | S3 logs bucket（`hwyuan-lab-logs`） | ❌ 實際不存在（AWS_RESOURCES.md 只有 artifacts 一桶） | — | ⚠️ 僅程式碼有（module s3_logs） | Terraform-only 資源；apply 時才會建立，目前無實際對應 |

## 下一步建議（按優先序）

1. **初始化 Terraform state**：選定 backend（Lab 內可用 local state + 定期備份，或 S3 backend 指向 artifacts bucket）；目前無 state，任何 `terraform apply` 都會把已存在的同名資源視為新建而衝突。
2. **先改模組再 import**（順序不可顛倒，否則 plan 會顯示 destroy+create）：
   - `modules/ecr`：改為 for_each 建 `hwyuan-portal-backend`／`hwyuan-portal-frontend`，immutability 改 MUTABLE、encryption 改 AES256（或接受 KMS 並重建 repo）。
   - `modules/sns`：name 改 `hwyuan-platform-alerts`；決定 abuse-alerts 去留。
   - `modules/cognito`：name 改 `hwyuan-tenants`，client 改 SRP-only（去掉 OAuth flows/callback_urls）或接受重建 client。
   - `modules/rds`：對齊 identifier `hwyuan-portal-db`、engine 18.3、gp2、backup 1、master `portal`、subnet group `hwyuan-lab-db`。
3. **逐項 import**（範例）：
   - `terraform import module.sns_alerts.aws_sns_topic.this hwyuan-platform-alerts`
   - `terraform import module.cognito_tenant.aws_cognito_user_pool.this us-west-2_XAPWZNwj1`
   - `terraform import module.rds.aws_db_instance.this hwyuan-portal-db`
   - `terraform import aws_guardduty_detector.this 88d13dd62ff72675ee4a503777faf6d6`（需先在根模組新增該資源）
4. **補齊缺口模組**：新增 EC2（4 台，含 userdata）與 SG（含 30080/30081/30082/30090、6443/9345 白名單）模組，讓 RKE2 叢集也进 IaC；GuardDuty + EventBridge 一併入代碼。
5. **風險記錄**：公網 IP 非 EIP、SG 6443 白名單綁定本機 IP（140.245.120.154/32）、RDS 密碼在 Secrets Manager（`rds!db-...`，本文件與代碼皆不含密碼）——這三點在任何 IaC 重構時都要保留或重新聲明。

## 結論摘要

- 18 項資源中：**0 項已被 Terraform state 接管**（無 tfstate）；實際資源全部 CLI 建立。
- Terraform 程式碼已覆蓋 S3／ECR／SNS／Cognito／RDS 五類模組骨架，但**命名與多項參數與實際資源不符**，直接 import 會失敗或觸發替换。
- EC2×4、SG、GuardDuty、EventBridge **完全不在 Terraform 內**，是最大缺口。
- 無 EIP；公網 IP 為 Lab 自動配發，屬不可靠依賴，重構時需正視。