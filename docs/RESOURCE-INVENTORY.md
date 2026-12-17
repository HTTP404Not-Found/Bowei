# RESOURCE-INVENTORY — AWS 資源盤點與每小時成本估算（EZ 工作包）

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

> 盤點日期：2026-12-16｜帳號：175827184138｜區域：us-west-2｜Profile：`hwyuan`
> 方法：`aws` CLI 對账号實際資源逐一 `describe-*`／`list-*` 實查（唯讀，未建立、未修改、未刪除任何資源）。
> 價格约定：沿用 `docs/cost-model.md`——月時數 730 hr；單價為公開牌價，**未经 AWS Pricing API 查證**（voclabs 帳號 `pricing:GetProducts` 被拒），未查證者標【推定】。本檔不含任何金鑰。

---

## 1. 資源總表（2026-12-16 實查）

### 1.1 運算與儲存

| 資源 | 識別碼 | 規格／狀態 | 數量 |
|---|---|---|---|
| EC2 | `i-089739bd5c907ece9`（hwyuan-control）等 4 台 | t3.large（2 vCPU/8 GiB），**running**，公有 IPv4，AZ：2c/2c/2b/2a | 4 |
| EBS | `vol-0c296ee4c6f3224c4` 等 | gp3，**合計 147 GiB**：control 30+2、worker-1 30、worker-2 5+30、worker-3 30+20，全部 in-use | 7 |
| RDS | `hwyuan-portal-db` | db.t3.micro、postgres 18.3、20 GB gp2、Single-AZ（MultiAZ=false）、`available`、backup retention 1 天、PubliclyAccessible=false、手動快照 0 | 1 |
| EFS | `fs-03c0dd792405db57b` | generalPurpose／bursting，存量 18,432 bytes（≈18 KB），3 個 mount target（172.31.15.57／29.207／42.91） | 1 |
| 自有 AMI／EBS 快照 | — | 0／0 | 0 |

### 1.2 網路

| 資源 | 識別碼 | 規格／狀態 | 數量 |
|---|---|---|---|
| NLB | `hwyuan-apps-nlb`（`hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`） | internet-facing、**active**；listener TCP 80/443 → target group `hwyuan-traefik-80`（NodePort 30879）、`hwyuan-traefik-443`（NodePort 30091） | 1 |
| ALB | `hwyuan-console-alb`（`hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com`） | internet-facing、**active**；listener HTTP 80＋HTTPS 443（掛 ACM 憑證 `console.hwyuan.uk`） | 1 |
| NAT Gateway | — | **無** | 0 |
| VPC | `vpc-054b65e2735f9464e` | 172.31.0.0/16 | 1 |
| VPC Endpoint | — | 無 | 0 |
| Route 53 zones | `Z023188618NBGYXDCXUFP`（tcp.hwyuan.uk.，2 筆）、`Z02644682AXFO1VE8B3Y1`（node.hwyuan.uk.，2 筆）、`Z02622313PJERHS2R12NW`（apps.hwyuan.uk.，4 筆） | 皆 public hosted zone | 3 |
| ACM 憑證 | `console.hwyuan.uk`、`apps.hwyuan.uk` | 皆 **ISSUED**（public）；private CA 0 個 | 2 |
| 公有 IPv4 | 4 個_instance 公網 IP_＋**6 個未掛載 EIP**（`eipalloc-00da7cc278cbeb3d6` 等，Attach=null） | 見 §3 成本黑洞 | 10 |

### 1.3 應用與安全服務

