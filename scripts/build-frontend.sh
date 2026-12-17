#!/usr/bin/env bash
# build-frontend.sh — hwyuan-portal frontend 映像建置（BM1，2026-12-17）
#
# 背景：NEXT_PUBLIC_COGNITO_* 是 build-time 內嵌變數（Dockerfile ARG）。
# 漏帶 --build-arg 時 /login 會退回「開發模式」（顯示「尚未設定 Cognito」），
# 線上曾因此出包（bi1-20261217 等）。本腳本把 3 個 Cognito build-arg 固化，
# 重建時一律走這裡，避免再漏。
#
# 用法：
#   ./build-frontend.sh [TAG]          # 預設 tag = bm-YYYYMMDD（--push 直推 ECR）
#   PUSH=0 ./build-frontend.sh [TAG]   # 只建本地（--load），不推送
#
# 前置：AWS_PROFILE=hwyuan；ECR 已登入（腳本会自動重新 get-login-password）。
set -euo pipefail

REG="${ECR_REG:-175827184138.dkr.ecr.us-west-2.amazonaws.com}"
REPO="hwyuan-portal-frontend"
REGION="us-west-2"
AWS_PROFILE="${AWS_PROFILE:-hwyuan}"
export AWS_PROFILE

# ── Cognito（租戶池 us-west-2_XAPWZNwj1 的 console client；皆為公開值，不含金鑰）──
# 來源：docs/WORKPKG-RB2.md §1、docs/WORKPKG-RD.md P0、frontend/.env.example
# client 43imsqu445q9202lagpnidgnu1：Authorization Code + PKCE（WORKPKG-RO 起），
# callback https://console.hwyuan.uk/login。
COGNITO_DOMAIN="${COGNITO_DOMAIN:-https://hwyuan-console.auth.us-west-2.amazoncognito.com}"
COGNITO_CLIENT_ID="${COGNITO_CLIENT_ID:-43imsqu445q9202lagpnidgnu1}"
COGNITO_SCOPES="${COGNITO_SCOPES:-openid email profile}"

TAG="${1:-bm-$(date +%Y%m%d)}"
IMAGE="$REG/$REPO:$TAG"
PUSH="${PUSH:-1}"
FRONTEND_DIR="$(cd "$(dirname "$0")/../hwyuan-portal/frontend" && pwd)"

echo "==> ECR login ($REGION)"
aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "$REG" >/dev/null

PUSH_FLAG=(--push)
if [ "$PUSH" = "0" ]; then PUSH_FLAG=(--load); fi

echo "==> buildx build $IMAGE (platform linux/amd64, context $FRONTEND_DIR)"
docker buildx build \
  --platform linux/amd64 \
  --build-arg "NEXT_PUBLIC_COGNITO_DOMAIN=$COGNITO_DOMAIN" \
  --build-arg "NEXT_PUBLIC_COGNITO_CLIENT_ID=$COGNITO_CLIENT_ID" \
  --build-arg "NEXT_PUBLIC_COGNITO_SCOPES=$COGNITO_SCOPES" \
  -t "$IMAGE" \
  "${PUSH_FLAG[@]}" \
  "$FRONTEND_DIR"

echo "==> done: $IMAGE"
echo "==> 部署：kubectl -n hwyuan-portal set image deploy/frontend frontend=$IMAGE"
echo "==> 驗證：curl -s https://console.hwyuan.uk/login | grep -c '尚未設定 Cognito'  # 應為 0"