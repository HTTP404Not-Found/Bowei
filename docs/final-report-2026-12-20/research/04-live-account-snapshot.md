# 實際 AWS 帳戶現況快照（Learner Lab）— 成本查證用

查詢時間：2026-12-20 17:50–17:56（台北時間）
查詢方式：本機 AWS CLI（已登入的 AWS Academy Learner Lab 臨時憑證），全部為唯讀 API
身分：arn:aws:sts::430998106816:assumed-role/voclabs/…（AWS Academy 學員沙盒帳戶，region = us-west-2）

## 一、帳務資料（Cost Explorer / Budgets 實際 API 回傳）

| 查詢 | 結果 |
|---|---|
| aws ce get-cost-and-usage 2026-11-20→12-20（MONTHLY、UnblendedCost） | 11/20–12/01：USD 0（Estimated=false）；12/01–12/20：USD 0（Estimated=true） |
| CE 12/01→12/21 依 SERVICE 分組 | 7 個服務群組全部 USD 0：AWS Certificate Manager、AWS CloudFormation、AWS Key Management Service、AWS Lambda、Amazon SNS、Amazon S3、AmazonCloudWatch |
| CE DAILY 12/01→12/21 | 20 天全部為 0（無非零日） |
| Budget hwyuan-monthly | BudgetLimit USD 50.0／MONTHLY（起始 2026-12-01）；**ActualSpend USD 0.0；ForecastedSpend USD 0.012** |

解讀（必須寫進簡報的注意事項）：
- Cost Explorer 在這個 Learner Lab 沙盒帳戶回傳的實際金額是 **0**（不是我們填 0，是 API 的回答）。Academy Learner Lab 的成本由 Academy 吸收或以學員 credit 計算，不會在學生帳戶出帳，因此「Actual AWS Cost」從帳務 API 只能得到 $0；這要在簡報中據實說明，不能把估算包裝成帳單。
- Budget 的 ForecastedSpend $0.012 是 AWS Budgets 依目前用量外推的月底數字（同樣來自實際 API）。
- 想呈現「實際消耗的 credit」→ 只能看 Vocareum Learner Lab 頁面的剩餘 credit（需登入），或課程提供的教師端用量報表。

## 二、實際資源現況（us-west-2，2026-12-20 17:52 快照）

| 服務 | 實際內容 |
|---|---|
| EC2（running ×6） | hwyuan-control t3.large（us-west-2c，i-05bbdd2f26c559c4a）／hwyuan-worker-1 t3.large（us-west-2a，i-0b8a41e9f550b7232）／hwyuan-worker-3 t3.large（us-west-2c，i-048709d6b84beb399）／hwyuan-worker-kvm m8i.large（us-west-2c，i-05aac8a193c02c63b）／hwyuan-worker-kvm-2 m8i.large（us-west-2c，i-0626eb3f3dba13302）／hwyuan-worker-kvm-3 m8i.large（us-west-2c，i-0a43c69bcfe7acc8c） |
| EC2 啟動時間 | 6 台全部 LaunchTime = 2026-12-20T05:30:45Z（約 13:30 台北；到查詢當下運行約 4.4 小時） |
| EBS | 10 顆 gp3、全部 in-use：60,60,60,60,60,40,20,5,2,1 → 合計 **368 GB** |
| ECR | 3 個 repo：hwyuan-portal-backend、hwyuan-portal-frontend、docker-hub/library-nginx |
| ELB | hwyuan-rke2-reg（network/internal）、hwyuan-apps-nlb（network/internet-facing）、hwyuan-console-alb（application/internet-facing） |
| Cognito | 2 個 user pools：hwyuan-operators（us-west-2_FYwItP655）、hwyuan-tenants（us-west-2_p6XZSQTN7） |
| Lambda | 3 個（128MB、python3.12、timeout 3s）：hwyuan-rp-presignup、hwyuan-am-sns-bridge、hwyuan-rp-presignup-probe |
| DynamoDB | 2 個 table：hwyuan-demo-items、hwyuan-tfstate-lock |
| WAF | regional Web ACL 1 個：hwyuan-console-waf |
| Route 53 | 3 個 hosted zone：node.hwyuan.uk（2 筆）、tcp.hwyuan.uk（2 筆）、apps.hwyuan.uk（4 筆） |
| CloudTrail | hwyuan-trail（IsMultiRegionTrail=false） |
| GuardDuty | detector 1 個（94d14937b17dad0b470b51e7526ae591） |
| S3 | 5 個 buckets：hwyuan-lab-artifacts、hwyuan-site-ky、hwyuan-tfstate、hwyuan-trail、hwyuan-velero（名稱皆以 -430998106816 結尾） |
| SNS | 1 個 topic：hwyuan-platform-alerts |
| KMS | 4 個 keys |
| ACM | 1 張憑證：console.hwyuan.uk |
| EIP | 6 個，全部已關聯（32.188.211.89、34.213.246.21、34.217.228.198、44.247.200.167、52.32.25.34、54.69.254.139） |
| VPC | 只有 1 個 default VPC：vpc-0951a2f6b5840bcd9（172.31.0.0/16，IsDefault=true） |
| CloudWatch Logs | 只有 1 個 log group：/aws/lambda/hwyuan-rp-presignup |

