output "control_asg_name" {
  description = "控制 ASG 名稱"
  value       = module.control_node.autoscaling_group_name
}

output "control_launch_template_id" {
  description = "控制 Launch Template ID"
  value       = module.control_node.launch_template_id
}

output "etcd_data_volume_id" {
  description = "etcd 資料卷 ID"
  value       = try(aws_ebs_volume.etcd_data[0].id, null)
}