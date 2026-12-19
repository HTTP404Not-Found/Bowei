# 舊帳號（175827184138）線上存在、但先前沒有 IaC 的雜項資源（2026-12-19 盤點）。
# 新帳號 Learner Lab：Lambda 一律用 LabRole（不能建 IAM role）。
terraform {
  required_version = ">= 1.9"
  required_providers {
    aws     = { source = "hashicorp/aws", version = ">= 6.0" }
    archive = { source = "hashicorp/archive", version = ">= 2.4" }
  }
  # state：terraform init -backend-config="bucket=hwyuan-tfstate-430998106816" -backend-config="key=lab-misc.tfstate" -backend-config="region=us-west-2"
  backend "s3" {}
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
# 註：Learner Lab 的 SCP 明確拒絕 s3:GetBucketObjectLockConfiguration，
# 導致 aws_s3_bucket 資源的 read 必定失敗（v5/v6 皆同），故 bucket 本體先以
# aws s3api create-bucket 建立，Terraform 只以 data source 參照，
# 並管理 website / public access block / policy 三個子資源。
#   aws s3api create-bucket --bucket hwyuan-site-ky-430998106816 \
#     --create-bucket-configuration LocationConstraint=us-west-2
data "aws_s3_bucket" "site" {
  bucket = "${var.name_prefix}-site-ky-${local.acct}"
}
resource "aws_s3_bucket_public_access_block" "site" {
  bucket                  = data.aws_s3_bucket.site.id
  block_public_acls       = false
  block_public_policy     = false
  ignore_public_acls      = false
  restrict_public_buckets = false
}
resource "aws_s3_bucket_website_configuration" "site" {
  bucket = data.aws_s3_bucket.site.id
  index_document { suffix = "index.html" }
  error_document { key = "404.html" }
}
resource "aws_s3_bucket_policy" "site" {
  bucket     = data.aws_s3_bucket.site.id
  depends_on = [aws_s3_bucket_public_access_block.site]
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "PublicReadGetObject"
      Effect    = "Allow"
      Principal = "*"
      Action    = "s3:GetObject"
      Resource  = "${data.aws_s3_bucket.site.arn}/*"
    }]
  })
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
