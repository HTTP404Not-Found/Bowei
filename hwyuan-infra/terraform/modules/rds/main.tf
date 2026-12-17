# 0.17 RDS PostgreSQL（private subnet group）
#
# 計畫要求：Multi-AZ、密碼存 Secrets Manager。
# 此處：multi_az 以變數控制（Lab 預設 false）；master 密碼以 sensitive variable 傳入，
# 正式環境應改 manage_master_user_password = true（交由 Secrets Manager 管理）。
# Learner Lab 可建的 instance class 未實測（preflight 標註），預設 db.t3.micro。

variable "identifier" {
  description = "DB instance identifier"
  type        = string
}

variable "subnet_ids" {
  description = "private subnet ID 清單（DB subnet group）"
  type        = list(string)
}

variable "instance_class" {
  description = "DB instance class"
  type        = string
  default     = "db.t3.micro"
}

variable "engine_version" {
  description = "PostgreSQL 版本（Lab 現況 18.3；正式環境可選 LTS 版本）"
  type        = string
  default     = "18.3"
}

variable "storage_type" {
  description = "儲存類型（Lab 現況 gp2；正式環境建議 gp3）"
  type        = string
  default     = "gp2"

  validation {
    condition     = contains(["gp2", "gp3"], var.storage_type)
    error_message = "storage_type 必須為 gp2 或 gp3。"
  }
}

variable "allocated_storage" {
  description = "gp3 儲存空間（GB）"
  type        = number
  default     = 20
}

variable "multi_az" {
  description = "是否 Multi-AZ（計畫 0.17 要求 true；Lab 省成本可為 false）"
  type        = bool
  default     = false
}

variable "master_password" {
  description = "master 密碼（敏感）；正式環境建議改用 manage_master_user_password"
  type        = string
  sensitive   = true
  default     = null
}

variable "master_username" {
  description = "master 帳號名稱（Lab 現況 portal）"
  type        = string
  default     = "portal"
}

variable "db_subnet_group_name" {
  description = "DB subnet group 名稱（Lab 現況 hwyuan-lab-db；預設為 identifier-subnet-group）"
  type        = string
  default     = null
}

variable "backup_retention_period" {
  description = "自動備份保留天數（Lab 現況 1 天；計畫正式環境要求較長）"
  type        = number
  default     = 1
}

variable "manage_master_user_password" {
  description = "是否由 Secrets Manager 管理 master 密碼（0.17 要求）"
  type        = bool
  default     = true
}

variable "backup_window" {
  description = "自動備份視窗（UTC，例 \"03:00-04:00\"）；null＝AWS 自動選擇"
  type        = string
  default     = null
}

variable "maintenance_window" {
  description = "維護視窗（UTC，例 \"sun:04:00-sun:05:00\"）；null＝AWS 自動選擇"
  type        = string
  default     = null
}

variable "deletion_protection" {
  description = "刪除保護（正式環境應為 true；Lab 預設 false）"
  type        = bool
  default     = false
}

variable "final_snapshot_identifier" {
  description = "銷毀前最終快照名稱；null＝skip_final_snapshot（Lab 用），正式環境應給定"
  type        = string
  default     = null
}

resource "aws_db_subnet_group" "this" {
  name       = coalesce(var.db_subnet_group_name, "${var.identifier}-subnet-group")
  subnet_ids = var.subnet_ids

  tags = {
    Project = "hwyuan"
  }
}

resource "aws_db_instance" "this" {
  identifier     = var.identifier
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = var.instance_class

  allocated_storage     = var.allocated_storage
  max_allocated_storage = var.allocated_storage * 2
  storage_type          = var.storage_type
  storage_encrypted     = true

  db_name  = "hwyuan"
  username = var.master_username
  password = var.manage_master_user_password ? null : var.master_password

  manage_master_user_password = var.manage_master_user_password

  db_subnet_group_name    = aws_db_subnet_group.this.name
  multi_az                = var.multi_az
  publicly_accessible     = false
  backup_retention_period = var.backup_retention_period
  backup_window           = var.backup_window
  maintenance_window      = var.maintenance_window

  skip_final_snapshot       = var.final_snapshot_identifier == null
  final_snapshot_identifier = var.final_snapshot_identifier

  deletion_protection = var.deletion_protection

  vpc_security_group_ids = var.vpc_security_group_ids

  tags = {
    Project = "hwyuan"
  }
}

variable "vpc_security_group_ids" {
  description = "允許連線的 security group ID 清單（不可放寬到 0.0.0.0/0）"
  type        = list(string)
  default     = []
}

output "endpoint" {
  value = aws_db_instance.this.endpoint
}

output "db_instance_id" {
  value = aws_db_instance.this.id
}