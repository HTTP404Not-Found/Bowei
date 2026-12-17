# ------------------------------------------------------------------
# Cluster Autoscaler IAM policy（architecture.md §9：irsa-cluster-autoscaler
# 「限本叢集 tag 的 ASG」）。
#
# 權限依據：CA AWS cloudprovider 實際呼叫面（v1.35.0，docker --help 與
# CA AWS cloudprovider README 核對）：
#   - autoscaling：DescribeAutoScalingGroups／DescribeAutoScalingInstances／
#     DescribeLifecycleHooks（探索與健康檢查）、SetDesiredCapacity／
#     UpdateAutoScalingGroup（扩容）、TerminateInstanceInAutoScalingGroup（縮容）、
#     EnterStandby／ExitStandby（lifecycle hook 處理）
#   - ec2：DescribeInstances／DescribeInstanceTypes／DescribeAvailabilityZones／
#     DescribeSubnets（節點→執行個體對應與 AZ 模擬）
# 未含 elasticloadbalancing：CA 不调用 ELB API（上游部分範例 policy 有含
# Describe*；如正式環境 CA 報 ELB 權限錯誤再补，見 docs/WORKPKG-LH.md）。
# ASG 操作以 ARN pattern 限縮：autoscaling 多數 action 不支援 resource tag
# condition，以名稱 pattern 落实 §9「限本叢集 tag 的 ASG」意圖；ec2 describe
# 為唯读且資源層級無法限縮，採 *。
# ------------------------------------------------------------------

data "aws_iam_policy_document" "ca" {
  statement {
    sid    = "AutoScalingOpsForHwyuanAsgs"
    effect = "Allow"
    actions = [
      "autoscaling:DescribeAutoScalingGroups",
      "autoscaling:DescribeAutoScalingInstances",
      "autoscaling:DescribeLifecycleHooks",
      "autoscaling:SetDesiredCapacity",
      "autoscaling:UpdateAutoScalingGroup",
      "autoscaling:TerminateInstanceInAutoScalingGroup",
      "autoscaling:EnterStandby",
      "autoscaling:ExitStandby",
    ]
    resources = [
      "arn:aws:autoscaling:${var.region}:${var.account_id}:autoScalingGroup:*:autoScalingGroupName/${var.asg_name_pattern}",
    ]
  }

  statement {
    sid    = "Ec2Describe"
    effect = "Allow"
    actions = [
      "ec2:DescribeInstances",
      "ec2:DescribeInstanceTypes",
      "ec2:DescribeAvailabilityZones",
      "ec2:DescribeSubnets",
    ]
    resources = ["*"]
  }
}

# 信任政策（骨架）：EC2 principal（節點 role 模式；Lab 現況即此模式：CA pod
# 經 IMDS 用節點 role，rke2-node LT hop limit=2 允許容器取用）。
# 正式環境自架 IRSA（architecture 行 66 pod-identity-webhook、行 815
# kube-apiserver-arg service-account-issuer【待實測】）就緒後，應改为 OIDC
# Federated principal：
#   principals { type = "Federated", identifiers = [oidc_provider_arn] }
#   condition  { test = "StringEquals", variable = "<issuer-url>:sub",
#                values = ["system:serviceaccount:kube-system:cluster-autoscaler"] }
data "aws_iam_policy_document" "ca_assume_role" {
  statement {
    sid     = "AssumeRoleForEc2"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_policy" "ca" {
  count       = var.create_iam ? 1 : 0
  name        = "hwyuan-cluster-autoscaler"
  description = "Cluster Autoscaler：限 hwyuan-* ASG 的 autoscaling 操作與 ec2 describe（architecture §9/§12；WORKPKG-LH）"
  policy      = data.aws_iam_policy_document.ca.json
}

resource "aws_iam_role" "ca" {
  count                = var.create_iam ? 1 : 0
  name                 = "irsa-cluster-autoscaler" # architecture §9 角色名；IRSA trust 待自架 IRSA 就緒後置換（見上）
  assume_role_policy   = data.aws_iam_policy_document.ca_assume_role.json
  max_session_duration = 3600
}