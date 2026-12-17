output "ca_iam_policy_name" {
  description = "建立的 CA policy 名稱（create_iam=false 時為 null）"
  value       = var.create_iam ? aws_iam_policy.ca[0].name : null
}

output "ca_iam_policy_arn" {
  description = "建立的 CA policy ARN（create_iam=false 時為 null）"
  value       = var.create_iam ? aws_iam_policy.ca[0].arn : null
}

output "ca_iam_role_arn" {
  description = "建立的 CA role ARN（create_iam=false 時為 null）"
  value       = var.create_iam ? aws_iam_role.ca[0].arn : null
}

output "ca_iam_policy_json" {
  description = "完整 CA policy JSON（Lab 偏差：可供手動掛 LabRole 或正式環境建 role 時直接使用；亦為 architecture §9「限本叢集 tag 的 ASG」的落地定義）"
  value       = data.aws_iam_policy_document.ca.json
}

output "lab_deviation_note" {
  description = "Lab 偏差說明"
  value       = "Learner Lab：iam:CreateRole／AttachRolePolicy 遭 VocLab 拒 → create_iam=false；CA 以節點 LabRole（IMDS）作業，SSM 實測具 autoscaling:Describe*/SetDesiredCapacity/TerminateInstance 權限（docs/WORKPKG-LH.md）。"
}