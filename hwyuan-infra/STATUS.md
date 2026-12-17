# STATUS — 計畫 0.11–0.19a Terraform 實作狀態

日期：2026-12-16。範圍：`/home/ubuntu/hwyuan/hwyuan-infra/terraform/`（僅程式碼，未 apply）。
依据：`docs/tasks.md`（hwyuan-cloud-plan-v0.11）與 `_aws-preflight.md`。
**2026-12-16 工作包 A 修訂**：程式碼預設值／命名已對齊 Lab 現況資源（ECR 兩 repo MUTABLE＋AES256、SNS `hwyuan-platform-alerts`、Cognito `hwyuan-tenants`＋`hwyuan-portal-client` 純 SRP、RDS `hwyuan-portal-db` 18.3/gp2/backup 1/`hwyuan-lab-db`、S3 artifacts 可選 module、EventBridge rule `hwyuan-guardduty-to-sns`）。全部目錄 `init -backend=false`＋`validate` 通過（exit 0）。對照表與 import 指令範例（未執行）見 `docs/WORKPKG-A.md`。

## 逐條狀態

| 項目 | 狀態 | 說明 |
|---|---|---|
| 0.8 state bootstrap | ⚠️ 部分 | `lab/versions.tf` 預留 S3 backend＋lockfile 註解；未初始化任何 state（無 tfstate），import 前必須先選定 backend。 |
| 0.11 VPC 模組 | ✅ 程式碼已寫 | `modules/network/`：3 AZ 公有／私有／專屬節点子網、NAT×3、EIP、IGW、路由、VPC Flow Logs 到 S3。子網 `map_public_ip_on_launch=false`。「destroy 後可完整重建」未實測（不 apply）。Lab 實際用 default VPC，此模組為正式環境參考。 |
| 0.12 VPC endpoints | ✅ 程式碼已寫 | 同模組：S3 gateway endpoint；ECR api/dkr、STS、SSM、Secrets Manager、EC2、GuardDuty（另加 ssmmessages、logs）interface endpoints，`enable_vpc_endpoints` 變數可關閉（費用待估）。 |
| 0.13 安全群組與 NACL | ⚠️ 部分 | 节点 SG（无網際網路入站、不开 22、ICMP type 3 code 4 放行）、專屬節點獨立 SG（egress 限 443/53，不含 10250 與 RDS）、NLB SG（9345/6443，建立時掛上）、專屬子網獨立 NACL 皆已寫。Lab 實際 SG `sg-0a0ded879f15b2787` 為 CLI 建立、未 IaC 化（無對應模組）；依〈介面定義 8〉的完整規則細目未逐條對應。 |
| 0.14 DNS：Cloudflare 委派 Route 53 | ✅ 已做（WORKPKG-BB，DW 2026-12-16 回填） | ~~❌ 未做~~ → BB 包已交付並實測：Route 53 三 zone（apps／tcp／node．hwyuan.uk）已建；Cloudflare `hwyuan.uk` zone 內新增 NS 委派；`dig NS apps/tcp/node.hwyuan.uk @1.1.1.1` 全 NOERROR；DNSSEC「父簽名、子不簽」為合法委派。ACM DNS 驗證 CNAME 已寫入 apps zone（change INSYNC）。`terraform/dns/` 模組 6 檔在位。 |
| 0.14a ACM 憑證 | ✅ 已做（WORKPKG-BB，DW 2026-12-16 回填） | ~~❌ 未做~~ → ACM us-east-1 兩張憑證均 **ISSUED**（2026-12-16→2027-07-02，RSA-2048，DNS 驗證）：apps 憑證（apps.hwyuan.uk＋`*.apps.hwyuan.uk`）、console 憑證（console.hwyuan.uk＋admin.hwyuan.uk）。ARN 見 `docs/WORKPKG-BB.md`（非秘密識別符）。 |
| 0.15 ECR | ⚠️ 部分 | `modules/ecr/`：repo（scan on push、lifecycle policy）＋可選 pull-through cache rule。**工作包 A 已對齊 Lab**：根模組拆 `ecr_backend`／`ecr_frontend` 兩 instance（`hwyuan-portal-backend`／`hwyuan-portal-frontend`），mutability 預設改 MUTABLE、encryption 新增變數預設 AES256（Lab 現況；正式環境可改 IMMUTABLE＋KMS）。计划的 8 條 pull-through rules 與 repository creation template 未完整實作。 |
| 0.16 S3 buckets | ✅ Lab 三桶已補建（WORKPKG-JH，2026-12-16 回填） | `modules/s3/`：版本控制、加密（新增 `sse_algorithm` 變數）、封鎖公開存取、lifecycle（新增 `enable_lifecycle_rule` 開關）。根模組建 `hwyuan-lab-logs`（Terraform-only，Lab 尚無此 bucket）；**工作包 A 新增 `s3_artifacts` 可選 module**（`var.artifacts_bucket_name` 不為 null 時建立，AES256、無 lifecycle，對齊 Lab 既有 `hwyuan-lab-artifacts-<account>` bucket；bucket 名含帳號 ID 故不寫死）。~~etcd 快照／Loki／IRSA 等 bucket 未逐一建~~ → **JH 包已以 `aws s3api` 補建** `hwyuan-etcd-snapshot`（lifecycle 30 天）／`hwyuan-loki`（90 天）／`hwyuan-irsa-oidc`（無 lifecycle），皆 versioning Enabled＋AES256＋PAB 全鎖，物件 round-trip 實測通過；CLI 建立、未收編 Terraform state（import 建議與差異說明見 `docs/WORKPKG-JH.md`）。`hwyuan-lab-logs` 仍未建。 |
| 0.17 RDS PostgreSQL | ✅ 程式碼已寫（已對齊 Lab） | `modules/rds/`。**工作包 A 已對齊 Lab 現況**：根模組 identifier `hwyuan-portal-db`、subnet group `hwyuan-lab-db`、engine 預設 18.3、storage_type 變數預設 gp2、master `portal`、backup 1 天、`manage_master_user_password=true`、單 AZ、新增傳入 `db_security_group_ids`。Lab 實際 instance 已存在（`lab/RDS-STATE.md`，available）但無 state 接管；import 範例見 `docs/WORKPKG-A.md`。db.t3.micro 已實測可用。正式環境应改 gp3＋較長 backup＋multi_az。 |
| 0.18 Cognito | ⚠️ 部分（已對齊 Lab） | `modules/cognito/`。**工作包 A 已對齊 Lab**：根模組池名 `hwyuan-tenants`、client `hwyuan-portal-client`、新增 `enable_oauth`（預設 false，與 Lab 純 SRP client 一致）。Google 聯合登入【待確認】未做；營運者帳號池（強制 MFA＋client secret）未做——可重複使用本模組但參數未實作。 |
| 0.19 IAM 節點角色 | ❌ 未做（Learner Lab 禁止） | `iam:CreateRole` = implicitDeny（preflight 實測）。只能沿用 LabRole＋LabInstanceProfile，無 per-node 最小權限。程式碼層面不寫（寫了也 apply 不了）。0.9 GitHub OIDC 同因，標「正式環境任務」。 |
| 0.19a SNS 告警主題 | ✅ 程式碼已寫（已對齊 Lab） | `modules/sns/`。**工作包 A 已對齊 Lab**：根模組建 `hwyuan-platform-alerts`（Lab 現況唯一 topic）；`abuse-alerts` 改为 `var.enable_abuse_alerts`（預設 false，Lab 無此 topic）。email subscription 以變數支援（未含測試訊息送達驗證——那需要實際 apply）。 |
| 1.48 GuardDuty＋EventBridge | ✅ 程式碼已寫（可選） | `modules/guardduty/`＋`modules/eventbridge/`，根模組 `var.enable_guardduty`（預設 false）。**工作包 A 已對齊**：rule 名改 `hwyuan-guardduty-to-sns`（Lab 現況）。Lab 實際 detector `88d13dd6...` 已 ENABLED 但無 state；import 範例見 `docs/WORKPKG-A.md`。 |