| 資源 | 識別碼 | 規格／狀態 | 數量 |
|---|---|---|---|
| Cognito user pools | `hwyuan-tenants`（`us-west-2_XAPWZNwj1`）、`hwyuan-operators`（`us-west-2_zc4kk53iw`） | 免費層（≤50,000 MAU） | 2 |
| S3 buckets | `hwyuan-lab-artifacts-175827184138`（1 物件，179,626,016 B）、`hwyuan-velero-175827184138`（28 物件，61,798 B） | 合計 ≈0.18 GB | 2 |
| SNS topics | `hwyuan-platform-alerts`、`hwyuan-abuse-alerts` | 發布量極小 | 2 |
| ECR repositories | `hwyuan-portal-backend`（12 images）、`hwyuan-portal-frontend`（12 images）、`hwyuan-charts/generic-app`（1 image） | 映像大小總和（未去層）≤1.81 GB【推定，實際计费較低】 | 3 |
| GuardDuty detector | `88d13dd62ff72675ee4a503777faf6d6` | 已啟用，依用量計費 | 1 |
| EventBridge rules | `hwyuan-guardduty-to-sns`（ENABLED）＋2 條 voc-* 系統規則 | 低流量 | 3 |
| Secrets Manager | `rds!db-2877…`、`hwyuan/cloudflare-dns-token`、`hwyuan/cognito-ops-admin-client`、`hwyuan/traefik-admin-basic-auth` | 僅列名稱，不含值 | 4 |
| KMS | 14 個 aliases 全為 AWS 受管（`alias/aws/*`），**自有 CMK 0 個** | $0 | 0 |
| Lambda | — | 無 | 0 |
| CloudTrail | — | 無 | 0 |
| CloudWatch | log groups 0、alarms 0 | $0 | 0 |
| RDS clusters／手動快照 | — | 無 | 0 |

> 另查 us-east-1：EC2 實例 0 台（資源全在 us-west-2）。

## 2. 每小時成本估算（全時運行情境）

| 項目 | 算式 | 每小時 | 每月（×730） |
|---|---|---|---|
| EC2 t3.large ×4 | 4 × $0.0832（任務指定牌價） | $0.3328 | $242.94 |
| EBS gp3 147 GiB | 147 × $0.08/GB-月 ÷ 730【推定】 | $0.0161 | $11.76 |
| RDS db.t3.micro | $0.017/hr | $0.0170 | $12.41 |
| RDS gp2 儲存 20 GB | 20 × $0.115/GB-月 ÷ 730【推定】 | $0.0032 | $2.30 |
| NLB | $0.0225/hr（US 牌價）【推定】＋NLCU 用量 | $0.0225 | $16.43 |
| ALB | $0.0225/hr（US 牌價）【推定】＋LCU 用量 | $0.0225 | $16.43 |
| 公有 IPv4 ×10 | 10 × $0.005/hr（4 实例＋6 未掛載 EIP）【推定】 | $0.0500 | $36.50 |
| Route 53 zones ×3 | 3 × $0.50/月 ÷ 730＋查詢用量【推定】 | $0.0021 | $1.50 |
| Secrets Manager ×4 | 4 × $0.40/月 ÷ 730【推定】 | $0.0022 | $1.60 |
| S3 ≈0.18 GB | 0.18 × $0.023/GB-月 ÷ 730【推定】 | ≈$0.000006 | ≈$0.004 |
| ECR ≤1.81 GB | ≤1.81 × $0.10/GB-月 ÷ 730【推定，上限】 | ≤$0.00025 | ≤$0.18 |
| EFS 18 KB | 18 KB × $0.30/GB-月 ÷ 730【推定】 | ≈$0 | ≈$0.000002 |
| **固定合計** | | **≈ $0.4686/hr** | **≈ $342.05/月**（≈$11.40/日） |

### 用量依存項目（未列入固定合計）

| 項目 | 估算 | 備註 |
|---|---|---|
| GuardDuty detector | $2–5/月【推定】（≈$0.003–0.007/hr） | 依偵測事件用量，無穩定牌價 |
| NLB NLCU／ALB LCU | <$5/月【推定】 | 低流量；NLCU $0.006、LCU $0.008 每單位時【推定】 |
| RDS 備份儲存（retention 1 天） | 可忽略【推定】 | 手動快照 0 個 |
| 資料 outbound | ≤免費層 100 GB/月【推定】 | — |
| EventBridge／CloudWatch | ≈$0 | 無 log groups、無 alarms、規則低流量 |

**含用量依存之總估算：≈ $0.472–0.475/hr ≈ $344–347/月【推定】。**

