# 0.20a EC2 Image Builder AMI 管線變數
#
# DoD（tasks.md 0.20a）：Ubuntu 24.04 Linux AMI 內含鎖定版 RKE2、airgap 映像
# tarball、ecr-credential-provider（放在 RKE2 預設目錄）；每次建置跑漏洞掃描
# 並產生版本號；Launch Template 以參數選 AMI。
#
# 只寫程式碼、未 apply。Learner Lab 不能建 IAM role，instance_profile_name
# 必須指向已存在、具 Image Builder  perms 的 role（見 README）。

variable "name_prefix" {
  description = "資源名稱前綴"
  type        = string
  default     = "hwyuan"
}

variable "rke2_version" {
  description = "鎖定的 RKE2 版本（例：v1.31.5+rke2r1）；與 lab-cluster var.rke2_version 一致，元件下載 URL 以此組出"
  type        = string
}

variable "rke2_download_base_url" {
  description = "RKE2 release 下載 base URL（airgap 模式不靠节点連外時可改指内部 mirror）"
  type        = string
  default     = "https://github.com/rancher/rke2/releases/download"
}

variable "parent_image_ssm_parameter" {
  description = "Ubuntu 24.04 官方 AMI 的 SSM 參數路徑（Canonical publishes）；us-west-2 实测 24.04 current 僅發布 ebs-gp3（ebs-gp2 路徑 ParameterNotFound），故預設 gp3"
  type        = string
  default     = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

variable "ecr_provider_version" {
  description = "ecr-credential-provider 版本號（例：v0.13.0）"
  type        = string
}

variable "ecr_provider_download_url" {
  description = <<-EOT
    ecr-credential-provider 二進位下載 URL。
    【不確定】awslabs 未發布獨立二進位（官方 EKS AMI 從內部 S3 取，見
    awslabs/amazon-eks-ami#1303）；社群 fork dntosas/ecr-credential-provider
    有 Linux amd64 建置產物。正式環境前需確認來源與雜湊，建議加 sha256 驗證。
  EOT
  type        = string
}

variable "ecr_provider_bin_dir" {
  description = "ecr-credential-provider 放置目錄（RKE2 image-credential-provider-bin-dir 預設位置的Sibling，依 RKE2 官方 server config 文件；【不確定】實際預設值以 rke2 --help 輸出為準）"
  type        = string
  default     = "/var/lib/rancher/credentialprovider/bin"
}

variable "root_volume_size_gb" {
  description = " builder instance 根磁碟大小（GB）；RKE2 binary + airgap images tarball 需要額外空間"
  type        = number
  default     = 30
}

variable "instance_profile_name" {
  description = "Image Builder build instance 的 IAM instance profile（Learner Lab 不能建 role，需先以既有权限 role 或正式環境另行建立；需含 AmazonImageBuilderLoggingPolicy + SSM + ECR pull 等）"
  type        = string
}

variable "subnet_id" {
  description = "Build instance 所在 subnet（建議私有 subnet＋NAT，或公有 subnet；builder 需連外下載 release 與掃描）"
  type        = string
}

variable "security_group_ids" {
  description = "Build instance 的 security group ID 清單"
  type        = list(string)
  default     = []
}

variable "instance_types" {
  description = "Build instance 機器類型"
  type        = list(string)
  default     = ["m5.large"]
}

variable "enable_image_scanning" {
  description = "每次建置是否跑漏洞掃描（0.20a DoD 要求；需 EC2 Image Builder 服务授權，Learner Lab 是否可用【不確定】）"
  type        = bool
  default     = true
}

variable "image_tests_enabled" {
  description = "是否跑 image tests（本管線未附 test document，預設关闭）"
  type        = bool
  default     = false
}

variable "schedule_expression" {
  description = "定期重建排程（含 cron() 包装，例：\"cron(0 4 ? * SUN *)\"）；null＝只手動或按需觸發"
  type        = string
  default     = null
}

variable "terminate_instance_on_failure" {
  description = "建置失敗時是否終止 build instance"
  type        = bool
  default     = true
}

variable "http_put_response_hop_limit" {
  description = "Build instance IMDS hop limit（builder 本體用 2；注意與 0.20 节点 Launch Template 的 DoD hop limit 1 是不同物件）"
  type        = number
  default     = 2
}

variable "distribution_region" {
  description = "AMI 分发目标 region（【不確定】依 0.2 Region 決策；lab 節點若在 us-west-2 則填 us-west-2）"
  type        = string
  default     = "us-west-2"
}

variable "ssm_parameter_name" {
  description = "把最新 AMI id 寫入的 SSM 參數名，供 Launch Template（lab-cluster var.ami_id）以參數選 AMI"
  type        = string
  default     = "/hwyuan/rke2-ami/latest-ami-id"
}