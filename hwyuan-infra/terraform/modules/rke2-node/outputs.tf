output "launch_template_id" {
  description = "Launch Template ID"
  value       = aws_launch_template.this.id
}

output "launch_template_arn" {
  description = "Launch Template ARN"
  value       = aws_launch_template.this.arn
}

output "autoscaling_group_name" {
  description = "ASG 名稱"
  value       = aws_autoscaling_group.this.name
}

output "autoscaling_group_id" {
  description = "ASG ID"
  value       = aws_autoscaling_group.this.id
}

output "desired_capacity" {
  description = "ASG 目前期望容量"
  value       = aws_autoscaling_group.this.desired_capacity
}