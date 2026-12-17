# hwyuan-portal frontend（前端骨架）

Next.js（App Router）+ TypeScript 前端骨架，依 `docs/ui-plan.md` v0.7 建立畫面骨架。大部分資料仍以 mock data 呈現；`/apps` 列表已改為優先呼叫後端 API，失敗時 fallback 到 mock（見下）。

## API 串接

- `lib/api.ts`：fetch wrapper，讀取環境變數 `NEXT_PUBLIC_API_BASE`。
  - **未設定（預設空字串）→ 使用相對路徑**（同源，適合經 reverse proxy 部署）。
  - 設定為後端外部位址（例：`NEXT_PUBLIC_API_BASE=https://api.hwyuan.uk`）→ 呼叫絕對位址。
  - 後端路徑依 `backend/app/routers/*.py`：`/health`、`/v1/apps`、`/v1/tenants`、`/v1/billing` 等；除 `/health` 外多需 Cognito JWT（`Authorization: Bearer`），未登入時後端回 401。
- 已接 API：`/apps`（`GET /v1/apps`）——呼叫失敗（含 401、網路錯誤）時自動 fallback 到 `lib/mock-data.ts`，並在頁面顯示提示。
- 仍為 mock：商店（`/`）、部署精靈（`/deploy`）、帳單（`/billing`）、營運總覽（`/admin`）、應用詳情（`/apps/[id]`）。
- 登入頁 `/login`：Cognito 登入**骨架**（表單＋提示，未實際串接 Cognito）。

環境變數範例（`.env.local`；完整說明見 `.env.example`）：

```bash
NEXT_PUBLIC_API_BASE=            # 空字串＝相對路徑
# NEXT_PUBLIC_API_BASE=https://api.hwyuan.uk
BACKEND_URL=http://backend.hwyuan-portal.svc.cluster.local:8000
```

同源 API proxy（BL-065，2026-12-16）：`next.config.mjs` 的 `rewrites()` 會把
`/api`（→ 後端 `/health`）、`/api/*`（→ 後端 `/*`）、`/v1/*`、`/health`、
`/healthz` 代理到 `BACKEND_URL`。`BACKEND_URL` 於 `next build` 時讀取（Dockerfile
`ARG BACKEND_URL`，預設即叢集內 Service）；`NEXT_PUBLIC_API_BASE` 是 build-time
變數，只改 Deployment env 不會影響已建置的瀏覽器 bundle。Next.js rewrites 不代理
WebSocket upgrade，日誌／終端 WS 仍需獨立入口。詳見 `docs/WORKPKG-FQ.md`。

> 框架說明：ui-plan 對前端框架標 `[待確認]`，本專案採 **Next.js【推定】**（App Router、React 19、TypeScript strict）。

## 啟動

```bash
npm install
npm run dev        # 開發模式 http://localhost:3000
npm run build      # production build（已驗證通過）
npm run typecheck  # tsc --noEmit
```

## 頁面與 ui-plan 對應

| 路由 | 檔案 | ui-plan 畫面 | 說明 |
|---|---|---|---|
| `/` | `app/page.tsx` | 畫面 1 商店 | Docker Hub 搜尋、貼映像位址＋私有憑證、分類、精選範本卡片 |
| `/deploy` | `app/deploy/page.tsx`＋`DeployWizard.tsx` | 畫面 1-A／1-B／1-C（＋1-D 未做） | 5 步驟精靈：映像解析→設定→資源與擴縮→docker run 進階→確認；含費用預覽 |
| `/apps` | `app/apps/page.tsx` | 畫面 2 我的應用 | 列表、狀態徽章（§4.4）、可用區副本分佈 |
| `/apps/[id]` | `app/apps/[id]/page.tsx` | 畫面 2／2-A／2-B | 概覽分頁＋擴縮與資源分頁骨架 |
| `/billing` | `app/billing/page.tsx` | 畫面 4 帳單與用量 | 餘額／本月已用／預估月底／帳號等級、每日費用圖、依應用、交易紀錄、提醒 |
| `/admin` | `app/admin/page.tsx` | 畫面 3 營運總覽 | KPI、控制節點、3 個可用區欄位、節點卡片、ASG 表、事件時間軸 |
| `/login` | `app/login/page.tsx` | （骨架新增） | Cognito 登入頁骨架：表單＋提示文字，未實際串接 Cognito |

## 元件

- `components/AppShell.tsx`：租戶版面（上方導覽列、餘額、通知、帳號）
- `components/AdminShell.tsx`：營運版面（admin.hwyuan.uk、MFA 登入文字）
- `components/TemplateCard.tsx`：商店範本卡片
- `components/CostPreview.tsx`：費用預覽（變更前 → 變更後）
- `components/StatusBadge.tsx`：狀態徽章，8 種狀態依 ui-plan §4.4（部署中、執行中、擴縮中、等待容量、搬移中、更新中、已停用、失敗）

## 骨架階段的限制

- 除 `/apps` 外全部資料為 `lib/mock-data.ts` 的示意資料，未接 catalog-service／portal-api。
- Cognito 登入（含營運者 MFA）僅有 `/login` 骨架與文字說明，未實作。
- docker-compose 部署（畫面 1-D）、SSE 事件串流（1.43d）、CPU 曲線、日誌／終端／attach、重新平衡面板僅佔位。
- 資源滑桿以數字輸入代替；範本僅 6 個示意（DoD 要求 catalog 30 個屬後端任務 1.35）。
