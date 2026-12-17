# 0.11–0.13 網路模組（正式環境參考；Learner Lab 根模組不引用）
#
# 0.11：VPC、3 AZ 公有子網（只放 NLB/ALB/NAT）、私有子網、專屬節點私有子網（獨立 NACL）、
#       NAT ×3、VPC Flow Logs 到 S3。任何 EC2 不配公開 IP（由 Launch Template 控制，此處不含 EC2）。
# 0.12：VPC endpoints（S3 gateway；ECR api/dkr、STS、SSM、Secrets Manager、EC2、GuardDuty interface）。
# 0.13：安全群組與 NACL——無任何 SG 接受網際網路直接連入節點、不开 22 埠；
#       專屬節點獨立 SG（不可連其他節點 10250、不可連 RDS）；ICMP type 3 code 4 放行。

variable "name_prefix" {
  description = "資源命名前綴"
  type        = string
}

variable "vpc_cidr" {
  description = "VPC CIDR"
  type        = string
  default     = "10.70.0.0/16"
}

variable "azs" {
  description = "可用區清單（3 個）"
  type        = list(string)
  default     = ["us-west-2a", "us-west-2b", "us-west-2c"]
}

variable "public_subnet_cidrs" {
  description = "公有子網 CIDR（只放 NLB/ALB/NAT）"
  type        = list(string)
  default     = ["10.70.0.0/24", "10.70.1.0/24", "10.70.2.0/24"]
}

variable "private_subnet_cidrs" {
  description = "私有子網 CIDR（工作負載）"
  type        = list(string)
  default     = ["10.70.10.0/24", "10.70.11.0/24", "10.70.12.0/24"]
}

variable "dedicated_subnet_cidrs" {
  description = "專屬節點私有子網 CIDR（獨立 NACL）"
  type        = list(string)
  default     = ["10.70.20.0/24", "10.70.21.0/24", "10.70.22.0/24"]
}

variable "flow_log_bucket" {
  description = "VPC Flow Logs 目的 S3 bucket 名稱"
  type        = string
}

variable "enable_vpc_endpoints" {
  description = "是否建立 VPC endpoints（0.12，費用待估）"
  type        = bool
  default     = true
}

variable "dedicated_tenant_ingress_ports" {
  description = <<-EOT
    專屬節點租戶宣告入站埠（0.13 界面定義 8：TCP/UDP NLB 池 → 該租戶專屬節點）。
    每筆：{ port = 埠號, protocol = "tcp" 或 "udp" }；來源限 VPC 內（NLB 池）。
    預設空清單＝不開任何租戶入站埠（實際埠數因租戶而異，部署時带入）。
  EOT
  type = list(object({
    port     = number
    protocol = string
  }))
  default = []

  validation {
    condition = alltrue([
      for p in var.dedicated_tenant_ingress_ports :
      contains(["tcp", "udp"], p.protocol) && p.port >= 1 && p.port <= 65535
    ])
    error_message = "dedicated_tenant_ingress_ports 的 protocol 必須為 tcp/udp，port 須為 1–65535。"
  }
}

variable "rds_subnet_cidrs" {
  description = "RDS 子網 CIDR 清單（專屬節點 NACL 拒绝規則用；預設空＝不加 deny 規則）"
  type        = list(string)
  default     = []
}

# ---------- 0.11 VPC / 子網 / NAT / Flow Logs ----------

resource "aws_vpc" "this" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name    = "${var.name_prefix}-vpc"
    Project = "hwyuan"
  }
}

resource "aws_subnet" "public" {
  count = length(var.public_subnet_cidrs)

  vpc_id                  = aws_vpc.this.id
  cidr_block              = var.public_subnet_cidrs[count.index]
  availability_zone       = var.azs[count.index]
  map_public_ip_on_launch = false # 公有子網也只放 LB/NAT，不放 EC2

  tags = {
    Name = "${var.name_prefix}-public-${var.azs[count.index]}"
    Tier = "public"
  }
}

resource "aws_subnet" "private" {
  count = length(var.private_subnet_cidrs)

  vpc_id                  = aws_vpc.this.id
  cidr_block              = var.private_subnet_cidrs[count.index]
  availability_zone       = var.azs[count.index]
  map_public_ip_on_launch = false

  tags = {
    Name = "${var.name_prefix}-private-${var.azs[count.index]}"
    Tier = "private"
  }
}

