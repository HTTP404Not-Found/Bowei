# WORKPKG-BI1：/compose 頁——旁邊範例＋貼 compose 後自動帶入 image 解析

日期：2026-12-17
範圍：`hwyuan-portal/frontend/app/compose/page.tsx`＋本文件。**未改 backend、未改 STATUS-MATRIX.md、未改其他包（BF1／BE1／BH1）之檔案**。

## 需求（使用者原話摘述）

1. 在 compose 文字框旁邊（或上方）放一個清楚、可照抄的範例（例：nginx + mariadb 三服務）；現有「載入範例」按鈕已經有，但把範例直接可見。
2. 貼上 compose（或載入範例）後，該 compose 的 image（nginx:1.27、mariadb:11…）自動帶入並解析（像 /deploy 步驟1 那樣：真 digest、OS/arch、大小、ports）——要接真 API。

## 做了什麼

### ① 可照抄範例（文字框旁、直接可見）

- 文字框改為左右並排 flex 佈局：左＝原有 `composeText` textarea；右＝範例面板。
- 範例面板直接以 `<pre>` 顯示 `SAMPLE` 常數全文（nginx:1.27＋redis:7-alpine＋mariadb:11 三服務，含 `db-data` volume 與 `${DB_PASSWORD}` 變數示範），附「複製範例」（`navigator.clipboard.writeText`，成功顯示「✓ 已複製」2 秒）與「載入到左邊」按鈕。
- `SAMPLE` 內容更新：原 `ghcr.io/owner/api:latest` 為佔位倉庫名（registry 回 403/404，無法解析真 digest），改為 `redis:7-alpine`，使三個映像全部可在 Docker Hub 解析；`.env` 變數示範改掛在 db 服務（`MARIADB_ROOT_PASSWORD=${DB_PASSWORD}`），保留原有變數插值展示功能。
- 原「清空／載入範例」按鈕保留（載入同一 `SAMPLE`）。

### ② 自動 image 解析（真 digest／大小／架構／埠）

- 新增 `extractComposeServices()`：以既有 `js-yaml`（`yamlLoad`）解析 **插入 .env 後** 的 compose 文字，抽出各服務 `image` 與容器埠；`extractPorts()` 支援數字、`"80:80"`、`"8000:80/tcp"`、`{published,target}` 四種寫法，取容器端埠。YAML 不完整時回空陣列（不阻擋輸入、不報錯）。
- 新增 `useEffect`（依賴 `interpolated.text`）：貼上／載入範例／上傳檔／改 .env 都會觸發；**去抖動 600ms** 後對去重後的 image 列表逐一呼叫 `resolveImageRef()`（`lib/api.ts`，WORKPKG-BF1 加入之同源 client wrapper → `GET /api/image-resolve?image=…`，伺服端代理 Docker Hub tags API／ghcr.io manifest API，回真 digest、`size_bytes`、`architectures`、`source`）。以 `resolveSeqRef` 序號丟棄過期回應，避免快速編輯時舊結果覆蓋新結果。
- 新增 section「**2. 映像解析（自動）**」表格（欄位對照 /deploy 步驟1）：服務｜映像｜Digest（縮短顯示、`title` 放完整值）｜大小（MiB）｜OS／架構｜容器埠（沿用 `guessPortExposure()` 標 HTTP／TCP 對外類型）｜狀態／來源。解析中顯示「解析中…」；失敗顯示 `✗ 解析失敗：<ApiError message>`（**不偽造 digest**，如佔位倉庫 403 會如實顯示）；成功顯示 `✓ <source>`。
- 既有 section 重新編號：轉換報告 2→3、轉換結果 2→4、我的堆疊 3→5。

### 為什麼接 `/api/image-resolve` 而非 `/v1/docker-run/parse`

- backend `POST /v1/docker-run/parse` 只解析 docker run 指令＋派送決策，`image_info` 由呼叫端自帶，**不做 registry 查詢**；backend 亦無 manifest／digest 端點（`hwyuan-operators/image-inspector` 設計上純本地、不發網路請求，真 digest 由上層 Kata Job 抓取）。
- 前端已有同源伺服端 route handler `app/api/image-resolve/route.ts`（BF1）＋ `lib/api.ts` 的 `resolveImageRef()`，可回 Docker Hub／ghcr.io 真 metadata；瀏覽器直連 registry 會被 CORS 擋，同源代理是正解。非 Docker Hub／ghcr.io 的 registry 由 handler 回 `source: parse-only（…）`，UI 誠實標註。

## 改了哪些檔

| 檔案 | 改動 |
|---|---|
| `frontend/app/compose/page.tsx` | 唯一程式改動：import `resolveImageRef`／`ImageResolveOut`；`SAMPLE` 換為全可解析三服務；新增 `ResolveState`／`ComposeImageService` 型別、`extractComposeServices()`、`extractPorts()`、`shortDigest()`、自動解析 effect（去抖動 600ms）、`copySample()`；UI＝範例面板＋「2. 映像解析（自動）」表格；section 重編號 2→3／2→4／3→5；檔頭註解補 BI1 說明 |
| `docs/WORKPKG-BI1.md` | 本文件 |

唯讀重用（未改）：`frontend/lib/api.ts`（`resolveImageRef`／`ImageResolveOut`）、`frontend/app/api/image-resolve/route.ts`、`frontend/lib/dotenv.ts`。

## 驗證

