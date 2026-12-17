# RKE2 0.27 aws-cloud-controller-manager：正式環境 enable 準備（WORKPKG-LG）
#
# ⚠️ 與 hwyuan-infra/terraform/lab-cluster/ 同一 Status：僅通過 `terraform validate`，
#    **未 plan／未 apply**（Lab STS 憑證已撤銷；正式環境 apply 前見 docs/WORKPKG-LG.md 未解決事項）。
#
# 本模組交付三件事（全部為「配置即程式碼」層，不含任何金鑰）：
#   1. CCM 所需 IAM policy（ELB/NLB 管理＋EC2 describe）——挂到控制節點 instance profile。
#   2. 子網 ELB discovery tags（kubernetes.io/role/internal-elb 等，cloud-provider-aws 前置條件）。
#   3. RKE2 config.yaml enable 片段（config/ccm-config.yaml，供 userdata/SSM 合併）。
#
# 決策依據：docs/WORKPKG-C.md §10、docs/RKE2-FINAL-DECISION.md §2、
#           hwyuan-infra/terraform/lab-cluster/main.tf 尾注（0.27）。
# 官方依據：RKE2 server_config reference（disable-cloud-controller / enable-servicelb /
#           cloud-provider-name）、RKE2 advanced（Public AWS regions: cloud-provider-name: aws）。

terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0"
    }
  }
}