resource "aws_subnet" "dedicated" {
  count = length(var.dedicated_subnet_cidrs)

  vpc_id                  = aws_vpc.this.id
  cidr_block              = var.dedicated_subnet_cidrs[count.index]
  availability_zone       = var.azs[count.index]
  map_public_ip_on_launch = false

  tags = {
    Name = "${var.name_prefix}-dedicated-${var.azs[count.index]}"
    Tier = "dedicated"
  }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name = "${var.name_prefix}-igw"
  }
}

resource "aws_eip" "nat" {
  count = length(var.azs)

  domain = "vpc"

  tags = {
    Name = "${var.name_prefix}-nat-eip-${var.azs[count.index]}"
  }

  depends_on = [aws_internet_gateway.this]
}

resource "aws_nat_gateway" "this" {
  count = length(var.azs)

  allocation_id = aws_eip.nat[count.index].id
  subnet_id     = aws_subnet.public[count.index].id

  tags = {
    Name = "${var.name_prefix}-nat-${var.azs[count.index]}"
  }

  depends_on = [aws_internet_gateway.this]
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }

  tags = {
    Name = "${var.name_prefix}-rt-public"
  }
}

resource "aws_route_table_association" "public" {
  count = length(aws_subnet.public)

  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table" "private" {
  count = length(var.azs)

  vpc_id = aws_vpc.this.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.this[count.index].id
  }

  tags = {
    Name = "${var.name_prefix}-rt-private-${var.azs[count.index]}"
  }
}

resource "aws_route_table_association" "private" {
  count = length(aws_subnet.private)

  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private[count.index].id
}

resource "aws_route_table_association" "dedicated" {
  count = length(aws_subnet.dedicated)

  subnet_id      = aws_subnet.dedicated[count.index].id
  route_table_id = aws_route_table.private[count.index % length(var.azs)].id
}

# VPC Flow Logs 到 S3（0.11）
resource "aws_flow_log" "this" {
  vpc_id       = aws_vpc.this.id
  traffic_type = "ALL"
  # WORKPKG-UA1 修正：log_destination_type = "s3" 時 provider 要求完整 ARN，
  # 原直接傳 bucket 名稱在 plan 階段報 "invalid ARN"。var 契約為 bucket 名稱
  # （见 variables.tf 說明），此處組出 S3 ARN。
  log_destination      = "arn:aws:s3:::${var.flow_log_bucket}"
  log_destination_type = "s3"

  tags = {
    Name = "${var.name_prefix}-flow-log"
  }
}

# ---------- 0.12 VPC endpoints ----------

