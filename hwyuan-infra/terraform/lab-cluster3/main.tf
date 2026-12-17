# 任務 2.29（選做）：三控制節點升級方案 — Terraform 骨架（WORKPKG-CE）
#
# ⚠️ 本檔案為 architecture-as-code 交付，**不 apply**：
#   - Learner Lab 的 STS 憑證已失效（見 lab-cluster/main.tf 標頭）；
#   - 觸發條件（付費租戶或承諾 SLA，decisions.md 第 19 項）未達；
#   - 現有 lab-cluster/（單控制節點）完全不動，本目錄為獨立新模組。
#
# 設計依據：docs/evaluations/three-control-nodes.md（§2 目標架構、§3 實施步驟）
#   - 控制節點 3 台：us-west-2 三 AZ 各 1 台（control_subnet_ids 恰 3 個，variables.tf 已驗證）
#   - 入口：內部 NLB（9345 supervisor + 6443 kube-api），後端掛 3 台控制節點
#   - etcd：3 成員（每節點一顆專用 gp3 卷），quorum 2/3；2379-2380 僅限控制節點 SG
#   - worker：3 台（既有 ASG 模式延伸，server 經 NLB 9345 連線）
#
# 與 lab-cluster/ 的差異（三控制節點專屬）：
#   1. 控制 ASG desired=3、跨 3 子網（lab-cluster 為 min=max=1 單 AZ）
#   2. etcd 卷 3 顆（每 AZ 一顆），userdata 以「本 AZ + tag」匹配，避免跨 AZ 誤掛
#   3. control userdata 區分「首台 bootstrap」與「加入既有叢集」（探測 NLB 6443 是否已就緒）
#      【推定：rke2 加入機制以官方文件為準，見 three-control-nodes.md §6 第 1 點】
#   4. NLB 橫跨 3 個控制子網（內部 NLB 需與 target 同 VPC；跨 AZ 提升可用性）

# ------------------------------------------------------------------
# 內部 NLB：9345（supervisor/registration）＋6443（kube-apiserver）
# ------------------------------------------------------------------
resource "aws_lb" "rke2_internal" {
  name               = "${var.name_prefix}-rke2-reg"
  internal           = true
  load_balancer_type = "network"
  subnets            = var.control_subnet_ids # 跨 3 AZ，與控制節點同子網分佈

  tags = merge(var.tags, { Name = "${var.name_prefix}-rke2-reg" })
}

resource "aws_lb_target_group" "rke2_supervisor" {
  name        = "${var.name_prefix}-rke2-9345"
  port        = 9345
  protocol    = "TCP"
  vpc_id      = var.vpc_id
  target_type = "instance"

  health_check {
    protocol            = "TCP"
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_target_group" "rke2_api" {
  name        = "${var.name_prefix}-rke2-6443"
  port        = 6443
  protocol    = "TCP"
  vpc_id      = var.vpc_id
  target_type = "instance"

  health_check {
    protocol            = "TCP"
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "supervisor" {
  load_balancer_arn = aws_lb.rke2_internal.arn
  port              = 9345
  protocol          = "TCP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.rke2_supervisor.arn
  }
}

resource "aws_lb_listener" "api" {
  load_balancer_arn = aws_lb.rke2_internal.arn
  port              = 6443
  protocol          = "TCP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.rke2_api.arn
  }
}

# NLB → ASG 自動掛載：新控制實例自動成為 target（三節點滚動替換的基礎）
resource "aws_autoscaling_attachment" "supervisor" {
  autoscaling_group_name = aws_autoscaling_group.control.name
  lb_target_group_arn    = aws_lb_target_group.rke2_supervisor.arn
}

resource "aws_autoscaling_attachment" "api" {
  autoscaling_group_name = aws_autoscaling_group.control.name
  lb_target_group_arn    = aws_lb_target_group.rke2_api.arn
}

# ------------------------------------------------------------------
# etcd 資料卷：3 顆（每 AZ 一顆 gp3，encrypted）
# 卷的 attach 刻意不放進 Terraform（aws_volume_attachment 需 instance_id，
# 與 ASG 動態實例有競態，沿用 lab-cluster 做法）；改由 userdata 腳本
# 以「tag:Name + 本 AZ」匹配、冪等 attach/mkfs/mount。
# 命名：<prefix>-etcd-data-<AZ 小寫>（例 hwyuan-etcd-data-usw2-2a）
# ------------------------------------------------------------------
data "aws_subnet" "control" {
  count = length(var.control_subnet_ids)
  id    = var.control_subnet_ids[count.index]
}

resource "aws_ebs_volume" "etcd_data" {
  count = length(var.control_subnet_ids)

  availability_zone = data.aws_subnet.control[count.index].availability_zone
  size              = var.etcd_volume_size_gb
  type              = "gp3"
  encrypted         = true

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-etcd-data-${lower(data.aws_subnet.control[count.index].availability_zone)}"
    Role = "etcd-data"
  })
}

