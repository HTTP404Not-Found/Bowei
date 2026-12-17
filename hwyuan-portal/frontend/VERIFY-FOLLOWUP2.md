# VERIFY-FOLLOWUP2（frontend 第二波：billing／admin 接 API）

日期：2026-12-16 CST

## 改動摘要

- `lib/api.ts`
  - 新增 `getAuthToken()`（讀 `localStorage('hwyuan_id_token')`）與 `authHeaders()`，所有 `/v1/*` 呼叫統一帶 Bearer token。
  - 新增 `ApiBalance`、`fetchBalance()`（GET /v1/billing/balance）、`topupBalance()`（POST /v1/billing/topup）、`formatDollars()`。
  - 新增 `ApiNode`、`fetchAdminNodes()`（GET /v1/admin/nodes）、`ApiAuditLog`、`fetchAuditLogs()`（GET /v1/admin/audit-logs）。
- `app/billing/page.tsx`：改 client component；餘額與低額警示優先取 `/v1/billing/balance`，失敗 fallback `mock-data.BALANCE` 並顯示琥珀色提示列。每日費用／依應用／交易紀錄後端 skeleton 尚無端點，維持示意。
- `app/admin/page.tsx`：改 client component；節點優先取 `/v1/admin/nodes`（依 zone 分組、KPI 由節點容量計算），事件時間軸優先取 `/v1/admin/audit-logs`（失敗不影響主資料）；整體失敗 fallback mock 節點／事件。ASG 表與控制節點區塊後端無唯讀端點，維持示意。
- `app/login/page.tsx`：文件註解統一 token 慣例（`localStorage('hwyuan_id_token')` → `getAuthToken()`），與 /apps、/billing、/admin 一致。

## 1. npx tsc --noEmit

```
TSC_EXIT=0（無錯誤輸出）
```

## 2. npm run build

```
   ▲ Next.js 15.1.6
 ✓ Compiled successfully
   Linting and checking validity of types ...
 ✓ Generating static pages (9/9)

Route (app)                              Size     First Load JS
┌ ○ /                                    175 B           109 kB
├ ○ /_not-found                          979 B           106 kB
├ ○ /admin                               3.89 kB         113 kB
├ ○ /apps                                3.64 kB         113 kB
├ ƒ /apps/[id]                           175 B           109 kB
├ ○ /billing                             4.12 kB         113 kB
├ ○ /deploy                              4.75 kB         114 kB
└ ○ /login                               1.08 kB         106 kB

BUILD_EXIT=0
```

## 備註

- 後端 skeleton 無 token 時回 401/403，頁面會正確落 fallback（與 /apps 第一波行為一致）。
- 尚未接線（後端有端點但 UI 未用）：PATCH /v1/admin/autoscaling/groups/{asg}、POST /v1/admin/rebalance、POST /v1/billing/topup（函數已備妥於 lib/api.ts）。