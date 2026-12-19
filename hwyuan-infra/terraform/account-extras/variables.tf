variable "region" {
  description = "主要 region（compute）"
  type        = string
}

variable "dr_region" {
  description = "AWS Backup 跨 Region 複製目的地"
  type        = string
  default     = "us-east-1"
}

variable "name_prefix" {
  type    = string
  default = "hwyuan"
}

variable "monthly_budget_usd" {
  type    = number
  default = 50
}

variable "budget_email" {
  description = "Budgets 超標通知信箱（空字串＝不建通知）"
  type        = string
  default     = ""
}

variable "waf_rate_limit" {
  description = "每 IP 每 5 分鐘請求上限"
  type        = number
  default     = 2000
}

variable "create_backup_role" {
  description = "新帳號 true（自建 Backup service role）；Learner Lab 設 false 並給 backup_role_arn=LabRole"
  type        = bool
  default     = true
}

variable "backup_role_arn" {
  type    = string
  default = ""
}

variable "backup_resource_arns" {
  description = "要備份的資源 ARN（例如 RDS 實例、EBS volume）；留空則只建 vault/plan"
  type        = list(string)
  default     = []
}

variable "enable_trail" {
  type    = bool
  default = true
}
