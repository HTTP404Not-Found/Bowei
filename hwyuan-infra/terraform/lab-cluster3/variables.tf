# 任務 2.29（選做）：三控制節點升級 — hwyuan-infra/terraform/lab-cluster3
# 設計依據：docs/evaluations/three-control-nodes.md（WORKPKG-R 產出）
# ⚠️ 本目錄為 architecture-as-code 骨架，**不 apply、不動現有 lab-cluster/**。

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

variable "control_subnet_ids" {
  description = "控制節點子網清單：3 個、分屬 3 個 AZ（a 既有、b／c 新增），每 subnet 1 台控制節點"
  type        = list(string)

  validation {
    condition     = length(var.control_subnet_ids) == 3
    error_message = "三控制節點方案需要恰好 3 個控制節點子網（跨 3 個 AZ）。"
  }
}

variable "worker_subnet_ids" {
  description = "工作節點子網清單（跨 AZ；3 worker）"
  type        = list(string)
  default     = []
}

variable "ami_id" {
  description = "RKE2 AMI（Ubuntu 24.04；Lab 實測 ami-07c8d811e6ed3823c）"
  type        = string
}

variable "instance_type" {
  description = "控制節點機型（decisions.md 第 16 項：Learner Lab 降級 t3.large／m6i.large 等級【推定】）"
  type        = string
  default     = "t3.large"
}

variable "worker_instance_type" {
  type    = string
  default = "t3.large"
}

variable "instance_profile" {
  description = "EC2 instance profile（正式環境為自建 rke2-node role，含 etcd-s3 權限）"
  type        = string
}

variable "security_group_ids" {
  description = <<-EOT
    節點 SG（需含：same-SG 全流量、9345/6443 來自內部 NLB SG、
    2379-2380 etcd client/peer 僅限控制節點 SG 之間）。
    三控制節點關鍵要求：2379-2380 的 source 必須是控制節點 SG 本身，
    不可對 worker SG 或 0.0.0.0/0 開放（three-control-nodes.md §3 第 4 點）。
  EOT
  type        = list(string)
}

variable "rke2_version" {
  description = "RKE2 版本（0.3 定案 pin；Lab 實測 v1.37.3+rke2r1）"
  type        = string
  default     = "v1.31.5+rke2r1"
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
  description = "內部 NLB DNS（0.21 產出後回填；worker 與加入型控制節點以此連線 control plane）"
  type        = string
  default     = ""
}

variable "etcd_volume_size_gb" {
  description = "每台控制節點的 etcd 專用資料卷大小（3 台各一顆，見 main.tf）"
  type        = number
  default     = 20
}

variable "worker_disk_size_gb" {
  description = "工作節點根磁碟（1.11 教訓：8GB 預設值不足；WORKPKG-RC5：30G 仍不足，實測 77% → 60G）"
  type        = number
  default     = 60
}

variable "control_desired_capacity" {
  description = <<-EOT
    控制節點 ASG 期望數量。正式上線建議「滾動逐步」：
    先 apply desired=1（首台 bootstrap）→ 確認 NLB/etcd 健康 →
    改 2 → 確認 → 改 3（three-control-nodes.md §4：避免一次性變更 quorum）。
    骨架 validate 用 default 3；直接 3 台同時開機有多重 bootstrap 風險
    （join 探測超時前集群尚未就緒），故不建議一次到位。
  EOT
  type        = number
  default     = 3

  validation {
    condition     = var.control_desired_capacity >= 1 && var.control_desired_capacity <= 3
    error_message = "control_desired_capacity 必須在 1–3 之間（三控制節點方案）。"
  }
}

variable "worker_desired_capacity" {
  description = "工作節點期望數量（3 worker）"
  type        = number
  default     = 3
}

variable "tags" {
  type    = map(string)
  default = {}
}