# 1.48 EventBridge 模組變數（GuardDuty finding → SNS 告警）

variable "rule_name" {
  description = "EventBridge rule 名稱"
  type        = string
}

variable "description" {
  description = "Rule 說明"
  type        = string
  default     = null
}

variable "sns_topic_arn" {
  description = "接收告警的 SNS topic ARN"
  type        = string
}

variable "severity_at_least" {
  description = "只轉發 severity ≥ 此值的 GuardDuty finding（如 4.0）；null 表示全部轉發"
  type        = number
  default     = null
}

variable "type_prefixes" {
  description = <<-EOT
    GuardDuty detail.type 前綴白名單（WORKPKG-FX 分流設計）；空清單＝不過濾（catch-all）。
    例如 abuse rule 帶 ["CryptoCurrency:", "Trojan:", ...]；平台 rule 保持空清單收全量。
  EOT
  type        = list(string)
  default     = []
}