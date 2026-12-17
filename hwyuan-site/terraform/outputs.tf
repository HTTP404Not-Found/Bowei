output "s3_bucket" {
  description = "介紹網站的私有 S3 bucket 名稱（含隨機後綴）"
  value       = aws_s3_bucket.site.bucket
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID（GitHub Actions 失效操作用，SITE_DISTRIBUTION_ID）"
  value       = aws_cloudfront_distribution.site.id
}

output "cloudfront_domain_name" {
  description = "CloudFront 網域名稱（Cloudflare 的 cloud CNAME 指向此值）"
  value       = aws_cloudfront_distribution.site.domain_name
}

output "acm_certificate_arn" {
  description = "us-east-1 的 ACM 憑證 ARN"
  value       = aws_acm_certificate.site.arn
}

output "acm_validation_records" {
  description = "ACM DNS 驗證所需的 CNAME 記錄（匯出給 Cloudflare DNS 設定；Terraform 不管理 Cloudflare）"
  value = [
    for option in aws_acm_certificate.site.domain_validation_options : {
      domain = option.domain_name
      name   = option.resource_record_name
      type   = option.resource_record_type
      value  = option.resource_record_value
    }
  ]
}

output "deploy_role_note" {
  description = "提示：gha-site-deploy OIDC 角色需另外建立（不在本檔案範圍），限制只能寫此 bucket 與對此 distribution 建立失效"
  value       = "bucket=${aws_s3_bucket.site.bucket}, distribution=${aws_cloudfront_distribution.site.id}"
}

output "aws_region" {
  description = "S3 bucket 與主資源所在區域（GitHub Actions 變數 AWS_REGION 取值來源；見 README 的 OIDC 部署角色說明）"
  value       = var.aws_region
}