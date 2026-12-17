# hwyuan-worker-kvm（Kata／KVM 驗證節點）— Terraform 化（WORKPKG-BZ8）
#
# 背景：
#   第 5 台節點 ``hwyuan-worker-kvm``（m8i.large、Nested Virtualization
#   enabled、us-west-2c、RKE2 worker、Ready）為 2026-12-16 **手動 launch**，
#   不在任何 terraform 管理內（見 docs/WORKPKG-GV.md §5「叢集外管理缺口」、
#   docs/WORKPKG-GG.md §2.1）。Lab 重設後可能消失，且無 infrastructure-as-code
#   記錄。本模組把該節點「寫進」Terraform，供之後重建／收編管理。
#
# ⚠️ 不變更 live：
#   - ``create_kvm_worker`` 預設 **false**（count=0），即使被 parent module
#     引用也不會建立任何資源。
#   - 本目錄**未 init／未 apply**；要收編现有 live 節點用 import（見
#     README.md），不要直接 apply 建第二台。
#
# 對應決策：WORKPKG-CX 決策 A（新增一台 m8i.large＋NV worker 驗證 Kata KVM）；
# 根碟建議 ≥50GB encrypted（CX 建議；live 節點目前為 40GB 未加密，收編時
# 一併改善或重建）。

variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-west-2"
}

variable "name_prefix" {
  description = "資源命名前綴"
  type        = string
  default     = "hwyuan"
}

variable "create_kvm_worker" {
  description = "是否建立 KVM worker（預設 false＝不變更 live）"
  type        = bool
  default     = false
}

variable "subnet_id" {
  description = "節點所在子網（live 節點在 default VPC us-west-2c）"
  type        = string
}

variable "ami_id" {
  description = "RKE2 worker AMI（Ubuntu 24.04；Lab 實測 ami-07c8d811e6ed3823c）"
  type        = string
}

variable "instance_type" {
  description = "机型（Kata/KVM 需 Nested Virtualization：m8i.large／m7i.large 等 NV 機型）"
  type        = string
  default     = "m8i.large"
}

variable "instance_profile" {
  description = "IAM instance profile（Lab 為 LabInstanceProfile；RKE2 worker 加入叢集用）"
  type        = string
}

variable "security_group_ids" {
  description = "安全群組（與 lab-cluster worker 同一組）"
  type        = list(string)
  default     = []
}

variable "root_volume_size_gb" {
  description = "根碟大小（CX 建議 ≥50GB）"
  type        = number
  default     = 50
}

variable "rke2_version" {
  description = "RKE2 版本（與集群一致）"
  type        = string
}

variable "rke2_token" {
  description = "RKE2 join token（機密；由 tfvars／環境注入，不寫入程式碼）"
  type        = string
  sensitive   = true
}

variable "internal_nlb_dns" {
  description = "內部 NLB DNS（worker 以此連線 control plane；0.21 產出）"
  type        = string
  default     = ""
}

variable "tags" {
  type    = map(string)
  default = {}
}

resource "aws_instance" "kvm_worker" {
  count = var.create_kvm_worker ? 1 : 0

  ami           = var.ami_id
  instance_type = var.instance_type
  subnet_id     = var.subnet_id

  # Nested Virtualization（Kata runtime-rs accel=kvm 路径需要 /dev/kvm）
  cpu_options {
    nested_virtualization = "enabled"
  }

  iam_instance_profile   = var.instance_profile
  vpc_security_group_ids = var.security_group_ids

  # Lab worker 慣例：配公開 IP（live 節點 184.35.219.188 可外部 SSH 除錯）；
  # 正式環境应改 false（0.11 DoD：節點不配公開 IP）。
  associate_public_ip_address = true

  root_block_device {
    volume_size = var.root_volume_size_gb
    volume_type = "gp3"
    encrypted   = true # CX 建議（live 節點未加密；此為重建目標值）
  }

  # IMDSv2：worker hop limit 1（與 lab-cluster worker LT 一致，封鎖
  # pod-network 直接存取 169.254.169.254）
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

  tags = merge(var.tags, {
    Name    = "${var.name_prefix}-worker-kvm"
    Role    = "worker"
    Pool    = "kvm" # 與共享池區隔（attestor／排程可辨識 Kata 節點）
    Project = "hwyuan"
  })

  lifecycle {
    create_before_destroy = true
    # live 節點為手動 launch；收編（import）時会與现有屬性有差異
    # （根碟 40GB 未加密等），ignore_changes 避免誤重建：
    ignore_changes = [ami, user_data, root_block_device]
  }
}

output "kvm_worker_instance_id" {
  description = "建立的 KVM worker instance id（create_kvm_worker=false 時為 null）"
  value       = try(aws_instance.kvm_worker[0].id, null)
}

output "kvm_worker_private_ip" {
  value = try(aws_instance.kvm_worker[0].private_ip, null)
}

output "kvm_worker_public_ip" {
  value = try(aws_instance.kvm_worker[0].public_ip, null)
}