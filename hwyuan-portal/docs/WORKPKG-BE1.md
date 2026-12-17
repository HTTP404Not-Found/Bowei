# WORKPKG-BE1：/apps 卡「載入中…」修复 ＋ 預設不主動建立副本

日期：2026-12-17。包：BE1。繁中；token／密碼值一律不落地。

## 問題

1. 使用者開 `https://console.hwyuan.uk/apps` 只看到「我的應用… 載入中…」，一直不動。
2. 需求：「預設不主動建立副本」——確認建 app 時預設 replicas 與是否有預設多建副本的行為。

## 診斷（做了什麼）

### (a) /apps 卡載入中

實測（SRP admin token，port-forward svc/backend 18000）：

| 請求 | 結果 | 耗時 |
|---|---|---|
| `GET /v1/apps`（有 token） | 404 `{"detail":"租戶尚未建立"}` | 0.74s |
| `GET /v1/apps`（無 token） | 401 `{"detail":"缺少bearer token"}` | 0.62s |
| `https://console.hwyuan.uk/v1/apps`（公網 rewrite） | 401 | 0.66s |
| 新瀏覽器開 `/apps`（無登入） | 正確顯示「尚未登入」 | fetch ~0.5s |

結論：**後端與 rewrite 沒有 hang**；正常路徑（401／404）會正確結束 loading。
卡載入中的根因是**前端 fetch 無逾時**：`lib/api.ts` 的 `request()` 直接 `await fetch(...)`，
fetch 無內建逾時——後端 pod 重啟（當日 backend/frontend 各 RESTARTS 1）、節點或網路停滯時，
promise 永不 settle → 頁面永遠停在 `source==='loading'`。另：無 token 時虽会收到 401，
但仍白出一趟請求；預检查可讓「未登入」態不依賴 fetch 完成。

### (b) 預設 replicas

- **後端（權威）**：`backend/app/schemas.py:55` `AppCreate.replicas: int = Field(default=1, ge=1, le=20)`；
  `routers/apps.py:161` 直接用 `body.replicas` → **POST /v1/apps 不帶 replicas 預設 1，無需改**。
- stacks 路徑：`routers/stacks.py:107` 預設 1，且 `:332` 僅 `replicas>1` 才寫入 → 不主動多建。
- **前端（問題所在）**：`app/deploy/DeployWizard.tsx:76` `useState(2)` ＋ `:80 autoScale=true`
  ＋ `:84 asMin=2` → 部署精靈**預設建 2 副本、預設開 HPA(min 2/max 6)＋rebalance**，
  建立後立即 PATCH——這就是「預設主動建立（擴充）副本」的來源。
- `app/apps/[id]/page.tsx:168` 擴縮區初始 `useState(2)`（載入後被實際值覆寫，但預設值應為 1）。

## 修改（改了哪些檔）

1. `frontend/lib/api.ts`
   - `request()` 加 AbortController 逾時（`REQUEST_TIMEOUT_MS = 15_000`）；逾時抛
     `ApiError(0, '請求逾時（超過 15 秒），請稍後重試')` → 各頁據此進 error 態（含重試按鈕）。
   - 所有走 `request()` 的 API（apps／usage／billing／admin…）一次受益。
2. `frontend/app/apps/page.tsx`
   - useEffect 預检查 `getAuthToken()`：無 token → 直接 `source='unauthorized'`（登入提示），
     不出請求、不依賴 fetch。
   - 401／404「租戶尚未建立」／error 分支原有邏輯保留；逾時經 (1) 自動結束 loading。
3. `frontend/app/usage/page.tsx`、`frontend/app/billing/page.tsx`
   - 同風格套用：無 token → 直接 unauthorized 態。
4. `frontend/app/deploy/DeployWizard.tsx`
   - `replicas` 預設 2→**1**；`autoScale` 預設 true→**false**；`asMin` 2→**1**。
   - 使用者可隨時手動調高（滑桿 min=1、HPA 面板逻辑不变）。
5. `frontend/app/apps/[id]/page.tsx`
   - 擴縮區 `replicas` 初始 2→**1**（載入後仍以應用實際值覆寫）。

後端**未改**（預設已為 1，符合「不改 default」）。

## 建置與部署

- `npx tsc --noEmit` ✓（exit 0）。
- 映像：`hwyuan-portal-frontend:be1-20261217-r1`（linux/amd64 QEMU 交叉，
  build-arg 三值與執行中映像一致：`NEXT_PUBLIC_COGNITO_DOMAIN=https://hwyuan-console.auth.us-west-2.amazoncognito.com`、
  `NEXT_PUBLIC_COGNITO_CLIENT_ID=43imsqu445q9202lagpnidgnu1`、`NEXT_PUBLIC_COGNITO_SCOPES=openid email profile`）→ push ECR。
- 部署：frontend deployment 不在 ArgoCD/GitOps 範圍（`hwyuan-gitops/platform/portal` 只含 backend），
  以 `kubectl -n hwyuan-portal set image` 更新 → rollout 驗證。

## 驗證

- `npx tsc --noEmit` ✓；QEMU build `✓ Compiled successfully`，BUILD_EXIT=0。
- 映像 `be1-20261217-r1` digest `sha256:146ddae52786bd060dab80e92af264f658b0cd9a9f3248ba1ba647fa0027f112` → ECR push ✓ →
  `kubectl set image deploy/frontend` → rollout ✓（frontend-84955569bc-brpgn 1/1）。
- 瀏覽器實測（新 session、無登入）：
  - `/apps`：立即顯示「尚未登入⋯前往登入」（未偵測到登入 token），**不再卡「載入中…」** ✓
  - `/usage`、`/billing`：同風格直接顯示未登入提示 ✓
  - `/deploy` 精靈步驟 3：副本數預設 **1**、「自動擴縮」**未勾選**（「目前 1 副本」）✓
- API：`https://console.hwyuan.uk/v1/apps` 無 token → 401（0.66s）；`/health` 200。
- 注意：驗證期間後端曾被平行部署重啟（backend 新 ReplicaSet，非本包所为），短暂 500 属重啟窗口，rollout 完成後恢复 200／401。
- 逾時路徑（fetch 卡住 15s → error 態＋重試）為代碼層修復，無法在正常後端下實測触发；
  tsc＋build 通過，逻辑为 AbortController 标准用法。