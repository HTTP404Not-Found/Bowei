variable "region" {
  description = "AWS region（正式環境預設 us-west-2，與 lab-cluster 一致）"
  type        = string
  default     = "us-west-2"
}

variable "name_prefix" {
  type    = string
  default = "hwyuan"
}

variable "cluster_name" {
  description = "Kubernetes cluster 名称（子網 tag kubernetes.io/cluster/<name> 用；ELB discovery 前置條件）"
  type        = string
  default     = "hwyuan"
}

variable "subnet_ids" {
  description = "CCM 可掛 ELB 的子網清单（正式環境：內部 NLB 用 internal subnet；公网 NLB 用 public subnet）"
  type        = list(string)
  default     = []
}

variable "internal_elb" {
  description = "true → tag kubernetes.io/role/internal-elb=1；false → kubernetes.io/role/elb=1（WORKPKG-C §10：0.21 同款 internal NLB 或公网 NLB）"
  type        = bool
  default     = true
}

variable "node_role_name" {
  description = "控制節點 IAM role 名称（掛 CCM policy）；空字串＝只建 policy 不 attachment（正式環境自建 rke2-node role，見 0.24/WORKPKG-C §11）"
  type        = string
  default     = ""
}

variable "tags" {
  type    = map(string)
  default = {}
}
