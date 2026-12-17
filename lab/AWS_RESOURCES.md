# AWS 共享資源清單（hwyuan）

- 帳號：175827184138
- 區域：us-west-2
- Profile：`hwyuan`（`export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""`）
- 建立日期：2026-12-16
- 撤銷脚本：`teardown-shared.sh`（同目錄，尚未執行）

## 資源總表

| 資源 | 識別碼 / ARN | 備註 |
|---|---|---|
| S3 bucket | `hwyuan-lab-artifacts-175827184138`<br>`arn:aws:s3:::hwyuan-lab-artifacts-175827184138` | Public access block 四項全 true；versioning Enabled；預設加密 AES256（SSE-S3） |
| ECR repo（backend） | `arn:aws:ecr:us-west-2:175827184138:repository/hwyuan-portal-backend`<br>URI: `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend` | scanOnPush=true |
| ECR repo（frontend） | `arn:aws:ecr:us-west-2:175827184138:repository/hwyuan-portal-frontend`<br>URI: `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend` | scanOnPush=true |
| SNS topic | `arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts` | 名稱 hwyuan-platform-alerts |
| Cognito user pool | `hwyuan-tenants`<br>`us-west-2_XAPWZNwj1`<br>`arn:aws:cognito-idp:us-west-2:175827184138:userpool/us-west-2_XAPWZNwj1` | auto-verified attributes: email；username attributes: email |
| Cognito app client | `hwyuan-portal-client`<br>ClientId: `43imsqu445q9202lagpnidgnu1` | 無 client secret；ExplicitAuthFlows: ALLOW_USER_SRP_AUTH、ALLOW_REFRESH_TOKEN_AUTH |

## 驗證輸出（2026-12-16，實際執行）

```
$ aws s3 ls | grep hwyuan
2026-12-16 03:30:28 hwyuan-lab-artifacts-175827184138

$ aws s3api get-public-access-block --bucket hwyuan-lab-artifacts-175827184138
{"BlockPublicAcls": true, "IgnorePublicAcls": true, "BlockPublicPolicy": true, "RestrictPublicBuckets": true}

$ aws s3api get-bucket-versioning --bucket hwyuan-lab-artifacts-175827184138
{"Status": "Enabled"}

$ aws s3api get-bucket-encryption --bucket hwyuan-lab-artifacts-175827184138 --query '...SSEAlgorithm'
["AES256"]

$ aws ecr describe-repositories --repository-names hwyuan-portal-backend hwyuan-portal-frontend
["175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend",
 "175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend"]

$ aws sns list-topics --query "Topics[?contains(TopicArn, 'hwyuan')].TopicArn"
["arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts"]

$ aws cognito-idp list-user-pools --max-results 20 --query '...hwyuan...'
[{"Name": "hwyuan-tenants", "Id": "us-west-2_XAPWZNwj1"}]

$ aws cognito-idp describe-user-pool-client --user-pool-id us-west-2_XAPWZNwj1 --client-id 43imsqu445q9202lagpnidgnu1
{"Name": "hwyuan-portal-client", "AuthFlows": ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_SRP_AUTH"]}
```

## 使用方式

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""

# ECR 登入與推送
aws ecr get-login-password | docker login --username AWS --password-stdin 175827184138.dkr.ecr.us-west-2.amazonaws.com
docker tag <image>:latest 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:latest
docker push 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:latest

# S3
aws s3 cp <file> s3://hwyuan-lab-artifacts-175827184138/<key>

# SNS
aws sns publish --topic-arn arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts --message "..."
```
