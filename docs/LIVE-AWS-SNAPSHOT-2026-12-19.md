# 線上 AWS 實際設定快照（2026-12-19，舊 Lab 帳號 us-west-2）

> 用唯讀 API 匯出（EC2／SG／WAF／Backup／Cognito／RDS 等），作為「新帳號架構一模一樣」的對照基準。
> 不含任何金鑰、token、使用者資料；帳號 ID 以 `<ACCOUNT>` 代替。與 Terraform／文件不一致處以**本檔為準**，並在末節列出差異。

## 1. EC2（6 台，全在可用區 a／c，同一個 SG）

| 名稱 | 機型 | 可用區 | 備註 |
|---|---|---|---|
| hwyuan-control | t3.large | us-west-2c | control-plane；EBS 60 GiB（根）＋2 GiB（etcd 獨立卷） |
| hwyuan-worker-1 | t3.large | us-west-2a | 60 GiB |
| hwyuan-worker-3 | t3.large | us-west-2c | 60＋20＋5 GiB |
| hwyuan-worker-kvm / -2 / -3 | m8i.large | us-west-2c | **巢狀虛擬化 enabled**（Kata microVM）；60／40／60 GiB，kvm 另掛 1＋1 GiB |

共通：同一 AMI（Ubuntu 24.04）、Instance Profile `LabInstanceProfile`（新帳號改自建角色＋profile）、**IMDSv2 required、hop limit 2**、EBS 皆 gp3、**無 Auto Scaling Group**（手動／腳本 launch；叢集內 Cluster Autoscaler 用的 launch template 見下）。

Launch template（專屬節點）：`hwyuan-dedicated-x86`、`hwyuan-dedicated-gpu`、`hwyuan-dedicated-graviton`（`hwyuan-infra/terraform/modules/dedicated-node`）。

> 節點上除根碟外的額外 EBS（control 2 GiB；worker 1／2／5／20 GiB，`DeleteOnTermination=false`）是 EBS CSI 動態配置的 PVC，不是 EC2 本身的設定。
> 重建用 Terraform：`hwyuan-infra/terraform/lab-replica`。

## 2. 網路

- 預設 VPC `172.31.0.0/16`，4 個預設子網路（a／b／c／d 各一，`172.31.{32,16,0,48}.0/20`）；**沒有 NAT Gateway**（節點用公網 IP 出網）。
- 安全群組：`hwyuan-lab-sg`（節點）、`hwyuan-console-alb-sg`、`hwyuan-apps-nlb-sg`、`hwyuan-dedicated-nodes-sg`、`k8s-traefik-traefik-*`（alb-controller／LB controller 自動建）、`efs-cb-test-sg`（測試）。
- `hwyuan-lab-sg` 入站：80／443 來自 0.0.0.0/0；6443、9345 來自 VPC CIDR；自我參照全通；8443 來自 console-alb-sg；30091 來自 apps-nlb-sg 與 console-alb-sg；30879 來自 apps-nlb-sg。
- 負載平衡器：`hwyuan-console-alb`（ALB，internet-facing，掛 WAF）、`hwyuan-apps-nlb`（NLB，internet-facing）、`k8s-traefik-traefik-*`（Traefik Service 的 NLB）、`hwyuan-rke2-reg`（**internal NLB**，9345／6443 節點註冊）。

## 3. WAF `hwyuan-console-waf`（REGIONAL，關聯 console ALB，預設 Allow）

1 AWSManagedRulesCommonRuleSet → 2 rate-limit-2000（每 IP／5 分鐘，Block）→ 3 console-admin-path-deny（Host=console 站且路徑符合 `^/(admin|api/v1/admin|v1/admin)([/?].*)?$`，Block）→ 4 waf-injection-query → 5 waf-injection-path（同一組注入正則，Block）→ 6 AWSManagedRulesKnownBadInputsRuleSet。
Terraform：`hwyuan-infra/terraform/account-extras`（已與此清單對齊）。

## 4. 其他服務

