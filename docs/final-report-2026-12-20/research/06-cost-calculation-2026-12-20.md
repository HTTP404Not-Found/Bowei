# 成本計算結果（真實數據版）— hwyuan Cloud 雲端服務期末報告

計算日期：2026-12-20（台北）｜Region：us-west-2｜帳戶：430998106816（AWS Academy Learner Lab，voclabs）
資料期間：實際資源與帳務為 2026-12-20 17:50–18:15 的 AWS API 快照；官方牌價為同日讀取的 AWS 公開定價資料

## 0. 資料來源（全部可追溯）

| 編號 | 來源 | 內容 | 讀取方式 |
|---|---|---|---|
| S1 | AWS Cost Explorer API `ce get-cost-and-usage` | 2026-11-20→12-20 UnblendedCost、12/01→12/21 依 SERVICE 分組、DAILY | AWS CLI（唯讀） |
| S2 | AWS Budgets API `budgets describe-budget hwyuan-monthly` | BudgetLimit $50/月、ActualSpend $0.0、ForecastedSpend $0.012 | AWS CLI（唯讀） |
| S3 | AWS 資源盤點 API（describe-instances / volumes / addresses / repositories / images / load-balancers / user-pools / functions / tables / list-web-acls / get-web-acl / list-hosted-zones / describe-trails / list-detectors / list-buckets / list-objects-v2 / list-topics / list-keys / describe-key / list-certificates / describe-vpcs / describe-subnets / describe-route-tables / list-backup-plans / list-recovery-points / describe-db-instances / list-stacks / list-secrets / get-rest-apis / list-state-machines 等） | 2026-12-20 17:52–18:15 實際值 | AWS CLI（唯讀） |
| S4 | AWS 官方公開定價資料 | EC2 on-demand Linux（US West (Oregon)）：`https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/ec2-ondemand-without-sec-sel/US%20West%20(Oregon)/Linux/index.json`（發布 2026-12-19T00:55:51Z） | curl |
| S5 | AWS Price List API（bulk） | `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<Offer>/current/us-west-2/index.json`：AmazonVPC、AWSELB、AmazonECR、AWSLambda、AmazonDynamoDB、AmazonS3、AmazonCloudWatch、AmazonGuardDuty、AWSCloudTrail、AmazonSNS、AmazonCognito、awswaf、awskms、AWSBackup；EBS gp3 由 AmazonEC2 us-west-2（477MB）串流擷取 | 下載解析（us-west-2 檔） |
| S6 | AWS Route 53 定價頁 | Standard hosted zone $0.50/zoned/月（前 25 個）；查詢 $0.40/百萬次（前 10 億次） | 頁面文字 |
| S7 | repo `docs/cost-model.md` §6、`docs/pricing.md` §8、`hwyuan-portal/backend/data/plans.yaml` | 專案前一版估算（2026-12-16）與六方案建議價 | GitHub HTTP404Not-Found/Bowei main（HEAD 9ec0597，2026-12-20T06:02Z） |

## 1. 實際帳務（Actual AWS Cost）：USD 0

- Cost Explorer 回傳：11/20–12/01 = USD 0（Estimated=false）；12/01–12/20 = USD 0（Estimated=true）；12/01–12/21 依 SERVICE 分組 7 個群組（ACM、CloudFormation、KMS、Lambda、SNS、S3、CloudWatch）全部 USD 0；DAILY 20 天全 0。
- Budget `hwyuan-monthly`：上限 USD 50/月；ActualSpend USD 0.0；ForecastedSpend USD 0.012。
- 結論：這是 Learner Lab 沙盒帳戶，費用不會向學生帳戶出帳，帳務 API 的實際金額就是 $0；**不能把任何估算寫成「帳單」**。若課程要求實際消耗，只能從 Vocareum Learner Lab 的 credit 儀表板取得。

## 2. 即時資源清單（計價基礎，2026-12-20 17:52–18:15 快照）

