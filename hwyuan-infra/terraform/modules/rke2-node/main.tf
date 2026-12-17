# ------------------------------------------------------------------
# 0.22 RKE2 節點 Launch Template + ASG（WORKPKG-HJ）
# user_data 显式 base64encode：aws_launch_template 的 provider 不會
# 自動編碼 user_data（與 modules/dedicated-node 註解宣稱不一致，
# 見 docs/WORKPKG-HJ.md 未解決事項；lab-cluster 慣例為显式編碼）。
# ------------------------------------------------------------------

locals {
  template_file = var.role == "control" ? "${path.module}/templates/control-userdata.sh.tftpl" : "${path.module}/templates/worker-userdata.sh.tftpl"
  role_tag      = var.role == "control" ? "control-plane" : "worker"
  pool_tag      = var.role == "control" ? "platform" : "shared"

  # Cluster Autoscaler 探索 tag（architecture.md §12；WORKPKG-LH）。
  # 僅 role=worker（variables.tf validation 保證）；控制節點 ASG 不由 CA 管理（§13）。
  ca_ownership_tags = var.ca_enabled ? {
    "k8s.io/cluster-autoscaler/enabled"                = "true"
    "k8s.io/cluster-autoscaler/${var.ca_cluster_name}" = "owned"
    "kubernetes.io/cluster/${var.ca_cluster_name}"     = "owned"
  } : {}

  # node-template tag：CA 以此模擬未來節點的 label／taint／resources（scale-from-zero 也靠它）。
  # taint 值格式 <value>:<effect>（CA AWS cloudprovider README）；ephemeral-storage 依根磁碟推定
  # （§12「依根磁碟大小」；實際 allocatable 略小於裸 disk，CA 以此為模擬值）。
  # propagate_at_launch=false：node-template tag 是 ASG 層後設資料，不要落到執行個體上。
  ca_node_template_tags = var.ca_enabled ? {
    "k8s.io/cluster-autoscaler/node-template/label/node-restriction.kubernetes.io/pool" = "shared"
    "k8s.io/cluster-autoscaler/node-template/taint/platform.hwyuan.uk/pool"             = "shared:NoSchedule"
    "k8s.io/cluster-autoscaler/node-template/resources/ephemeral-storage"               = "${var.root_volume_size_gb}Gi"
  } : {}

  userdata = base64encode(templatefile(local.template_file, {
    rke2_version             = var.rke2_version
    rke2_token               = var.rke2_token
    rke2_token_source        = var.rke2_token_source
    rke2_token_ssm_param     = var.rke2_token_ssm_param
    tls_san                  = var.tls_san
    nlb_dns                  = var.nlb_dns
    etcd_vol_tag             = var.etcd_vol_tag
    enable_kubelet_hardening = var.enable_kubelet_hardening
    kubelet_system_reserved  = var.kubelet_system_reserved
    kubelet_kube_reserved    = var.kubelet_kube_reserved
    kubelet_eviction_hard    = var.kubelet_eviction_hard
    kubelet_pod_max_pids     = var.kubelet_pod_max_pids
    ssm_init_flag            = var.ssm_init_flag
  }))
}

resource "aws_launch_template" "this" {
  name_prefix   = "${var.name}-${var.role}-"
  image_id      = var.ami_id
  instance_type = var.instance_type

  iam_instance_profile {
    name = var.instance_profile
  }

  vpc_security_group_ids = var.security_group_ids

  # 0.11 DoD：任何 EC2 不配公開 IP（Launch Template 層顯式關閉；
  # 子網仍由 ASG vpc_zone_identifier 提供、SG 仍由 vpc_security_group_ids 提供）
  network_interfaces {
    associate_public_ip_address = false
  }

  block_device_mappings {
    device_name = "/dev/sda1"
    ebs {
      volume_size = var.root_volume_size_gb
      volume_type = "gp3"
      encrypted   = true
    }
  }

  # IMDSv2（hop limit 2：節點上腳本可存取 IMDS，容器不可穿透至下一跳）
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
    http_endpoint               = "enabled"
  }

  user_data = local.userdata

  tag_specifications {
    resource_type = "instance"
    tags = merge(var.tags, {
      Name = "${var.name}-${var.role}"
      Role = local.role_tag
      Pool = local.pool_tag
    })
  }

  tag_specifications {
    resource_type = "volume"
    tags = merge(var.tags, {
      Name = "${var.name}-${var.role}"
      Role = local.role_tag
    })
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_autoscaling_group" "this" {
  name                      = "${var.name}-${var.role}-asg"
  min_size                  = var.min_size
  max_size                  = var.max_size
  desired_capacity          = var.desired_capacity
  vpc_zone_identifier       = var.subnet_ids
  target_group_arns         = var.target_group_arns
  health_check_type         = var.health_check_type
  health_check_grace_period = var.health_check_grace_period

  launch_template {
    id      = aws_launch_template.this.id
    version = "$Latest"
  }

  tag {
    key                 = "Name"
    value               = "${var.name}-${var.role}"
    propagate_at_launch = true
  }

  tag {
    key                 = "Role"
    value               = local.role_tag
    propagate_at_launch = true
  }

  tag {
    key                 = "Pool"
    value               = local.pool_tag
    propagate_at_launch = true
  }

  # CA 所有權 tag（§12）：propagate 到執行個體，便於其他工具識別集群歸屬
  dynamic "tag" {
    for_each = local.ca_ownership_tags
    content {
      key                 = tag.key
      value               = tag.value
      propagate_at_launch = true
    }
  }

  # CA node-template tag（§12）：僅 ASG 層後設資料，不 propagate 到執行個體
  dynamic "tag" {
    for_each = local.ca_node_template_tags
    content {
      key                 = tag.key
      value               = tag.value
      propagate_at_launch = false
    }
  }

  lifecycle {
    create_before_destroy = true
    # 防止誤刪：正式環境應為 true（與 lab-cluster 同款註解）
    prevent_destroy = false
  }
}