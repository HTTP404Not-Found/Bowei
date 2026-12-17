#!/usr/bin/env bash
# teardown-shared.sh — 撤銷 hwyuan 共享資源（S3/ECR/SNS/Cognito）
# 注意：此腳本「尚未執行」。執行前請確認這些資源確實要刪除。
# 使用：export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER="" && bash teardown-shared.sh
set -euo pipefail

ACCOUNT=175827184138
REGION=us-west-2
BUCKET=hwyuan-lab-artifacts-175827184138
POOL_ID=us-west-2_XAPWZNwj1
CLIENT_ID=43imsqu445q9202lagpnidgnu1

echo "== 1/5 刪除 S3 bucket（需先清空，含 versioned objects）=="
aws s3 rb "s3://${BUCKET}" --force || true

echo "== 2/5 刪除 ECR repo: hwyuan-portal-backend =="
aws ecr delete-repository --repository-name hwyuan-portal-backend --force || true

echo "== 3/5 刪除 ECR repo: hwyuan-portal-frontend =="
aws ecr delete-repository --repository-name hwyuan-portal-frontend --force || true

echo "== 4/5 刪除 SNS topic: hwyuan-platform-alerts =="
aws sns delete-topic --topic-arn "arn:aws:sns:${REGION}:${ACCOUNT}:hwyuan-platform-alerts" || true

echo "== 5/5 刪除 Cognito app client 與 user pool: hwyuan-tenants =="
aws cognito-idp delete-user-pool-client --user-pool-id "${POOL_ID}" --client-id "${CLIENT_ID}" || true
aws cognito-idp delete-user-pool --user-pool-id "${POOL_ID}" || true

echo "Teardown 完成（若某些資源已不存在，指令會報錯但不中斷，以 || true 處理）"