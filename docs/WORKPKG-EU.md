# WORKPKG-EU — console.hwyuan.uk/api 404 排查：API 正確入口與路由現況

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（臺北時間）。執行者：子代理（工作包 EU）。
KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；namespace `hwyuan-portal`。
關聯：`docs/WORKPKG-EC.md`、`docs/FINAL-URLS.md`（#2 `/api/` 308→404 記錄）、`docs/WORKPKG-BY.md`、`hwyuan-gitops/platform/alb-controller/console-ingress-example.yaml`。

## 結論

**`console.hwyuan.uk/api` 的 404 不是故障，是「該路徑从未被設計成 API 入口」＋「ALB 沒有任何 /api 路由規則」的結果。**

1. **路由現況**：console.hwyuan.uk → ALB `hwyuan-console-alb`（HTTPS:443 default forward；80:80 redirect→443）。443 listener 上**唯一非 default rule** 是 `host-header = admin.hwyuan.uk` → authenticate-cognito（Cognito pool `us-west-2_zc4kk53iw`）＋ forward；**console.hwyuan.uk 没有任何 host/path rule、更沒有 /api path rule**。預設流量全部走 default action → target group `hwyuan-console-tg-http`（HTTP:30090，TargetType ip，healthcheck path `/`，3 個節點 target 全 healthy：172.31.0.41／30.184／38.199）→ NodePort 30090 → `hwyuan-portal/frontend`（Next.js）。
2. **`/api` 的 404 來自 Next.js 本體**：frontend 的 App Router 只有頁面路由（`/`、`/login`、`/apps`、`/admin`、`/billing`、`/compose`、`/deploy`），**沒有任何 `app/api/*/route.ts`**，`next.config.mjs` 也無 rewrites。所以 `/api`、`/api/health`、`/healthz`、`/v1/apps` 全部落到 Next.js not-found（404 HTML）；`/api/` 的 308 是 Next.js 的尾斜線正規化（`/api/` → `/api`），非 ALB 行為。
3. **後端真實存在且健康，但沒有對外入口**：`hwyuan-portal/backend`（FastAPI）只有 ClusterIP Service（`backend:8000`），無 NodePort、無 Ingress、無 ALB target group。實測（port-forward）`GET /health` → 200 `{"status":"ok","version":"0.1.0"}`；後端**沒有 `/api` 前綴、沒有 `/healthz`**——健康端點是 `/health`，業務端點是 `/v1/*`（如 `/v1/apps`、`/v1/tenants`、`/v1/billing`、`/v1/admin/*`）。
4. **正確 API 入口（現況答案是「目前不存在公開入口」）**：後端只能在叢集內透過 `http://backend.hwyuan-portal.svc.cluster.local:8000` 存取，路徑為 `/health` 與 `/v1/*`（除 `/health` 外多半需 Cognito JWT）。
5. **設計與實作的落差（404 根因）**：
   - 設計範例 `console-ingress-example.yaml`  planned：ALB 上 `/api` path → `portal-api:8000`、`/` → console-frontend——但該檔標記【未 apply】【推定】，實際 ALB 是手動建的，只有 default TG（30090），**从未建立 /api 規則**。
   - 前端 `lib/api.ts` 用 `NEXT_PUBLIC_API_BASE`（預設空字串＝相對路徑同源代理），呼叫 `/v1/*`；但部署的 frontend Deployment 設的是 **`BACKEND_URL`**（`deploy/frontend.yaml`），而前端程式碼**完全沒有讀 `BACKEND_URL`**——env 名稱對不上，等于沒設。因此前端實際打 relative `/v1/apps` → ALB → frontend 本體 → 404，各頁面 fallback 到 mock 資料（`lib/mock-data.ts`）。

## 證據

