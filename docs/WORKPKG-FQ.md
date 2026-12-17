# WORKPKG-FQ — BL-065 console.hwyuan.uk/api 404：frontend API 設定對齊與同源 proxy rewrite

日期：2026-12-16（臺北時間）。執行者：子代理（工作包 FQ）。
關聯：`docs/WORKPKG-EU.md`（根因分析）、`docs/BACKLOG.md` BL-065、`docs/FINAL-URLS.md`、`lab/FRONTEND-REDEPLOY.md`、`hwyuan-portal/deploy/frontend.yaml`、`hwyuan-portal/frontend/`。

## 結論

1. **現況（本包未部署前）維持 EU 所述**：`https://console.hwyuan.uk/api`、`/api/health`、`/v1/apps`、`/health`、`/healthz` 仍為 Next.js 404；`/api/` 為 308 → `/api` → 404。本包依限制**未重建映像、未改動叢集／ALB／AWS**，因此對外行為尚未改變。
2. **根因確認（三項互相印證）**：
   - 部署 pod 的 `/app/.next/routes-manifest.json` 為 `rewrites=[]`；`app-path-routes-manifest.json` 只有頁面路由（`/`、`/apps`、`/billing`、`/compose`、`/deploy`、`/login`、`/admin`、`/apps/[id]`），沒有任何 API route handler。
   - runtime 映像 `/app` 只有 `.next`、`node_modules`、`package.json`、`package-lock.json`，**沒有 `next.config.mjs`**；Deployment env 只有 `BACKEND_URL`，而前端程式碼不讀它。
   - `lib/api.ts` 的 `API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? ''`；部署映像建置時未注入該變數，瀏覽器端讀到 `process.env` shim 的空值 → `API_BASE=''`，於是打同源 `/health`、`/v1/*` → Next 404 → 各頁 fallback 到 mock 資料。
3. **正確修法（本包已實作原始碼層）**：由 frontend 自己當同源 reverse proxy（不改 ALB、不另開 api 網域）：
   - `next.config.mjs` 新增 `rewrites()`，destination 使用 `BACKEND_URL`（build 時讀取；預設叢集內 Service `http://backend.hwyuan-portal.svc.cluster.local:8000`）：

     | source | destination | 用途 |
     |---|---|---|
     | `/api` | `${BACKEND_URL}/health` | 讓 `/api` 直接回健康 JSON；`/api/` 308 → `/api` → 200，解 BL-065 的 404 |
     | `/api/:path*` | `${BACKEND_URL}/:path*` | 去掉 `/api` 前綴：`/api/health` → `/health`、`/api/v1/apps` → `/v1/apps` |
     | `/v1/:path*` | `${BACKEND_URL}/v1/:path*` | 前端現行 `API_BASE=''` 的相對路徑呼叫 |
     | `/health`、`/healthz` | `${BACKEND_URL}/health` | 後端健康端點（後端無 `/healthz`，以此為別名補齊） |

   - **env 名稱語意對齊**：
     - `NEXT_PUBLIC_API_BASE`＝build-time、瀏覽器可見；空字串＝同源相對路徑；**只改 Deployment env 不會改變已建置的瀏覽器 bundle**。
     - `BACKEND_URL`＝server-side／build-time（只給 `next.config.mjs` rewrites 使用，不進瀏覽器）；Dockerfile build stage 新增 `ARG BACKEND_URL`（預設同叢集 Service），讓 `deploy/frontend.yaml` 既有的 `BACKEND_URL` 有名實相符的注入點。
     - 新增 `hwyuan-portal/frontend/.env.example` 記錄方案 A（同源 proxy）與方案 B（獨立 API 網域）。
4. **本機端到端驗證通過**（見證據 6–9）：以 scratch 重建 `.next`、`BACKEND_URL` 指向 `kubectl port-forward svc/backend`，`/api`、`/api/`、`/api/health`、`/health`、`/healthz` 皆 200；`/api/v1/apps`、`/v1/apps` 回後端 401（證明 rewrite 確實到 FastAPI 而非 Next 404）；`/api/v1/nonexistent` 回後端 JSON 404；`Authorization` header 有轉送；在「沒有 `next.config.mjs` 的 runtime 形狀」下同樣有效（rewrites 已烘進 `.next/routes-manifest.json`）。
5. **生效條件**：需重建 frontend 映像並 rollout（照 `lab/FRONTEND-REDEPLOY.md`）。本包受「不重建映像」限制，尚未套用至叢集；WebSocket（日誌／終端）不受 Next rewrites 支援，列於未解決事項。