## Learner Lab 不能做的項目（引自 _aws-preflight.md 實測）

- **IAM role / user**：`iam:CreateRole`、`iam:CreateUser` simulate = implicitDeny → 0.9、0.19、IRSA 全部不可行。
- **CloudFront**：`cloudfront:ListDistributions` AccessDenied → 整個服務不可用。
- **xlarge 以上機型**：Pvoclabs2 explicit deny（與本任務無直接關係，記錄供後續）。
- Route 53 建 hosted zone：simulate allowed 但無法實測（不確定）。

## 檔案結構

```
terraform/
├── lab/                  # 根模組（Learner Lab 用；不含 IAM、不引用 network 模組）
│   ├── versions.tf       # provider aws ~> 5.0；S3 backend 註解保留（0.8）
│   ├── variables.tf      # region、name_prefix、subnet_ids、db_instance_class、db_master_password
│   ├── main.tf           # 引用 s3/ecr/sns/cognito/rds 模組
│   └── outputs.tf
└── modules/
    ├── network/          # 0.11–0.13（正式環境參考）
    ├── ecr/              # 0.15
    ├── s3/               # 0.16
    ├── sns/              # 0.19a
    ├── cognito/          # 0.18
    └── rds/              # 0.17
```

驗證輸出見 `VERIFY.md`。任何檔案皆無真實帳號 ID 或金鑰（帳號 ID 未寫入；密碼以 sensitive variable 传入，無預設值）。