# lab-misc：舊帳號線上有、之前沒 IaC 的雜項

介紹站公開 S3 bucket、DynamoDB（tfstate-lock／demo-items）、SNS 告警 topic、Lambda（am-sns-bridge、presignup、probe）。
`hwyuan-demo-items` Lambda／API Gateway／Step Functions／CFN stack 仍由 `scripts/aws-extras/deploy.py` 建立。
Lambda 一律用 `LabRole`（Learner Lab 不能建 IAM role）。Presignup 建好後，要手動把 ARN 掛到 Cognito tenant pool 的 PreSignUp trigger（見 runbook Cognito 段）。
```
terraform init && terraform apply
```
