terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # 0.8 Terraform state bootstrap：正式環境使用 S3 backend + lockfile。
  # bucket 為 WORKPKG-JB 已建立並驗證之 state bucket（versioning＋加密＋封鎖公開
  # 存取＋lock table，backend e2e 實測通過；BL-088）。
  # WORKPKG-UA1（2026-12-17）：0.16 三 bucket 收編需要持久 state，依 TFSTATE.md §3
  # 正式启用此 backend（region 不可用 var，寫死字面值；use_lockfile 需 Terraform ≥1.10）。
  # 注意：Learner Lab 凭証會过期——init/plan 前若遇 UnrecognizedClientException/ExpiredToken，
  # 先跑 awslab-sync 续凭証；纯语法验证仍可用 `terraform init -backend=false`＋`validate`。
  backend "s3" {
    bucket       = "hwyuan-tfstate-175827184138"
    key          = "hwyuan/lab/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
    encrypt      = true
  }
}