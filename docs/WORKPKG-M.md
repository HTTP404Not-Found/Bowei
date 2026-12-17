# WORKPKG-M｜hwyuan-portal frontend 收尾

- **日期**：2026-12-16
- **範圍**：`hwyuan-portal/frontend/`（唯一可改動目錄）＋本文件
- **驗收**：`npx tsc --noEmit` exit 0、`npm run build` exit 0（無警告）

## 任務狀態（8 項）

| # | 任務 | 狀態 | 說明 |
|---|------|------|------|
| 1.41 | 版面商店頁 | ✅ 完成（接真 API） | `app/page.tsx` 重写：精选範本走 `GET /v1/catalog/templates`（`fetchCatalogTemplates`）、关键字搜索走 `GET /v1/catalog/search`（`searchCatalog`）；分类筛选使用后端 categories（web／database／queue／devops／tool）；API 失败时 fallback 到 mock `TEMPLATES`，并显示提示。 |
| 1.42 | 部署精靈 | ✅ 完成（解析按钮已接） | 步骤 4「解析」：后端无 docker-run 解析端点（见 `docs/api-guide.md`），改为前端解析器 `lib/docker-run.ts`（`parseDockerRun`）：支持 `-p/--publish`、`-e/--env`、`-v/--volume`、`--name`、`--restart`、`--network`、`--privileged`、`--user`、image、命令覆写；不支援参数（hostNetwork/GPU 等）明确提示。解析结果同步到步骤 1／2／4／5 栏位。步骤 5「部署」：`POST /v1/apps`（`createApp`），成功导往 `/apps/{id}`；401 有明确提示（需先登入）。余额：`GET /v1/billing/balance`。 |
| 1.43 | 我的應用（清單＋詳情） | ✅ 完成 | 清单页原已接 `GET /v1/apps`（mock fallback）。详情页 `app/apps/[id]/page.tsx` 重写：`GET /v1/apps/{id}`（`fetchApp`），失败 fallback mock `APPS`；概览显示后端 `AppOut` 全部栏位（映像、mode、run_options.ports/volumes/env、subdomain、replicas、cpu_millicores、memory_mb、persistent、时间戳）；删除走 `DELETE /v1/apps/{id}`（含确认）。CPU 曲线／日志／终端／attach：后端无端点，维持佔位并注明。 |
| 1.43a | 擴縮資源 | ✅ 完成 | 详情页「擴縮與資源」分页：副本数／CPU millicores／内存 MiB 可编辑；「預覽變更」走 `POST /v1/apps/{id}:preview`（`previewAppChange`），显示月度费用变化（`CostDelta`）与配额检查表（`QuotaCheck`，超配额标红并禁用「套用」）；「套用变更」走 `PATCH /v1/apps/{id}`（`updateApp`）后重新载入。`CostPreview` 组件保留。 |
| 1.43b | 帳單用量 | ✅ 完成 | 余额：`GET /v1/billing/balance`（原有）。新增储值：`POST /v1/billing/topup`（`topupBalance`，金额 USD→cents，成功／401 有提示并更新余额）。新增「匯出 CSV」：前端把每日费用／依应用／交易纪录组成为 CSV（含 BOM、UTF-8）下载 —— 后端无帐单明细端点。每日费用／依应用／交易纪录仍为 mock（后端 skeleton 未提供），页面已注明。 |
| 1.43c | 營運總覽 | ✅ 完成 | 节点清单 `GET /v1/admin/nodes`、事件时间轴 `GET /v1/admin/audit-logs`（原有，mock fallback）。新增 ASG 表：查询 `GET /v1/admin/autoscaling/groups/{asg_name}`（`fetchAsg`）＋调整 min/max/desired 走 `PATCH` 同路径（`updateAsg`）。新增重新平衡面板：`POST /v1/admin/rebalance`（`rebalance`），显示 action／candidates／audit_log_id。静态 ASG 表格保留为示意。 |
| 1.43d | 事件串流（SSE） | ✅ 完成 | 新增 `lib/sse.ts`：`openSseStream(path, handlers, options)`。因 `EventSource` 无法附 `Authorization` header，改用 `fetch` + `ReadableStream` 实作 SSE 解析（`parseSseBlock`），base URL 用 `API_BASE`（即 `NEXT_PUBLIC_API_BASE`），token 用 `getAuthToken()`；断线指数退避重连（默认最多 3～5 次）、可关闭。接线：① 应用详情页「設定／事件」分页 → `GET /v1/events/stream`（租户流，已去敏感栏位），显示连线状态灯＋事件表（最近 50 笔）；② admin 页「事件时间轴」→ `GET /v1/admin/events/stream`（营运者流），按钮切换启用／停止。 |
| 1.63 | compose 部署頁 | ✅ 完成 | 新增 `app/compose/page.tsx`：贴上 docker-compose YAML（或 JSON）→ `js-yaml` 前端解析 → `POST /v1/stacks:convert`（`convertCompose`）显示 services／volumes 转换结果 → `POST /v1/stacks`（`createStack`）建立堆叠；「我的堆叠」清单 `GET /v1/stacks`、删除 `DELETE /v1/stacks/{id}`（含持久化 volume 时确认）。`AppShell` 导航新增「Compose 部署」项。依赖：`js-yaml`（已加入 package.json）。 |

## 新增／修改檔案

- 新增：`lib/sse.ts`、`lib/docker-run.ts`、`app/compose/page.tsx`
- 修改：`lib/api.ts`（新增 `fetchAsg`／`updateAsg`／`ApiAsg`／`ApiAsgUpdate` 等）、`app/page.tsx`、`app/deploy/DeployWizard.tsx`、`app/apps/[id]/page.tsx`、`app/billing/page.tsx`、`app/admin/page.tsx`、`components/AppShell.tsx`、`package.json`（js-yaml）

## Build／tsc 輸出

```
$ npx tsc --noEmit
TSC_EXIT=0

$ npm run build
✓ Compiled successfully
✓ Generating static pages (10/10)
Route (app)
┌ ○ /                5.16 kB   First Load JS 114 kB
├ ○ /admin           6.49 kB            115 kB
├ ○ /apps            4.22 kB            113 kB
├ ƒ /apps/[id]       5.21 kB            117 kB
├ ○ /billing         5.51 kB            114 kB
├ ○ /compose        19.3 kB             128 kB
├ ○ /deploy          5.64 kB            118 kB
└ ○ /login           1.08 kB            106 kB
BUILD_EXIT=0（无警告）
```

## 未解決事項（交接）

1. **Cognito 登入**：依赖 L 包；未登入时各 API 回 401，页面均有明确提示（「請先登入」），不阻断骨架浏览。
2. **CPU 曲线／日志／终端／attach**：后端无端点，详情页维持佔位并注明来源缺口。
3. **帐单明细（每日费用／依应用／交易纪录）**：后端 skeleton 未提供，仍为 mock；CSV 汇出为前端组档。
4. **ASG 静态表**：保留为示意；即时查询／调整以「查詢」「套用（PATCH）」按钮走真端点。
5. **docker run 解析**：后端无解析端点，采前端 `lib/docker-run.ts`；若后端后续提供 `image-inspector` 解析 API，可替换为后端调用（步骤 1 页面已预留说明文字）。
6. **SSE 重连**：指数退避、上限重连次数；长期断线后需手动重新启用（admin）或切换分页（详情页）。