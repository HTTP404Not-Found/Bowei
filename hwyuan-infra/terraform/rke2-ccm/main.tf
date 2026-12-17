# ------------------------------------------------------------------
# 0.27 CCM IAM policy（掛在控制節點 instance profile／node role）
#
# 說明：RKE2 內建 cloud-controller-manager 以 static pod 跑在控制節點上，
#       使用節點自身的 EC2 instance credentials（IMDSv2），**不是 IRSA**；
#       IRSA 只适用于叢集內需要 AWS 权限的工作負載 Pod（另案）。
#       因此本 policy 的目标是 node role，而非 service account。
# ------------------------------------------------------------------
resource "aws_iam_policy" "ccm" {
  name        = "${var.name_prefix}-rke2-ccm"
  description = "RKE2 built-in cloud-controller-manager (AWS): NLB/ELB provisioning + EC2 discovery (0.27, WORKPKG-LG)"
  policy      = file("${path.module}/ccm-policy.json")

  tags = merge(var.tags, {
    Component = "rke2-ccm"
    Task      = "0.27"
  })
}

# 掛到既有節點 role（正式環境自建 rke2-node role；Lab 沿用 LabInstanceProfile 但 Lab 不启用 CCM）
resource "aws_iam_role_policy_attachment" "ccm_node" {
  count      = var.node_role_name != "" ? 1 : 0
  role       = var.node_role_name
  policy_arn = aws_iam_policy.ccm.arn
}

# ------------------------------------------------------------------
# 子網 ELB discovery tags（kubernetes cloud-provider-aws 前置條件）
# CCM 建 NLB 時靠這些 tags 揀子網；缺 tag → CreateLoadBalancer 失敗或挑錯子網。
# ------------------------------------------------------------------
resource "aws_ec2_tag" "subnet_cluster" {
  for_each    = toset(var.subnet_ids)
  resource_id = each.value
  key         = "kubernetes.io/cluster/${var.cluster_name}"
  value       = "shared" # 多叢集共用子網；專屬子網可改 "owned"
}

resource "aws_ec2_tag" "subnet_elb_role" {
  for_each    = toset(var.subnet_ids)
  resource_id = each.value
  key         = var.internal_elb ? "kubernetes.io/role/internal-elb" : "kubernetes.io/role/elb"
  value       = "1"
}
