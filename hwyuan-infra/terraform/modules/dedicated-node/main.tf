# 1.25 專屬節點 Launch Templates（x86 / GPU / Graviton）
#
# 設計原則：
# - 三個節點池（x86 通用、GPU、Graviton ARM64）各一份 launch template。
# - 不指定 public IP：NIC 挂私有 subnet，associate_public_ip_address = false。
# - user_data 不含任何 token／憑證（見 variables.tf 說明）；節點註冊憑證由
#   node-attestor 於執行期另行取得。
# - instance type / AMI / subnet / SG 全部變數化，AMI 未指定時為 null（不 apply）。
# - Learner Lab 限制：本模組不建 IAM role；如需執行期角色，沿用 LabInstanceProfile
#   或於正式環境另行評估。

locals {
  # 三個節點池的差異只在 instance type 與 AMI，其余共用
  dedicated_pools = {
    x86 = {
      instance_type = var.x86_instance_type
      ami_id        = var.x86_ami_id
    }
    gpu = {
      instance_type = var.gpu_instance_type
      ami_id        = var.gpu_ami_id
    }
    graviton = {
      instance_type = var.graviton_instance_type
      ami_id        = var.graviton_ami_id
    }
  }

  common_tags = merge(
    { Project = "hwyuan" },
    var.tags
  )
}

resource "aws_launch_template" "dedicated" {
  for_each = local.dedicated_pools

  name          = "${var.name_prefix}-dedicated-${each.key}"
  image_id      = each.value.ami_id
  instance_type = each.value.instance_type
  key_name      = var.key_name

  # 1.25 DoD：use_userdata_template=true 時改用內建模板（不含 token、
  # GPU 池裝 NVIDIA 驅動＋container toolkit）；否則沿用 var.user_data。
  # 注意（UA3 实测修正）：aws_launch_template 的 user_data 屬性需為 base64——
  # provider v5.100.0 对 launch template 不會自動編碼（明文會回
  # InvalidUserData.Malformed；auto-encode 僅存在於 aws_instance）。
  # 故模板分支顯式 base64encode()；var.user_data 分支维持原行为（呼叫端自備 base64）。
  user_data = var.use_userdata_template ? base64encode(templatefile("${path.module}/templates/dedicated-userdata.sh.tftpl", {
    rke2_version   = var.rke2_version
    node_taints    = join(",", var.node_taints)
    install_nvidia = each.key == "gpu" && var.gpu_install_nvidia ? "true" : "false"
  })) : var.user_data

  # GPU／Graviton 實例一律啟用 EBS 最佳化
  ebs_optimized = true

  network_interfaces {
    associate_public_ip_address = false # 專屬節點不開公網 IP
    subnet_id                   = try(var.subnet_ids[0], null)
    security_groups             = var.security_group_ids
    delete_on_termination       = true
  }

  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_size           = 50
      volume_type           = "gp3"
      encrypted             = true
      delete_on_termination = true
    }
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required" # 強制 IMDSv2
    http_put_response_hop_limit = 2
  }

  monitoring {
    enabled = true
  }

  tag_specifications {
    resource_type = "instance"
    tags = merge(local.common_tags, {
      Name     = "${var.name_prefix}-dedicated-${each.key}"
      NodePool = each.key
    })
  }

  tag_specifications {
    resource_type = "volume"
    tags = merge(local.common_tags, {
      Name     = "${var.name_prefix}-dedicated-${each.key}"
      NodePool = each.key
    })
  }

  lifecycle {
    create_before_destroy = true
  }
}

# ---------- outputs（掛在 main.tf 尾段，保持檔案精簡） ----------
output "launch_template_ids" {
  description = "各節點池 launch template ID"
  value       = { for k, v in aws_launch_template.dedicated : k => v.id }
}

output "launch_template_versions" {
  description = "各節點池 launch template 最新版本"
  value       = { for k, v in aws_launch_template.dedicated : k => v.latest_version }
}
