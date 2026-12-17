# RKE2 正式化：控制節點 ASG＋內部 NLB＋etcd 資料卷（任務 0.20、0.21、0.22、0.23）
#
# ⚠️ 本檔案為「正式環境 architecture-as-code」交付：
#   - 【WORKPKG-UA2 2026-12-17】STS 憑證已恢復可用（voclabs role，account 175827184138）；
#     0.21 內部 NLB 已 targeted apply 常驻（7 資源：NLB＋TG×2＋listeners×2＋私有 zone＋alias），
#     E2E 實測通過（集群內经 rke2-reg.internal.hwyuan.uk 打 6443/9345 皆通、TG healthy）。
#     詳見 docs/WORKPKG-UA2.md。
#   - 其餘資源（ASG／LT／etcd 卷）仍未 apply：Lab 現況為簡化部署
#     （直接 EC2＋userdata，見 lab/DEPLOY_STATE.md）；本模組是定案目標架構。
#
# 對應任務：
#   0.20 控制節點 Launch Template、etcd 資料卷與 user-data
#   0.21 內部 NLB（9345 supervisor + 6443 kube-api）
#   0.22 控制節點 ASG（大小 1）並啟動叢集
#   0.23 控制節點自動復原驗證（ASG min=max=desired=1 + NLB health check）
#
# 設計依據：docs/runbooks/control-node-replacement.md、docs/architecture.md（控制節點開機與自動復原）

variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-west-2"
}

variable "name_prefix" {
  type    = string
  default = "hwyuan"
}

variable "vpc_id" {
  description = "目標 VPC（正式環境自建；Lab 為 default VPC）"
  type        = string
}

variable "subnet_id" {
  description = "控制節點所在子網（正式環境綁單一 AZ，配合 etcd 資料卷）"
  type        = string
}

variable "worker_subnet_ids" {
  description = "工作節點子網清單（跨 AZ）"
  type        = list(string)
  default     = []
}

variable "ami_id" {
  description = "RKE2 AMI（Ubuntu 24.04；Lab 實測 ami-07c8d811e6ed3823c）"
  type        = string
}

variable "instance_type" {
  type    = string
  default = "t3.large" # Lab 上限；正式環境控制節點建議 m5.large 以上
}

variable "worker_instance_type" {
  type    = string
  default = "t3.large"
}

variable "instance_profile" {
  description = "EC2 instance profile（Lab 沿用 LabInstanceProfile；正式環境為自建 rke2-node role，含 etcd-s3 权限，見 0.24）"
  type        = string
}

variable "security_group_ids" {
  description = "節點 SG（需含：same-SG 全流量、9345/6443 來自內部 NLB SG、2379-2380 etcd peer）"
  type        = list(string)
}

variable "rke2_version" {
  description = "RKE2 版本（0.3 定案：Lab 實測 v1.37.3+rke2r1，滿足 ≥v1.37.2+rke2r1）"
  type        = string
  default     = "v1.31.5+rke2r1" # 正式環境 pin 版本範例；Lab 實測值見 lab/DEPLOY_STATE.md
}

variable "rke2_token" {
  description = "RKE2 token（敏感；正式環境改由 Secrets Manager/SSM Parameter 注入，勿寫入程式碼或 commit）"
  type        = string
  sensitive   = true
}

variable "tls_san" {
  description = "憑證 SAN（正式環境為內部 NLB DNS，例：rke2-reg.internal.hwyuan.uk）"
  type        = string
}

variable "internal_nlb_dns" {
  description = "內部 NLB DNS（0.21 產出後回填；worker 以此連線 control plane）"
  type        = string
}

variable "etcd_volume_size_gb" {
  type    = number
  default = 20
}

variable "worker_disk_size_gb" {
  description = "工作節點根磁碟（1.11 教訓：8GB 預設值不足，DiskPressure 頻繁；WORKPKG-RC5：30G 仍不足，實測 77% → 60G）"
  type        = number
  default     = 60
}

