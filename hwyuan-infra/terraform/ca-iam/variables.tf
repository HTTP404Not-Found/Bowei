# ------------------------------------------------------------------
# 1.4 Cluster Autoscaler IAM（WORKPKG-LH；architecture.md §9：
# irsa-cluster-autoscaler「限本叢集 tag 的 ASG」；tag 定義見 §12）。
#
# Learner Lab 限制：iam:CreateRole／iam:AttachRolePolicy 遭 VocLab 拒
# （1.2a 自架 IRSA 同因被封；先例見 WORKPKG-E 1.3 EBS CSI 改節點 role）
# → create_iam 預設 false，Lab 的 CA 以節點 LabRole（IMDS）作業；
# 本根模組在 Lab 僅 validate／plan，不 apply。
# ------------------------------------------------------------------

variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-west-2"
}

variable "account_id" {
  description = "AWS account ID（組 ASG ARN 用；非敏感性識別碼，正式環境以 TF_VAR_account_id 注入）"
  type        = string
  default     = "175827184138"
}

variable "create_iam" {
  description = "是否建立 IAM policy／role。Learner Lab＝false（iam:CreateRole implicitDeny）；正式環境＝true。"
  type        = bool
  default     = false
}

variable "ca_cluster_name" {
  description = "CA 集群名稱（architecture §12 示例 hwyuan-prod；僅作文件與命名參照，policy 以 ASG 名稱 pattern 限縮）"
  type        = string
  default     = "hwyuan-prod"
}

variable "asg_name_pattern" {
  description = "policy 限縮的 ASG 名稱 pattern（modules/rke2-node ASG 命名為 <name>-<role>-asg，name=hwyuan → hwyuan-*）"
  type        = string
  default     = "hwyuan-*"
}