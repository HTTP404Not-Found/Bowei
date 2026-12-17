# 1.48 GuardDuty：威脅偵測 detector（搭配 modules/eventbridge 轉發 finding）

resource "aws_guardduty_detector" "this" {
  enable = var.enable

  finding_publishing_frequency = var.finding_publishing_frequency

  tags = merge(
    { Project = "hwyuan" },
    var.tags,
  )
}