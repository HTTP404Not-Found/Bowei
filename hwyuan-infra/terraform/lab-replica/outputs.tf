output "control_public_ip" {
  value = aws_instance.node[local.control_name].public_ip
}

output "control_instance_id" {
  value = aws_instance.node[local.control_name].id
}

output "node_security_group_id" {
  value = aws_security_group.node.id
}

output "internal_nlb_dns" {
  value = aws_lb.rke2_reg.dns_name
}
