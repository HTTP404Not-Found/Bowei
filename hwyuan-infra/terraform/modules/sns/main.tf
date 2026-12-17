# 0.19a SNS 告警主題（platform-alerts / abuse-alerts）

variable "name" {
  description = "Topic 名稱"
  type        = string
}

variable "email_subscriptions" {
  description = "要訂閱的 Email 清單（正式環境需逐一確認訂閱）"
  type        = list(string)
  default     = []
}

resource "aws_sns_topic" "this" {
  name = var.name

  tags = {
    Project = "hwyuan"
  }
}

resource "aws_sns_topic_subscription" "email" {
  count = length(var.email_subscriptions)

  topic_arn = aws_sns_topic.this.arn
  protocol  = "email"
  endpoint  = var.email_subscriptions[count.index]
}

output "topic_arn" {
  value = aws_sns_topic.this.arn
}

output "topic_name" {
  value = aws_sns_topic.this.name
}