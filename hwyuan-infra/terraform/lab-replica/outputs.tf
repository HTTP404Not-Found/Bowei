output "control_public_ip" {
  value = aws_instance.control[local.control_name].public_ip
}

output "control_instance_id" {
  value = aws_instance.control[local.control_name].id
}

output "node_security_group_id" {
  value = aws_security_group.node.id
}

output "internal_nlb_dns" {
  value = aws_lb.rke2_reg.dns_name
}

output "console_alb_arn" {
  description = "帶給 account-extras 的 alb_arn 以關聯 WAF"
  value       = aws_lb.console.arn
}

output "console_alb_dns" {
  value = aws_lb.console.dns_name
}

output "apps_nlb_dns" {
  value = aws_lb.apps.dns_name
}
