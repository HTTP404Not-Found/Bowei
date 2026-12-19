# 重建線上 Lab 的 EC2 層：預設 VPC、無 NAT、單一節點 SG、6 台 EC2、internal NLB（節點註冊）
# 對照基準：docs/LIVE-AWS-SNAPSHOT-2026-12-19.md
# 不在此建立的東西（由叢集內控制器動態建立，重建叢集後自動出現）：
#   - 應用 NLB／Traefik NLB／console ALB 及其 SG（alb-controller、Traefik Service type=LoadBalancer）
#   - 節點上額外的 EBS 卷（EBS CSI 動態配置的 PVC，不屬於 EC2 定義）

data "aws_caller_identity" "me" {}

data "aws_vpc" "default" {
  default = true
}

data "aws_subnet" "az" {
  for_each          = toset([for n in var.nodes : n.az_suffix])
  vpc_id            = data.aws_vpc.default.id
  availability_zone = "${var.region}${each.key}"
  default_for_az    = true
}

# Ubuntu 24.04 LTS amd64（線上為 ubuntu-noble-24.04-amd64-server-20261211；AMI ID 隨 region／日期而異，故以名稱查詢）
data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"]
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

# RKE2 cluster token：由 Terraform 產生（不需事先準備），同時寫入 SSM SecureString /hwyuan/rke2-token
resource "random_password" "rke2_token" {
  length  = 48
  special = false
}

resource "aws_ssm_parameter" "rke2_token" {
  name  = "/${var.name_prefix}/rke2-token"
  type  = "SecureString"
  value = random_password.rke2_token.result
}

# ───────────── 安全群組（規則與線上 hwyuan-lab-sg 一致）─────────────
resource "aws_security_group" "node" {
  name        = "${var.name_prefix}-lab-sg"
  description = "hwyuan lab nodes"
  vpc_id      = data.aws_vpc.default.id
}

resource "aws_vpc_security_group_ingress_rule" "http" {
  security_group_id = aws_security_group.node.id
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "https" {
  security_group_id = aws_security_group.node.id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "k8s_api" {
  security_group_id = aws_security_group.node.id
  ip_protocol       = "tcp"
  from_port         = 6443
  to_port           = 6443
  cidr_ipv4         = data.aws_vpc.default.cidr_block
}

resource "aws_vpc_security_group_ingress_rule" "rke2_supervisor" {
  security_group_id = aws_security_group.node.id
  ip_protocol       = "tcp"
  from_port         = 9345
  to_port           = 9345
  cidr_ipv4         = data.aws_vpc.default.cidr_block
}

resource "aws_vpc_security_group_ingress_rule" "self_all" {
  security_group_id            = aws_security_group.node.id
  ip_protocol                  = "-1"
  referenced_security_group_id = aws_security_group.node.id
}

resource "aws_vpc_security_group_egress_rule" "all" {
  security_group_id = aws_security_group.node.id
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

# 8443／30091／30879 來自 console ALB／apps NLB 的 SG：這兩個 SG 由 alb-controller／Service 建立後，
# 以 aws_vpc_security_group_ingress_rule 追加（見 README「LB 建好後的補規則」），避免 Terraform 與控制器互搶。

# ───────────── EC2 節點 ─────────────
locals {
  control_name = [for k, v in var.nodes : k if v.role == "control"][0]
}

# control 與 worker 拆成兩個資源：worker 的 userdata 要填 control 的私有 IP，
# 單一 for_each 資源內互相參照會被 Terraform 判為 self-referential block（2026-12-19 重建實測）。
resource "aws_instance" "control" {
  for_each = { for k, v in var.nodes : k => v if v.role == "control" }

  ami                    = data.aws_ami.ubuntu.id
  instance_type          = each.value.type
  subnet_id              = data.aws_subnet.az[each.value.az_suffix].id
  vpc_security_group_ids = [aws_security_group.node.id]
  iam_instance_profile   = var.instance_profile

  associate_public_ip_address = true
  ebs_optimized               = false
  monitoring                  = false

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = each.value.root_gb
    iops                  = 3000
    throughput            = 125
    delete_on_termination = true
  }

  user_data = templatefile("${path.module}/templates/control-userdata.sh.tftpl", {
    token              = random_password.rke2_token.result
    rke2_version       = var.rke2_version
    etcd_bucket        = var.etcd_snapshot_bucket
    region             = var.region
    etcd_folder        = "etcd/${each.key}"
    refresh_san_script = file("${path.module}/templates/refresh-rke2-san.sh")
  })

  tags = {
    Name    = each.key
    project = "hwyuan"
    role    = each.value.role
  }

  lifecycle {
    ignore_changes = [ami, user_data]
  }
}

resource "aws_instance" "node" {
  for_each = { for k, v in var.nodes : k => v if v.role != "control" }

  ami                    = data.aws_ami.ubuntu.id
  instance_type          = each.value.type
  subnet_id              = data.aws_subnet.az[each.value.az_suffix].id
  vpc_security_group_ids = [aws_security_group.node.id]
  iam_instance_profile   = var.instance_profile

  associate_public_ip_address = true
  ebs_optimized               = false
  monitoring                  = false

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  dynamic "cpu_options" {
    for_each = each.value.nested_virt ? [1] : []
    content {
      nested_virtualization = "enabled"
    }
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = each.value.root_gb
    iops                  = 3000
    throughput            = 125
    delete_on_termination = true
  }

  user_data = templatefile("${path.module}/templates/worker-userdata.sh.tftpl", {
    token        = random_password.rke2_token.result
    rke2_version = var.rke2_version
    server_ip    = aws_instance.control[local.control_name].private_ip
  })

  tags = {
    Name    = each.key
    project = "hwyuan"
    role    = each.value.role
  }

  lifecycle {
    ignore_changes = [ami, user_data]
  }
}

# ───────────── internal NLB：節點註冊（9345）與 API（6443）→ control ─────────────
resource "aws_lb" "rke2_reg" {
  name               = "${var.name_prefix}-rke2-reg"
  load_balancer_type = "network"
  internal           = true
  subnets            = [data.aws_subnet.az[var.nodes[local.control_name].az_suffix].id] # 線上只掛 control 所在子網路
}

resource "aws_lb_target_group" "supervisor" {
  name     = "${var.name_prefix}-rke2-9345"
  port     = 9345
  protocol = "TCP"
  vpc_id   = data.aws_vpc.default.id
}

resource "aws_lb_target_group" "api" {
  name     = "${var.name_prefix}-rke2-6443"
  port     = 6443
  protocol = "TCP"
  vpc_id   = data.aws_vpc.default.id
}

resource "aws_lb_target_group_attachment" "supervisor" {
  target_group_arn = aws_lb_target_group.supervisor.arn
  target_id        = aws_instance.control[local.control_name].id
}

resource "aws_lb_target_group_attachment" "api" {
  target_group_arn = aws_lb_target_group.api.arn
  target_id        = aws_instance.control[local.control_name].id
}

resource "aws_lb_listener" "supervisor" {
  load_balancer_arn = aws_lb.rke2_reg.arn
  port              = 9345
  protocol          = "TCP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.supervisor.arn
  }
}

resource "aws_lb_listener" "api" {
  load_balancer_arn = aws_lb.rke2_reg.arn
  port              = 6443
  protocol          = "TCP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}
