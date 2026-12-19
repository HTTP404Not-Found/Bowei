data "aws_caller_identity" "me" {}

# ───────────── WAF（掛在 console ALB；ALB 由 alb-controller 建立後把 ARN 填入 alb_arn）─────────────
variable "alb_arn" {
  description = "console ALB 的 ARN；空字串＝只建 Web ACL 不關聯（可在 Ingress annotation alb.ingress.kubernetes.io/wafv2-acl-arn 指定 waf_acl_arn 輸出）"
  type        = string
  default     = ""
}

locals {
  managed_rules = {
    CommonRuleSet  = { name = "AWSManagedRulesCommonRuleSet", priority = 10 }
    KnownBadInputs = { name = "AWSManagedRulesKnownBadInputsRuleSet", priority = 20 }
    SQLi           = { name = "AWSManagedRulesSQLiRuleSet", priority = 30 }
    LinuxRuleSet   = { name = "AWSManagedRulesLinuxRuleSet", priority = 40 }
    IpReputation   = { name = "AWSManagedRulesAmazonIpReputationList", priority = 50 }
  }
}

resource "aws_wafv2_web_acl" "console" {
  name  = "${var.name_prefix}-console-waf"
  scope = "REGIONAL"

  default_action {
    allow {}
  }

  dynamic "rule" {
    for_each = local.managed_rules
    content {
      name     = rule.key
      priority = rule.value.priority
      override_action {
        none {}
      }
      statement {
        managed_rule_group_statement {
          name        = rule.value.name
          vendor_name = "AWS"
        }
      }
      visibility_config {
        cloudwatch_metrics_enabled = true
        metric_name                = "${var.name_prefix}-${rule.key}"
        sampled_requests_enabled   = true
      }
    }
  }

  rule {
    name     = "rate-limit"
    priority = 5
    action {
      block {}
    }
    statement {
      rate_based_statement {
        limit              = var.waf_rate_limit
        aggregate_key_type = "IP"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.name_prefix}-rate-limit"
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
resource "aws_s3_bucket" "trail" {
  count  = var.enable_trail ? 1 : 0
  bucket = "${var.name_prefix}-trail-${data.aws_caller_identity.me.account_id}"
}

resource "aws_s3_bucket_public_access_block" "trail" {
  count                   = var.enable_trail ? 1 : 0
  bucket                  = aws_s3_bucket.trail[0].id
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
    resources = [aws_s3_bucket.trail[0].arn]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
  }
  statement {
    sid       = "Write"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.trail[0].arn}/AWSLogs/${data.aws_caller_identity.me.account_id}/*"]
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
  bucket = aws_s3_bucket.trail[0].id
  policy = data.aws_iam_policy_document.trail[0].json
}

resource "aws_cloudtrail" "main" {
  count                 = var.enable_trail ? 1 : 0
  name                  = "${var.name_prefix}-trail"
  s3_bucket_name        = aws_s3_bucket.trail[0].id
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