## 證據

1. **現況量測（2026-12-16，curl `https://console.hwyuan.uk`）**：

   | 路徑 | 結果 |
   |---|---|
   | `/api` | 404（Next.js not-found） |
   | `/api/` | 308 → `/api` |
   | `/api/health` | 404 |
   | `/v1/apps` | 404 |
   | `/health` | 404 |
   | `/healthz` | 404 |

2. **部署 pod 路由表**（`kubectl exec -n hwyuan-portal deploy/frontend` 讀檔）：
   - `/app/.next/routes-manifest.json`：`rewrites=[]`、`redirects=['/:path+/']`（尾斜線 308）。
   - `/app/.next/app-path-routes-manifest.json`：僅頁面路由，無 `api`。
3. **部署環境**：`kubectl get deploy frontend -n hwyuan-portal -o jsonpath='{...env[*]}'` → 僅 `BACKEND_URL=http://backend.hwyuan-portal.svc.cluster.local:8000`；映像 `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend@sha256:3ce528d5490a5d2395855420679ebc4dc8f94f669e001bac10f67308da8e75d5`（tag `lab-amd64-v3`）。
4. **runtime 映像內容**：`/app` 只有 `.next`、`node_modules`、`package.json`、`package-lock.json`，無 `next.config.mjs`；代表任何「只改 runtime 設定檔」的作法在現有 pod 不可行，必須重建映像。
5. **瀏覽器 bundle**：`/app/.next/static/chunks/469-af4eba65aeee45c0.js` 內為
   `let r=null!==(o=e(2818).env.NEXT_PUBLIC_API_BASE)&&void 0!==o?o:""`；
   webpack module 2818 在 client 端先取 `globalThis.process?.env`，不存在則 fallback 到 process shim → 空值，故部署後 `API_BASE` 為空字串。`lib/api.ts` 因此打同源 `/health`、`/v1/*`。
6. **設定靜態檢查**：`node --check next.config.mjs` 通過；動態 import 取得 5 筆 rewrites（destination 為預設叢集 Service）；以 `BACKEND_URL=http://example.internal:9999/` 覆寫時正確去尾斜線。
7. **本機 build（scratch 複本，不動 repo 的 `.next`）**：`BACKEND_URL=http://127.0.0.1:18000 npx next build` → compiled successfully、10 頁靜態產出；`.next/routes-manifest.json` 的 `rewrites` 含 5 條，destination 為 `http://127.0.0.1:18000/...`。
8. **端到端（scratch `next start -p 3100`，`BACKEND_URL` 指向 port-forward 的真實 backend `:8000`）**：

   | 路徑 | 結果 | 判讀 |
   |---|---|---|
   | `/api` | 200 `{"status":"ok","version":"0.1.0"}` | rewrite → backend `/health` |
   | `/api/` | 308 `location: /api`；follow 後 200 同上 | 解 BL-065 的 308→404 |
   | `/api/health` | 200 同上 | `/api` 前綴去除成功 |
   | `/api/v1/apps` | 401 `{"detail":"缺少bearer token"}` | 已達 FastAPI（非 Next 404） |
   | `/v1/apps` | 401 同上 | 前端現行相對路徑可通 |
   | `/health` | 200 `{"status":"ok","version":"0.1.0"}` | |
   | `/healthz` | 200 同上 | 健康檢查別名 |
   | `/api/v1/nonexistent` | 404、`content-type: application/json`、`{"detail":"Not Found"}` | 後端 JSON 404，非 Next HTML |
   | `/` | 200（zh-Hant HTML） | UI 不受影響 |
   | `/api/v1/apps`＋`Authorization: Bearer test-token-fq` | 503 `{"detail":"Cognito 尚未配置"}` | 測試用假 token（非真憑證）；證明 header 有轉送到後端 auth 流程 |

