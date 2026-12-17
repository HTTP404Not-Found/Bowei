# WORKPKG-BM1｜重建 frontend 映像（帶 NEXT_PUBLIC_COGNITO_* build args）→ 修「尚未設定 Cognito」

> 日期：2026-12-17（Asia/Taipei）
> 範圍：`hwyuan-portal/frontend` **原始碼零改動**（只重建映像＋部署）；新增 `scripts/build-frontend.sh`、本文件。
> 結果：**通過**。`https://console.hwyuan.uk/login` 已显示 Cognito Hosted UI 登入按钮，不再出现「尚未設定 Cognito」。

## 1. 問題與根因（實測查證）

- 現象：`https://console.hwyuan.uk/login` 显示「尚未設定 Cognito（NEXT_PUBLIC_COGNITO_DOMAIN／NEXT_PUBLIC_COGNITO_CLIENT_ID）；可使用下方開發模式」。
- 线上 deployment 当时 image：`hwyuan-portal-frontend@sha256:8ad29f1efc06…`＝ECR tag **`bi1-20261217`**（14:38 push）——該次 build **未帶** Cognito build-arg（Dockerfile 默认空字串）。
- Pod 内实测：`env | grep -i cognito` → `NEXT_PUBLIC_COGNITO_DOMAIN=`（空，runtime stage 預設值）；deployment env 只有 `BACKEND_URL`。
- 旧 HTML 实测：`grep -c '尚未設定 Cognito'` → **1**；无任何 `amazoncognito` 引用。
- 根因：`NEXT_PUBLIC_COGNITO_*` 是 **build-time** 內嵌（`frontend/Dockerfile` build stage ARG :18-20；runtime stage 另需 `NEXT_PUBLIC_COGNITO_DOMAIN` 給 `middleware.ts` 組 CSP connect-src，:37-38）。改 Deployment env 无效，必須重建映像時帶 `--build-arg`。

## 2. 正確做法依據（既有 build 紀錄）

- `docs/WORKPKG-RB2.md` §1/§4：`rb2-20261217` 映像带 Cognito args 建成、login chunk 含 cognito domain 的驗證法。
- `docs/WORKPKG-RD.md` §② P0：三個 build-arg 的完整值。
- `docs/WORKPKG-RP.md` §5：`rp2-20261217` 同样带三值；frontend deploy 不在 ArgoCD `platform-portal` path 内，可直接 `set image`（backend 才会被 selfHeal 回滚）。
- buildx 指令型录：`docker buildx build --platform linux/amd64 …`（宿主 aarch64 → QEMU 交叉建置，参见 WORKPKG-GY／UA10）。

### 使用的 3 個 build-arg（值皆為公開設定，不含金鑰）

| ARG | 值 |
|---|---|
| `NEXT_PUBLIC_COGNITO_DOMAIN` | `https://hwyuan-console.auth.us-west-2.amazoncognito.com` |
| `NEXT_PUBLIC_COGNITO_CLIENT_ID` | `43imsqu445q9202lagpnidgnu1` |
| `NEXT_PUBLIC_COGNITO_SCOPES` | `openid email profile` |

（租戶池 `us-west-2_XAPWZNwj1` console client；Authorization Code + PKCE，回呼 `https://console.hwyuan.uk/login`——WORKPKG-RO 後已移除 implicit。`middleware.ts`／`lib/auth.ts` 會自行去 protocol 前綴，带不带 `https://` 皆可；與同期 BK1／BK2 build 所用值一致。）

## 3. 重建與部署

1. **共享樹快照**：build 前確認 `hwyuan-portal/frontend` 為最新（BK1–BK5 並行改檔至 15:37，包含 `lib/api.ts`、`AppShell.tsx`、`compose/`、`builds/` 等）；本包**未 revert 任何人的變更**，直接以 15:41 的樹快照建置（`npm run build` ✓ Compiled successfully、型別檢查通過——同時证明BK 们的并行改动可编译）。
2. **建置**（15:41–15:51，QEMU amd64，log `/tmp/bm1-build.log`）：
   ```
   docker buildx build --platform linux/amd64 \
     --build-arg NEXT_PUBLIC_COGNITO_DOMAIN=https://hwyuan-console.auth.us-west-2.amazoncognito.com \
     --build-arg NEXT_PUBLIC_COGNITO_CLIENT_ID=43imsqu445q9202lagpnidgnu1 \
     --build-arg "NEXT_PUBLIC_COGNITO_SCOPES=openid email profile" \
     -t 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:bm1-20261217 \
     --push ./frontend
   ```
