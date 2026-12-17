variable "aws_region" {
  description = "ACM 憑證固定建於 us-east-1；Route 53 為 global 資源不受 region 影響。"
  type        = string
  default     = "us-east-1"
}

variable "aws_profile" {
  description = "AWS CLI profile 名稱（Lab 用 hwyuan）。留空字串走預設凭证鏈。"
  type        = string
  default     = ""
}

variable "parent_domain" {
  description = "由 Cloudflare 管理的父網域（例：hwyuan.uk）。子網域委派與 ACM 驗證記錄-relative 此網域。"
  type        = string
}

variable "cloudflare_api_token" {
  description = "Cloudflare API token（Zone.DNS 權限）。請用 TF_VAR_cloudflare_api_token 環境變數或 -var-file（不入库）傳入；留空時所有 Cloudflare 資源略過。"
  type        = string
  default     = ""
  sensitive   = true
}

variable "cf_zone_id" {
  description = "已有 Cloudflare 父 zone 的 ID（hwyuan.uk 為 9e29dba065c1687ac5da88dca57c0ff2，見 docs/WORKPKG-BB.md）。留空則以 data source 依 parent_domain 查詢。"
  type        = string
  default     = ""
}

variable "delegated_subdomains" {
  description = <<-EOT
    要委派到 Route 53 的子網域 label 清單（例：["apps","tcp","node"] →
    apps.hwyuan.uk、tcp.hwyuan.uk、node.hwyuan.uk）。每個 label 建立一個
    public hosted zone，並在 Cloudflare 父網域寫入該 zone 的 4 筆 NS 記錄。
    已由 CLI 建立的 zone 以 import 收編（見 README），資源位址為
    aws_route53_zone.delegated["<label>"]。
  EOT
  type        = list(string)
  default     = []
}

variable "acm_certificates" {
  description = <<-EOT
    ACM 憑證清單（0.14a）。validation_subdomain：有值時 DNS 驗證 CNAME 寫入
    該 Route 53 委派 zone（必須存在於 delegated_subdomains）；null → 寫入
    Cloudflare 父網域。已由 CLI 建立且 ISSUED 的憑證以 import 收編（見 README）。
  EOT
  type = list(object({
    domain_name               = string
    subject_alternative_names = optional(list(string), [])
    validation_subdomain      = optional(string)
  }))
  default = []
}

variable "wildcard_records" {
  description = "萬用 DNS 記錄；zone_subdomain 有值 → 寫入該 Route 53 委派 zone，null → Cloudflare 父網域。type 支援 A/CNAME。"
  type = list(object({
    name           = string
    type           = string
    values         = list(string)
    ttl            = optional(number, 300)
    zone_subdomain = optional(string)
  }))
  default = []
}

variable "apps_wildcard_alias" {
  description = <<-EOT
    1.7：`*.apps` 萬用 ALIAS 目標（公網 NLB）。物件格式：
    { nlb_dns_name = "...", nlb_zone_id = "..." }（取自 1.5 NLB output）。
    需要 delegated_subdomains 含 "apps"。null（預設）表示尚未建 NLB，略過此記錄。
  EOT
  type = object({
    nlb_dns_name = string
    nlb_zone_id  = string
  })
  default = null
}

variable "tags" {
  description = "資源標籤。"
  type        = map(string)
  default = {
    Project     = "hwyuan"
    WorkPackage = "B"
    ManagedBy   = "terraform"
  }
}