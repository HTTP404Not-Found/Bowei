# ---------- 2.12 環境變數化（WORKPKG-MI） ----------

output "env" {
  description = "目前環境（var.env；lab／staging／prod）"
  value       = var.env
}

output "effective_name_prefix" {
  description = "實際套用的資源命名前綴（env.tf locals；env=lab 時等於 var.name_prefix）"
  value       = local.effective_name_prefix
}

output "s3_artifacts_bucket" {
  description = "Lab artifacts bucket（var.artifacts_bucket_name 為 null 時不建立）"
  value       = try(module.s3_artifacts[0].bucket, null)
}

output "s3_logs_bucket" {
  value = module.s3_logs.bucket
}

output "ecr_backend_repository_url" {
  value = module.ecr_backend.repository_url
}

output "ecr_frontend_repository_url" {
  value = module.ecr_frontend.repository_url
}

output "sns_platform_alerts_arn" {
  value = module.sns_alerts.topic_arn
}

output "sns_abuse_alerts_arn" {
  description = "abuse-alerts topic ARN（enable_abuse_alerts=false 時為 null）"
  value       = try(module.sns_abuse[0].topic_arn, null)
}

output "cognito_user_pool_id" {
  value = module.cognito_tenant.user_pool_id
}

output "cognito_user_pool_client_id" {
  value = module.cognito_tenant.user_pool_client_id
}

output "rds_endpoint" {
  value = module.rds.endpoint
}

# ---------- 0.15 ECR pull-through（enable_ecr_pull_through=false 時為 null） ----------

output "ecr_pull_through_rule_prefixes" {
  description = "已建立的 pull-through cache rule prefix 清單（未啟用時為 null）"
  value       = try(module.ecr_pull_through[0].pull_through_rule_prefixes, null)
}

output "ecr_creation_template_prefixes" {
  description = "已建立的 repository creation template prefix 清單（未啟用時為 null）"
  value       = try(module.ecr_pull_through[0].creation_template_prefixes, null)
}

# ---------- 0.16 S3 buckets（etcd-snapshot／loki／irsa） ----------

output "s3_etcd_snapshot_bucket" {
  description = "etcd 快照 bucket（enable_etcd_snapshot_bucket=false 時為 null）"
  value       = try(module.s3_etcd_snapshot[0].bucket, null)
}

output "s3_loki_bucket" {
  description = "Loki 日誌 bucket（enable_loki_bucket=false 時為 null）"
  value       = try(module.s3_loki[0].bucket, null)
}

output "s3_irsa_oidc_bucket" {
  description = "IRSA OIDC discovery bucket（enable_irsa_oidc_bucket=false 時為 null）"
  value       = try(module.s3_irsa_oidc[0].bucket, null)
}

output "irsa_oidc_issuer_url" {
  description = "IRSA OIDC discovery issuer URL（未啟用時為 null）"
  value       = try(module.s3_irsa_oidc[0].oidc_issuer_url, null)
}