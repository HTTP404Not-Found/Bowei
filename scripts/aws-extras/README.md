# aws-extras：評分項目補強（最小可行）
- `deploy.py`：建立 CloudFormation(DynamoDB)、Lambda、API Gateway(REST)、Step Functions、CloudTrail、Budgets（憑證用環境變數，region us-west-2）
- `cost-report.py`：Cost Explorer 本月費用
- `log-analysis.py`：CloudWatch Logs Insights 分析
- 前端測試：`cd hwyuan-portal/frontend && npm run e2e`（需 playwright）
- 報告：`docs/aws-rubric-report/`
Lab 限制：CloudFront、Pricing API 被拒。
