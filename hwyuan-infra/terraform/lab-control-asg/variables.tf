# ------------------------------------------------------------------
# 0.22 控制節點 ASG 根模組（WORKPKG-HJ）
# 只建 control 節點（0.22 DoD）；worker 以同一 module role="worker" 掛載。
# ------------------------------------------------------------------

variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-west-2"
}

variable "name_prefix" {
  description = "資源名稱前綴"
  type        = string
  default     = "hwyuan"
}

variable "ami_id" {
  description = "Lab AMI（Ubuntu 24.04：ami-07c8d811e6ed3823c）"
  type        = string
}

variable "instance_type" {
  description = "控制節點 instance type"
  type        = string
  default     = "t3.large"
}

variable "instance_profile" {
  description = "Lab instance profile（LabInstanceProfile；本工作包不建立 IAM）"
  type        = string
}

variable "security_group_ids" {
  description = "Lab security group（sg-0a0ded879f15b2787）"
  type        = list(string)
}

variable "subnet_id" {
  description = "控制節點子網（0.22 DoD：只綁 us-west-2a）"
  type        = string
}

variable "availability_zone" {
  description = "etcd 資料卷 AZ（與子網一致）"
  type        = string
  default     = "us-west-2a"
}

variable "rke2_version" {
  description = "RKE2 版本（Lab 實測 v1.37.3+rke2r1）"
  type        = string
}

variable "rke2_token" {
  description = "RKE2 token —— 以 TF_VAR_rke2_token 注入，不寫入 repo（不寫金鑰）"
  type        = string
  sensitive   = true
}

variable "tls_san" {
  description = "TLS SAN（0.21 私有 DNS rke2-reg.internal.hwyuan.uk）"
  type        = string
}

variable "internal_nlb_dns" {
  description = "內部 NLB DNS（0.21 apply 後填入；空字串代表無 NLB）"
  type        = string
  default     = ""
}

variable "control_min_size" {
  description = "控制 ASG min（0.22 DoD：1）"
  type        = number
  default     = 1
}

variable "control_max_size" {
  description = "控制 ASG max"
  type        = number
  default     = 1
}

variable "control_desired" {
  description = "控制 ASG desired（0.22 DoD：1）"
  type        = number
  default     = 1
}

variable "root_volume_size_gb" {
  description = "根磁碟 GB（1.11 教訓：8GB 預設導致 DiskPressure）"
  type        = number
  default     = 30
}

variable "create_etcd_volume" {
  description = "是否建立 etcd 資料卷（0.20）"
  type        = bool
  default     = true
}

variable "etcd_volume_size_gb" {
  description = "etcd 資料卷 GB"
  type        = number
  default     = 20
}

variable "ssm_init_flag" {
  description = "SSM 初始化旗標路徑（0.22 DoD；空字串跳過）"
  type        = string
  default     = "/hwyuan/rke2/control-initialized"
}

variable "tags" {
  description = "額外標籤"
  type        = map(string)
  default     = {}
}

variable "target_group_arns" {
  description = "0.22/0.21：控制 ASG 要掛的 NLB target group ARNs（0.21 NLB 建立後填入 9345/6443 TG；空清單＝不掛，行為與現況一致）"
  type        = list(string)
  default     = []
}

variable "health_check_type" {
  description = "0.22：ASG 健康檢查類型；0.21 NLB 建立後設 ELB（模組預設 EC2）"
  type        = string
  default     = "EC2"

  validation {
    condition     = contains(["EC2", "ELB"], var.health_check_type)
    error_message = "health_check_type 必須為 EC2 或 ELB。"
  }
}