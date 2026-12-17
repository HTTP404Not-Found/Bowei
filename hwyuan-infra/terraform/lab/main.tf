# Learner Lab 根模組（0.11–0.19a 程式碼基線；不要求 apply）
#
# 注意：Learner Lab 限制（見 _aws-preflight.md）：
# - 不能建 IAM role（0.9、0.19 不适用，只能沿用 LabRole + LabInstanceProfile）→ 本根模組不含任何 IAM role。
# - CloudFront 被拒 → 不含 CloudFront。
# - 預設 VPC 已存在 → network 模組（modules/network）僅供正式環境參考，此處不引用。

provider "aws" {
  region = var.region
}

# ---------- 0.16 S3 buckets ----------
# Lab 現況：hwyuan-lab-artifacts-<account>（AES256、無 lifecycle、versioning Enabled）。
# artifacts bucket 名稱含帳號 ID，不寫死於程式碼；以 var.artifacts_bucket_name 帶入（見 WORKPKG-A.md）。
module "s3_artifacts" {
  source = "../modules/s3"
  count  = var.artifacts_bucket_name != null ? 1 : 0

  name                  = var.artifacts_bucket_name
  force_destroy         = true # Lab 用；正式環境應為 false
  sse_algorithm         = "AES256"
  enable_lifecycle_rule = false # Lab 既有 bucket 無 lifecycle 規則
}

# Terraform-only：日誌 bucket（Lab 目前不存在，apply 時才會建立）
module "s3_logs" {
  source = "../modules/s3"

  name          = "${local.effective_name_prefix}-lab-logs"
  force_destroy = true # Lab 用；正式環境應為 false
}

# 0.16 Terraform-only：etcd 快照 bucket。
# WORKPKG-JH（2026-12-16）已以 CLI 建立 hwyuan-etcd-snapshot（versioning／AES256／PAB 全鎖／
# lifecycle 30 天），WORKPKG-UA1 收編进 S3 backend state；sse_algorithm 必須對齊实測的
# AES256（模組預設 aws:kms 會產生 encryption drift，见 WORKPKG-JH §import 注意）。
module "s3_etcd_snapshot" {
  source = "../modules/s3"
  count  = var.enable_etcd_snapshot_bucket ? 1 : 0

  name                      = "${local.effective_name_prefix}-etcd-snapshot"
  purpose                   = "etcd-snapshot"
  force_destroy             = true # Lab 用；正式環境應為 false
  lifecycle_expiration_days = var.etcd_snapshot_retention_days
  sse_algorithm             = "AES256" # 對齊 CLI 建桶实測（JH）；避免 drift
}

# 0.16 Terraform-only：Loki 日誌 bucket。
# WORKPKG-JH（2026-12-16）已以 CLI 建立 hwyuan-loki（versioning／AES256／PAB 全鎖／
# lifecycle 90 天），WORKPKG-UA1 收編进 S3 backend state；sse_algorithm 對齊 AES256。
module "s3_loki" {
  source = "../modules/s3"
  count  = var.enable_loki_bucket ? 1 : 0

  name                      = "${local.effective_name_prefix}-loki"
  purpose                   = "loki"
  force_destroy             = true # Lab 用；正式環境應為 false
  lifecycle_expiration_days = var.loki_retention_days
  sse_algorithm             = "AES256" # 對齊 CLI 建桶实測（JH）；避免 drift
}

# 0.16 Terraform-only：VPC Flow Logs bucket（DoD 明列；Lab 目前不存在，以變數控制）。
# 正式環境的 network 模組（modules/network，Lab 根模組不引用——預設 VPC 已存在）
# 可以本 bucket 承接 aws_flow_log；Lab 預留供正式啟用 Flow Logs 時使用。
module "s3_flow_logs" {
  source = "../modules/s3"
  count  = var.enable_flow_logs_bucket ? 1 : 0

  name                      = "${local.effective_name_prefix}-flow-logs"
  purpose                   = "flow-logs"
  force_destroy             = true # Lab 用；正式環境應為 false
  lifecycle_expiration_days = var.flow_logs_retention_days
}

