# 0.15 ECR repository＋pull-through cache rules＋repository creation template
#
# 設計原則（對齊 Lab 現況，程式碼保留擴充點）：
# - Repository：Lab 現況兩 repo 皆 MUTABLE、AES256、scanOnPush=true；預設值即對齊 Lab。
# - Pull-through cache rules（0.15）：var.pull_through_rules 清單、for_each 以 prefix 為鍵；
#   預設空清單＝不建立（可選關閉）。上游憑證存於 Secrets Manager，此處只收 ARN、
#   永不寫入 secret 內容；secret 名稱須符合 ecr-pullthroughcache/ 前綴 pattern。
# - Repository creation template：可選（var.enable_creation_template），供 pull-through
#   cache 自動建立的 repo 統一 lifecycle／encryption／tag mutability。
#   注意：creation template 不支援 scan-on-push 設定，掃描须在 repo 本體設定；
#   且 template 若使用 resource_tags 或 KMS 加密需搭配 custom_role_arn（Lab 不能建 role），
#   故本模組的 template 不設 resource_tags。

variable "name" {
  description = "Repository 名稱；null 表示不建 repository，只建 pull-through rules／creation template"
  type        = string
  default     = null
}

variable "scan_on_push" {
  description = "推送時掃描映像"
  type        = bool
  default     = true
}

variable "image_tag_mutability" {
  description = "IMMUTABLE 或 MUTABLE。Lab 現況兩 repo 皆為 MUTABLE（scanOnPush=true、AES256）；正式環境建議 IMMUTABLE"
  type        = string
  default     = "MUTABLE"

  validation {
    condition     = contains(["IMMUTABLE", "MUTABLE"], var.image_tag_mutability)
    error_message = "image_tag_mutability 必須為 IMMUTABLE 或 MUTABLE。"
  }
}

variable "encryption_type" {
  description = "AES256（SSE-S3，Lab 現況）或 KMS（正式環境建議）"
  type        = string
  default     = "AES256"

  validation {
    condition     = contains(["AES256", "KMS"], var.encryption_type)
    error_message = "encryption_type 必須為 AES256 或 KMS。"
  }
}

# ---------- 0.15 pull-through cache rules ----------

variable "pull_through_rules" {
  description = <<-EOT
    pull-through cache rules（0.15）。每筆：
    - prefix：ECR repository prefix（小寫、2–30 字元、允許 . _ - 與 /）
    - upstream_registry_url：上游 registry URL（例：registry-1.docker.io、ghcr.io、quay.io、
      public.ecr.aws、registry.k8s.io、registry.gitlab.com、cgr.dev、<custom>.azurecr.io）
    - credential_arn（選填）：上游憑證的 Secrets Manager secret ARN（只寫 ARN，不寫憑證內容）；
      secret 名稱須符合 ecr-pullthroughcache/ 前綴。公開上游（ECR Public、Quay、registry.k8s.io）可免。
    - upstream_repository_prefix（選填）：上游端 repository 路徑前綴。
    預設空清單＝不建立任何 rule（可選關閉）。
  EOT
  type = list(object({
    prefix                     = string
    upstream_registry_url      = string
    credential_arn             = optional(string)
    upstream_repository_prefix = optional(string)
  }))
  default = []

  validation {
    condition = alltrue([
      for r in var.pull_through_rules :
      can(regex("^([a-z0-9]+((\\.|_|__|-+)[a-z0-9]+)*(\\/[a-z0-9]+((\\.|_|__|-+)[a-z0-9]+)*)*\\/?|ROOT)$", r.prefix)) &&
      length(r.prefix) >= 2 && length(r.prefix) <= 30
    ])
    error_message = "pull_through_rules.prefix 須為小寫英數字（可含 . _ - /），長度 2–30，或為 ROOT。"
  }
}

resource "aws_ecr_pull_through_cache_rule" "this" {
  for_each = { for r in var.pull_through_rules : r.prefix => r }

  ecr_repository_prefix      = each.value.prefix
  upstream_registry_url      = each.value.upstream_registry_url
  credential_arn             = each.value.credential_arn
  upstream_repository_prefix = each.value.upstream_repository_prefix
}

# ---------- 0.15 repository creation template（可選） ----------

variable "enable_creation_template" {
  description = "是否建立 repository creation template（供 pull-through cache 自動建立的 repo 套用）"
  type        = bool
  default     = false
}

variable "creation_template_prefixes" {
  description = "creation template 要比對的 repository prefix 清單（0.15 DoD：platform、charts、platform-helpers、rke2-system、mirror-public、tenants）"
  type        = list(string)
  default     = ["platform", "charts", "platform-helpers", "rke2-system", "mirror-public", "tenants"]
}

resource "aws_ecr_repository_creation_template" "this" {
  for_each = var.enable_creation_template ? toset(var.creation_template_prefixes) : []

  prefix               = each.value
  applied_for          = ["PULL_THROUGH_CACHE"]
  description          = "hwyuan pull-through repository template（0.15）：统一 lifecycle 與加密"
  image_tag_mutability = var.image_tag_mutability

  encryption_configuration {
    encryption_type = var.encryption_type
  }

  lifecycle_policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "expire untagged images after 7 days"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 7
        }
        action = {
          type = "expire"
        }
      }
    ]
  })
}

# ---------- repository（name 為 null 時不建立） ----------

resource "aws_ecr_repository" "this" {
  count = var.name != null ? 1 : 0

  name                 = var.name
  image_tag_mutability = var.image_tag_mutability

  image_scanning_configuration {
    scan_on_push = var.scan_on_push
  }

  encryption_configuration {
    encryption_type = var.encryption_type
  }

  tags = {
    Project = "hwyuan"
  }
}

# 預設生命週期 policy：未標記映像保留 7 天後过期
resource "aws_ecr_lifecycle_policy" "this" {
  count = var.name != null ? 1 : 0

  repository = aws_ecr_repository.this[0].name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "keep last 7 untagged images"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 7
        }
        action = {
          type = "expire"
        }
      }
    ]
  })
}

output "repository_url" {
  description = "Repository URL（name 為 null 時為 null）"
  value       = try(aws_ecr_repository.this[0].repository_url, null)
}

output "repository_arn" {
  description = "Repository ARN（name 為 null 時為 null）"
  value       = try(aws_ecr_repository.this[0].arn, null)
}

output "pull_through_rule_prefixes" {
  description = "已建立的 pull-through cache rule prefix 清單"
  value       = sort(keys(aws_ecr_pull_through_cache_rule.this))
}

output "creation_template_prefixes" {
  description = "已建立的 repository creation template prefix 清單"
  value       = sort(keys(aws_ecr_repository_creation_template.this))
}