9. **runtime 形狀驗證**：另建不含 `next.config.mjs` 的 scratch 目錄（只放 `.next`、`package*.json`、`node_modules`），`next start -p 3101` 後 `/api`、`/api/`、`/api/health`、`/api/v1/apps`、`/v1/apps`、`/health`、`/healthz`、`/` 結果與第 8 點相同 → 證明 rewrites 已烘入 `.next`，runtime stage 不需 config 檔。
10. **清理**：兩個 `next start` 與 `kubectl port-forward` 均已終止；`3100`、`3101`、`18000` 無殘留監聽。

## 變更檔案

| 檔案 | 變更 |
|---|---|
| `hwyuan-portal/frontend/next.config.mjs` | 新增 `rewrites()`（`/api`、`/api/:path*`、`/v1/:path*`、`/health`、`/healthz` → `BACKEND_URL`），附 build-time 語意與 WS 限制註解 |
| `hwyuan-portal/frontend/.env.example` | **新增**：方案 A 同源 proxy（`NEXT_PUBLIC_API_BASE=`、`BACKEND_URL=...`）與方案 B 絕對網域 |
| `hwyuan-portal/frontend/Dockerfile` | build stage 新增 `ARG BACKEND_URL`／`ENV BACKEND_URL=${BACKEND_URL}`（預設叢集 Service），供 rewrites 於 build 時讀取 |
| `hwyuan-portal/frontend/README.md` | 補 `BACKEND_URL` 範例與同源 proxy 說明（含 build-time 與 WS 限制） |
| `docs/WORKPKG-FQ.md` | **新增**：本報告 |

- 未修改 `deploy/frontend.yaml`、集群資源、ALB、AWS；無刪除或搬移任何檔案；未寫入任何密鑰。

### 後續套用步驟（需 owner 執行；不在本包限制內）

1. 照 `lab/FRONTEND-REDEPLOY.md`：ECR login → 於 `hwyuan-portal/frontend` 執行
   `docker buildx build --platform linux/amd64 -t 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:lab-amd64-v4 --load .`
   （預設 `BACKEND_URL` 即可；如需覆寫加 `--build-arg BACKEND_URL=...`）→ push → 取 digest → `kubectl set image deploy/frontend ...@sha256:<digest>` → `kubectl rollout status`。
2. 驗收：`/api` 200、`/api/` 308 → 200、`/api/health` 200、`/healthz` 200、`/v1/apps` 401（非 404），且 `/`、`/apps`、`/billing`、`/compose`、`/login`、`/admin` 仍 200。

## 未解決事項

1. **尚未套用**：本包未重建映像、未 rollout，live 仍為 404；需 owner 執行上述步驟（amd64 交叉建置約 10–12 分鐘）。
2. **WebSocket 無法經 Next rewrites**：`/v1/apps/{id}/logs`、`/terminal`（`streams.py`）的 upgrade 不被 Next.js rewrites 代理；`lib/api.ts` 的 `wsUrl()` 在 `API_BASE=''` 時仍產生 `wss://console.hwyuan.uk/...`。需另案：ALB path rule 直達後端（含 WS）、獨立 api 網域，或自訂 Next server。SSE `/v1/events/stream` 理論上可經 rewrite 串流，但本次未用有效 JWT 驗證。
3. **`/api/*` 曝露範圍**：`/api/:path*` 去前綴等於把後端 `/v1/*` 全部映射到 console 網域；後端 JWT 授權仍在（未帶 token 實測 401），但多了一個別名入口。若要收斂，可只保留 `/api/health`、`/api/v1/*` 等明確清單。
4. **`BACKEND_URL` 為 build-time**：未來後端 Service 位址變更需重建或 `--build-arg` 注入；若要 runtime 可變，需另案新增 route handler（如 `app/api/[...path]/route.ts`）於請求時讀 `process.env.BACKEND_URL`（仍須重建一次以帶入 handler）。
5. **未驗證項目**：有效 Cognito JWT 下 `/api/v1/apps` 的 200 回應、SSE 串流、WebSocket、瀏覽器端頁面實際載入後端資料（本次僅 curl 路由層）。
6. **過程異常**：`next.config.mjs` 初版註解寫 `/v1/apps/*/logs`，其中 `*/` 提前結束區塊註解，`node --check` 失敗 1 次；改為 `/v1/apps/{id}/logs` 後通過，未達「同一步驟失敗 3 次停手」條件。