# 0.16 Terraform-only：IRSA OIDC discovery bucket（仅公開 openid-configuration 與 keys.json）。
# WORKPKG-JH（2026-12-16）已以 CLI 建立 hwyuan-irsa-oidc（versioning／AES256／PAB 全鎖、
# 無 lifecycle），WORKPKG-UA1 收編进 S3 backend state。
# 注意：IRSA 本身在 Lab 仍不可行（iam:CreateRole 被拒）；bucket 收編不affected。
# enable_public_oidc_discovery 在 Lab 設 false：实測桶無公開 policy、PAB 四項全鎖
# （JH §明細）；正式環境啟用 IRSA 時再設 true（會同時放开 PAB 的 policy 兩項）。
module "s3_irsa_oidc" {
  source = "../modules/s3"
  count  = var.enable_irsa_oidc_bucket ? 1 : 0

  name          = "${local.effective_name_prefix}-irsa-oidc"
  purpose       = "irsa-oidc"
  force_destroy = true
  region        = var.region
  sse_algorithm = "AES256" # 對齊 CLI 建桶实測（JH）；避免 drift

  # OIDC discovery 文件必须长期存在：不套用过期 lifecycle（避免 discovery 文件被清掉）
  enable_lifecycle_rule        = false
  enable_public_oidc_discovery = false # Lab 实測桶無公開 policy（JH）；正式啟用 IRSA 时再設 true
}

# ---------- 0.15 ECR pull-through cache rules（可選關閉；預設 enable=false） ----------
# 8 條上游：Docker Hub、GHCR、Quay、ECR Public、registry.k8s.io、GitLab、Chainguard 為固定清單；
# Azure CR 需自定义 host（var.azure_cr_registry_host），设定后自动加入第 8 條。
# 需要凭証的上游（Docker Hub／GHCR／GitLab 等）应在 Secrets Manager 建 secret 后，
# 以 credential_arn 带入（secret 名称须符合 ecr-pullthroughcache/ 前缀；本程式碼永不写入 secret 内容）。
locals {
  ecr_fixed_pull_through_rules = [
    { prefix = "dockerhub", upstream_registry_url = "registry-1.docker.io" },
    { prefix = "ghcr", upstream_registry_url = "ghcr.io" },
    { prefix = "quay", upstream_registry_url = "quay.io" },
    { prefix = "ecr-public", upstream_registry_url = "public.ecr.aws" },
    { prefix = "k8s", upstream_registry_url = "registry.k8s.io" },
    { prefix = "gitlab", upstream_registry_url = "registry.gitlab.com" },
    { prefix = "chainguard", upstream_registry_url = "cgr.dev" },
  ]

  ecr_pull_through_rules = var.azure_cr_registry_host != null ? concat(
    local.ecr_fixed_pull_through_rules,
    [{ prefix = "azurecr", upstream_registry_url = "${var.azure_cr_registry_host}.azurecr.io" }]
  ) : local.ecr_fixed_pull_through_rules
}

module "ecr_pull_through" {
  source = "../modules/ecr"
  count  = var.enable_ecr_pull_through ? 1 : 0

  name = null # 不建 repository，只建 pull-through rules／creation template

  pull_through_rules         = local.ecr_pull_through_rules
  enable_creation_template   = var.enable_ecr_creation_template
  creation_template_prefixes = var.ecr_creation_template_prefixes
}

# ---------- 0.15 ECR（Lab 現況：backend／frontend 兩 repo，MUTABLE、AES256、scanOnPush） ----------
module "ecr_backend" {
  source = "../modules/ecr"

  name         = "${local.effective_name_prefix}-portal-backend"
  scan_on_push = true
}

module "ecr_frontend" {
  source = "../modules/ecr"

  name         = "${local.effective_name_prefix}-portal-frontend"
  scan_on_push = true
}