- `npx tsc --noEmit`：exit 0。
- `npm run build`：exit 0，16 條路由全過（`/compose` 22 kB First Load 135 kB；`/api/image-resolve` 路由存在）。
- 本機 production build smoke（`next start :3117`）：`/compose` 200、HTML 含「映像解析（自動）」「範例（可照抄）」「複製範例」「載入到左邊」；`/api/image-resolve` 回真 digest（详见下方記錄）。
- 映像：`175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:bi1-20261217`（buildx `--platform linux/amd64`，宿主 aarch64 交叉建置；build context 為共享工作樹快照，含 BF1／BE1 当时已落 disk 之改动——`find -newermt` 確認 14:19 後僅 `compose/page.tsx` 有改動，故 rollout 不丟其他包之前端變更）。

## 部署與驗證記錄（2026-12-17）

### 部署

- 映像 push 完成：manifest digest `sha256:8ad29f1efc061eb1d8e5ad501f2662e8684a2c2a4c366e6e60f3a1c997cb8201`（tag `bi1-20261217`）。
- `kubectl -n hwyuan-portal set image deploy/frontend frontend=<ECR>/hwyuan-portal-frontend@sha256:8ad29f1e…` → `rollout status` 成功；新 pod `frontend-56c656bf7b-dzh6w` 1/1 Running（node `ip-172-31-38-199`）。deploy 現行 image 即上述 digest（钉選）。
- 注意：rollout 前線上是 BE1 的 `:be1-20261217-r1`；本映像 build context 已含 BE1 改动（同一工作樹、BE1 檔案 14:00–14:13 落 disk、早於本 build 開始），故未丢 BE1 之前端變更。

### 線上驗證（port-forward `svc/frontend` → curl 实測）

| 項目 | 結果 |
|---|---|
| `GET /compose` | **200**；HTML 含「映像解析（自動）」「範例（可照抄）」「複製範例」「載入到左邊」 |
| `GET /api/image-resolve?image=nginx:1.27` | **200 真 digest** `sha256:6784fb0834aa7dbbe12e3d7471e69c290df3e6ba810dc38b34ae33d3c1c05f7d`、`size_bytes=72385735`、`last_pushed=2025-06-11T02:51:15Z`、architectures amd64／ppc64le／386… |
| `GET /api/image-resolve?image=mariadb:11` | **200**（真 metadata） |
| `GET /api/image-resolve?image=redis:7-alpine` | **200**，digest `sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe`、`size_bytes=16414673` |
| 真 token（Cognito SRP） | `lab/cognito-test/bi1_get_token.py`：`admin-set-user-password` → `AWSSRP.authenticate_user()` → IdToken 取得成功（**token 內容未輸出**；0600 暂存档验证后已删） |
| `GET /v1/stacks`（真 token） | **500 — 受阻於 backend 全線下线（非 BI1 問題）**，详见下节 |

### ⚠️ 環境問題：backend Deployment 卡死（影响所有包之 /v1/* 验证）

- backend Deployment **revision 38**（image `…hwyuan-portal-backend@sha256:2cc28620…`，经 gitops 提交、Argo `platform-portal` Synced 但 backend health **Degraded**）；策略为 **Recreate** → 旧健康 pod（`backend-5d7865f9bc-*`，Running 4d+）已被杀，新 pod `backend-5479fdbd94-*` **Pending 15+ 分钟**，`svc/backend` endpoints `<none>` → 所有 `/v1/*` API 回 500。
- 排程失败链：PVC `backend-data`（gp3）nodeAffinity=`us-west-2c` → 只能排 2c 节点（`ip-172-31-0-41`、`ip-172-31-6-23`；`ip-172-31-8-178` 为 control-plane tainted）。scheduler 持续报「3–4 Insufficient cpu」，但 **API 实测矛盾**：0-41 已配 1940m/2000m（97%，剩 60m）、6-23 已配 1675m/2000m（剩 325m），而 backend 仅 request **50m** —— 理论上 6-23 应可容纳。`kube-scheduler-ip-172-31-8-178` 曾重启 5 次（69m 前），scheduler 视图与 API 不一致（疑 stale cache 或叢集剧烈 churn：`bd1-probe9` 250m、`img-compat/bg6-*` 等 sibling 测试负载持续进出）。
- Cluster Autoscaler **无法扩容**：node providerID 为 `rke2://ip-…`（非 `aws:///zone/name` 格式）→「Failed to check cloud provider has instance」「No expansion options」→ CA 实质失效。
- 已尝试：删除 Pending pod 强制重新排程（新 pod 仍 FailedScheduling）；等待 90s 观察自愈（未愈）。
- **BI1 包未越权处理**（不删其他 namespace 测试 pod、不改 Argo 管理之 backend、不重启 kube-scheduler）。BI1 两功能不依赖 backend（image-resolve 走 frontend 自身 route handler），前端验证已完整。
- 建议父层／backend 变更 owner 处理：释放 2c 节点 CPU（清 sibling 测试负载）或修复 scheduler／CA providerID 格式后，重跑 `GET /v1/stacks`（真 token）确认 200。复验脚本：`lab/cognito-test/bi1_get_token.py`（取 token）＋ port-forward `svc/frontend` 后 `curl -H "Authorization: Bearer $TOK" http://localhost:<port>/v1/stacks`。

### 结论

BI1 功能（①可见範例面板 ②自动映像解析真 digest）**已部署并线上验证通过**；`/v1/stacks` 真 token 验证因 backend 全线下线（环境问题、非本包改动所致）暂阻，待 backend 恢复后复验。