variable "tags" {
  type    = map(string)
  default = {}
}

variable "create_private_dns" {
  description = "0.21 DoD：是否建立私有 hosted zone 與 rke2-reg alias 記錄（工作節點一律經 rke2-reg.internal.hwyuan.uk 連線）"
  type        = bool
  default     = true
}

variable "private_zone_name" {
  description = "私有 hosted zone 網域（0.21 DoD：internal.hwyuan.uk）"
  type        = string
  default     = "internal.hwyuan.uk"
}

# ------------------------------------------------------------------
# 0.21 內部 NLB：9345（supervisor/registration）＋6443（kube-apiserver）
# ------------------------------------------------------------------
resource "aws_lb" "rke2_internal" {
  name               = "${var.name_prefix}-rke2-reg"
  internal           = true
  load_balancer_type = "network"
  subnets            = [var.subnet_id]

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

# NLB → ASG 自動掛載（0.23 自動復原的關鍵：新實例自動成為 target）
resource "aws_autoscaling_attachment" "supervisor" {
  autoscaling_group_name = aws_autoscaling_group.control.name
  lb_target_group_arn    = aws_lb_target_group.rke2_supervisor.arn
}

resource "aws_autoscaling_attachment" "api" {
  autoscaling_group_name = aws_autoscaling_group.control.name
  lb_target_group_arn    = aws_lb_target_group.rke2_api.arn
}

# ------------------------------------------------------------------
# 0.21 私有 DNS：rke2-reg.internal.hwyuan.uk → 內部 NLB（alias 記錄）
# DoD：工作節點一律經此位址連線（控制節點換 IP 不用改設定，
# 日後升級高可用也沿用同一位址，只換 NLB 後方 target）。
# ------------------------------------------------------------------
resource "aws_route53_zone" "private" {
  count = var.create_private_dns ? 1 : 0

  name = var.private_zone_name

  vpc {
    vpc_id = var.vpc_id
  }

  tags = merge(var.tags, { Name = "${var.name_prefix}-private-${var.private_zone_name}" })
}

resource "aws_route53_record" "rke2_reg" {
  count = var.create_private_dns ? 1 : 0

  zone_id = aws_route53_zone.private[0].zone_id
  name    = "rke2-reg"
  type    = "A"

  alias {
    name                   = aws_lb.rke2_internal.dns_name
    zone_id                = aws_lb.rke2_internal.zone_id
    evaluate_target_health = false
  }
}

# ------------------------------------------------------------------
# 0.20 控制節點 Launch Template＋etcd 專用資料卷
# ------------------------------------------------------------------
# etcd 資料卷：獨立 gp3 volume，以 tag 標記；control-userdata.sh.tftpl 在实例開機時
# 依 tag（Name=<prefix>-etcd-data）查詢、attach 到本實例、mkfs（若未格式化）並掛載到
# /var/lib/rancher/rke2（docs/runbooks/control-node-replacement.md 步驟 2）。
# ASG 替換實例時，新實例的 userdata 會重新掛載同一顆卷 → etcd 資料不遺失。
# 卷的 attach 刻意不放进 Terraform（aws_volume_attachment 需知道 instance_id，
# 與 ASG 動態實例有競態）；改由 userdata 脚本冪等處理。
data "aws_subnet" "control" {
  id = var.subnet_id
}

resource "aws_ebs_volume" "etcd_data" {
  availability_zone = data.aws_subnet.control.availability_zone
  size              = var.etcd_volume_size_gb
  type              = "gp3"
  encrypted         = true

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-etcd-data"
    Role = "etcd-data"
  })
}

