# 1.48 EventBridge：擷取 aws.guardduty finding 事件，轉發至 SNS topic
# WORKPKG-FX/HC：detail 條件可組合 severity 下限與 type 前綴白名單（扇出分流）。

locals {
  detail_conditions = merge(
    var.severity_at_least != null ? {
      severity = [{ numeric = [">=", var.severity_at_least] }]
    } : {},
    length(var.type_prefixes) > 0 ? {
      type = [for p in var.type_prefixes : { prefix = p }]
    } : {}
  )
}

resource "aws_cloudwatch_event_rule" "guardduty" {
  name        = var.rule_name
  description = var.description

  event_pattern = jsonencode(
    merge(
      {
        source      = ["aws.guardduty"]
        detail-type = ["GuardDuty Finding"]
      },
      length(local.detail_conditions) > 0 ? { detail = local.detail_conditions } : {}
    )
  )
}

# Learner Lab 不能建 IAM role：改在 SNS topic 上加 resource-based policy，
# 允許 events.amazonaws.com 對该 topic 投递。
resource "aws_sns_topic_policy" "eventbridge" {
  arn = var.sns_topic_arn

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowEventBridgePublish"
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
        Action    = "sns:Publish"
        Resource  = var.sns_topic_arn
        Condition = {
          ArnEquals = { "aws:SourceArn" = aws_cloudwatch_event_rule.guardduty.arn }
        }
      }
    ]
  })
}

resource "aws_cloudwatch_event_target" "sns" {
  rule      = aws_cloudwatch_event_rule.guardduty.name
  target_id = "guardduty-to-sns"
  arn       = var.sns_topic_arn
}