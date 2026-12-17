variable "aws_region" {
  description = "S3 bucket 與主資源的區域。規劃文件未指定，預設東京；實際區域以 deploy 決策為準。"
  type        = string
  default     = "ap-northeast-1"
}

variable "domain_name" {
  description = "網站網域名稱（Cloudflare CNAME 指向 CloudFront）"
  type        = string
  default     = "cloud.hwyuan.uk"
}