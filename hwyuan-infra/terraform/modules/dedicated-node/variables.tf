variable "name_prefix" {
  description = "資源命名前綴"
  type        = string
  default     = "hwyuan"
}

# ---------- instance type（依節點池別） ----------
variable "x86_instance_type" {
  description = "x86 通用池 instance type"
  type        = string
  default     = "m6i.large"
}

variable "gpu_instance_type" {
  description = "GPU 池 instance type"
  type        = string
  default     = "g5.xlarge"
}

variable "graviton_instance_type" {
  description = "Graviton（ARM64）池 instance type"
  type        = string
  default     = "m7g.large"
}

# ---------- AMI（變數化；正式環境建議改用 SSM Parameter / data source 解析） ----------
variable "x86_ami_id" {
  description = "x86 池 AMI ID（null 表示尚未指定）"
  type        = string
  default     = null
}

variable "gpu_ami_id" {
  description = "GPU 池 AMI ID（需含 GPU driver；null 表示尚未指定）"
  type        = string
  default     = null
}

variable "graviton_ami_id" {
  description = "Graviton（ARM64）池 AMI ID（null 表示尚未指定）"
  type        = string
  default     = null
}

# ---------- 網路 ----------
variable "subnet_ids" {
  description = "專屬節點 subnet ID 清單（取第一條掛 NIC；建議私有子網）"
  type        = list(string)
  default     = []
}

variable "security_group_ids" {
  description = "專屬節點安全群組 ID 清單（依介面定義：egress 限 443/53，不開 10250 與 RDS 入站）"
  type        = list(string)
  default     = []
}

# ---------- SSH / user_data ----------
variable "key_name" {
  description = "SSH key pair 名稱（不寫入任何私鑰；null 表示不掛 key，改用 SSM）"
  type        = string
  default     = null
}

variable "user_data" {
  description = <<-EOT
    三個 launch template 共用的 user_data（Terraform 會自动 base64）。
    安全規則：內容不得含任何 token、密碼、kubelet bootstrap token 或憑證；
    節點註冊憑證一律由 node-attestor 於執行期另行取得。null 表示不使用。
  EOT
  type        = string
  default     = null
}

variable "tags" {
  description = "額外共用 tags"
  type        = map(string)
  default     = {}
}

# ---------- 1.25 DoD 補強：taint 與 GPU 驅動 ----------
variable "use_userdata_template" {
  description = <<-EOT
    是否使用內建 templates/dedicated-userdata.sh.tftpl 產生 user_data。
    true 時忽略 var.user_data（模板內容不含任何 token，符合 1.25 DoD）；
    false（預設）時沿用 var.user_data 原行為，向後相容。
  EOT
  type        = bool
  default     = false
}

variable "rke2_version" {
  description = "RKE2 版本（use_userdata_template=true 時写入模板；例：v1.31.5+rke2r1）"
  type        = string
  default     = "v1.31.5+rke2r1"
}

variable "node_taints" {
  description = <<-EOT
    專屬節點 taint 清單（DoD 1.25：註冊帶 startup taint 與租戶 taint）。
    例：["node-restriction.kubernetes.io/pool=dedicated:NoSchedule", "tenant=<租戶>:NoExecute"]。
    模板只把清單寫入 /etc/rancher/rke2/dedicated-node-taints.txt 供
    node-attestor（1.27a）读取；实际 taint 由 attestor 在注册时设定。
  EOT
  type        = list(string)
  default     = ["node-restriction.kubernetes.io/pool=dedicated:NoSchedule"]
}

variable "gpu_install_nvidia" {
  description = "GPU 池是否在用資料模板內安裝 NVIDIA 驅動＋container toolkit（DoD 1.25）。只影響 gpu 池。"
  type        = bool
  default     = true
}
