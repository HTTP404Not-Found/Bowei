# FRONTEND-ROUTES.md — hwyuan-portal/frontend 路由、畫面與 API 對照

> 產生日期：2026-12-16。來源：`hwyuan-portal/frontend/app/`（實機目錄掃描）＋ `lib/api.ts` ＋ `frontend/README.md`（ui-plan v0.7 畫面對應表）。
> 註：`docs/ui-plan.md` 本機檔案不存在（README 有引用）；「ui-plan 畫面」欄沿用 `frontend/README.md` 的既有對應表。

## 1. 路由總表

| 路由 | 檔案 | ui-plan 畫面 | 用到的 API（`lib/api.ts` fetch 函數 → 後端端點） | 現況 |
|---|---|---|---|---|
| `/`（商店） | `app/page.tsx` | 畫面 1 商店 | 無（僅 `lib/mock-data.ts` 的 TEMPLATES） | **mock**（Docker Hub 搜尋、貼映像位址、分類、範本卡片均為骨架 UI） |
| `/deploy`（部署精靈） | `app/deploy/page.tsx` ＋ `DeployWizard.tsx` | 畫面 1-A／1-B／1-C（1-D docker-compose 未做） | 無（未呼叫任何 fetch 函數；範本來自 mock-data） | **mock**（5 步驟精靈＋費用預覽皆骨架；後端已有 `POST /v1/apps`、`POST /v1/apps/{id}:preview` 可接但未接） |
| `/apps`（我的應用） | `app/apps/page.tsx` | 畫面 2 我的應用 | `fetchApps()` → `GET /v1/apps` | **實接**（優先呼叫 API；401／網路錯誤時 fallback 到 mock-data 並顯示提示橫幅） |
| `/apps/[id]`（應用詳情） | `app/apps/[id]/page.tsx` | 畫面 2／2-A／2-B | 無（由 mock-data 的 APPS 以 id 查找；後端有 `GET /v1/apps/{app_id}` 未接） | **mock**（概覽＋擴縮／資源分頁骨架；日誌、終端、attach、CPU 曲線僅佔位） |
| `/billing`（帳單與用量） | `app/billing/page.tsx` | 畫面 4 帳單與用量 | `fetchBalance()` → `GET /v1/billing/balance`；`topupBalance()` 已定義但頁面未使用（→ `POST /v1/billing/topup`，stub） | **實接（部分）**（餘額卡即時；每日費用圖、依應用、交易紀錄仍為 mock；餘額取不到時 fallback mock） |
| `/admin`（營運總覽） | `app/admin/page.tsx` | 畫面 3 營運總覽 | `fetchAdminNodes()` → `GET /v1/admin/nodes`；`fetchAuditLogs(20)` → `GET /v1/admin/audit-logs?limit=20`（失敗不影響主資料） | **實接（部分）**（節點卡片＋稽核日誌即時；ASG 表、事件時間軸為示意，`/v1/events/stream` SSE 未接） |
| `/login`（登入） | `app/login/page.tsx` | （骨架新增，ui-plan 無獨立畫面） | 無（表單送出僅顯示提示，不發任何請求） | **mock／骨架**（未串接 AWS Cognito；正式實作應導向 Hosted UI 並將 id token 存入 `localStorage('hwyuan_id_token')`） |

## 2. `lib/api.ts` 函數清單（173 行）

| 函數 | 端點 | 鑑權 | 備註 |
|---|---|---|---|
| `fetchHealth()` | `GET /health` | 無 | 已定義，**前端頁面尚未使用** |
| `fetchApps(token?)` | `GET /v1/apps` | Bearer（401 fallback） | `/apps` 使用 |
| `fetchBalance(token?)` | `GET /v1/billing/balance` | Bearer（401 fallback；租戶未建立 404） | `/billing` 使用 |
| `topupBalance(amountCents, token?)` | `POST /v1/billing/topup` | Bearer | **定義但無頁面使用**（後端為直接加餘額的 stub） |
| `fetchAdminNodes(token?)` | `GET /v1/admin/nodes` | 營運者 Bearer（非營運者 403） | `/admin` 使用 |
| `fetchAuditLogs(limit, token?)` | `GET /v1/admin/audit-logs` | 營運者 Bearer | `/admin` 使用（limit=20） |
| `getAuthToken()` | — | — | 讀 `localStorage('hwyuan_id_token')`，`authHeaders()` 自動加 `Authorization: Bearer` |
| `formatDollars(cents)` | — | — | 純格式化 helper |
| `API_BASE` | — | — | `process.env.NEXT_PUBLIC_API_BASE`，預設空字串＝相對路徑（同源 reverse proxy） |

