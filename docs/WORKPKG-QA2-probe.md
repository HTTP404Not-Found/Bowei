# WORKPKG-QA2 probe：stack 服務與「我的應用」列表（唯讀定位）

日期：2026-12-18｜KUBECONFIG=lab/kubeconfig.yaml｜pod：hwyuan-portal/backend-7df79796d6-6w7jq

## 結論
Stack 服務**沒有** apps 表列，也**不會**出現在「我的應用」列表。
狀態只存 `stacks`＋`stack_deployments.services`（JSON 含 application 名）；
`GET /v1/apps` 只查 apps 表，無任何 stacks 聯集。

## 證據
1. DB（/data/app.db）：`apps WHERE tenant_id='9d7f21a0…' AND name LIKE '%my-stack%'` → **0 列**（該租戶共 33 個 apps）。
   apps 表欄位：id/tenant_id/name/image/image_digest/os/mode/status/run_options/replicas/cpu_millicores/memory_mb/persistent/subdomain/created_at/updated_at/deleted_at —— **無 stack_id / source 欄位**。
2. `stacks` 表：my-stack 共 4 列（1 deleted、3 error，最新兩列 7b7177c3/65b5268c 未刪除但 status=error）；
   `stack_deployments.services` JSON 內有 `application:"c8818350d02170d02680--my-stack-web"` 等（deployment 状态 failed）。
3. `backend/app/services/stack_deploy.py`（462 行）：`db.add` 僅 3 处（L229/L272/L356），全部是 `AuditLog`；**無 `App(` 寫入**。deploy_stack 走 `client.apply`（ArgoCD AppSpec，與商店部署同一條路，見 L246 docstring），application 只存在 ArgoCD 端＋deployment JSON。
4. 前端：`frontend/app/apps/page.tsx` L19 註解「GET /v1/apps」、L43 `fetchApps()`；`frontend/lib/api.ts` L179-181 → `request('/v1/apps')`。
5. 後端：`backend/app/routers/apps.py` L229-239 `list_apps`：`filter(App.tenant_id==tenant.id, App.deleted_at.is_(None))`，order_by created_at —— 無 mode 過濾，但**只查 apps 表**，stack 服務天然不在其中。
6. Stack 自有 UI/端點：`frontend/app/compose/page.tsx`（GET /v1/stacks 等，L33-35）；`backend/app/routers/stacks.py`（L137-468：create/list/deploy/update/diff/delete）。

## 若要「整合到應用頁」的可行方向（未實作）
- A：`list_apps` 彙回包時聯集 `stack_deployments.services`（唯讀视图，不動寫入路徑）。
- B：`stack_deploy.py` 部署成功時同步寫 apps 列（需決定 mode/source 欄位語義，apps 表現無 stack_id）。

## 未解決
- 整合方式屬設計決策（A/B 擇一），超出本唯讀任務。
- stack 服務 subdomain=None → 無 IngressRoute 為 QY1 發現，與本任務獨立。
- 【不確定】最新兩列 my-stack status=error 的原因（deployment services 多為 applied 但 overall failed）未深入。