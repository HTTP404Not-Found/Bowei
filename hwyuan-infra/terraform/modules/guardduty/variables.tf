# 1.48 GuardDuty 模組變數

variable "enable" {
  description = "是否啟用 GuardDuty detector（正式環境 true）"
  type        = bool
  default     = true
}

variable "finding_publishing_frequency" {
  description = "Finding 發布頻率：FIFTEEN_MINUTES / ONE_HOUR / SIX_HOURS"
  type        = string
  default     = "FIFTEEN_MINUTES"
}

variable "tags" {
  description = "資源標籤"
  type        = map(string)
  default     = {}
}