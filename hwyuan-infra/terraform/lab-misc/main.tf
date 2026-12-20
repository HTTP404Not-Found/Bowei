# 舊帳號（175827184138）線上存在、但先前沒有 IaC 的雜項資源（2026-12-19 盤點）。
# 新帳號 Learner Lab：Lambda 一律用 LabRole（不能建 IAM role）。
terraform {
  required_version = ">= 1.9"
  required_providers {
    aws     = { source = "hashicorp/aws", version = ">= 6.0" }
    archive = { source = "hashicorp/archive", version = ">= 2.4" }
  }
}

variable "region" {
  type    = string
  default = "us-west-2"
}
variable "name_prefix" {
  type    = string
  default = "hwyuan"
}
variable "allowed_email_domains" {
  type    = string
  default = "@asia.edu.tw,@live.asia.edu.tw"
}
variable "alert_topic_name" {
  type    = string
  default = "hwyuan-platform-alerts"
}

provider "aws" { region = var.region }

data "aws_caller_identity" "me" {}
locals {
  acct     = data.aws_caller_identity.me.account_id
  lab_role = "arn:aws:iam::${local.acct}:role/LabRole"
  lambda   = "${path.module}/../../../hwyuan-portal/lambda"
}

# ── 介紹站靜態網站 bucket（公開讀；舊帳號 hwyuan-site-ky-<acct>）──
resource "aws_s3_bucket" "site" {
  bucket = "${var.name_prefix}-site-ky-${local.acct}"
}
resource "aws_s3_bucket_public_access_block" "site" {
  bucket                  = aws_s3_bucket.site.id
  block_public_acls       = false
  block_public_policy     = false
  ignore_public_acls      = false
  restrict_public_buckets = false
}
resource "aws_s3_bucket_website_configuration" "site" {
  bucket = aws_s3_bucket.site.id
  index_document { suffix = "index.html" }
  error_document { key = "404.html" }
}
resource "aws_s3_bucket_policy" "site" {
  bucket     = aws_s3_bucket.site.id
  depends_on = [aws_s3_bucket_public_access_block.site]
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "PublicReadGetObject"
      Effect    = "Allow"
      Principal = "*"
      Action    = "s3:GetObject"
      Resource  = "${aws_s3_bucket.site.arn}/*"
    }]
  })
}

# ── 其他 S3 bucket（Terraform state、Velero 備份）──
# 注意：tfstate 要先有才能 init S3 backend。新帳號第一次請先用 local backend 套用本模組（或照
# ../lab/TFSTATE.md 用 CLI 建），之後再遷移 state。
# 設定值：tfstate 取自 TFSTATE.md（versioning／AES256／PAB 全鎖）；velero 套同樣防護，
# 但線上 velero bucket 的實際設定本輪未能讀取（Lab 憑證已過期），下次有憑證時需對照。
locals {
  private_buckets = {
    tfstate = "${var.name_prefix}-tfstate-${local.acct}"
    velero  = "${var.name_prefix}-velero-${local.acct}"
  }
}
resource "aws_s3_bucket" "private" {
  for_each = local.private_buckets
  bucket   = each.value
}
resource "aws_s3_bucket_versioning" "private" {
  for_each = aws_s3_bucket.private
  bucket   = each.value.id
  versioning_configuration { status = "Enabled" }
}
resource "aws_s3_bucket_server_side_encryption_configuration" "private" {
  for_each = aws_s3_bucket.private
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}
resource "aws_s3_bucket_public_access_block" "private" {
  for_each                = aws_s3_bucket.private
  bucket                  = each.value.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

# ── DynamoDB（Terraform state lock、demo API 資料表）──
resource "aws_dynamodb_table" "tfstate_lock" {
  name         = "${var.name_prefix}-tfstate-lock"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "LockID"
  attribute {
    name = "LockID"
    type = "S"
  }
}
resource "aws_dynamodb_table" "demo_items" {
  name         = "${var.name_prefix}-demo-items"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"
  attribute {
    name = "id"
    type = "S"
  }
}

# ── SNS 告警 topic + Alertmanager bridge Lambda ──
resource "aws_sns_topic" "alerts" {
  name = var.alert_topic_name
}

data "archive_file" "am_bridge" {
  type        = "zip"
  source_dir  = "${local.lambda}/am-sns-bridge"
  output_path = "${path.module}/.build/am-sns-bridge.zip"
}
resource "aws_lambda_function" "am_bridge" {
  function_name    = "${var.name_prefix}-am-sns-bridge"
  runtime          = "python3.12"
  handler          = "index.handler"
  role             = local.lab_role
  filename         = data.archive_file.am_bridge.output_path
  source_code_hash = data.archive_file.am_bridge.output_base64sha256
  environment { variables = { SNS_TOPIC_ARN = aws_sns_topic.alerts.arn } }
}

# ── Cognito PreSignUp：網域白名單 + probe ──
data "archive_file" "presignup" {
  type        = "zip"
  source_dir  = "${local.lambda}/presignup-domain-allowlist"
  output_path = "${path.module}/.build/presignup.zip"
}
resource "aws_lambda_function" "presignup" {
  function_name    = "${var.name_prefix}-rp-presignup"
  runtime          = "python3.12"
  handler          = "lambda_function.lambda_handler"
  role             = local.lab_role
  filename         = data.archive_file.presignup.output_path
  source_code_hash = data.archive_file.presignup.output_base64sha256
  environment { variables = { ALLOWED_EMAIL_DOMAINS = var.allowed_email_domains } }
}
data "archive_file" "probe" {
  type        = "zip"
  source_dir  = "${local.lambda}/presignup-probe"
  output_path = "${path.module}/.build/probe.zip"
}
resource "aws_lambda_function" "probe" {
  function_name    = "${var.name_prefix}-rp-presignup-probe"
  runtime          = "python3.12"
  handler          = "lambda_function.lambda_handler"
  role             = local.lab_role
  filename         = data.archive_file.probe.output_path
  source_code_hash = data.archive_file.probe.output_base64sha256
}

output "site_website_endpoint" { value = aws_s3_bucket_website_configuration.site.website_endpoint }
output "presignup_lambda_arn" { value = aws_lambda_function.presignup.arn }
output "alerts_topic_arn" { value = aws_sns_topic.alerts.arn }
