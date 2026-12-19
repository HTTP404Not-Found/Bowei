variable "region" {
  type    = string
  default = "us-west-2"
}

variable "name_prefix" {
  type    = string
  default = "hwyuan"
}

variable "instance_profile" {
  description = "節點 Instance Profile 名稱。Learner Lab 固定 LabInstanceProfile；正式帳號請自建（需 SSM、ECR、S3、EBS CSI、ELB 權限）"
  type        = string
  default     = "LabInstanceProfile"
}

variable "rke2_version" {
  description = "留空＝安裝腳本預設 stable（線上實際為 v1.37.3+rke2r1，建議釘版本以重現）"
  type        = string
  default     = "v1.37.3+rke2r1"
}

variable "etcd_snapshot_bucket" {
  description = "control 節點 etcd 每小時快照上傳的 S3 bucket（線上為 hwyuan-lab-artifacts-<帳號ID>）；空字串＝不啟用 S3 快照"
  type        = string
  default     = ""
}

variable "nodes" {
  description = "節點清單；預設值＝2026-12-19 線上實際的 6 台（機型、可用區後綴、根碟大小、是否巢狀虛擬化）"
  type = map(object({
    role        = string # control | worker
    type        = string
    az_suffix   = string # a | b | c | d
    root_gb     = number
    nested_virt = bool
  }))
  default = {
    "hwyuan-control"      = { role = "control", type = "t3.large", az_suffix = "c", root_gb = 60, nested_virt = false }
    "hwyuan-worker-1"     = { role = "worker", type = "t3.large", az_suffix = "a", root_gb = 60, nested_virt = false }
    "hwyuan-worker-3"     = { role = "worker", type = "t3.large", az_suffix = "c", root_gb = 60, nested_virt = false }
    "hwyuan-worker-kvm"   = { role = "worker", type = "m8i.large", az_suffix = "c", root_gb = 60, nested_virt = true }
    "hwyuan-worker-kvm-2" = { role = "worker", type = "m8i.large", az_suffix = "c", root_gb = 40, nested_virt = true }
    "hwyuan-worker-kvm-3" = { role = "worker", type = "m8i.large", az_suffix = "c", root_gb = 60, nested_virt = true }
  }
}

variable "console_cert_arn" {
  description = "console ALB 443 的 ACM 憑證 ARN（console.hwyuan.uk＋admin.hwyuan.uk；需與 ALB 同 region，先於 dns 模組簽發）"
  type        = string
}

variable "operators_user_pool_arn" {
  description = "營運者 Cognito 池 ARN（admin.hwyuan.uk 登入）"
  type        = string
}

variable "operators_client_id" {
  type = string
}

variable "operators_domain_prefix" {
  type    = string
  default = "hwyuan-operators"
}

variable "console_host" {
  type    = string
  default = "console.hwyuan.uk"
}

variable "admin_host" {
  type    = string
  default = "admin.hwyuan.uk"
}

variable "grafana_host" {
  type    = string
  default = "grafana.hwyuan.uk"
}