# 控制節點 Launch Template
resource "aws_launch_template" "control" {
  name_prefix   = "${var.name_prefix}-control-"
  image_id      = var.ami_id
  instance_type = var.instance_type

  iam_instance_profile {
    name = var.instance_profile
  }

  vpc_security_group_ids = var.security_group_ids

  # 0.11 DoD：節點不配公開 IP（NLB 掛私有子網，節點一律走內部位址）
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

  # IMDSv2（hop limit 2：WORKPKG-BZ8 註解修正——實際值為 2，因為集群內
  # ESO／velero／ECR 相關元件（pod 內 via IRSA/node role 路徑）需要穿透
  # 一層容器網路才能存取 IMDS；hop 1 會讓這些元件拿不到節點角色憑證。
  # 容器直接存取仍受 IMDSv2（http_tokens=required）防護。）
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
    etcd_vol_tag = "${var.name_prefix}-etcd-data"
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
# 0.22 控制節點 ASG：min=max=desired=1（單控制節點；三控制節點為選做 2.29）
# ------------------------------------------------------------------
resource "aws_autoscaling_group" "control" {
  name                      = "${var.name_prefix}-control-asg"
  min_size                  = 1
  max_size                  = 1
  desired_capacity          = 1
  vpc_zone_identifier       = [var.subnet_id]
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
      min_healthy_percentage = 100
    }
  }

  lifecycle {
    # 防止誤刪：正式環境應為 true
    prevent_destroy = false # Lab/示例設 false；上線前改 true
  }
}

# 0.23 自動復原：ASG 偵測不健康實例（ELB health check）→ 終止並補替新實例
# 驗證方式見 docs/runbooks/control-node-replacement.md 與 WORKPKG-C.md「演練」。
resource "aws_autoscaling_policy" "control_recovery" {
  name                   = "${var.name_prefix}-control-recovery"
  autoscaling_group_name = aws_autoscaling_group.control.name
  policy_type            = "SimpleScaling"
  adjustment_type        = "ExactCapacity"
  scaling_adjustment     = 1
}

# ------------------------------------------------------------------
# 工作節點 ASG（1.11 正式化；Lab 現況為直接 EC2）
# ------------------------------------------------------------------
resource "aws_launch_template" "worker" {
  count = length(var.worker_subnet_ids) > 0 ? 1 : 0

  name_prefix   = "${var.name_prefix}-worker-"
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

  # RC1 安全底線：worker IMDS hop limit 降為 1，封鎖 pod-network 對 169.254.169.254 的存取
  # （HttpTokens 維持 required）。控制節點不在本次範圍，維持 hop limit 2。
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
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
      Pool = "shared" # attestor 標記（1.11 殘留項）
    })
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_autoscaling_group" "worker" {
  count = length(var.worker_subnet_ids) > 0 ? 1 : 0

  name                      = "${var.name_prefix}-worker-asg"
  min_size                  = 3
  max_size                  = 6
  desired_capacity          = 3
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
# 0.27 aws-cloud-controller-manager（HC 版本；正式環境启用 NLB/ELB integration）
# 以 HelmRelease/manifest 交付，此处仅记录 decision：
#   - RKE2 内建 cloud-controller-manager 已含 AWS provider 支援；
#     正式環境設 disable-cloud-controller: false 並提供 AWS credentials（IRSA/instance profile）。
#   - Lab 簡化部署未启用（service type LoadBalancer 不可用 → 用 NodePort，見 DEPLOY_STATE.md）。
# ------------------------------------------------------------------

output "internal_nlb_dns_name" {
  description = "0.21 內部 NLB DNS（回填 tls-san 與 worker server 連線位址）"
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

output "etcd_data_volume_id" {
  value = aws_ebs_volume.etcd_data.id
}

output "private_zone_id" {
  description = "0.21 私有 hosted zone ID（internal.hwyuan.uk）"
  value       = try(aws_route53_zone.private[0].zone_id, null)
}

output "rke2_reg_fqdn" {
  description = "0.21 工作節點連線位址（私有 DNS；tls_san 與 server URL 用此值）"
  value       = var.create_private_dns ? "rke2-reg.${var.private_zone_name}" : null
}