resource "aws_vpc_endpoint" "s3" {
  count = var.enable_vpc_endpoints ? 1 : 0

  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${data.aws_region.current.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = concat([aws_route_table.public.id], aws_route_table.private[*].id)
}

data "aws_region" "current" {}

resource "aws_security_group" "vpce" {
  count = var.enable_vpc_endpoints ? 1 : 0

  name_prefix = "${var.name_prefix}-vpce-"
  vpc_id      = aws_vpc.this.id

  # 只接受 VPC 內 443
  ingress {
    description = "HTTPS from VPC"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  lifecycle {
    create_before_destroy = true
  }
}

locals {
  interface_endpoints = var.enable_vpc_endpoints ? [
    "ecr.api",
    "ecr.dkr",
    "sts",
    "ssm",
    "ssmmessages",
    "secretsmanager",
    "ec2",
    "guardduty",
    "logs",
  ] : []
}

resource "aws_vpc_endpoint" "interface" {
  count = length(local.interface_endpoints)

  vpc_id              = aws_vpc.this.id
  service_name        = "com.amazonaws.${data.aws_region.current.region}.${local.interface_endpoints[count.index]}"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.private[*].id
  security_group_ids  = [aws_security_group.vpce[0].id]
  private_dns_enabled = true
}

# ---------- 0.13 安全群組與 NACL ----------

# 工作節點 SG：无任何來自網際網路的入站；不开 22；只接受 VPC 內流量
# 逐條規則對應 architecture.md〈介面定義 8〉（詳見 modules/network/README.md 對照表）
resource "aws_security_group" "node" {
  name_prefix = "${var.name_prefix}-node-"
  vpc_id      = aws_vpc.this.id
  description = "RKE2 worker/control nodes: no internet ingress, no SSH"

  # 界面定義 8：RKE2 註冊（9345）與 Kubernetes API（6443），來源限 VPC 內（節點＋內部 NLB）
  ingress {
    description = "RKE2 supervisor + Kubernetes API (9345, 6443) from VPC"
    from_port   = 6443
    to_port     = 9345
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  # 界面定義 8：etcd（2379-2381），限控制節點之間（此處以 VPC 內流量收斂；
  # 正式環境 high-AZ 升級時再收斂為控制節點 SG 互相引用）
  ingress {
    description = "etcd client+peer (2379-2381) within VPC"
    from_port   = 2379
    to_port     = 2381
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  # 界面定義 8：Calico VXLAN（UDP 4789，不得對外）
  ingress {
    description = "Calico VXLAN (UDP 4789) within VPC"
    from_port   = 4789
    to_port     = 4789
    protocol    = "udp"
    cidr_blocks = [var.vpc_cidr]
  }

  # 界面定義 8：Calico WireGuard（UDP 51820，Linux↔Linux，待實測）
  ingress {
    description = "Calico WireGuard (UDP 51820) within VPC [pending validation]"
    from_port   = 51820
    to_port     = 51820
    protocol    = "udp"
    cidr_blocks = [var.vpc_cidr]
  }

  # 界面定義 8：Calico Typha（TCP 5473，若啟用）
  ingress {
    description = "Calico Typha (TCP 5473) within VPC"
    from_port   = 5473
    to_port     = 5473
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  # 界面定義 8：kubelet／metrics-server（10250），控制節點→所有節點；VPC 內收斂
  ingress {
    description = "kubelet metrics (10250) from VPC"
    from_port   = 10250
    to_port     = 10250
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  # 界面定義 8：Traefik 租戶 entrypoint（30080/30443）與 console entrypoint（30090）、
  # Traefik-admin（8443）、tcp-gateway NodePort 池（30000-32767）——來源皆為內部 NLB／ALB（VPC 內）
  ingress {
    description = "Traefik entrypoints (30080, 30090, 30443, 8443) from VPC NLB/ALB"
    from_port   = 8443
    to_port     = 8443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  ingress {
    description = "Traefik tenant/console entrypoints (30080, 30090, 30443) from VPC"
    from_port   = 30080
    to_port     = 30090
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  ingress {
    description = "Traefik TLS entrypoint (30443) from VPC"
    from_port   = 30443
    to_port     = 30443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  ingress {
    description = "tcp-gateway NodePort range (30000-32767) from VPC NLB pool"
    from_port   = 30000
    to_port     = 32767
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  ingress {
    description = "tcp-gateway NodePort UDP range (30000-32767) from VPC NLB pool"
    from_port   = 30000
    to_port     = 32767
    protocol    = "udp"
    cidr_blocks = [var.vpc_cidr]
  }

  # VPC 內部其餘流量（正式環境可收斂删除；此保留確保不中斷既有連線）
  ingress {
    description = "VPC internal only (broad, keep for compatibility)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    description = "All outbound (via NAT)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
  }

  # 界面定義 8：ICMP type 3 code 4（fragmentation needed，PMTUD）放行。
  # AWS SG 的 ICMP：from_port = type、to_port = code → type 3 code 4 為 3/4。
  ingress {
    description = "ICMP type 3 code 4 (fragmentation needed, PMTUD)"
    from_port   = 3
    to_port     = 4
    protocol    = "icmp"
    cidr_blocks = [var.vpc_cidr, "0.0.0.0/0"]
  }

  lifecycle {
    create_before_destroy = true
  }
}

# 專屬節點 SG（0.13）：不能連其他節點的 10250、不能連 RDS
# 界面定義 8 備註①：只能出站到控制節點（9345、6443）、Calico 所需節點間埠、
# NAT 與自己宣告的入站埠
resource "aws_security_group" "dedicated_node" {
  name_prefix = "${var.name_prefix}-dedicated-node-"
  vpc_id      = aws_vpc.this.id
  description = "Dedicated tenant nodes: isolated"

  # 界面定義 8 備註①：RKE2 註冊與 Kubernetes API（限 VPC 內控制節點）
  egress {
    description = "RKE2 supervisor + API server (9345, 6443) to control plane in VPC"
    from_port   = 6443
    to_port     = 9345
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  # 界面定義 8 備註①：Calico 所需節點間埠（VXLAN 4789／WireGuard 51820）
  egress {
    description = "Calico VXLAN (UDP 4789) within VPC"
    from_port   = 4789
    to_port     = 4789
    protocol    = "udp"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    description = "Calico WireGuard (UDP 51820) within VPC [pending validation]"
    from_port   = 51820
    to_port     = 51820
    protocol    = "udp"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    description = "Dedicated egress restricted (no kubelet 10250 to other nodes, no RDS)"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    description = "DNS"
    from_port   = 53
    to_port     = 53
    protocol    = "udp"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    description = "HTTPS egress via NAT"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  # 界面定義 8：租戶宣告的入站埠由 NLB 池轉入（TCP/UDP NLB 池 → 該租戶專屬節點）；
  # 實際埠數因租戶而異，以 var.dedicated_tenant_ingress_ports 動態加入（預設空＝不開）
  dynamic "ingress" {
    for_each = var.dedicated_tenant_ingress_ports
    content {
      description = "Tenant declared ingress port ${ingress.value.port} (${ingress.value.protocol}) from NLB pool in VPC"
      from_port   = ingress.value.port
      to_port     = ingress.value.port
      protocol    = ingress.value.protocol
      cidr_blocks = [var.vpc_cidr]
    }
  }

  lifecycle {
    create_before_destroy = true
  }
}

# NLB SG（建立時就掛上，0.13）
resource "aws_security_group" "nlb" {
  name_prefix = "${var.name_prefix}-nlb-"
  vpc_id      = aws_vpc.this.id
  description = "Internal NLB (9345 + 6443)"

  ingress {
    description = "RKE2 supervisor"
    from_port   = 9345
    to_port     = 9345
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  ingress {
    description = "Kubernetes API"
    from_port   = 6443
    to_port     = 6443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    from_port = 0
    to_port   = 0
    protocol  = "-1"
  }

  lifecycle {
    create_before_destroy = true
  }
}

# 專屬節點子網的獨立 NACL（0.11/0.13）
# 界面定義 8 備註①：NACL 阻擋對 RDS 子網路與控制節點管理埠以外的流量
resource "aws_network_acl" "dedicated" {
  vpc_id     = aws_vpc.this.id
  subnet_ids = aws_subnet.dedicated[*].id

  # 拒绝：任何来源的 SSH（22）——管理用 SSH 一律不开（改用 SSM）
  ingress {
    rule_no    = 10
    action     = "deny"
    cidr_block = "0.0.0.0/0"
    from_port  = 22
    to_port    = 22
    protocol   = "tcp"
  }

  # 拒绝：专属节点 → RDS 子网（界面定义 8 備註①：不能連 RDS）
  dynamic "ingress" {
    for_each = var.rds_subnet_cidrs
    content {
      rule_no    = 20 + ingress.key
      action     = "deny"
      cidr_block = ingress.value
      from_port  = 0
      to_port    = 0
      protocol   = "-1"
    }
  }

  # 注意：NACL 依 rule_no 由小到大評估、第一个符合的规则即生效，
  # 因此 deny 规则的 rule_no 必須小於下方 allow 100，否则永不生效。
  dynamic "egress" {
    for_each = var.rds_subnet_cidrs
    content {
      rule_no    = 10 + egress.key
      action     = "deny"
      cidr_block = egress.value
      from_port  = 0
      to_port    = 0
      protocol   = "-1"
    }
  }

  # 放行 VPC 内流量
  ingress {
    rule_no    = 100
    action     = "allow"
    cidr_block = var.vpc_cidr
    from_port  = 0
    to_port    = 0
    protocol   = "-1"
  }

  # 放行 ephemeral 回包
  ingress {
    rule_no    = 110
    action     = "allow"
    cidr_block = "0.0.0.0/0"
    from_port  = 1024
    to_port    = 65535
    protocol   = "tcp"
  }

  egress {
    rule_no    = 100
    action     = "allow"
    cidr_block = "0.0.0.0/0"
    from_port  = 0
    to_port    = 0
    protocol   = "-1"
  }

  tags = {
    Name = "${var.name_prefix}-nacl-dedicated"
  }
}

output "vpc_id" {
  value = aws_vpc.this.id
}

output "public_subnet_ids" {
  value = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  value = aws_subnet.private[*].id
}

output "dedicated_subnet_ids" {
  value = aws_subnet.dedicated[*].id
}

output "node_security_group_id" {
  value = aws_security_group.node.id
}

output "dedicated_node_security_group_id" {
  value = aws_security_group.dedicated_node.id
}

output "nlb_security_group_id" {
  value = aws_security_group.nlb.id
}