### 關機情境（Lab 會話結束，EC2 stop）

| 情境 | 每月 | 每小時 |
|---|---|---|
| EC2 全停、RDS／NLB／ALB 續留 | ≈ $84.51 | ≈ $0.1158 |
| 上述＋RDS 也停 | ≈ $69.80 | ≈ $0.0956 |

- EC2 stop 後計算費與 4 個 instance 公網 IP 費消失；**EBS 147 GiB、RDS（若續跑）、NLB/ALB、6 個未掛載 EIP 仍計費**。
- Learner Lab 帳單由 Lab 額度吸收與否不在本估算範圍；以上為公開牌價估算。

## 3. 成本黑洞與發現（只記錄，未處置）

1. **6 個未掛載 EIP**（Attach=null）：$0.005/hr × 6 = **$21.90/月**純浪費，且 EC2 關機後仍計費。釋放指令（**本包未執行**，遵守「不得刪除」規則，留待主 agent／使用者決定）：`aws ec2 release-address --allocation-id <id>`。
2. **NLB＋ALB 合計 $32.85/月**：舊文件 `docs/cost-model.md` §1 聲稱「NLB/ALB/NAT Gateway：無（任務 1.5 未做）」——**已過時**，兩者現為 active。
3. **EBS 實際 147 GiB**，遠高於 `docs/COST-ESTIMATE-CURRENT.md` 假設的「4×8 GB root＝32 GB」；該檔合計 ≈$263/月 與本檔 ≈$342/月 的落差主要來自：NLB/ALB（+$32.85）、IPv4 ×10（+$36.50）、Route53/Secrets Manager（+$3.10）、EBS 實際容量（+$9.20）。
4. `lab/AWS_RESOURCES.md`（舊）列 1 Cognito pool／1 SNS topic／1 S3 bucket／2 ECR repo——實查為 **2／2／2／3**，該檔未反映 `hwyuan-operators` pool、`hwyuan-abuse-alerts`、velero bucket、generic-app repo。
5. GuardDuty detector 已啟用：EC2 關機不會停止其計費，離 Lab 前應停用（本包未執行）。

## 4. 不確定事項

- 所有「【推定】」單價（gp3、gp2、IPv4、ALB/NLB、Route53、Secrets Manager、S3、ECR、EFS、GuardDuty）為記憶中公開牌價，**未向 AWS API 查證**；t3.large $0.0832/hr 與 RDS $0.017/hr 沿用任務指定值。上線前應以 Pricing Calculator 複核。
- ECR 存量為映像大小總和（未做 layer 去重），實際計費_storage_較低；S3 以 `s3 ls --summarize` 物件大小加總（≈0.18 GB），未含版本历史／非標準儲存類別。
- LCU／NLCU、GuardDuty 事件量、Route53 查詢量為用量依存，僅給區間【推定】。
- Lab 帳單實際金額未取得（無 `ce:GetCostAndUsage` 權限），實際成本可能與估算有落差。

## 5. 驗證方式

- 盤點指令：`aws ec2 describe-instances／describe-volumes／describe-addresses／describe-nat-gateways／describe-vpcs`、`aws rds describe-db-instances／describe-db-clusters／describe-db-snapshots`、`aws elbv2 describe-load-balancers／describe-listeners／describe-target-groups`、`aws efs describe-file-systems／describe-mount-targets`、`aws route53 list-hosted-zones／list-resource-record-sets`、`aws acm list-certificates`、`aws cognito-idp list-user-pools`、`aws s3api list-buckets`＋`aws s3 ls --summarize`、`aws sns list-topics`、`aws ecr describe-repositories／describe-images`、`aws guardduty list-detectors`、`aws events list-rules`、`aws secretsmanager list-secrets`、`aws kms list-aliases`、`aws lambda list-functions`、`aws cloudtrail describe-trails`、`aws logs describe-log-groups`、`aws cloudwatch describe-alarms`（全部 rc=0，唯讀）。
- 成本算式以 Python 復算（730 hr/月），见 `docs/WORKPKG-EZ.md` §3。