| 服務 | 數量 | 明細 |
|---|---|---|
| EC2 running | 6 | t3.large ×3：hwyuan-control、hwyuan-worker-1、hwyuan-worker-3；m8i.large ×3：hwyuan-worker-kvm、-kvm-2、-kvm-3；全部 LaunchTime 2026-12-20T05:30:45Z |
| EBS gp3 | 10 顆 / 368 GB | 60×5、40×1、20×1、5×1、2×1、1×1 |
| 公有 IPv4 | 12 | 6 個 EC2 自動公網 IP（44.248.210.32、35.90.171.146、18.237.161.5、54.189.42.152…）＋ 6 個已關聯 EIP（32.188.211.89、34.213.246.21、34.217.228.198、44.247.200.167、52.32.25.34、54.69.254.139） |
| ELB | 3 | hwyuan-rke2-reg（NLB internal）、hwyuan-apps-nlb（NLB internet-facing）、hwyuan-console-alb（ALB internet-facing） |
| Route 53 hosted zone | 3 | node.hwyuan.uk、tcp.hwyuan.uk、apps.hwyuan.uk |
| WAF | 1 ACL / 6 rules | hwyuan-console-waf（rules：AWSManagedRulesCommonRuleSet、rate-limit-2000、console-admin-path-deny、waf-injection-query、waf-injection-path、AWSManagedRulesKnownBadInputsRuleSet；WCU 913） |
| ECR | 5 repos / 710,590,426 bytes | hwyuan-portal-backend（3 images, 257,939,084 B）、hwyuan-portal-frontend（3 images, 349,891,128 B）、docker-hub/library-nginx（28,804,217 B）、tenants/t-e2eb1797760900/e2esite（28,531,092 B）、docker-hub/library-redis（45,424,905 B） |
| S3 | 5 buckets / 689,297,124 bytes | lab-artifacts 686,948,608 B；site-ky 919,033 B；tfstate 282,488 B；trail 1,116,853 B；velero 30,142 B |
| DynamoDB | 2 表 / 0 bytes | hwyuan-demo-items（PAY_PER_REQUEST, 0 items）、hwyuan-tfstate-lock（PAY_PER_REQUEST, 0 items） |
| Cognito | 2 user pools | hwyuan-tenants（EstimatedNumberOfUsers=3）、hwyuan-operators（=1） |
| Lambda | 3 | hwyuan-rp-presignup、hwyuan-am-sns-bridge、hwyuan-rp-presignup-probe（128MB、python3.12） |
| CloudTrail | 1 | hwyuan-trail（非 multi-region） |
| GuardDuty | 1 | detector 94d14937… |
| CloudWatch Logs | 1 log group | /aws/lambda/hwyuan-rp-presignup（storedBytes 458） |
| SNS | 1 | hwyuan-platform-alerts |
| KMS | 4 keys（全 AWS managed） | Backup／SSM／Lambda／ACM 預設金鑰，$0 月費 |
| ACM | 1 憑證 | console.hwyuan.uk |
| AWS Backup | 1 plan / 1 vault / 0 recovery point | hwyuan-lab-plan、hwyuan-lab-vault（無備份資料） |
| VPC | 1（default） | vpc-0951a2f6b5840bcd9（172.31.0.0/16，default 子網 ×4，0.0.0.0/0→IGW） |
| 查無資源 | — | RDS、API Gateway REST、Step Functions、EKS、CloudFormation stack、Secrets Manager、SQS、NAT Gateway、CloudWatch alarms、EBS snapshots（皆為 API 回空） |

## 3. 預估基礎設施月費（Estimated Infrastructure Cost）— 全部按官方 us-west-2 牌價

假設：每月 730 小時、on-demand、Linux、不含稅、不含資料傳出流量；僅列可確定給定的固定資源，用量依存項目見 §4。

| 項目 | 用量 | 單價 USD | 月費 USD | 來源 |
|---|---|---|---|---|
| EC2 t3.large | 3 台 × 730h | 0.0832/hr | 182.2080 | S4 |
| EC2 m8i.large | 3 台 × 730h | 0.10584/hr | 231.7896 | S4 |
| EBS gp3 | 368 GB-月 | 0.08/GB-月 | 29.4400 | S5（AmazonEC2, USW2-EBS:VolumeUsage.gp3） |
| Public IPv4（In-use） | 12 個 × 730h | 0.005/hr | 43.8000 | S5（USW2-PublicIPv4:InUseAddress） |
| ELB 小時費 | 3 個（1 ALB＋2 NLB）× 730h | 0.0225/hr | 49.2750 | S5（USW2-LoadBalancerUsage） |
| Route 53 hosted zone | 3 zone | 0.50/月 | 1.5000 | S6 |
| WAF WebACL | 1 | 5.00/月 | 5.0000 | S5（USW2-WebACL） |
| WAF 規則 | 6 條 | 1.00/條·月 | 6.0000 | S5（USW2-Rule） |
| ECR 儲存 | 0.7106 GB-月 | 0.10/GB-月 | 0.0711 | S5（USW2-TimedStorage-ByteHrs） |
| S3 標準儲存 | 0.6893 GB-月 | 0.023/GB-月（首 50TB） | 0.0159 | S5（USW2-TimedStorage-ByteHrs） |
| **固定合計** | — | — | **$549.10/月**（$0.7522/hr、$18.30/日） | 計算腳本 `calc_cost.py` |

