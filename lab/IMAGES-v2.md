# IMAGES-v2 — hwyuan-portal 鏡像重建記錄（2026-12-16）

## Backend（本次重建）
- Tag: `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:lab-amd64-v2`
- Digest: `sha256:eba7727316a7a86ab6e6af931910856f89bb9e0df752c2e1c0e7b709cb745821`
- 平台: linux/amd64（本機 aarch64，经 QEMU 模擬 build）
- Media type: `application/vnd.oci.image.index.v1+json`（含 build attestation 的 OCI index）
- 大小: 75,948,101 bytes；狀態 ACTIVE（ecr describe-images 已驗證）
- Build log: `/tmp/backend-build.log`；Push log: `/tmp/backend-push.log`
- `deploy/lab-override/backend.yaml` 的 image 已更新為上述 digest（**未 apply**）

## Frontend（未變動）
- 沿用既有 `hwyuan-portal-frontend:lab-amd64`（digest 同前次記錄），本次未重建、未推送。

## 環境修正（重要）
- 本機 aarch64 原本 `/usr/bin/qemu-x86_64`（Debian 動態連結版）經 binfmt_misc 在容器內 exec 失敗
  （`exec /bin/sh: no such file or directory`，因 qemu 需要在容器 rootfs 內解析 guest 函式庫）。
- 解法：改用 tonistiigi/binfmt 映像内的**靜態連結** qemu：
  - 复制到 `/usr/local/bin/qemu-x86_64-static`
  - 重新注册 binfmt_misc（flags `PF`，interpreter 指向上述靜態版）
  - 验证：`docker run --rm --platform linux/amd64 alpine:latest uname -m` → `x86_64`
- 此注册为临时（重启后失效）；如需持久化，可重跑
  `docker run --privileged --rm tonistiigi/binfmt --install amd64` 或把注册写入开机流程。

## 重建步骤（供复用）
```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
cd ~/hwyuan/hwyuan-portal/backend
docker build --platform linux/amd64 \
  -t 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:lab-amd64-v2 .
aws ecr get-login-password | docker login --username AWS --password-stdin \
  175827184138.dkr.ecr.us-west-2.amazonaws.com
docker push 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:lab-amd64-v2
aws ecr describe-images --repository-name hwyuan-portal-backend \
  --image-ids imageTag=lab-amd64-v2 --query 'imageDetails[0].imageDigest'
```