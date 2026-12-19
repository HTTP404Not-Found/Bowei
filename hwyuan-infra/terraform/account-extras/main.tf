data "aws_caller_identity" "me" {}

# ───────────── WAF（掛在 console ALB；ALB 由 alb-controller 建立後把 ARN 填入 alb_arn）─────────────
variable "alb_arn" {
  description = "console ALB 的 ARN；空字串＝只建 Web ACL 不關聯（可在 Ingress annotation alb.ingress.kubernetes.io/wafv2-acl-arn 指定 waf_acl_arn 輸出）"
  type        = string
  default     = ""
}

locals {
  # 與舊帳號線上 hwyuan-console-waf 一致（2026-12-19 用 get-web-acl 匯出）：
  # 1 CommonRuleSet → 2 rate-limit → 3 console 後台路徑封鎖 → 4/5 注入特徵（query／path）→ 6 KnownBadInputs
  injection_regex = file("${path.module}/injection.regex")
}

variable "console_host" {
  description = "console 站網域；此 Host 的 /admin、/api/v1/admin、/v1/admin 路徑一律由 WAF 擋（後台只走 admin 站）"
  type        = string
  default     = "console.hwyuan.uk"
}

resource "aws_wafv2_web_acl" "console" {
  name  = "${var.name_prefix}-console-waf"
  scope = "REGIONAL"

  default_action {
    allow {}
  }

  rule {
    name     = "AWSManagedRulesCommonRuleSet"
    priority = 1
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.name_prefix}-common"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "rate-limit-2000"
    priority = 2
    action {
      block {}
    }
    statement {
      rate_based_statement {
        limit                 = var.waf_rate_limit
        aggregate_key_type    = "IP"
        evaluation_window_sec = 300
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.name_prefix}-rate-limit"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "console-admin-path-deny"
    priority = 3
    action {
      block {}
    }
    statement {
      and_statement {
        statement {
          byte_match_statement {
            search_string         = var.console_host
            positional_constraint = "EXACTLY"
            field_to_match {
              single_header {
                name = "host"
              }
            }
            text_transformation {
              priority = 0
              type     = "NONE"
            }
          }
        }
        statement {
          regex_match_statement {
            regex_string = "^/(admin|api/v1/admin|v1/admin)([/?].*)?$"
            field_to_match {
              uri_path {}
            }
            text_transformation {
              priority = 0
              type     = "NONE"
            }
          }
        }
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.name_prefix}-console-admin-path-deny"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "waf-injection-query"
    priority = 4
    action {
      block {}
    }
    statement {
      regex_match_statement {
        regex_string = local.injection_regex
        field_to_match {
          query_string {}
        }
        text_transformation {
          priority = 0
          type     = "NONE"
        }
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.name_prefix}-injection-query"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "waf-injection-path"
    priority = 5
    action {
      block {}
    }
    statement {
      regex_match_statement {
        regex_string = local.injection_regex
        field_to_match {
          uri_path {}
        }
        text_transformation {
          priority = 0
          type     = "NONE"
        }
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.name_prefix}-injection-path"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "AWSManagedRulesKnownBadInputsRuleSet"
    priority = 6
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.name_prefix}-known-bad-inputs"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "${var.name_prefix}-console-waf"
    sampled_requests_enabled   = true
  }
}

resource "aws_wafv2_web_acl_association" "console" {
  count        = var.alb_arn == "" ? 0 : 1
  resource_arn = var.alb_arn
  web_acl_arn  = aws_wafv2_web_acl.console.arn
}

# ───────────── CloudTrail ─────────────
# 註：Learner Lab 的 SCP 明確拒絕 s3:GetBucketObjectLockConfiguration，
# aws_s3_bucket 資源的 read 必定失敗，故 bucket 先用 aws s3api create-bucket 建立，
# Terraform 以 data source 參照並管理 public access block / policy。
#   aws s3api create-bucket --bucket hwyuan-trail-430998106816 \
#     --create-bucket-configuration LocationConstraint=us-west-2
data "aws_s3_bucket" "trail" {
  count  = var.enable_trail ? 1 : 0
  bucket = "${var.name_prefix}-trail-${data.aws_caller_identity.me.account_id}"
}

resource "aws_s3_bucket_public_access_block" "trail" {
  count                   = var.enable_trail ? 1 : 0
  bucket                  = data.aws_s3_bucket.trail[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "trail" {
  count = var.enable_trail ? 1 : 0
  statement {
    sid       = "AclCheck"
    actions   = ["s3:GetBucketAcl"]
    resources = [data.aws_s3_bucket.trail[0].arn]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
  }
  statement {
    sid       = "Write"
    actions   = ["s3:PutObject"]
    resources = ["${data.aws_s3_bucket.trail[0].arn}/AWSLogs/${data.aws_caller_identity.me.account_id}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "s3:x-amz-acl"
      values   = ["bucket-owner-full-control"]
    }
  }
}

resource "aws_s3_bucket_policy" "trail" {
  count  = var.enable_trail ? 1 : 0
  bucket = data.aws_s3_bucket.trail[0].id
  policy = data.aws_iam_policy_document.trail[0].json
}

resource "aws_cloudtrail" "main" {
  count                 = var.enable_trail ? 1 : 0
  name                  = "${var.name_prefix}-trail"
  s3_bucket_name        = data.aws_s3_bucket.trail[0].id
  is_multi_region_trail = false
  depends_on            = [aws_s3_bucket_policy.trail]
}

# ───────────── AWS Backup（主 vault + DR vault + 每日計畫，保留 30 天，複製到 DR）─────────────
resource "aws_backup_vault" "main" {
  name = "${var.name_prefix}-lab-vault"
}

resource "aws_backup_vault" "dr" {
  provider = aws.dr
  name     = "${var.name_prefix}-lab-vault-dr"
}

data "aws_iam_policy_document" "backup_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["backup.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "backup" {
  count              = var.create_backup_role ? 1 : 0
  name               = "${var.name_prefix}-backup-role"
  assume_role_policy = data.aws_iam_policy_document.backup_assume.json
}

resource "aws_iam_role_policy_attachment" "backup" {
  count      = var.create_backup_role ? 1 : 0
  role       = aws_iam_role.backup[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}

resource "aws_iam_role_policy_attachment" "restore" {
  count      = var.create_backup_role ? 1 : 0
  role       = aws_iam_role.backup[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForRestores"
}

resource "aws_backup_plan" "daily" {
  name = "${var.name_prefix}-lab-plan"
  rule {
    rule_name         = "daily"
    target_vault_name = aws_backup_vault.main.name
    schedule          = "cron(0 3 * * ? *)"
    start_window      = 180
    completion_window = 360
    lifecycle {
      delete_after = 30
    }
    copy_action {
      destination_vault_arn = aws_backup_vault.dr.arn
      lifecycle {
        delete_after = 30
      }
    }
  }
}

resource "aws_backup_selection" "targets" {
  count        = length(var.backup_resource_arns) > 0 ? 1 : 0
  name         = "${var.name_prefix}-targets"
  plan_id      = aws_backup_plan.daily.id
  iam_role_arn = var.create_backup_role ? aws_iam_role.backup[0].arn : var.backup_role_arn
  resources    = var.backup_resource_arns
}

# ───────────── Budgets ─────────────
resource "aws_budgets_budget" "monthly" {
  name         = "${var.name_prefix}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = var.budget_email == "" ? [] : [80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.budget_email]
    }
  }
}
