variable "region" {
  description = "AWS region（Learner Lab 為 us-west-2）"
  type        = string
  default     = "us-west-2"
}

variable "name_prefix" {
  description = <<-EOT
    資源命名基底前綴。環境前綴由 var.env 疊加（見 env.tf 的 locals）：
    env="lab" 時 effective prefix＝本值（向後相容，Lab 現況資源名稱不變）；
    env="staging"/"prod" 時 effective prefix＝$${var.name_prefix}-$${var.env}
    （例：hwyuan-staging）。切環境時只改 env，不要同時改 name_prefix，
    避免疊出雙環境後綴（hwyuan-staging-staging）。
  EOT
  type        = string
  default     = "hwyuan"
}

# ---------- 2.12 環境變數化（WORKPKG-MI；staging-env.md §2–§4） ----------

variable "env" {
  description = <<-EOT
    環境識別（2.12 DoD「同一套 Terraform 以變數產生 staging」）。
    lab＝Learner Lab 現況（預設，資源名稱與既有 CLI 建立資源一致）；
    staging／prod＝以 $${var.name_prefix}-$${var.env} 命名前綴產生該環境資源
    （命名前綴 locals 層見 env.tf）。state 隔離（S3 backend key 區分）見 TFSTATE.md，
    apply 級動作待正式帳號（IG-3）。
  EOT
  type        = string
  default     = "lab"

  validation {
    condition     = contains(["lab", "staging", "prod"], var.env)
    error_message = "env 必須為 lab、staging 或 prod（2.12 環境變數化，WORKPKG-MI）。"
  }
}

variable "subnet_ids" {
  description = "RDS private subnet group 使用的 subnet ID 清單（Learner Lab 可先填 default VPC 的 subnet）"
  type        = list(string)
  default     = []
}

variable "db_security_group_ids" {
  description = "RDS 允許連線的 security group ID（Lab 現況為 hwyuan-lab-sg；apply/import 時填入）"
  type        = list(string)
  default     = []
}

variable "artifacts_bucket_name" {
  description = "Lab artifacts bucket 名稱（含帳號 ID 後綴，不寫死於程式碼；設定後才会建立/导入 module.s3_artifacts）"
  type        = string
  default     = null
}

variable "enable_abuse_alerts" {
  description = <<-EOT
    是否建立 abuse-alerts SNS topic。Lab 已於 WORKPKG-EM 以 CLI 建立
    hwyuan-abuse-alerts，WORKPKG-FX 將預設改為 true 對齊現況；apply 前需先
    terraform import 既有 topic，避免 AlreadyExists。
  EOT
  type        = bool
  default     = true
}

variable "db_instance_class" {
  description = "RDS instance class（Learner Lab 預設 db.t3.micro；可用等級受 lab policy 限制，未實測）"
  type        = string
  default     = "db.t3.micro"
}

variable "dedicated_node_sg_ids" {
  description = "專屬節點安全群組 ID 清單（1.25 launch template 使用；egress 限 443/53）"
  type        = list(string)
  default     = []
}

variable "db_master_password" {
  description = "RDS master 密碼（敏感；正式環境應改用 Secrets Manager / manage_master_user_password，勿寫入程式碼）"
  type        = string
  sensitive   = true
  default     = null
}

# ---------- 0.16 S3 buckets（etcd-snapshot／loki／irsa；以變數控制） ----------

variable "enable_etcd_snapshot_bucket" {
  description = "是否建立 etcd 快照 bucket（0.16；Lab 目前不存在，apply 時才会建立）"
  type        = bool
  default     = true
}

variable "etcd_snapshot_retention_days" {
  description = "etcd 快照保留天數（生命週期过期）"
  type        = number
  default     = 30
}

variable "enable_loki_bucket" {
  description = "是否建立 Loki 日誌 bucket（0.16）"
  type        = bool
  default     = true
}

variable "loki_retention_days" {
  description = "Loki 日誌保留天數（生命週期过期）"
  type        = number
  default     = 90
}

variable "enable_flow_logs_bucket" {
  description = "是否建立 VPC Flow Logs bucket（0.16 DoD 要求；Lab 目前不存在，apply 時才会建立）"
  type        = bool
  default     = true
}

variable "flow_logs_retention_days" {
  description = "Flow Logs 保留天數（生命週期过期）"
  type        = number
  default     = 30
}

variable "enable_irsa_oidc_bucket" {
  description = <<-EOT
    是否建立 IRSA OIDC discovery bucket（0.16；仅公開 /.well-known/openid-configuration
    與 keys.json）。WORKPKG-JH（2026-12-16）已以 CLI 建立 hwyuan-irsa-oidc 並由
    WORKPKG-UA1 收編进 state，故預設 true（bucket 存在；IRSA 本身在 Lab 仍不可行，
    iam:CreateRole 被拒）。正式環境啟用 IRSA 時另設 enable_public_oidc_discovery=true。
  EOT
  type        = bool
  default     = true
}

# ---------- 0.15 ECR pull-through cache（可選關閉） ----------

variable "enable_ecr_pull_through" {
  description = "是否建立 ECR pull-through cache rules（0.15；預設 false＝可選關閉）"
  type        = bool
  default     = false
}

variable "azure_cr_registry_host" {
  description = "Azure Container Registry 自定义 host（不含 .azurecr.io 後綴）；設定后自動加入第 8 條 pull-through rule"
  type        = string
  default     = null
}

variable "enable_ecr_creation_template" {
  description = "是否建立 repository creation template（0.15；供 pull-through 自动建立的 repo 套用 lifecycle／加密）"
  type        = bool
  default     = false
}

variable "ecr_creation_template_prefixes" {
  description = "creation template 要比對的 repository prefix 清單（0.15 DoD：platform、charts、platform-helpers、rke2-system、mirror-public、tenants）"
  type        = list(string)
  default     = ["platform", "charts", "platform-helpers", "rke2-system", "mirror-public", "tenants"]
}

variable "sns_alert_emails" {
  description = "0.19a：訂閱两颗 SNS topic 的 Email 清單（空清單＝不建訂閱；訂閱後需完成 Email 確認）"
  type        = list(string)
  default     = []
}

variable "enable_operator_pool" {
  description = "0.18：是否以 Terraform 建立營運者帳號池（Lab 現況 hwyuan-operators 由 WORKPKG-BV 以 CLI 建立；啟用前需先 import 並核对屬性）"
  type        = bool
  default     = false
}

variable "operator_pool_callback_urls" {
  description = "0.18：營運者池 App client 的 OAuth callback（1.6a：admin.hwyuan.uk 的 ALB 路徑；ALB 建立後填入）"
  type        = list(string)
  default     = []
}