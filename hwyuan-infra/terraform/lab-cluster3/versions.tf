terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # 0.8 Terraform state bootstrap：正式環境使用 S3 backend + lockfile。
  # 本工作包（CE）不 apply，以 -backend=false 驗證；正式啟用時取消註解。
  # bucket 為 WORKPKG-JB 已建立並驗證之 state bucket（BL-088）。
  # backend "s3" {
  #   bucket         = "hwyuan-tfstate-175827184138"
  #   key            = "hwyuan/lab-cluster3/terraform.tfstate"
  #   region         = var.region
  #   use_lockfile   = true
  #   encrypt        = true
  # }
}