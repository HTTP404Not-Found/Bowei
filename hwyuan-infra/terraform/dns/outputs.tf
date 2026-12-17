output "delegated_zone_ids" {
  description = "各委派子網域的 Route 53 hosted zone ID（key＝子網域 label）。"
  value       = { for k, z in aws_route53_zone.delegated : k => z.zone_id }
}

output "delegated_name_servers" {
  description = "各委派子網域的 Route 53 NS（key＝子網域 label）。"
  value       = { for k, z in aws_route53_zone.delegated : k => z.name_servers }
}

output "acm_certificate_arns" {
  description = "ACM 憑證 ARN（us-east-1），key＝憑證主網域；供 ALB/CloudFront 使用。"
  value       = { for k, c in aws_acm_certificate.this : k => c.arn }
}

output "acm_validation_cnames" {
  description = "ACM DNS 驗證 CNAME 與應寫入目標（route53:<subdomain> 或 cloudflare）。"
  value = [
    for v in local.acm_validation : {
      name   = v.name
      type   = v.type
      value  = v.value
      target = v.validation_subdomain != null ? "route53:${v.validation_subdomain}" : "cloudflare"
    }
  ]
}

output "cloudflare_zone_id" {
  description = "Cloudflare 父 zone ID（未提供 token 且未提供 cf_zone_id 時為 null）。"
  value       = local.cf_zone_id != "" ? local.cf_zone_id : null
}

output "wildcard_fqdns" {
  description = "萬用 DNS 記錄的 FQDN 清單（Route 53 委派 zone＋Cloudflare 父網域）。"
  value = concat(
    [for r in aws_route53_record.wildcard : r.fqdn],
    [for wr in var.wildcard_records : "${wr.name}.${var.parent_domain}" if wr.zone_subdomain == null],
  )
}

output "apps_wildcard_alias_fqdn" {
  description = "1.7：`*.apps` 萬用 ALIAS 記錄 FQDN（未設定 NLB 目標時為 null）。"
  value       = try(aws_route53_record.apps_wildcard_alias[0].fqdn, null)
}