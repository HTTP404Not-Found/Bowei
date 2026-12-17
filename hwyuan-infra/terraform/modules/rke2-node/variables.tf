# ------------------------------------------------------------------
# 0.22 RKE2 節點 Launch Template + Auto Scaling Group module（WORKPKG-HJ）
# 使用現有 AMI／instance profile／SG（本 module 不建立 IAM 資源）。
# role=control：server 模式（etcd 卷掛載、0.26 kubelet 硬化、SSM 初始化旗標）
# role=worker ：agent 模式（經內部 NLB 9345 連接 control plane）
# ASG size 可變：min_size／max_size／desired_capacity 皆為變數。
# ------------------------------------------------------------------

variable "name" {
  description = "資源名稱前綴（例：hwyuan）"
  type        = string
}

variable "role" {
  description = "節點角色：control（server）或 worker（agent）"
  type        = string
  validation {
    condition     = contains(["control", "worker"], var.role)
    error_message = "role 必須為 control 或 worker。"
  }
}

variable "ami_id" {
  description = "EC2 AMI ID（Lab：ami-07c8d811e6ed3823c，Ubuntu 24.04）"
  type        = string
}

variable "instance_type" {
  description = "EC2 執行個體類型"
  type        = string
  default     = "t3.large"
}

variable "instance_profile" {
  description = "IAM instance profile 名稱（Lab：LabInstanceProfile；本 module 不建立）"
  type        = string
}

variable "security_group_ids" {
  description = "EC2 security group ID 列表（現有 SG，例：sg-0a0ded879f15b2787）"
  type        = list(string)
}

variable "subnet_ids" {
  description = "ASG 綁定子網列表（0.22 DoD：控制節點只綁 AZ a，傳單一子網即可）"
  type        = list(string)
}

variable "min_size" {
  description = "ASG 最小实例数"
  type        = number
  default     = 1
}

variable "max_size" {
  description = "ASG 最大実例数"
  type        = number
  default     = 1
}

variable "desired_capacity" {
  description = "ASG 期望実例数（0.22 DoD 控制節點：1）"
  type        = number
  default     = 1
}

variable "health_check_type" {
  description = "ASG 健康檢查類型：EC2 或 ELB（ELB 需搭配 target_group_arns）"
  type        = string
  default     = "EC2"
  validation {
    condition     = contains(["EC2", "ELB"], var.health_check_type)
    error_message = "health_check_type 必須為 EC2 或 ELB。"
  }
}

variable "health_check_grace_period" {
  description = "ASG 健康檢查寬限期（秒）"
  type        = number
  default     = 300
}

variable "target_group_arns" {
  description = "ELB 健康檢查用 NLB target group ARN（0.21 NLB 建立後填入）"
  type        = list(string)
  default     = []
}

variable "root_volume_size_gb" {
  description = "根磁碟大小 GB（1.11 教訓：8GB 預設導致 DiskPressure）"
  type        = number
  default     = 30
}

variable "rke2_version" {
  description = "RKE2 版本（Lab 實測：v1.37.3+rke2r1；正式環境 pin 至通過驗收版本）"
  type        = string
}

variable "rke2_token" {
  description = "RKE2 集群 token（sensitive；僅 rke2_token_source=inline 時使用；用 TF_VAR_rke2_token 注入，不寫入 repo。source=ssm 時留空，token 由節點開機時自 SSM 拉取，見 WORKPKG-LJ）"
  type        = string
  sensitive   = true
  default     = ""

  validation {
    condition     = var.rke2_token_source != "inline" || var.rke2_token != ""
    error_message = "rke2_token_source=inline 時 rke2_token 不得為空（請用 TF_VAR_rke2_token 注入）。"
  }
}

variable "rke2_token_source" {
  description = "token 注入來源（WORKPKG-LJ）：inline=渲染進 user_data（現狀，token 會留在 LT/tfstate）；ssm=節點開機時從 SSM Parameter Store（SecureString）拉取，user_data 不含 token（決策：LAB 環境優先用 SSM，理由見 docs/WORKPKG-LJ.md）"
  type        = string
  default     = "inline"

  validation {
    condition     = contains(["inline", "ssm"], var.rke2_token_source)
    error_message = "rke2_token_source 只接受 inline 或 ssm。"
  }
}

variable "rke2_token_ssm_param" {
  description = "rke2_token_source=ssm 時的 SSM 參數名（SecureString；預設 /hwyuan/rke2-token，由 control 節點上 lab/rke2-token-publish.sh 發布）"
  type        = string
  default     = "/hwyuan/rke2-token"
}

variable "tls_san" {
  description = "TLS Subject Alternative Name（內部 DNS 或 NLB DNS）"
  type        = string
  default     = ""
}

variable "nlb_dns" {
  description = "內部 NLB DNS 名稱（worker 經 9345 連線；空字串代表無 NLB）"
  type        = string
  default     = ""
}

variable "etcd_vol_tag" {
  description = "etcd 資料卷 Name tag（僅 control 使用；空字串跳過卷掛載邏輯）"
  type        = string
  default     = ""
}

variable "enable_kubelet_hardening" {
  description = "是否寫入 0.26 kubelet-arg 硬化參數（control 節點）"
  type        = bool
  default     = true
}

variable "kubelet_system_reserved" {
  description = "kubelet-arg system-reserved（WORKPKG-CF.md SSM 實套驗證值）"
  type        = string
  default     = "cpu=200m,memory=500Mi,ephemeral-storage=1Gi"
}

variable "kubelet_kube_reserved" {
  description = "kubelet-arg kube-reserved（WORKPKG-CF.md SSM 實套驗證值）"
  type        = string
  default     = "cpu=200m,memory=500Mi"
}

variable "kubelet_eviction_hard" {
  description = "kubelet-arg eviction-hard（WORKPKG-CF.md 修正後：nodefs.available，非 node-filesystem.available）"
  type        = string
  default     = "nodefs.available<1Gi,imagefs.available<1Gi"
}

variable "kubelet_pod_max_pids" {
  description = "kubelet-arg pod-max-pids（WORKPKG-CF.md 修正後：pod-max-pids，非 pod-pids-limit）"
  type        = number
  default     = 4096
}

variable "ssm_init_flag" {
  description = "SSM Parameter 初始化旗標路徑（0.22 DoD；空字串跳過寫入）"
  type        = string
  default     = ""
}

variable "tags" {
  description = "額外標籤"
  type        = map(string)
  default     = {}
}

# ---- Cluster Autoscaler（WORKPKG-LH；architecture.md §12/§13）----

variable "ca_enabled" {
  description = "是否為 ASG 加上 Cluster Autoscaler 探索 tag（architecture.md §12/§13）。僅 role=worker 可開啟：控制節點 ASG 不由 CA 管理（§13）。"
  type        = bool
  default     = false

  validation {
    condition     = !var.ca_enabled || (var.role == "worker" && var.ca_cluster_name != "")
    error_message = "ca_enabled=true 僅允許 role=worker 且 ca_cluster_name 非空（architecture.md §13：控制節點 ASG 不由 CA 管理；§12：tag 鍵須與 CA manifest --node-group-auto-discovery 一致）。"
  }
}

variable "ca_cluster_name" {
  description = "CA 探索 tag 第二段（k8s.io/cluster-autoscaler/<name> 與 kubernetes.io/cluster/<name>）；須與 gitops cluster-autoscaler manifest 的 --node-group-auto-discovery tag 一致。正式環境＝hwyuan-prod（architecture §12）；Lab＝hwyuan-lab（WORKPKG-LH 定案）。"
  type        = string
  default     = ""
}