# ------------------------------------------------------------------
# 控制節點 Launch Template（3 台共用；bootstrap／加入由 userdata 自適應）
# ------------------------------------------------------------------
resource "aws_launch_template" "control" {
  name_prefix   = "${var.name_prefix}-control3-"
  image_id      = var.ami_id
  instance_type = var.instance_type

  iam_instance_profile {
    name = var.instance_profile
  }

  vpc_security_group_ids = var.security_group_ids

  # 0.11 DoD：節點不配公開 IP
  network_interfaces {
    associate_public_ip_address = false
  }

  block_device_mappings {
    device_name = "/dev/sda1"
    ebs {
      volume_size = 60 # WORKPKG-RC5（PD-2 緊急5）：30G 不足（DiskPressure 實測 77%）→ 60G；線上擴容＋growpart 已驗證
      volume_type = "gp3"
      encrypted   = true
    }
  }

  # IMDSv2（hop limit 2：節點上腳本需存取 IMDS，容器不可穿透）
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
    http_endpoint               = "enabled"
  }

  user_data = base64encode(templatefile("${path.module}/templates/control-userdata.sh.tftpl", {
    rke2_version = var.rke2_version
    rke2_token   = var.rke2_token
    tls_san      = var.internal_nlb_dns != "" ? var.internal_nlb_dns : var.tls_san
    nlb_dns      = var.internal_nlb_dns
    etcd_vol_tag = "${var.name_prefix}-etcd-data-"
  }))

  tag_specifications {
    resource_type = "instance"
    tags = merge(var.tags, {
      Name = "${var.name_prefix}-control"
      Role = "control-plane"
      Pool = "platform"
    })
  }

  tag_specifications {
    resource_type = "volume"
    tags = merge(var.tags, {
      Name = "${var.name_prefix}-control"
      Role = "control-plane"
    })
  }

  lifecycle {
    create_before_destroy = true
  }
}

# ------------------------------------------------------------------
# 控制節點 ASG：min=max=desired=3，跨 3 子網（每 AZ 1 台）
# 註意：ASG 跨子網分佈為「最佳 effort」；正式上線前需以
# `aws autoscaling describe-auto-scaling-instances` 確認 3 AZ 各 1 台，
# 必要時改用 per-AZ ASG（three-control-nodes.md §6 未驗證事項）。
# ------------------------------------------------------------------
resource "aws_autoscaling_group" "control" {
  name                      = "${var.name_prefix}-control-asg"
  min_size                  = var.control_desired_capacity
  max_size                  = var.control_desired_capacity
  desired_capacity          = var.control_desired_capacity
  vpc_zone_identifier       = var.control_subnet_ids
  target_group_arns         = [aws_lb_target_group.rke2_supervisor.arn, aws_lb_target_group.rke2_api.arn]
  health_check_type         = "ELB"
  health_check_grace_period = 600 # RKE2 server 開機＋etcd 起步需時

  launch_template {
    id      = aws_launch_template.control.id
    version = "$Latest"
  }

  tag {
    key                 = "Name"
    value               = "${var.name_prefix}-control"
    propagate_at_launch = true
  }

  tag {
    key                 = "Role"
    value               = "control-plane"
    propagate_at_launch = true
  }

  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = 67 # 3 台容忍 1 台同時替換（quorum 2/3 仍成立）
    }
  }

  lifecycle {
    # 防止誤刪：正式環境應為 true
    prevent_destroy = false # 骨架/Lab 設 false；上線前改 true
  }
}

# ------------------------------------------------------------------
# 工作節點 ASG：3 台（cross-AZ；與 lab-cluster worker 同模式）
# ------------------------------------------------------------------
resource "aws_launch_template" "worker" {
  count = length(var.worker_subnet_ids) > 0 ? 1 : 0

  name_prefix   = "${var.name_prefix}-worker3-"
  image_id      = var.ami_id
  instance_type = var.worker_instance_type

  iam_instance_profile {
    name = var.instance_profile
  }

  vpc_security_group_ids = var.security_group_ids

  # 0.11 DoD：節點不配公開 IP
  network_interfaces {
    associate_public_ip_address = false
  }

  block_device_mappings {
    device_name = "/dev/sda1"
    ebs {
      volume_size = var.worker_disk_size_gb
      volume_type = "gp3"
      encrypted   = true
    }
  }

  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
    http_endpoint               = "enabled"
  }

  user_data = base64encode(templatefile("${path.module}/templates/worker-userdata.sh.tftpl", {
    rke2_version = var.rke2_version
    rke2_token   = var.rke2_token
    nlb_dns      = var.internal_nlb_dns
  }))

  tag_specifications {
    resource_type = "instance"
    tags = merge(var.tags, {
      Name = "${var.name_prefix}-worker"
      Role = "worker"
      Pool = "shared"
    })
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_autoscaling_group" "worker" {
  count = length(var.worker_subnet_ids) > 0 ? 1 : 0

  name                      = "${var.name_prefix}-worker-asg"
  min_size                  = var.worker_desired_capacity
  max_size                  = var.worker_desired_capacity + 3
  desired_capacity          = var.worker_desired_capacity
  vpc_zone_identifier       = var.worker_subnet_ids
  health_check_type         = "EC2"
  health_check_grace_period = 300

  launch_template {
    id      = aws_launch_template.worker[0].id
    version = "$Latest"
  }

  tag {
    key                 = "Name"
    value               = "${var.name_prefix}-worker"
    propagate_at_launch = true
  }

  tag {
    key                 = "Pool"
    value               = "shared"
    propagate_at_launch = true
  }
}

# ------------------------------------------------------------------
# Outputs
# ------------------------------------------------------------------
output "internal_nlb_dns_name" {
  description = "內部 NLB DNS（回填 tls-san 與 worker／加入型控制節點連線位址）"
  value       = aws_lb.rke2_internal.dns_name
}

output "internal_nlb_zone_id" {
  value = aws_lb.rke2_internal.zone_id
}

output "control_asg_name" {
  value = aws_autoscaling_group.control.name
}

output "worker_asg_name" {
  value = try(aws_autoscaling_group.worker[0].name, null)
}

output "etcd_data_volume_ids" {
  description = "3 顆 etcd 專用卷（index 對應 control_subnet_ids 順序；AZ 見 names）"
  value = {
    for i, v in aws_ebs_volume.etcd_data :
    lower(data.aws_subnet.control[i].availability_zone) => v.id
  }
}

output "etcd_data_volume_names" {
  value = aws_ebs_volume.etcd_data[*].tags.Name
}