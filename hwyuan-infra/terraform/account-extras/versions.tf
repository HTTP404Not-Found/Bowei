terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
  # state：terraform init -backend-config="bucket=<新帳號 tfstate bucket>" -backend-config="key=account-extras.tfstate" -backend-config="region=<region>"
  backend "s3" {}
}

provider "aws" {
  region = var.region
}

# AWS Backup 跨 Region 複製的 DR vault
provider "aws" {
  alias  = "dr"
  region = var.dr_region
}