| 項目 | 實際值 |
|---|---|
| RDS | `hwyuan-portal-db`，postgres 18.3、db.t3.micro、20 GiB gp2、**Multi-AZ**、備份保留 1 天、未加密、無刪除保護；子網路群組 `hwyuan-lab-db`（預設 VPC 4 子網路） |
| AWS Backup | plan `hwyuan-lab-plan`：rule `daily` cron(0 3 * * ? *) UTC、保留 30 天、複製到 us-east-1 `hwyuan-lab-vault-dr`（30 天）；selection：RDS 實例＋8 個 EBS volume（Lab 用 LabRole） |
| CloudTrail | `hwyuan-trail` → S3 `hwyuan-trail-<ACCOUNT>`，單 region |
| Cognito 租戶池 | `hwyuan-tenants`：email 登入、MFA OFF、開放註冊、密碼 8 字元含四類、PreSignUp Lambda `hwyuan-rp-presignup`、hosted UI domain 前綴 `hwyuan-console`；client `hwyuan-portal-client`（**無 secret**，流程 SRP＋**USER_PASSWORD_AUTH**＋REFRESH，OAuth code，scopes email/openid/profile，callback `https://console.hwyuan.uk/login`） |
| Cognito 營運者池 | `hwyuan-operators`：MFA **ON**、僅管理員建立使用者、domain 前綴 `hwyuan-operators`；client `hwyuan-admin-client`（**有 secret**，SRP＋REFRESH，callback `https://admin.hwyuan.uk/oauth2/idpresponse`） |
| Secrets Manager | RDS 託管密碼、`hwyuan/cloudflare-dns-token`、`hwyuan/cognito-ops-admin-client`、`hwyuan/traefik-admin-basic-auth`、`hwyuan/eso-iy-test`、`hwyuan/e2e-ops-totp`（值不在 repo） |
| SSM Parameter | `/hwyuan/rke2-token`（SecureString） |
| SNS | `hwyuan-platform-alerts`、`hwyuan-abuse-alerts`、`node-attestor-alerts` |
| EventBridge | `hwyuan-guardduty-to-sns`、`hwyuan-guardduty-abuse-to-sns` |
| Route 53 | public zones：`apps`、`tcp`、`node`（`*.hwyuan.uk` 子網域委派自 Cloudflare）、`internal`（`internal.hwyuan.uk`） |
| ACM | apps（含萬用）、console（含 admin）、grafana；皆 ISSUED |
| ECR | 35 個 repo（portal 前後端、operators、PTC／mirror、charts） |

## 5. 與先前文件／Terraform 的差異（重建時以本檔為準）

1. **EC2 沒有 ASG、跑在預設 VPC**：`lab-control-asg`／`modules/network` 的 3 AZ 私有子網路＋NAT 是理想設計，Lab 實際沒有。新帳號可照 Terraform 建完整網路，或照本檔用預設 VPC；兩者擇一，SG 規則見 §2。
2. 租戶 client 實際**啟用了 USER_PASSWORD_AUTH**（runbook §7 原寫「不用」，以本檔為準）。
3. WAF 實際是 6 條（含自訂注入規則），先前文件寫法不一。
4. Backup selection 以資源 ARN 列舉（RDS＋EBS），不是 tag；新帳號 EBS volume ID 不同，需重新列出。

## 6. 負載平衡器詳細（2026-12-19 補）

- **console ALB**：internet-facing、掛 a／b／c 三子網路、SG `hwyuan-console-alb-sg`（80／443 全開）、idle 60 秒、HTTP/2、cross-zone、tags `task=BH-1.6`；掛 WAF。443 憑證＝ACM、policy `ELBSecurityPolicy-TLS13-1-2-2021-06`；80 全部 301 轉 443。443 規則：1 `admin.hwyuan.uk` → Cognito（營運者池）→ `hwyuan-admin-traefik-tg`；2 `grafana.hwyuan.uk` → `hwyuan-admin-tg`；3 console 站＋路徑 `/admin*`、`/api/v1/admin*`、`/v1/admin*` → 403 固定回應；4 console 站 → `hwyuan-console-traefik-tg`；100 其他 → 403；預設 → `hwyuan-console-tg-http`。
- **Target groups（ip 型，間隔 30 秒、healthy 5／unhealthy 2）**：`hwyuan-console-tg-http` 30090 HTTP（200-399）；`hwyuan-console-traefik-tg` 30091 HTTPS（200,404）；`hwyuan-admin-tg` 30091 HTTPS；`hwyuan-admin-traefik-tg` 8443 HTTPS（目標為 control 的 8443）。
- **apps NLB**：internet-facing、a／b／c、SG `hwyuan-apps-nlb-sg`（80／443）；80→`hwyuan-traefik-80`（30879）、443→`hwyuan-traefik-443`（30091），ip 型指 worker 節點。
- **Traefik NLB `k8s-traefik-traefik-*`**：alb-controller 建，掛 a／b／c／d，目標為 Traefik Pod（8000／8443），SG 為受管 LB SG；叢集名仍是占位 `REPLACE_CLUSTER_NAME`。
- **`hwyuan-rke2-reg`**：internal NLB，只掛 control 所在子網路，9345→`hwyuan-rke2-9345`、6443→`hwyuan-rke2-6443`（instance 型 TCP，healthy 2／unhealthy 3，保留 client IP）。
- **`hwyuan-dedicated-nodes-sg`**：入站只收 `hwyuan-lab-sg` 與自己；出站 6443、9345（節點 SG）、53 tcp／udp、443。
- 匯出時間點所有 EC2 皆為 stopped（Lab session 結束），IP 在重啟後會改變。
