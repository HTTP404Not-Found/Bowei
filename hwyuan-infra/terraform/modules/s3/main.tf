# 0.16 S3 bucket：日誌／備份（版本控制、加密、封鎖公開存取、生命週期）

variable "name" {
  description = "Bucket 名稱（需全域唯一）"
  type        = string
}

variable "force_destroy" {
  description = "是否允許 destroy 時清空 bucket（僅 Lab 用）"
  type        = bool
  default     = false
}

variable "lifecycle_expiration_days" {
  description = "物件過期天數"
  type        = number
  default     = 365
}

variable "noncurrent_version_expiration_days" {
  description = "非目前版本過期天數"
  type        = number
  default     = 90
}

variable "sse_algorithm" {
  description = "SSE 演算法：AES256（SSE-S3，Lab 現況）或 aws:kms（正式環境建議）"
  type        = string
  default     = "aws:kms"

  validation {
    condition     = contains(["AES256", "aws:kms"], var.sse_algorithm)
    error_message = "sse_algorithm 必須為 AES256 或 aws:kms。"
  }
}

variable "enable_lifecycle_rule" {
  description = "是否建立生命週期規則（Lab 既有 artifacts bucket 無 lifecycle，import 時設 false 避免 drift）"
  type        = bool
  default     = true
}

variable "purpose" {
  description = "Bucket 用途標註（artifacts／logs／etcd-snapshot／loki／irsa-oidc／flow-logs），僅用於 tags 與文件對照"
  type        = string
  default     = "general"
}

variable "enable_public_oidc_discovery" {
  description = <<-EOT
    IRSA OIDC discovery（0.16）：設 true 時建立 bucket policy，仅公開
    /.well-known/openid-configuration 與 keys.json 兩個物件的 s3:GetObject，
    並放寬 public access block 的 block_public_policy／restrict_public_buckets。
    僅供 irsa bucket 使用；其他 bucket 保持全鎖。
  EOT
  type        = bool
  default     = false
}

variable "oidc_well_known_prefix" {
  description = "OIDC discovery 物件的 key 前綴（bucket 內路徑）"
  type        = string
  default     = ".well-known"
}

resource "aws_s3_bucket_policy" "oidc_discovery" {
  count = var.enable_public_oidc_discovery ? 1 : 0

  bucket = aws_s3_bucket.this.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowPublicOIDCDiscovery"
        Effect    = "Allow"
        Principal = "*"
        Action    = "s3:GetObject"
        Resource = [
          "${aws_s3_bucket.this.arn}/${var.oidc_well_known_prefix}/openid-configuration",
          "${aws_s3_bucket.this.arn}/keys.json",
        ]
      }
    ]
  })
}

resource "aws_s3_bucket" "this" {
  bucket        = var.name
  force_destroy = var.force_destroy

  tags = {
    Project = "hwyuan"
    Purpose = var.purpose
  }
}

resource "aws_s3_bucket_versioning" "this" {
  bucket = aws_s3_bucket.this.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  bucket = aws_s3_bucket.this.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = var.sse_algorithm
    }
    bucket_key_enabled = var.sse_algorithm == "aws:kms"
  }
}

resource "aws_s3_bucket_public_access_block" "this" {
  bucket = aws_s3_bucket.this.id

  block_public_acls  = true
  ignore_public_acls = true

  # IRSA OIDC discovery bucket 需允許公開 policy（仅两个 discovery 物件）；其他保持全鎖
  block_public_policy     = var.enable_public_oidc_discovery ? false : true
  restrict_public_buckets = var.enable_public_oidc_discovery ? false : true
}

resource "aws_s3_bucket_lifecycle_configuration" "this" {
  count  = var.enable_lifecycle_rule ? 1 : 0
  bucket = aws_s3_bucket.this.id

  rule {
    id     = "expire-old-objects"
    status = "Enabled"

    filter {}

    expiration {
      days = var.lifecycle_expiration_days
    }

    noncurrent_version_expiration {
      noncurrent_days = var.noncurrent_version_expiration_days
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

output "bucket" {
  value = aws_s3_bucket.this.bucket
}

output "bucket_arn" {
  value = aws_s3_bucket.this.arn
}

variable "region" {
  description = "AWS region（供 IRSA OIDC issuer URL 输出；预设 Lab region）"
  type        = string
  default     = "us-west-2"
}

output "oidc_issuer_url" {
  description = "IRSA OIDC discovery issuer URL（enable_public_oidc_discovery=true 時才有值）"
  # 不用 data.aws_region：provider 5.100 的 name/id 已标记 deprecated 而 region 属性尚未存在，
  # 改以 var.region 带入（呼叫端可覆盖）
  value = var.enable_public_oidc_discovery ? "https://s3.${var.region}.amazonaws.com/${var.name}/${var.oidc_well_known_prefix}/openid-configuration" : null
}