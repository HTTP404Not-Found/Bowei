# ------------------------------------------------------------------
# 0.27 outputs
# ------------------------------------------------------------------
output "ccm_policy_arn" {
  description = "CCM IAM policy ARN（正式環境掛到控制節點 node role／instance profile）"
  value       = aws_iam_policy.ccm.arn
}

output "ccm_policy_name" {
  value = aws_iam_policy.ccm.name
}

output "ccm_policy_attached_to" {
  description = "已 attachment 的 node role（空 list＝只建 policy 未掛，需人工补 attachment 或填 var.node_role_name）"
  value       = aws_iam_role_policy_attachment.ccm_node[*].role
}

output "subnet_elb_discovery_tags" {
  description = "已打 ELB discovery tag 的子網（CCM CreateLoadBalancer 前置條件）"
  value       = var.subnet_ids
}