## 3. 共通元件

- `components/AppShell.tsx`：租戶版面（導覽列：商店／我的應用／帳單與用量、餘額、通知、帳號）
- `components/AdminShell.tsx`：營運版面（admin.hwyuan.uk、MFA 提示文字）
- `components/TemplateCard.tsx`：商店範本卡片
- `components/CostPreview.tsx`：費用預覽（deploy 精靈使用）
- `components/StatusBadge.tsx`：狀態徽章，8 種狀態依 ui-plan §4.4

## 4. 如何跑 dev／build

於 `hwyuan-portal/frontend/` 目錄下（package.json scripts：`next dev` / `next build` / `next start` / `tsc --noEmit`）：

```bash
cd hwyuan-portal/frontend
npm install

# 選擇性：指向後端（預設空字串＝相對路徑，經 reverse proxy 同源部署時用）
echo 'NEXT_PUBLIC_API_BASE=https://api.hwyuan.uk' > .env.local   # 或留空

npm run dev        # 開發模式 → http://localhost:3000
npm run build      # production build（README 記載已驗證通過）
npm run start      # 啟動 production server
npm run typecheck  # tsc --noEmit
```

技術棧：Next.js 15.1.6（App Router）＋ React 19 ＋ TypeScript 5.7（strict）。ui-plan 對前端框架標 `[待確認]`，本專案採 Next.js【推定】。

## 5. 已知缺口（骨架階段）

- `/`、`/deploy`、`/apps/[id]` 全 mock；後端 catalog-service（`/v1/catalog/search`、`/v1/catalog/templates`）與 `GET /v1/apps/{id}` 已存在但前端未接。
- `/login` 未串接 Cognito（含營運者 MFA）。
- `/admin` 的 ASG 表（後端有 `GET /v1/admin/autoscaling/groups/{asg}`、`POST /v1/admin/rebalance`）、事件 SSE（`/v1/events/stream`）、重新平衡控制面板未接。
- docker-compose 部署（ui-plan 畫面 1-D）、日誌／終端／attach 僅佔位。

## 6. WORKPKG-BK4 增補（2026-12-17）

上方 §1–§5 為 2026-12-16 骨架階段快照，其後多個工作包已大幅接線（此處只記 BK4 新增，不改既有表）：

| 路由 | 檔案 | 用到的 API（`lib/api.ts` → 後端端點） |
|---|---|---|
| `/registries`（私有 Registry） | `app/registries/page.tsx`（BK4 新增） | `fetchRegistries()` → `GET /v1/registries`；`fetchRegistryCredentials/putRegistryCredentials/deleteRegistryCredentials` → `GET/PUT/DELETE /v1/registries/{id}/credentials`；`deleteRegistry` → `DELETE /v1/registries/{id}` |
| `/account`（帳號與資料） | `app/account/page.tsx`（BK4 新增） | `fetchMyTenant()` → `GET /v1/tenants/me`；`fetchMyExport()` → `GET /v1/export`（JSON 下載）；`fetchMyAuditLogs(limit)` → `GET /v1/tenants/me/audit-logs?limit=` |
| `/apps/[id]`「用量曲線」分頁 | `app/apps/[id]/page.tsx`（BK4 新增分頁＋`components/UsageCurve.tsx`） | `fetchAppMetrics(id, days)` → `GET /v1/apps/{id}/metrics?days=`（計費週期聚合序列，非即時叢集指標） |
| `/deploy` 步驟 3 方案詳情 | `app/deploy/DeployWizard.tsx`（BK4 新增） | `fetchPlanDetail(planId)` → `GET /v1/plans/{plan_id}`（best-effort，404 如實顯示） |

AppShell 导航新增「私有 Registry（/registries）」「帳號與資料（/account）」兩項。§5 已知缺口中「/apps/[id] CPU 曲線僅佔位」已由 BK4 的用量曲線分頁補上（後端仍無即時叢集指標端點，曲線為計費聚合）。
