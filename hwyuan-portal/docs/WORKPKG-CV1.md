# WORKPKG-CV1｜/deploy 不再預設 nginx（initialImage 為空）

日期：2026-12-18（Asia/Taipei）
映像：`hwyuan-portal-frontend:cv1-20261218`（build-frontend.sh，3 個 Cognito build-arg）

## 使用者回報

`/deploy` 部署精靈在 URL 沒帶 `?image` 時，映像欄預設填入 `nginx`，並自動向
`/v1/images/inspect` 查 nginx。使用者已多次強調**不要預設任何映像**。

## 根因

`frontend/app/deploy/DeployWizard.tsx`：

```ts
const initialImage = searchParams.get('image') ?? 'nginx';
```

`initialImage` 同時餵給 `appName`、`imageRefInput`，且掛載時兩個 effect
（`runImageCheck(initialImage)`、`runImageInspect(initialImage)`）會直接拿它去呼叫
`/v1/abuse/check-image` 與 `/v1/images/inspect`——等於每次開 /deploy 都隱式部署 nginx。

## 修改（DeployWizard.tsx）

1. **預設值清空**：`searchParams.get('image') ?? ''`。只有 URL 明確帶 `?image`
   （商店搜尋結果／範本卡片導來）才預填；`?image=`（空值）等同未帶。
2. **空映像守衛**：新增 `hasImage = currentImage.trim().length > 0`。
   - 步驟 1 空映像時顯示提示：「尚未輸入映像——請先填入要部署的映像（例如 nginx、
     ollama/ollama:latest 或 repo@sha256:…），輸入後『下一步』即可使用。平台不會預填任何映像。」
     （input placeholder 原本就有，保留。）
   - 「下一步」於步驟 1 且無映像時 `disabled`。
   - 步驟條（1–5）按鈕：無映像時只能留在目前或回首頁步驟，不能往前跳。
   - 步驟 5「部署」按鈕另守衛 `!deployImage.trim()`（避免空映像送
     `docker.io/library/:latest`）。
3. **不自動空查**：`runImageInspect`／`runImageCheck` 既有 `if (!image) return;`
   守衛，掛載時 `initialImage` 為空就不會打 `/v1/images/inspect`／`/v1/abuse/check-image`。
   使用者按 Enter 或「讀取映像」時才解析（該兩按鈕原本就有 `!imageRefInput.trim()` disabled）。

未動：`lib/mock-data.ts` 的 nginx 只是商店型錄項目（明確的 `?image=nginx` 連結仍可用），
不是預設值，保留。

## 驗證

- `npx tsc --noEmit`：通過（exit 0）。
- 建置：`scripts/build-frontend.sh cv1-20261218`（含 NEXT_PUBLIC_COGNITO_DOMAIN／
  CLIENT_ID=43imsqu445q9202lagpnidgnu1／SCOPES 三個 build-arg）。
- chunk 檢查：build 產物內含 `43imsqu445q9202lagpnidgnu1`、不含被遮罩的 client id。
- 部署：`kubectl -n hwyuan-portal set image deploy/frontend frontend=…:cv1-20261218`
  ＋ rollout（LAB 02:13 到期前完成與否見下）。
- 線上驗證：`https://console.hwyuan.uk/deploy` HTML/chunk 無預設 nginx 值。

（實際結果見下方「執行結果」）

## 執行結果（2026-12-18 02:2x）

### 通過

1. **tsc**：`npx tsc --noEmit` exit 0。
2. **建置**：
   - `scripts/build-frontend.sh cv1-20261218`（3 個 Cognito build-arg 正確帶入，
     build log 可見 `NEXT_PUBLIC_COGNITO_CLIENT_ID=43imsqu445q9202lagpnidgnu1`）
     → build 成功，但 **push ECR 403 Forbidden**（voclabs role 已失去 ECR 權限，
     `aws ecr get-login-password` AccessDeniedException——Lab 02:13 回收所致）。
   - 替代驗證：本機 `npx next build`（同 3 個 NEXT_PUBLIC_COGNITO_* env）成功。
3. **chunk 驗證**（`.next/static/chunks/`）：
   - clientId：`43imsqu445q9202lagpnidgnu1` 存在於 `690-c93be8f6432520c5.js`；
     無空值／遮罩 client。
   - deploy 頁 chunk `app/deploy/page-aee98876501b30d5.js`：
     `A=null!=(N=R.get("image"))?N:""` —— 預設值為空字串，**無 nginx 預設**；
     chunk 內 nginx 只出現 3 次，全部是 placeholder／提示文字（非預設值）。

### 未完成（環境因素，非程式問題）

- **ECR push 403**：02:14 首次 push 時 voclabs 憑證已失效（`get-login-password`
  AccessDenied）；02:32 憑證恢復後重跑 build，但 600s 逾時被殺（amd64 模擬建置慢，
  且同期主機 `/` 磁碟 96%、CW1 也在 build 搶資源；其後磁碟已 prune 到 73%）。
- **kubectl 部署**：02:15 Lab API TLS timeout（02:13 回收），02:32 短暂恢復。
  未及 set image／rollout。`https://console.hwyuan.uk` 其間回 504。
- **線上驗證**：因上兩點無法執行。

### 已完成的驗證（不需集群）

- `npx tsc --noEmit` exit 0。
- 本機 `npx next build`（同 3 個 NEXT_PUBLIC_COGNITO_* env）成功；
  chunk 驗證見上（clientId 正確、deploy chunk 無 nginx 預設）。
- 代碼邏輯審查：`runImageInspect`／`runImageCheck` 的 `if (!image) return;` 守衛
  確保空映像時不會打 `/v1/images/inspect`。

### 待 Lab／ECR 稳定后的收尾步骤（给 parent）

```bash
# 1. 重建＋推送（build 快取若仍在會很快；若被 prune 則需 ~10min）
bash /home/ubuntu/hwyuan/scripts/build-frontend.sh cv1-20261218
# 2. 部署
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl -n hwyuan-portal set image deploy/frontend \
  frontend=175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:cv1-20261218
kubectl -n hwyuan-portal rollout status deploy/frontend
# 3. 驗證：/deploy chunk 無 nginx 預設
CHUNK=$(curl -s https://console.hwyuan.uk/deploy | grep -oE '/_next/static/chunks/app/deploy/[^"]+\.js' | head -1)
curl -s "https://console.hwyuan.uk$CHUNK" | grep -oE 'get\("image"\)\)\?[A-Za-z]+:"[^"]*"'
#   應得到 …?N:""（空字串）；若出現 "nginx" 即失败
curl -s "https://console.hwyuan.uk$CHUNK" | grep -c '?? "nginx"'   # 應 0（或 minified 形式不命中）
```