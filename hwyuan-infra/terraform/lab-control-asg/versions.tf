terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # 0.8 Terraform state bootstrap：正式環境使用 S3 backend + lockfile
  # （bucket/region 見 lab/TFSTATE.md）。本工作包（HJ）不 apply，
  # validate/plan 以 -backend=false 或本機 state 執行；正式啟用時取消註解。
  # backend "s3" {
  #   bucket       = "hwyuan-tfstate-175827184138"
  #   key          = "hwyuan/lab-control-asg/terraform.tfstate"
  #   region       = "us-west-2"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}