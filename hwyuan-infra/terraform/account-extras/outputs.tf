output "waf_acl_arn" {
  value = aws_wafv2_web_acl.console.arn
}

output "backup_vault" {
  value = aws_backup_vault.main.name
}