# ---------- 0.19a SNS 告警主題 ----------
# Lab 現況：hwyuan-platform-alerts 與 hwyuan-abuse-alerts 兩顆 topic 均已存在
# （abuse-alerts 由 WORKPKG-EM 以 CLI 建立）；enable_abuse_alerts 預設 true
# 對齊現況（WORKPKG-FX）。首次 apply 前需先 import module.sns_abuse[0]，
# 否則會撞 AlreadyExists。
module "sns_alerts" {
  source = "../modules/sns"

  name                = "${local.effective_name_prefix}-platform-alerts"
  email_subscriptions = var.sns_alert_emails
}

module "sns_abuse" {
  source = "../modules/sns"
  count  = var.enable_abuse_alerts ? 1 : 0

  name                = "${local.effective_name_prefix}-abuse-alerts"
  email_subscriptions = var.sns_alert_emails
}

# ---------- 0.18 Cognito 租戶帳號池 ----------
# Lab 現況：池名 hwyuan-tenants；client 名 hwyuan-portal-client、無 secret、純 SRP auth flow（無 OAuth）。
module "cognito_tenant" {
  source = "../modules/cognito"

  name        = "${local.effective_name_prefix}-tenants"
  client_name = "${local.effective_name_prefix}-portal-client"
  # enable_oauth 預設 false：與 Lab 現況 client（僅 SRP + refresh token）一致
}

# ---------- 0.18 Cognito 營運者帳號池（DoD：不開放自行註冊、強制 MFA、client secret＋授權碼流程） ----------
# Lab 現況：池 hwyuan-operators 由 WORKPKG-BV 以 CLI 建立（MfaConfiguration=ON、
# DeletionProtection=ACTIVE、ops-admin 群組）。enable_operator_pool 預設 false；
# 啟用前需先 import module.cognito_operators[0] 並核对 MFA／密碼政策／client 屬性
# （见 WORKPKG-NW.md §缺口）。callback 為 admin.hwyuan.uk 的 ALB 路徑（1.6a），
# ALB 建立後填入 var.operator_pool_callback_urls。
module "cognito_operators" {
  source = "../modules/cognito"
  count  = var.enable_operator_pool ? 1 : 0

  name                   = "${local.effective_name_prefix}-operators"
  client_name            = "${local.effective_name_prefix}-admin-client"
  enable_mfa             = true # DoD：強制 MFA
  admin_create_user_only = true # DoD：不開放自行註冊
  generate_secret        = true # DoD：App client 產生 client secret
  enable_oauth           = true # DoD：授權碼（code）流程
  callback_urls          = var.operator_pool_callback_urls
}

# ---------- 0.17 RDS PostgreSQL ----------
# Lab 現況：identifier hwyuan-portal-db、postgres 18.3、db.t3.micro、20GB gp2、
# master portal、密碼 AWS 管理（Secrets Manager）、backup 1 天、subnet group hwyuan-lab-db、單 AZ。
module "rds" {
  source = "../modules/rds"

  identifier             = "${local.effective_name_prefix}-portal-db"
  subnet_ids             = var.subnet_ids
  db_subnet_group_name   = "${local.effective_name_prefix}-lab-db"
  instance_class         = var.db_instance_class
  master_password        = var.db_master_password
  vpc_security_group_ids = var.db_security_group_ids
  multi_az               = false # 計畫要求 Multi-AZ（0.17），Lab 預設單 AZ 省成本（與 Lab 現況一致）
}

# ---------- 1.25 專屬節點 Launch Templates（x86 / GPU / Graviton） ----------
module "dedicated_nodes" {
  source = "../modules/dedicated-node"

  name_prefix        = local.effective_name_prefix
  subnet_ids         = var.subnet_ids
  security_group_ids = var.dedicated_node_sg_ids
  # AMI 與 instance type 用模組預設；正式環境再依池別覆蓋

  # 1.25 DoD：使用內建 userdata 模板（不含 token；GPU 池裝 NVIDIA 驅動）
  use_userdata_template = true
  node_taints           = ["node-restriction.kubernetes.io/pool=dedicated:NoSchedule"]
}