3. **映像**：`hwyuan-portal-frontend:bm1-20261217`＝`sha256:39cf991ae507a5baa7efa145d77f748a2338aceb61c8d02ea8a54606bfad13df`。
4. **映像內容驗證**（部署前）：`docker run --rm --platform linux/amd64 … grep` → `/app/.next/static/chunks/app/login/page-*.js` 同时含 cognito domain 與 client id。
5. **部署**（15:53）：`kubectl -n hwyuan-portal set image deploy/frontend frontend=…:bm1-20261217` → `rollout status` **successfully rolled out**；pod imageID 與 push digest 一致。

## 4. 線上驗證（15:55，通過）

| 檢查 | 結果 |
|---|---|
| `curl /login` | **200**；`grep -c '尚未設定 Cognito'` → **0**（原本 1）✅ |
| HTML 含 cognito domain | ✅（`hwyuan-console.auth.us-west-2.amazoncognito.com`） |
| CSP header（runtime ARG） | ✅ `connect-src 'self' https://hwyuan-console.auth.us-west-2.amazoncognito.com` |
| Serve 的 login chunk | ✅ 含 client id `43imsqu…gnu1`、`oauth2/authorize`＋`oauth2/token`（PKCE flow） |
| 頁面文字 | ✅ 「Cognito Hosted UI（hwyuan-console.auth…」登入按钮存在 |
| 其他頁 | `/`、`/apps`、`/billing` 皆 **200**（BK 并行改动未破版） |

## 5. 改動檔案

| 檔 | 動作 |
|---|---|
| `scripts/build-frontend.sh` | **新增**：固化 3 個 Cognito build-arg 的建置腳本（見下） |
| `docs/WORKPKG-BM1.md` | 本文件 |

`hwyuan-portal/frontend/**` 原始碼：**零改動**。未动 STATUS-MATRIX.md、未動 backend／gitops。

## 6. 建議：build script（已落地）

`scripts/build-frontend.sh`（本次新增）把三個 build-arg 寫死在腳本內（值可经环境变量覆写），用法：

```
AWS_PROFILE=hwyuan scripts/build-frontend.sh [TAG]   # 默认 tag=bm-YYYYMMDD，--push 直推 ECR
PUSH=0 scripts/build-frontend.sh [TAG]               # 只建本地 --load
```

脚本文字内注明了漏带 args 的后果（/login 退回开发模式）与验证指令。**后续任何 frontend 重建请一律走此脚本**；BK1–BK5 等并行包若自行 buildx，也建议比照其参数（本次观察到 bk1／bk2 的 build 已带相同三值）。可选进一步：把脚本接入 CI 或在 `frontend/README.md` 指引用法，让「漏带 build-arg」结构性不可能发生。

## 7. 遗留／注意

1. **ECR `latest` tag 未动**（仍指 12:01 的旧映像 `sha256:561b6470…`）：deployment 以明确 tag／digest 引用，`latest` 无人消费；且 BK 并行包可能 also 更新 `latest`，为避免互踩本次不碰。需要时 `docker buildx imagetools create -t …:latest …:bm1-20261217`。
2. **BK1–BK5 仍在跑**：他们后续若再 build＋set image（其 build 已带 Cognito args，如 15:32 起跑的 `bk1-20261217-r1`／`bk2-20261217`），线上会换成他们的映像——不影响本修复（Cognito 已烘入），但 digest 会变；验收时以「/login 无『尚未設定 Cognito』＋CSP connect-src 含 cognito domain」为准。
3. 本包 build 快照（15:41）与 BK 后续改动可能有时间差；若 BK 的页面改动需上线，以他们自己的 build／部署为准，本包不代建。
4. Cognito client 若将来换 domain／client id，须同步更新 `scripts/build-frontend.sh` 内的预设值并重建。