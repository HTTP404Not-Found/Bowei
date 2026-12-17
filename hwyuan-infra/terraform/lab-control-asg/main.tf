provider "aws" {
  region = var.region
}

# ------------------------------------------------------------------
# 0.20 etcd 資料卷（單卷單 AZ；三控制節點變體見 lab-cluster3）
# ------------------------------------------------------------------
resource "aws_ebs_volume" "etcd_data" {
  count             = var.create_etcd_volume ? 1 : 0
  availability_zone = var.availability_zone
  size              = var.etcd_volume_size_gb
  type              = "gp3"
  encrypted         = true

  tags = merge(var.tags, {
    Name = "${var.name_prefix}-etcd-data"
    Role = "etcd-data"
  })
}

# ------------------------------------------------------------------
# 0.22 控制節點 LT + ASG（module rke2-node；size 可變，DoD 預設 1/1/1）
# ------------------------------------------------------------------
module "control_node" {
  source = "../modules/rke2-node"

  name             = var.name_prefix
  role             = "control"
  ami_id           = var.ami_id
  instance_type    = var.instance_type
  instance_profile = var.instance_profile

  security_group_ids = var.security_group_ids
  subnet_ids         = [var.subnet_id]

  min_size         = var.control_min_size
  max_size         = var.control_max_size
  desired_capacity = var.control_desired

  root_volume_size_gb = var.root_volume_size_gb

  rke2_version  = var.rke2_version
  rke2_token    = var.rke2_token
  tls_san       = var.internal_nlb_dns != "" ? var.internal_nlb_dns : var.tls_san
  nlb_dns       = var.internal_nlb_dns
  etcd_vol_tag  = var.create_etcd_volume ? "${var.name_prefix}-etcd-data" : ""
  ssm_init_flag = var.ssm_init_flag
  # 0.26 硬化參數：使用 module 預設值（＝WORKPKG-CF.md SSM 實套驗證值）
  # 0.22 ELB 健康檢查：0.21 NLB 建立後填入 9345/6443 TG 的 ARN 並設
  # health_check_type="ELB"（WORKPKG-NW 已暴露變數；填入前預設 []/"EC2"，行為不變）
  target_group_arns = var.target_group_arns
  health_check_type = var.health_check_type
}