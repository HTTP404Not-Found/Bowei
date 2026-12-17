# modules/network — 0.13 安全群組與 NACL（〈介面定義 8〉逐條對照）

> 來源：`plan/docs/architecture.md`〈介面定義 8〉（行 851 起，13 列規則＋3 條備註）。
> 本表逐條對照 `modules/network/main.tf` 的實際資源與規則。Learner Lab 根模組不引用本模組
> （Lab 用 default VPC），故本模組為正式環境參考實作。

## SG/NACL 資源清單

| 資源 | 內容 |
|---|---|
| `aws_security_group.node` | 工作／控制節點：无任何來自網際網路的入站、不开 22 埠；只接受 VPC 內流量 |
| `aws_security_group.dedicated_node` | 專屬節點：獨立 SG；egress 限控制節點（9345/6443）、Calico（4789/51820）、DNS、NAT；租戶宣告埠以 `var.dedicated_tenant_ingress_ports` 动态加入 |
| `aws_security_group.nlb` | 內部 NLB：建立時就掛上（9345＋6443 ingress 限 VPC） |
| `aws_network_acl.dedicated` | 專屬節點子網獨立 NACL：deny SSH（22）、deny RDS 子網（`var.rds_subnet_cidrs`）、放行 VPC 內流量與 ephemeral 回包 |

## 〈介面定義 8〉13 列逐條對照

| # | 協定/連接埠 | 來源 → 目的 | 用途 | 本模組對應 | 狀態 |
|---|---|---|---|---|---|
| 1 | TCP 9345、6443 | 所有節點、內部 NLB → 控制節點 | RKE2 註冊、K8s API | `node` SG ingress 6443–9345（VPC）；`nlb` SG ingress 9345＋6443（VPC） | ✅ |
| 2 | TCP 2379–2381 | 控制節點本機（升級高可用時控制節點之間） | etcd | `node` SG ingress 2379–2381（VPC 收斂；high-AZ 時再收斂為控制節點 SG 互引） | ✅（收斂） |
| 3 | UDP 4789 | Linux/Windows 節點 ↔ 節點 | Calico VXLAN（不得對外） | `node` SG ingress UDP 4789（VPC） | ✅ |
| 4 | UDP 51820 | Linux 節點 ↔ Linux 節點 | Calico WireGuard `[待實測]` | `node` SG ingress UDP 51820（VPC，標記 pending validation） | ✅（待實測） |
| 5 | TCP 5473 | 所有節點 → Typha | Calico Typha（若啟用） | `node` SG ingress TCP 5473（VPC） | ✅ |
| 6 | TCP 10250 | 控制節點 → 所有節點 | kubelet、metrics-server；專屬節點之間與專屬→其他節點不開 | `node` SG ingress 10250（VPC）；`dedicated_node` SG **無** 10250 ingress/egress | ✅ |
| 7 | TCP 30080/30443 | 公網 NLB → 工作節點 | Traefik 租戶 entrypoint | `node` SG ingress 30080–30090＋30443（VPC；公網 NLB 在 VPC 內，來源即 VPC） | ✅ |
| 8 | TCP 30090 | console ALB → 工作節點 | Traefik console entrypoint | `node` SG ingress 30080–30090（VPC） | ✅ |
| 9 | TCP 8443 | ALB → 控制節點 | Traefik-admin（營運後台，HTTPS） | `node` SG ingress 8443（VPC） | ✅ |
| 10 | TCP/UDP 30000–32767 | TCP/UDP NLB 池 → 工作節點 | tcp-gateway NodePort | `node` SG ingress 30000–32767 TCP＋UDP（VPC） | ✅ |
| 11 | ICMP type 3 code 4 | VPC 內與網際網路 → 所有節點 | PMTUD | `node` SG ingress icmp from_port=3（type）、to_port=4（code）、cidr 含 VPC＋0.0.0.0/0 | ✅ |
| 12 | 租戶宣告的連接埠 | TCP/UDP NLB 池 → 該租戶專屬節點 | 專屬方案對外服務（不接受網際網路直接連入） | `dedicated_node` SG dynamic ingress（`var.dedicated_tenant_ingress_ports`，預設空＝不開；來源限 VPC NLB 池） | ✅（部署時带入） |
| 13 | 任何埠 | 網際網路 → 任何節點 | **一律拒絕**；節點無公開 IP、SSH 不开（改用 SSM） | 所有節點 SG 无 0.0.0.0/0 ingress（僅 #11 ICMP PMTUD）；`dedicated` NACL rule 10 deny TCP 22 | ✅ |

