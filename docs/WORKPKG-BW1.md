# WORKPKG-BW1｜重建 frontend（帶 Cognito 3 build-arg）→ 修「尚未設定 Cognito」再現

> 日期：2026-12-17（Asia/Taipei）
> 執行者：sub-agent BW1
> 範圍：`hwyuan-portal/frontend` **原始碼零改動**（只重建映像＋部署）；新增本文件。
> 結果：**通過**。`https://console.hwyuan.uk/login` 已不再出現「尚未設定 Cognito」，HTML 含 Cognito domain。

## 1. 問題與根因

- 現象：`/login` 再見「尚未設定 Cognito（NEXT_PUBLIC_COGNITO_DOMAIN／NEXT_PUBLIC_COGNITO_CLIENT_ID）；可使用下方開發模式」。
- 實測基线（修前）：`kubectl` 看 deploy frontend image＝`…hwyuan-portal-frontend@sha256:63ed865dab80…`（BP1 部署）；`curl /login` → HTTP 200、`grep -c '尚未設定 Cognito'`＝**1**、`grep -c 'amazoncognito'`＝**0**。
- 根因：與 BM1 相同——`NEXT_PUBLIC_COGNITO_*` 是 **build-time** 內嵌（`frontend/Dockerfile` build stage ARG）。BP1 的建置未帶 `--build-arg`（未走 `scripts/build-frontend.sh`），映像内 domain/client id 為空字串 → `lib/auth.ts getCognitoConfig` 回 null → /login 退回開發模式文案。
- 對照：BM1（`bm1-20261217`＝`sha256:39cf991a…`）当时已带三值建成並驗證通過；BP1 其後以無 args 的映像覆蓋部署，造成回退。

### 使用的 3 個 build-arg（值皆為公開設定，不含金鑰；與 `scripts/build-frontend.sh` 固化值一致）

| ARG | 值 |
|---|---|
| `NEXT_PUBLIC_COGNITO_DOMAIN` | `https://hwyuan-console.auth.us-west-2.amazoncognito.com` |
| `NEXT_PUBLIC_COGNITO_CLIENT_ID` | `43imsqu445q9202lagpnidgnu1` |
| `NEXT_PUBLIC_COGNITO_SCOPES` | `openid email profile` |

## 2. 重建與部署

1. **前置確認**：任務上下文提示「Lab AWS session 已過期」，但實測 `aws sts get-caller-identity --profile hwyuan` **通過**（voclabs role，Account 175827184138）、ECR repo 可 describe、`kubectl`（KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）正常、5 節點全 Ready → 直接执行，未停手。
2. **樹快照**：build 前確認 `hwyuan-portal/frontend` 含 BQ1 改動（`lib/port-policy.ts`、`app/deploy/DeployWizard.tsx` 的 `primary_port`）及其他並行工作包改動（AppShell、compose/、builds/ 等，15:41 後有更新）；`npx tsc --noEmit` 通過（型別零錯誤）。本包未 revert 任何人的變更。
3. **建置**（走固化腳本，log `/tmp/bw1-build.log`）：
   ```
   ./scripts/build-frontend.sh bw1-20261217
   # = docker buildx build --platform linux/amd64 + 3 個 Cognito build-arg
   #   -t 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:bw1-20261217 --push
   ```
   `✓ Compiled successfully`、lint／型別檢查通過、`BUILD_EXIT=0`。
4. **映像**：`hwyuan-portal-frontend:bw1-20261217`＝`sha256:4a2ffefba9b7ab5f6be1d65b8829117e97e039ee148818a31a0fe0ce2bba645d`。
5. **映像內容驗證**（部署前）：`docker run --rm --platform linux/amd64 … grep` → `/app/.next/static/chunks/app/login/page-7d3c22ecf8de482a.js` 同时含 cognito domain 與 client id `43imsqu…`。（bundle 内仍含「尚未設定 Cognito」字串＝未設定時的 fallback 文案，屬預期；線上是否渲染取決於 build-arg 是否有值。）
6. **部署**：`kubectl -n hwyuan-portal set image deploy/frontend frontend=…:bw1-20261217` → `rollout status` **successfully rolled out**；pod imageID＝`sha256:4a2ffef…` 與 push digest 一致。frontend deploy 不在 ArgoCD selfHeal 路徑（同 BM1／WORKPKG-RP §5 結論），不会被回滚。

## 3. 線上驗證（18:2x，通過）

| 檢查 | 結果 |
|---|---|
| `curl https://console.hwyuan.uk/login` | HTTP **200** |
| `grep -c '尚未設定 Cognito'`（/login HTML） | **0**（修前＝1）✅ |
| HTML 含 Cognito domain | ✅ `hwyuan-console.auth.us-west-2.amazoncognito.com`（含「Hosted UI」字樣） |
| 其他頁 | `/`、`/apps`、`/builds`、`/compose`、`/deploy`、`/account`、`/registries`、`/usage`、`/report`、`/domains`、`/billing` 全 **200** |
| `/admin` | **403**——response header `server: awselb/2.0`、content-length 13，為 **ALB 層封鎖**（既有行為），非 frontend 映像問題；frontend pod 日志正常（`✓ Ready in 1665ms`） |

## 4. BQ1 前端改動 × 舊 backend schema 相容性檢查

目前樹含 BQ1 改動：`lib/port-policy.ts`（`exposedPortNumbers`／通用 port 規則）、`DeployWizard.tsx` 送出 `run_options.primary_port`。線上 backend 仍為舊映像（`…hwyuan-portal-backend@sha256:05482610…`，其 `RunOptions` **無** `primary_port` 欄位）。實測（在 backend pod 内）：

- `AppCreate.model_validate({…, 'run_options': {'ports': [8080], 'primary_port': 8080}})` → **通過，無 422**；pydantic 預設忽略未定義欄位（`model_dump()` 显示 `primary_port` 被丢弃），且 `/app/app/` 全樹無 `extra="forbid"`。
- 前端送出的其他欄位（`plan`、`docker_run_command`、`image_size_mb`）旧 backend `AppCreate` **都已存在**（實測 model_fields）。
- `POST /v1/images/inspect` 路由在旧 backend **存在**，且 `image_inspector.py` 回應含 `exposed_ports` → BQ1 步驟 1 的 ports 權威來源可用。
- `exposedPortNumbers(undefined)` 回 `[]` → DeployWizard 有 template_fallback 兜底，缺欄位不致崩溃。

**結論：旧 backend 不會因 BQ1 新欄位回 422，新 frontend 可单独部署（本次已做）。** 但 `primary_port` 在旧 backend 会被静默丢弃（部署結果由後端通用規則决定，不影响功能正确性）；要让 BQ1 的 primary_port 語意完整生效，仍需**等 BV1 Lab 回来後把含 BQ1 schema 的 backend 一起部署**（樹上 `backend/app/schemas.py`、`services/template_ports.py` 已含改動）。

## 5. 遗留／移交

| 事項 | 建議 |
|---|---|
| backend（含 BQ1 `primary_port` schema＋`template_ports.py`）未部署 | BV1 Lab 就緒後與 frontend 同批部署；部署前旧 backend 忽略 `primary_port`（無 422 風險，已實測） |
| BP1 类「無 build-arg 建置」再發生 | 一律走 `scripts/build-frontend.sh`（BM1 已固化 3 args）；CI／交接文件应禁止裸 `docker build` frontend |
| `/admin` ALB 403 | 既有 ALB 層行為，非本包範圍；如需開放走 ALB 規則調整 |

## 6. 模型呼叫用量

本工作包實際約 16 次模型呼叫（≤40 限制内）。