EC2 佔 75.4%（$414.00）；ELB 9.0%；公有 IPv4 8.0%；EBS 5.4%；WAF 2.0%；Route 53 0.3%；ECR/S3 合計 <0.02%。

## 4. 未計入的用量依存項目與其官方單價

| 項目 | 官方單價（us-west-2） | 實際用量 | 說明 |
|---|---|---|---|
| ELB LCU | ALB $0.008/LCU-hr；NLB $0.006/LCU-hr | 未量測 | 低流量下通常 <$5/月 |
| WAF requests | $0.60/百萬次 | 未量測 | 低流量 <$1/月 |
| Route 53 queries | $0.40/百萬次（前 10 億） | 未量測 | 極低 |
| Lambda | $0.20/百萬次請求；$0.0000166667/GB-s（x86）；免費層 100 萬次＋40 萬 GB-s/月 | 3 函式 128MB | 免費層內或 <$1/月 |
| DynamoDB on-demand | $0.125/百萬 RRU；$0.625/百萬 WRU；儲存首 25GB 免費 | 0 items | ≈$0 |
| GuardDuty | $0.000004/CloudTrail event（試用期後） | 未量測 | 量小，估計 <$1/月 |
| CloudTrail | 第一份管理事件免費；資料事件 $0.000001/event；S3 儲存另計（已含在 S3） | 只有 trail | ≈$0 |
| CloudWatch Logs | 自訂日誌攝入 $0.50/GB；儲存 $0.03/GB-月；免費層 5GB 攝入/5GB 儲存 | 458 bytes | ≈$0 |
| Cognito | Essentials 免費層 10,000 MAU；Lite tier 1 $0.0055/MAU（超 10k 後） | 4 MAU（3+1） | $0 |
| SNS | Email 通知前 1,000 封免費，之後 $2.00/10 萬封 | 1 topic | ≈$0 |
| KMS | 客戶自管金鑰 $1/月；AWS 管理金鑰 $0；請求 2 萬次/月免費 | 4 把皆 AWS 管理 | $0 |
| AWS Backup | 依資源類型計費 | 0 recovery points | $0（有 plan 無備份） |
| ACM | 免費 | 1 張 | $0 |

注意：**AWS Backup 目前有 plan 但 0 備份點**、**GuardDuty 試用期/計費依事件量** — 這兩個會隨使用而增加，不能寫成永遠 $0。

## 5. 與 repo 舊版成本模型（2026-12-16，$440.87/月）的差異

| 項目 | repo 2026-12-16（5 節點） | 本次 2026-12-20（6 節點） | 差異原因 |
|---|---|---|---|
| EC2 | 4×t3.large＋1×m8i.large = $320.21 | 3×t3.large＋3×m8i.large = $414.00 | Lab 重設後變成 6 節點：+2 台 m8i.large、-1 台 t3.large |
| EBS gp3 | 187 GB = $14.96 | 368 GB = $29.44 | 磁碟容量加倍（6 節點） |
| RDS | db.t3.micro Multi-AZ ≈ $29.42 | $0（查無 RDS） | 目前帳戶無 RDS |
| 公有 IPv4 | 11 個 = $40.15 | 12 個 = $43.80 | 6 台 EC2 公網 IP ＋ 6 EIP |
| ELB | 2 個 = $32.85 | 3 個 = $49.28 | 多 1 個 NLB（hwyuan-rke2-reg） |
| Secrets Manager | 4 個 = $1.60 | $0（查無） | — |
| WAF | 未計 | $11.00 | 本次加入（WebACL $5＋6 規則 $6） |
| Route 53 | 3 zones = $1.50 | $1.50 | 相同 |
| 合計 | **$440.87** | **$549.10** | ＋$108.23（+24.6%） |

另：repo 的單價全部標【推定】（t3.large 是「任務指定值」、m8i.large 來自第三方 vantage），本次已改為**官方定價資料查得**：t3.large $0.0832/hr（與 repo 巧合一致）、m8i.large $0.10584/hr（與 repo 一致）、gp3 $0.08、IPv4 $0.005、ALB/NLB $0.0225、WAF $5+$1/rule、Route53 $0.50。

