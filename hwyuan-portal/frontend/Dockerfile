# hwyuan-portal frontend (Next.js 15) — multi-stage
# ---- build stage ----
FROM node:22-alpine AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . ./
# next.config.mjs 的 rewrites 於 build 時讀取 BACKEND_URL（預設為叢集內 Service）
ARG BACKEND_URL=http://backend.hwyuan-portal.svc.cluster.local:8000
ENV BACKEND_URL=${BACKEND_URL}
# Cognito Hosted UI（任務 1.41；WORKPKG-MV）：NEXT_PUBLIC_* 為 build-time 內嵌，
# 未於 build 時帶入則 /login 維持「開發模式」（lib/auth.ts getCognitoConfig 回 null）。
# 租戶池 console client（implicit flow＋回呼 https://console.hwyuan.uk/login）
# 成立後，建映像時以 --build-arg 帶入以下三值（見 .env.example）。
ARG NEXT_PUBLIC_COGNITO_DOMAIN=""
ARG NEXT_PUBLIC_COGNITO_CLIENT_ID=""
ARG NEXT_PUBLIC_COGNITO_SCOPES="openid email profile"
ENV NEXT_PUBLIC_COGNITO_DOMAIN=${NEXT_PUBLIC_COGNITO_DOMAIN} \
    NEXT_PUBLIC_COGNITO_CLIENT_ID=${NEXT_PUBLIC_COGNITO_CLIENT_ID} \
    NEXT_PUBLIC_COGNITO_SCOPES=${NEXT_PUBLIC_COGNITO_SCOPES}
# BZ1（2026-12-17）：fail-fast——production build 必須帶 Cognito build-arg。
# 漏帶時 /login 會退回「尚未設定 Cognito」開發模式（線上曾出包，見
# scripts/build-frontend.sh 與 docs/WORKPKG-BZ1.md）。檢查放在重建 node_modules
# 的 npm ci 之前，缺 arg 直接失敗，不浪費第二次依賴安裝與 build 時間。
RUN if [ -z "$NEXT_PUBLIC_COGNITO_DOMAIN" ] || [ -z "$NEXT_PUBLIC_COGNITO_CLIENT_ID" ]; then \
      echo "ERROR: NEXT_PUBLIC_COGNITO_DOMAIN / NEXT_PUBLIC_COGNITO_CLIENT_ID 為必填 build-arg；" >&2; \
      echo "       請改用 scripts/build-frontend.sh（已固化 3 個 Cognito build-arg）。" >&2; \
      exit 1; \
    fi
# 宿主機 node_modules 可能被 COPY 進來（無 .dockerignore 限制），先移除再重建，避免平台不符
RUN rm -rf node_modules && npm ci
RUN npm run build

# ---- runtime stage ----
FROM node:22-alpine

ENV NODE_ENV=production

# WORKPKG-RO: middleware.ts (per-request CSP nonce) reads the Cognito domain at
# runtime to compose connect-src. This value is public (already inlined into the
# browser bundle); build-stage ENV does not carry over to the runtime stage, so
# it must be passed again here.
ARG NEXT_PUBLIC_COGNITO_DOMAIN=""
ENV NEXT_PUBLIC_COGNITO_DOMAIN=${NEXT_PUBLIC_COGNITO_DOMAIN}

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --omit=dev && npm cache clean --force

COPY --from=build /app/.next ./.next
# JG-08（WORKPKG-MD）：runtime 必須有 next.config.mjs——headers()/rewrites() 雖已
# build-time 烘焙進 .next/routes-manifest.json，但 poweredByHeader 是 runtime 選項，
# 缺config時 next start 用預設 true → 仍輸出 X-Powered-By: Next.js。
COPY --from=build /app/next.config.mjs ./next.config.mjs

# 非 root 執行（node:22-alpine 內建 node 使用者）
USER node

EXPOSE 3000

CMD ["npx", "next", "start", "-p", "3000"]