# ------------------------------------------------------------------
# 1.4 Cluster Autoscaler IAM（WORKPKG-LH）
# 版本約束同 modules/rke2-node/versions.tf（aws >= 5.0, < 7.0）。
# ------------------------------------------------------------------

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0, < 7.0"
    }
  }
  # 正式環境啟用 S3 backend（與 lab-control-asg 同款，先註解）：
  # backend "s3" {
  #   bucket       = "hwyuan-tfstate-175827184138"
  #   key          = "hwyuan/ca-iam/terraform.tfstate"
  #   region       = "us-west-2"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}

provider "aws" {
  region = var.region
}