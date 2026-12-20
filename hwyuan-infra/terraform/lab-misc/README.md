# lab-misc：舊帳號線上有、之前沒 IaC 的雜項

介紹站公開 S3 bucket、DynamoDB（tfstate-lock／demo-items）、SNS 告警 topic、Lambda（am-sns-bridge、presignup、probe）。
`hwyuan-demo-items` Lambda／API Gateway／Step Functions／CFN stack 仍由 `scripts/aws-extras/deploy.py` 建立。
Lambda 一律用 `LabRole`（Learner Lab 不能建 IAM role）。Presignup 建好後，要手動把 ARN 掛到 Cognito tenant pool 的 PreSignUp trigger（見 runbook Cognito 段）。
```
terraform init && terraform apply
```

## S3 bucket 總表（舊帳號 9 個）
| Bucket | IaC 位置 |
|---|---|
| `hwyuan-artifacts-…`（lab-artifacts） | `terraform/lab`（`artifacts_bucket_name`） |
| `hwyuan-etcd-snapshot`、`hwyuan-loki`、`hwyuan-irsa-oidc` | `terraform/lab`（`enable_*_bucket`） |
| `hwyuan-trail-<acct>` | `terraform/account-extras` |
| `hwyuan-site-ky-<acct>`（公開靜態站） | 本模組；內容用 `aws s3 sync hwyuan-site/site s3://<bucket>/` 上傳 |
| `hwyuan-tfstate-<acct>`、`hwyuan-velero-<acct>` | 本模組 |
| `hwyuan-node-broker` | **尚無 IaC**：用途／設定未能確認（憑證過期），待下次盤點補上 |
