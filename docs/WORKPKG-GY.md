# WORKPKG-GY — frontend 映像重建＋部署：讓 FQ rewrites 上線生效（BL-065）

日期：2026-12-16（臺北時間）。執行者：子代理（工作包 GY）。
關聯：`docs/WORKPKG-FQ.md`（rewrites 原始碼）、`docs/WORKPKG-CP.md`（建映像流程）、`docs/BACKLOG.md` BL-065、`lab/FRONTEND-REDEPLOY.md`（runbook）、`hwyuan-portal/frontend/`、`hwyuan-portal/deploy/frontend.yaml`。

## 結論

1. ✅ **新映像已建置、推送、部署**：`hwyuan-portal-frontend:lab-amd64-v4`（digest `sha256:d6ae7bd85f2c9ff19d0ef51b340d1ba05f9563d7e1c2784e97c3d651c7d2d4ff`），含 FQ 的 `next.config.mjs` rewrites（`BACKEND_URL` 採 Dockerfile 預設＝叢集內 Service `http://backend.hwyuan-portal.svc.cluster.local:8000`）。
2. ✅ **FQ rewrites 已生效**：deployment `frontend`（ns `hwyuan-portal`）更新为新 digest，rollout 一次成功；新 pod `frontend-84bf7d54f4-mdq75` Running 1/1，imageID 與推送 digest 一致。
3. ✅ **驗收全數通過**（curl `https://console.hwyuan.uk`，见證據 4）：`/api` **200**（後端 `/health` JSON）、`/api/v1/apps` **401**（FastAPI「缺少bearer token」，非 Next 404）、`/v1/apps` **401**、`/health` 200、`/` 200，且所有 UI 頁（`/compose`、`/billing`、`/login`、`/apps`、`/admin`）仍 200。**BL-065 的 `/api` 404 已解**。
4. **未遇到 ECR secret 過期**：`ecr-pull` secret（15:26 建立）仍有效，push 與 pod 拉取均一次成功，無需重建（runbook 坑 1／坑 3 未觸發）。
5. 未刪除或搬移任何檔案；舊 pod `frontend-775fd489dd-fxrlf` 以 `Completed` 狀態殘留（遵守規則不清理，舊 RS desired=0，不影響服務）；未寫入任何密鑰。

## 證據

### 1. 部署前 baseline（16:11，curl）

| 路徑 | 結果 |
|---|---|
| `/` | 200 |
| `/api` | **404** |
| `/api/v1/apps` | **404** |
| `/v1/apps` | **404** |
| `/health` | **404** |
| `/healthz` | **404** |

deployment 原 image：`…hwyuan-portal-frontend@sha256:3ce528d5…8e75d5`（tag `lab-amd64-v3`，無 rewrites）。

### 2. 建置（照 `lab/FRONTEND-REDEPLOY.md`）

- 前置檢查：`AWS_PROFILE=hwyuan` STS 有效；frontend 原始碼最近 30 分鐘僅 FQ 的 4 檔改动（`Dockerfile`、`next.config.mjs`、`.env.example`、`README.md`），其後無新改動。
- ECR login：`aws ecr get-login-password | docker login`（即時憑證，未落地）。
- 指令：`docker buildx build --platform linux/amd64 -t $REG/hwyuan-portal-frontend:lab-amd64-v4 --load .`（本機 aarch64 → QEMU 交叉建置；`npm ci` 130s、`next build` ✓ Compiled successfully）。**BUILD_EXIT=0**，log 存 `/tmp/gy-build.log`。
- push：一次成功（未遇 403）：`lab-amd64-v4: digest: sha256:d6ae7bd8…d2d4ff size: 856`。

### 3. 部署