本次查詢「沒有列到」的（不代表永久沒有，只是 17:52 當下 API 回空）：
- RDS（describe-db-instances、describe-db-snapshots 皆空）
- API Gateway REST APIs（空）、Step Functions（空）、EKS（空）
- CloudFormation stacks（空）
- Secrets Manager（list-secrets 空）
- SQS（空）、NAT Gateway（空）、CloudWatch alarms（空）

→ 與 aws-poster.svg 描述主張（RDS、CloudFormation 建 API Gateway/Lambda/DynamoDB/Step Functions 示範 API、Secrets Manager）不一致的點，需與 agent A/B 的結果交叉核對；可能原因：示範堆疊已拆、或圖是設計規劃而非現況。

## 三、這份快照可以怎麼用

| 成本類別 | 可用證據 | 狀態 |
|---|---|---|
| Actual AWS Cost | CE／Budgets API 實際回傳：$0；Budget 上限 $50、Forecast $0.012 | 已取得（但值為 0，因 Learner Lab 不出帳）；credit 實際消耗需另從 Vocareum 取得 |
| Estimated Infrastructure Cost | 本檔資源現況 + AWS 官方 us-west-2 牌價（agent C 查詢中） | 進行中，逐項可追溯 |
| Cost per Tenant | repo 計費/配額程式碼（agent C） | 進行中 |
| Platform Pricing | repo billing 模組（agent C） | 進行中 |

## 四、對「成本要真實準確」的意涵

1. 可以做到 100% 真實且可追溯的是：**即時資源清單**（本檔，來自 AWS API）＋**AWS 官方公開牌價**（us-west-2、on-demand、查詢日期）推出的「預估月費」。每一列都能指回一個活生生的資源與一個官方價格來源。
2. 不能假裝有的是：一張「本月實際帳單 NT$xxx」。這個 Learner Lab 帳戶的帳務 API 就是 $0，沒有可用來當帳單的數字。
3. 若課程要求「真實帳單/消耗紀錄」，來源只有 Vocareum Learner Lab 的 credit 儀表板或教師端報表，需要使用者本人登入取得。

（所有查詢指令皆唯讀：get-cost-and-usage、describe-budget、describe-instances、describe-volumes、describe-repositories、describe-load-balancers、list-user-pools、list-functions、list-tables、list-web-acls、list-hosted-zones、describe-trails、list-detectors、list-buckets、list-topics、list-keys、list-certificates、describe-addresses、describe-vpcs、describe-nat-gateways、describe-log-groups、describe-alarms。未建立、修改或刪除任何資源。）