| # | 量測 | 結果 |
|---|---|---|
| 1 | `https://console.hwyuan.uk/` | 200（Next.js 首頁） |
| 2 | `/api/` → `/api` | 308 →（Next.js 尾斜線正規化）→ 404 HTML |
| 3 | `/api`、`/api/health`、`/healthz`、`/v1/apps`、`/health`（經 console 網域） | 全 404（Next.js not-found；body 為 zh-Hant HTML） |
| 4 | `aws elbv2 describe-listeners/describe-rules`（console ALB） | 443 default forward→console-tg、80 redirect；非 default rule 僅 1 筆：host `admin.hwyuan.uk` → authenticate-cognito＋forward（admin 已非 403 佔位，符合 FINAL-URLS #3 之 302）；**console 無任何 rule** |
| 5 | console ALB target groups／健康 | `hwyuan-console-tg-http`（HTTP:30090）3 個 IP target 全 healthy；**無任何指向 backend 的 TG**（另有 admin-tg:30091 與 NLB 之 traefik TG，均與 console /api 無關） |
| 6 | `kubectl get svc/endpoints -n hwyuan-portal` | `frontend` NodePort 3000:30090（endpoint 10.42.1.13:3000）；`backend` **ClusterIP** 8000（endpoint 10.42.3.243:8000，無對外） |
| 7 | frontend Pod `.next/server/app` 內容 | 僅页面路由（admin/apps/billing/compose/deploy/login＋根頁），無 `api/` 目录、無 route handlers |
| 8 | backend port-forward `:8000` 實測 | `GET /health` → 200 `{"status":"ok","version":"0.1.0"}`；`/api/health` → 404；`/healthz` → 404 |
| 9 | backend router prefix（`app/routers/*.py`） | `/v1/apps`、`/v1/tenants`、`/v1/billing`、`/v1/admin`、`/v1/catalog` 等；health 為無前綴 `/health` |
| 10 | frontend env（Deployment） | 僅 `BACKEND_URL=http://backend.hwyuan-portal.svc.cluster.local:8000`；`NEXT_PUBLIC_API_BASE` 未設；前端原始碼 grep 無 `BACKEND_URL` 使用 |

## 正確 API 入口（定義）

- **後端本體**：`hwyuan-portal/backend:8000`（FastAPI），路徑 `/health`（免 auth）＋ `/v1/*`（多半需 `Authorization: Bearer <Cognito JWT>`）。OpenAPI 文件：`hwyuan-portal/backend/openapi.json`。
- **目前唯一可用入口**：叢集內 `http://backend.hwyuan-portal.svc.cluster.local:8000`。**對外（公网）目前没有任何 API 入口**；`console.hwyuan.uk` 只提供前端 UI。
- 若要对外提供 API，需三选一（見下節），並注意前端 `NEXT_PUBLIC_API_BASE` 需對應設定，或加同源 proxy。

## 未解決事項／建議（本包僅排查，未做任何變更）

1. **对外 API 入口未定案**，三種可行做法：
   - (a) ALB 加 path rule：host `console.hwyuan.uk`、path `/api/*` → 新 TG（需先給 backend 一個可被 ALB IP target 存取的位址：NodePort 或 pod IP target），並在 backend 或 ALB 層處理 `/api` 前綴去除（FastAPI 現無 `/api` prefix，建議在 ALB rule 用 redirect/rewrite 或於 backend 加 `root_path`）。
   - (b) 走 Traefik：照 `console-ingress-example.yaml` 設計，`/api` → backend service（阻塞於 traefik LB pending，見 WORKPKG-BY）。
   - (c) 獨立 `api.hwyuan.uk`（前端 `lib/api.ts` 註解已预留此方案：`NEXT_PUBLIC_API_BASE=https://api.hwyuan.uk`）。
2. **前端 `BACKEND_URL` env 无效**：deploy manifest 設的變數名前端程式碼不讀（前端讀 `NEXT_PUBLIC_API_BASE`，且那是 build-time 变量，需重建镜像才生效）。在入口定案前，frontend 所有 `/v1/*` 呼叫都 404 並 fallback mock 資料——UI 看似正常但無真實後端數據。
3. `/healthz` 在任何層都不存在；健康檢查慣例是後端 `/health`（ALB TG healthcheck 亦應以此為準，現用 `/` 亦可但不語意化）。
4. 本包遵守規則：未刪除或搬移任何檔案、未修改任何集群/AWS 資源（僅唯讀查詢＋臨時 port-forward，已結束）；無步驟失敗達 3 次。
5. 修改檔案：仅新增本檔 `docs/WORKPKG-EU.md`。