- `kubectl set image deploy/frontend frontend=$REG/hwyuan-portal-frontend@sha256:d6ae7bd8… -n hwyuan-portal` → `deployment.apps/frontend image updated`。
- `kubectl rollout status --timeout=180s` → `successfully rolled out`（未遇 Kyverno webhook 擋、未遇 ErrImagePull）。
- 新 pod `frontend-84bf7d54f4-mdq75` Running 1/1（節點 ip-172-31-38-199）；deployment image 與 pod imageID 均為 `…@sha256:d6ae7bd85f2c9ff19d0ef51b340d1ba05f9563d7e1c2784e97c3d651c7d2d4ff`。

### 4. 外部驗證（16:25，curl `https://console.hwyuan.uk`）

| 路徑 | 部署前 | 部署後 | 內容 |
|---|---|---|---|
| `/` | 200 | **200** | UI 正常 |
| `/api` | 404 | **200** | `{"status":"ok","version":"0.1.0"}`（rewrite → 後端 `/health`） |
| `/api/` | — | **200**（308 → `/api`，`-L` follow） | BL-065 的 308→404 已解 |
| `/api/health` | 404 | **200** | 同上 |
| `/api/v1/apps` | 404 | **401** | `{"detail":"缺少bearer token"}`（FastAPI auth，非 Next 404） |
| `/v1/apps` | 404 | **401** | 同上 |
| `/health` | 404 | **200** | `{"status":"ok","version":"0.1.0"}` |
| `/healthz` | 404 | **200** | 同上 |
| `/api/v1/nonexistent` | — | **404** | `{"detail":"Not Found"}`（後端 JSON 404） |
| `/compose` `/billing` `/login` `/apps` `/admin` | 200 | **200** | 頁面無回归 |

### 5. Pod 內 rewrites 烘入確認

`kubectl exec frontend-84bf7d54f4-mdq75 -- cat /app/.next/routes-manifest.json`：

| source | destination |
|---|---|
| `/api` | `http://backend.hwyuan-portal.svc.cluster.local:8000/health` |
| `/api/:path*` | `http://backend.hwyuan-portal.svc.cluster.local:8000/:path*` |
| `/v1/:path*` | `http://backend.hwyuan-portal.svc.cluster.local:8000/v1/:path*` |
| `/health` | `http://backend.hwyuan-portal.svc.cluster.local:8000/health` |
| `/healthz` | `http://backend.hwyuan-portal.svc.cluster.local:8000/health` |

與 FQ 設計一致；runtime 映像無 `next.config.mjs` 亦不影響（rewrites 已烘入 `.next`）。

## 變更檔案

| 檔案 | 變更 |
|---|---|
| `docs/WORKPKG-GY.md` | **新增**：本報告 |

- 未改任何 frontend 原始碼、deployment yaml、ALB、AWS 資源（僅 `kubectl set image` 改 deployment image 欄位）；未刪除或搬移檔案；未寫入密鑰。
- 附帶產物（非 repo 檔）：`/tmp/gy-build.log`（建置 log）。

## 未解決事項

1. **WebSocket 仍不通**：Next rewrites 不代理 WS upgrade，`/v1/apps/{id}/logs`、`/terminal` 需另案（ALB path rule 直達後端、獨立 api 網域或自訂 server）——同 FQ 未解事項 2。
2. **`BACKEND_URL` 為 build-time**：後端 Service 位址若變，需重建映像或 `--build-arg` 注入。
3. **`/api/:path*` 曝露範圍**：等於把後端 `/v1/*` 全部映射到 console 網域（JWT 授權仍在，實測未帶 token 401）；若要收斂可改明確清單。
4. **未驗證項目**：有效 Cognito JWT 下 `/api/v1/apps` 的 200、SSE 串流、瀏覽器端實際載入後端資料（本包僅 curl 路由層，與 FQ 相同邊界）。
5. **舊 pod 殘留**：`frontend-775fd489dd-fxrlf`（`Completed`）依「不得刪除」規則保留。
6. **過程異常**：無。build／push／set image／rollout 均一次成功，未達「同一步驟失敗 3 次停手」條件。