## 3 條備註對照

| 備註 | 內容 | 本模組對應 | 狀態 |
|---|---|---|---|
| ① | 專屬節點使用獨立安全群組與子網路；只能出站到控制節點（9345、6443）、Calico 所需節點間埠、NAT 與自己宣告的入站埠；子網路 NACL 阻擋對 RDS 子網路與控制節點管理埠以外的流量 | `dedicated_node` SG（egress 限 6443–9345、4789、51820、443、53）；`dedicated` 子網＋獨立 NACL（deny RDS `var.rds_subnet_cidrs`、deny 22） | ✅ |
| ② | 控制節點 SG 不接受任何來自網際網路的入站；租戶流量只到工作節點 | `node` SG 无網際網路 ingress；租戶 entrypoint（#7、#12）来源限 VPC 內 NLB/ALB | ✅ |
| ③ | NLB 的安全群組只能在建立時指定，Terraform 建立 NLB 時就要掛上 | `aws_security_group.nlb` 為獨立資源，由 `output.nlb_security_group_id` 匯出，供建立 NLB 的根模組（如 `lab-cluster/`）掛上 | ✅（掛載端见 WORKPKG-AI.md 未解決事項） |

## 已知差異與待辦

1. **`node` SG 保留 VPC 全通規則**（`protocol = "-1"`、來源 VPC CIDR）以確保不中斷既有連線；
   上表 #1–#10 已逐條展開细粒度規則，正式環境可评估删除全通規則收斂為僅逐條規則。
2. **etcd（#2）以 VPC 收斂**而非控制節點 SG 互引；high-AZ 升級時应改为 `self`/控制節點 SG 引用。
3. **租戶宣告埠（#12）** 因租戶而異，程式碼提供 `var.dedicated_tenant_ingress_ports`，部署時带入。
4. **RDS deny（備註①）** 需 `var.rds_subnet_cidrs` 带入实际 RDS 子網 CIDR，預設空＝不加 deny。
5. **NLB SG 掛載端**：`lab-cluster/main.tf` 的 `aws_lb.rke2_internal` 未見 `security_groups` 參數，
   属另一工作包範圍（本包不改 `lab-cluster/`）。
6. **Lab 現況 SG `sg-0a0ded879f15b2787`** 為 CLI 建立、未 IaC 化；本模組不引用（Lab 用 default VPC）。

## 0.12 VPC endpoints 費用估算（WORKPKG-UA1，2026-12-17）

计价依据：AWS 官方 PrivateLink pricing 页（us-west-2 列表价、730 小时/月）。界面 endpoint 按「每 endpoint 每 AZ」$0.01/小时计费，另加数据处理 $0.01/GB；gateway endpoint 免费。

| 項目 | 數量 | 單價 | 月費（固定） |
|---|---|---|---|
| 界面 endpoint（9 服務 × 3 AZ＝27 個 endpoint-AZ） | 27 | $0.01/小時 | $197.10 |
| S3 gateway endpoint | 1 | 免費 | $0 |
| NAT gateway（0.11，3 AZ 各一） | 3 | $0.045/小時 | $98.55 |
| VPC Flow Logs → S3 | 1 | 無额外費用（S3 儲存另計） | $0 |

- **固定月費合計 ≈ $295.65**（endpoints $197.10＋NAT $98.55）。
- **變動費用**：endpoint 数据处理 $0.01/GB（主要成分为 ECR 拉image：例 500 GB/月 ≈ $5）；NAT 流量 $0.045/GB。
- **節流选项**：`enable_vpc_endpoints = false` 可省 ≈ $197/月（代價：ECR/SSM/Secrets Manager 等改走 NAT/公网）；或减少 endpoint 子網数（ENI 按 AZ 計費）。
- 正式 apply 前請以 AWS Pricing Calculator 按实际流量複核。
