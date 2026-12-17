terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 4.0"
    }
  }

  # 0.8 共用 state bootstrap：正式環境改 S3 backend；Lab 以 -backend=false 驗證。
  # bucket 為 WORKPKG-JB 已建立並驗證之 state bucket（BL-088）。
  # backend "s3" {
  #   bucket       = "hwyuan-tfstate-175827184138"
  #   key          = "hwyuan/dns/terraform.tfstate"
  #   region       = "us-east-1"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}

# ACM 憑證必須建在 us-east-1（供 CloudFront/ALB 使用）。
provider "aws" {
  region  = var.aws_region
  profile = var.aws_profile # Lab 環境用 `--profile hwyuan`；留空則用預設凭证鏈
}

# Cloudflare provider（0.14）。API token 只經 var / TF_VAR_ 環境變數傳入，
# 不可寫入程式碼或 tfvars 存档（全域規則：不寫金鑰）。
provider "cloudflare" {
  api_token = var.cloudflare_api_token != "" ? var.cloudflare_api_token : null
}