## 6. 情境換算（以 $549.10/月 為基準）

| 情境 | 月費 | 說明 |
|---|---|---|
| 現況全時運行（固定項目） | **$549.10** | 見 §3 |
| 夜停 3 台 t3 worker（每天 12h） | **$458.00** | 省 $91.10/月 |
| EC2 全停（EBS、ELB、IPv4、WAF、R53 續留） | **$135.10** | 省 $414.00/月 |
| EC2 全停＋釋放 6 個 EIP | **$113.20** | 再省 $21.90/月 |
| 邊際擴一台 t3.large＋1 公有 IPv4 | **$64.39/月** | $0.0832×730＋$0.005×730 |
| 邊際擴一台 m8i.large＋1 公有 IPv4 | **$80.91/月** | $0.10584×730＋$0.005×730 |

## 7. Cost per Tenant（以實際帳單結構分攤，$549.10/月）

| 租戶數 N | 每租戶分攤 $549.10 ÷ N | 40% 毛利價（÷0.6） | 60% 毛利價（÷0.4） | 對照 repo v2 建議 shared-std $49 的毛利 |
|---|---|---|---|---|
| 5 | $109.82 | $183.03 | $274.55 | 負（(49−109.82)/49 ≈ −124%） |
| 10 | $54.91 | $91.52 | $137.28 | ≈ −12% |
| 15 | $36.61 | $61.01 | $91.52 | ≈ +25% |
| 20 | $27.45 | $45.76 | $68.64 | ≈ +44% |

- 兩平租戶數：`shared-std $49` 需 $549.10 ÷ $49 ≈ **11.2 → 12 個**；`shared-pro $99` 需 **5.5 → 6 個**。
- 對比 repo v2（$440.87 基準）：std $49 兩平 9 個、pro $99 兩平 5 個 → 實際目前需多 2–3 個租戶。
- 目前 Cognito `hwyuan-tenants` 的預估使用者數為 3（非付費租戶數）。
- 注意：**這些是分攤假設（10–20 租戶共享池）**；repo 的 plans.yaml `price_cents` 目前全部為 null（尚未定價），所以「Platform Pricing」屬於尚未實作的計費模型，不是已收費金額。

## 8. Platform Pricing（專案實際計費模型）

- repo `hwyuan-portal/backend/data/plans.yaml`：6 個方案（shared-mini／shared-std／shared-pro／dedicated-linux／dedicated-gpu／dedicated-win2022），**price_cents 全部 null**。
- repo `docs/pricing.md` §8（2026-12-16，v2，全部標【推定】）：建議月價 shared-mini $0、shared-std $49、shared-pro $99、dedicated-linux $219、dedicated-gpu $869、dedicated-win2022 $299 — 以 $440.87/月 為基準。
- 以本次實際 $549.10/月 基準，v2 表的成本基準已過時；§7 的敏感度表已更新。
- 計費程式碼：repo 有 billing-worker 元件（docs 列於 operators 12 元件之一）與 usage-dashboard；本次未逐行審查其實作是否上線。

## 9. 四類成本對照（總表）

| 成本類別 | 數字 | 狀態 |
|---|---|---|
| Actual AWS Cost | USD 0（CE/Budgets API 實際回傳；Forecast $0.012） | ✅ 已取得（Learner Lab 不出帳） |
| Estimated Infrastructure Cost | **$549.10/月**（固定項目，官方牌價；用量依存另計） | ✅ 已計算（可追溯） |
| Cost per Tenant | $549.10 ÷ N（見 §7）；兩平 12 個 std 租戶 | ✅ 已計算（分攤假設已列） |
| Platform Pricing | plans.yaml price_cents=null；pricing.md v2 為【推定】建議 | ⚠️ 模型未拍板 |

## 10. 限制

1. 快照為 2026-12-20 17:52–18:15；資源在 17:52→18:04 間已變動過（ECR 從 3 個 repo 變 5 個）。
2. ELB LCU、WAF 請求量、Route 53 查詢量、Lambda 呼叫量、GuardDuty 事件量無法由唯讀清單得知，只能列單價。
3. CloudFront 查詢被 AccessDenied 擋下（未計）。
4. ECR 儲存以 describe-images 的 imageSizeInBytes 加總估算（非帳單實測的實際儲存）。
5. 未含稅、資料傳出（egress）與 CloudWatch 其他計費。