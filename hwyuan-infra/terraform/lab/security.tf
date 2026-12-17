# 1.48 GuardDuty + EventBridge（Lab 可選；變數預設關閉，不影響既有基線）

variable "enable_guardduty" {
  description = "是否啟用 GuardDuty detector + EventBridge→SNS 告警链"
  type        = bool
  default     = false
}

variable "guardduty_severity_at_least" {
  description = "只轉發 severity ≥ 此值的 GuardDuty finding"
  type        = number
  default     = 4.0
}

# ---------- GuardDuty detector ----------
module "guardduty" {
  source = "../modules/guardduty"
  count  = var.enable_guardduty ? 1 : 0

  enable = true
}

# ---------- EventBridge rule → SNS ----------
module "eventbridge_guardduty" {
  source = "../modules/eventbridge"
  count  = var.enable_guardduty ? 1 : 0

  rule_name         = "${local.effective_name_prefix}-guardduty-to-sns"
  description       = "GuardDuty findings → platform-alerts SNS"
  sns_topic_arn     = module.sns_alerts.topic_arn
  severity_at_least = var.guardduty_severity_at_least
}

# ---------- 0.19b EventBridge abuse 分流 rule（WORKPKG-FX 設計、WORKPKG-HC 實作） ----------
# 扇出（fan-out）：濫用類 finding 同時進 abuse-alerts 與 platform-alerts（後者 catch-all）。
locals {
  guardduty_abuse_type_prefixes = [
    "CryptoCurrency:", "Trojan:", "Backdoor:", "Recon:", "PenTest:",
    "Exfiltration:", "Impact:", "UnauthorizedAccess:",
    "ResourceConsumption:", "AttackSequence:",
  ]
}

# 注意：本 module 自帶 aws_sns_topic_policy（單一 statement，含 aws:SourceArn 條件）。
# 兩顆 topic 各自掛一條 rule、各自建 policy，不會互相覆蓋；若未來同一 topic 掛多條
# rule，需把 policy 合併為單一 statement 清單，否則後寫覆蓋前寫（WORKPKG-FX §2b 注意事項）。
module "eventbridge_guardduty_abuse" {
  source = "../modules/eventbridge"
  count  = var.enable_guardduty && var.enable_abuse_alerts ? 1 : 0

  rule_name         = "${local.effective_name_prefix}-guardduty-abuse-to-sns"
  description       = "GuardDuty abuse findings → abuse-alerts SNS"
  sns_topic_arn     = module.sns_abuse[0].topic_arn
  severity_at_least = var.guardduty_severity_at_least
  type_prefixes     = local.guardduty_abuse_type_prefixes
}