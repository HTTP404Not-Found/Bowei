# 架構圖（SVG）主張 vs 實際帳戶狀態 — 交叉核對

比對時間：2026-12-20 17:58（台北）
SVG 來源：agent B 解析 research/02-diagram-console.md（圖為 2026-12-20T08:47:52Z 最後修改）
實際狀態：research/04-live-account-snapshot.md ＋ 本輪補查（describe-instances 公開 IP／subnets／route tables／backup／apigateway／cloudformation；CloudFront 查詢被 AccessDenied 擋下，無法驗證）

| SVG 圖上主張 | 實際帳戶（17:52–17:58 us-west-2） | 判定 |
|---|---|---|
| RKE2 叢集 EC2「1 控制＋5 工作節點」 | 6 台 running：hwyuan-control、worker-1、worker-3（t3.large）；worker-kvm、-kvm-2、-kvm-3（m8i.large） | ✅ 節點數與角色一致（機型有兩種，圖未寫機型） |
| 「VPC · 私有子網路（節點沒有公開 IP）」 | 只有 default VPC 172.31.0.0/16、4 個 default 子網（MapPublicIpOnLaunch=true）、0.0.0.0/0 → IGW；6 台都分配了公開 IP（44.248.210.32、35.90.171.146、18.237.161.5、54.189.42.152、…） | ❌ 不一致：目前是公開子網＋公開 IP |
| RDS PostgreSQL「Multi-AZ｜portal 資料庫」 | describe-db-instances 空、describe-db-snapshots 空 | ❌ 目前帳戶沒有 RDS |
| Secrets Manager（資料庫密碼、token） | list-secrets 空 | ❌ 目前沒有 |
| 示範 API · CloudFormation stack「hwyuan-demo」 | list-stacks 空（含所有狀態） | ❌ 目前沒有 stack |
| 示範 API：API Gateway REST GET/POST /items | get-rest-apis 空、apigatewayv2 get-apis 空 | ❌ 目前沒有 |
| 示範 API：Step Functions hwyuan-demo-flow | list-state-machines 空 | ❌ 目前沒有 |
| 示範 API：Lambda／DynamoDB 名為 hwyuan-demo-items | DynamoDB 有 hwyuan-demo-items ✅；但 Lambda 只有 hwyuan-rp-presignup、hwyuan-am-sns-bridge、hwyuan-rp-presignup-probe，沒有 demo-items 相關 Lambda | ⚠️ 部分相符（表在、函式不在） |
| DynamoDB hwyuan-demo-items | 存在（另有 hwyuan-tfstate-lock） | ✅ |
| S3：etcd 快照、artifacts、日誌 | 5 個 bucket：hwyuan-lab-artifacts、hwyuan-site-ky、hwyuan-tfstate、hwyuan-trail、hwyuan-velero | ✅ 大致相符 |
| AWS Backup（RDS／EBS 備份、跨區還原） | backup plan hwyuan-lab-plan、vault hwyuan-lab-vault 存在 | ✅ |
| GuardDuty（告警走 SNS） | detector 存在、SNS topic hwyuan-platform-alerts 存在 | ✅ |
| CloudTrail hwyuan-trail → S3 | trail hwyuan-trail 存在（非 multi-region）；hwyuan-trail bucket 存在 | ✅ |
| Budgets hwyuan-monthly | 存在，限額 USD 50/月，Actual 0、Forecast 0.012 | ✅ |
| Cost Explorer「用腳本查詢費用」 | ce get-cost-and-usage 可呼叫（回 USD 0） | ✅ 可查 |
| WAF hwyuan-console-waf | regional Web ACL 存在 | ✅ |
| ALB console 入口 | hwyuan-console-alb 存在；另有 hwyuan-rke2-reg（NLB internal）、hwyuan-apps-nlb（NLB internet-facing），圖上沒有這兩個 NLB | ⚠️ 部分相符（圖少了 2 個 NLB） |
| Route 53 hwyuan.uk 網域 | 3 個 hosted zone：node.hwyuan.uk、tcp.hwyuan.uk、apps.hwyuan.uk | ✅ |
| Cognito 租戶池｜營運者池 | hwyuan-tenants、hwyuan-operators | ✅ |
| ECR 平台與租戶映像 | 3 個 repo：hwyuan-portal-backend、hwyuan-portal-frontend、docker-hub/library-nginx | ✅ |
| CloudFront「Lab 拒絕／改用 Cloudflare」 | cloudfront:ListDistributions 被 AccessDenied 擋下 | ⚠️ 無法驗證 |

## 可以寫進簡報的結論
1. 「有部署的」核心入口與平台層（Route 53、ALB、WAF、Cognito、EC2 RKE2、ECR、S3、GuardDuty、CloudTrail、Budgets、AWS Backup、DynamoDB）都查得到實際資源。
2. 「示範 API（CloudFormation）+ RDS + Secrets Manager」目前查無資源，與圖不符：要嘛已拆除、要嘛圖是設計/曾規劃；簡報應改為「曾規劃／已拆除」或「未部署」，並在 Limitations 標明。需再跟 repo（agent A）比對確認是不是 IaC 有定義但目前沒開。
3. 「私有子網路、節點沒有公開 IP」在 2026-12-20 17:52 的實況是相反：節點跑在 default VPC 的 default 子網（公開 IP＋IGW）。這點若老師查帳戶會看得到，要據實寫或修正圖。
4. CloudFront 目前無法從學員權限驗證（AccessDenied）；圖自己已標「Lab 拒絕」。