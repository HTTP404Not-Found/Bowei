# hwyuan-portal Docker Images — ECR 推送結果

日期：2026-12-15（UTC 19:34 推送完成）
帳號：175827184138／Region：us-west-2
Registry：`175827184138.dkr.ecr.us-west-2.amazonaws.com`
建置主機：本機 aarch64（Docker 29.1.3），映像平台 linux/arm64
Dockerfile 未修改；backend／frontend 建置與推送皆成功（exit 0）。

## hwyuan-portal-backend

| 項目 | 值 |
|---|---|
| Image URI（tagged） | `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:latest` |
| Digest（tag `latest`，manifest list） | `sha256:c208b6f61e1e5fb8179f11a02d78842fd5aba81cdd381f4ba9fe8f9860df544d` |
| 本機映像尺寸 | 75,823,393 bytes（約 75.8 MB，linux/arm64） |
| Build | 成功，exit 0（log：`/tmp/build-backend.log`） |
| Push | 成功，exit 0（log：`/tmp/push-backend.log`） |
| ECR 驗證 | `aws ecr describe-images` 可見 `latest` tag 與上列 digest（imagePushedAt 2026-12-15 19:34:04 UTC） |

ECR 內另有 2 個 untagged manifest（`sha256:1189baa7…`、`sha256:d551dc0b…`），為 buildx 附帶的 attestation／子 manifest，屬正常現象。

## hwyuan-portal-frontend

| 項目 | 值 |
|---|---|
| Image URI（tagged） | `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:latest` |
| Digest（tag `latest`，manifest list） | `sha256:e9f45bf2ec4efdfbe4345a50d042e46da822ebb3698a874857978e926d087e91` |
| 本機映像尺寸 | 155,188,227 bytes（約 155.2 MB，linux/arm64） |
| Build | 成功，exit 0（log：`/tmp/build-frontend.log`；Next.js build 約 32 秒） |
| Push | 成功，exit 0（log：`/tmp/push-frontend.log`） |
| ECR 驗證 | `aws ecr describe-images` 可見 `latest` tag 與上列 digest（imagePushedAt 2026-12-15 19:34:14 UTC） |

ECR 內另有 2 個 untagged manifest（`sha256:bb16800e…`、`sha256:4498880a…`），同為 buildx attestation／子 manifest。

## 執行指令（實際使用）

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
REG=175827184138.dkr.ecr.us-west-2.amazonaws.com
aws ecr get-login-password --region us-west-2 | docker login --username AWS --password-stdin $REG
docker build -t $REG/hwyuan-portal-backend:latest /home/ubuntu/hwyuan/hwyuan-portal/backend
docker build -t $REG/hwyuan-portal-frontend:latest /home/ubuntu/hwyuan/hwyuan-portal/frontend
docker push $REG/hwyuan-portal-backend:latest
docker push $REG/hwyuan-portal-frontend:latest
aws ecr describe-images --repository-name hwyuan-portal-backend
aws ecr describe-images --repository-name hwyuan-portal-frontend
```

## 備註

- `describe-images` 回傳的 `imageSizeBytes` 為 null（tagged digest 為 manifest list 類型，ECR 此欄位不回填）；尺寸以本機 `docker image inspect` 為準。
- frontend 目錄無 `.dockerignore`，宿主機 `node_modules`（317 MB）會被 COPY 進 build context，但 Dockerfile 內已 `rm -rf node_modules && npm ci` 處理，建置結果正常；未更動任何檔案。
- 未刪除或修改任何既存容器、鏡像或 Dockerfile。