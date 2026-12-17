# WORKPKG-AF：frontend 剩餘佔位功能接 API

日期：2026-12-16　範圍：`hwyuan-portal/frontend/`（未改 backend、STATUS-MATRIX.md）

## 結論

1.43 的日誌、終端、attach、事件、刪除、當月用量已接真實後端端點；重啟、執行 job、即時 CPU
曲線確認後端無端點，改為清楚標示「尚未支援」的 UI；1.43c rebalance 面板確認已接
`POST /v1/admin/rebalance`（前一套裝工作完成，本次僅驗證）；1.37a 精靈步驟 4 新增
host 層級參數改派專屬節點提示。`npx tsc --noEmit` 與 `npm run build` 均 exit 0。

## 逐項內容

### 1. 日誌（1.43／1.40）— 已接 API
- 後端实际存在 `WS /v1/apps/{app_id}/logs`（`backend/app/routers/streams.py`，mock streamer，
  frame 協定 `{type: hello|log|stream_end|error}`），前端舊註解「後端尚無端點」屬过时資訊。
- `app/apps/[id]/page.tsx`「日誌 / 終端 / attach」分頁：新增「連接日誌串流」按鈕，
  WebSocket 連線（`?tail=100&follow=true`），即時顯示 `[timestamp] (stdout) line`，
  狀態燈（串流中／連線中／結束／錯誤）、中斷、清空按鈕；保留最近 500 行。
- 錯誤處理：WS close code 4401（未認證）／4403（非本租戶）／4404（應用不存在）顯示明確訊息。

### 2. 終端／attach（1.43／1.40）— 已接 API
- 接 `WS /v1/apps/{app_id}/terminal?cols=80&rows=24`（後端骨架為受控 echo，未真接 k8s exec；
  attach 屬敏感操作，後端會寫 audit_logs `app.terminal.attach`）。
- UI：開啟／關閉終端按鈕、輸出區、stdin 輸入框（Enter 或「送出」送
  `{type:'stdin', data}`）；骨架 echo 限制於畫面文字清楚標示。
- interactive 模式 attach：说明文字指出 attach 走同一 terminal 端點（後端無獨立 attach 端點）。

### 3. 事件（1.43d）— 既有完成，本次驗證
- 租戶流：`app/apps/[id]/page.tsx`「設定 / 事件」分頁已接 SSE `/v1/events/stream`
  （`lib/sse.ts` fetch 串流，可帶 Bearer token，斷線指數退避重連）。
- 營運流：`app/admin/page.tsx` 已接 SSE `/v1/admin/events/stream`＋`/v1/admin/audit-logs`。

### 4. 刪除（1.43）— 既有完成，本次驗證
- `DELETE /v1/apps/{id}` 已接（confirm 後呼叫、成功導向 /apps、錯誤顯示）。

### 5. 重啟／執行 job（1.43）— 後端無端點，改為明確「尚未支援」UI
- 查遍 `backend/app/routers/apps.py`（僅 CRUD＋`:preview`）與全部 routers，無 restart／run-job
  端點。按鈕改為 disabled＋「（尚未支援）」字樣＋title 說明原因（job 模式於建立時指定
  `mode=job`），不再是無說明的啞按鈕。

### 6. CPU 曲線（1.43）— 後端無即時 metrics 端點；改接當月用量聚合
- 無 time-series metrics API；`GET /v1/usage/summary?app_id=`（任務 2.5）提供實際當月聚合。
- 概覽分頁新增「當月用量」列：CPU core-hours、記憶體 GB-hours、storage、網路、費用
  （`formatDollars`），並注明來源端點；即時曲線以文字說明「後端無 metrics 端點」。
- `app/apps/page.tsx` 列表「本月費用」欄：API 模式下由「—」改為真實
  `usage/summary` 的 per-app `cost_cents`（失敗仍顯示「—」，不影響主資料）。

### 7. rebalance 面板（1.43c）— 已接，本次驗證
- `app/admin/page.tsx` 已有完整面板：ASG 名稱＋原因輸入 → `POST /v1/admin/rebalance`，
  顯示 action、candidate 數、稽核日誌 id、candidates JSON；advisory 性質（實際搬移由
  descheduler 執行）已標示。另含 `/v1/admin/nodes`、ASG GET/PATCH 均已接。

### 8. 精靈 host 參數改派提示（1.37a）
- `lib/docker-run.ts`：新增 `hostLevel: string[]` 欄位與 `HOST_LEVEL_FLAGS`／
  `isHostLevelValue()` 判定——`--privileged`、`--network host`、`--gpus all`、
  `--runtime nvidia`、`--pid host`、`--ipc host` 等屬 host 層級需求；
  `--restart`（pod 語意）與 `--network bridge`（非 host）不算。
- 顺带修正原解析 bug：`--privileged ubuntu` 會把映像名當旗標值吞掉（image=null、
  error「找不到映像」）；`--privileged` 現在為布林旗標不吃下一 token。
- `app/deploy/DeployWizard.tsx` 步驟 4：解析結果含 hostLevel 時顯示黄色提示框
  「偵測到 host 層級參數：… 將改派專屬節點（dedicated node）並更新月費」，
  并注明後端 dispatch 決策引擎（1.37）上線前由營運側處理。
- 解析邏輯以 node --experimental-strip-types 實測 7 組指令（含上述 bug case），全部符合預期。

## 修改檔案

| 檔案 | 变更 |
|---|---|
| `lib/api.ts` | 新增 `wsUrl()`（WS 位址推導）、`fetchUsageSummary()`＋型別（ApiUsageTotals/ApiUsageApp/ApiUsageSummary） |
| `app/apps/[id]/page.tsx` | 日誌／終端／attach 分頁改真实 WS 串流 UI；概覽新增當月用量列；重啟／job 按钮改「尚未支援」说明 |
| `app/apps/page.tsx` | 列表本月費用接 `usage/summary` per-app cost |
| `lib/docker-run.ts` | `hostLevel` 欄位＋判定函数；修正 `--privileged` 吞映像名 bug |
| `app/deploy/DeployWizard.tsx` | 步驟 4 host 層級參數改派專屬節點提示框 |

## Build 驗證

```
$ npx tsc --noEmit        → exit 0
$ npm run build           → exit 0
Route (app)
├ ○ /admin                6.6 kB
├ ○ /apps                 1.93 kB
├ ƒ /apps/[id]            7.7 kB
├ ○ /deploy               6.15 kB
（10 routes 全部生成成功，無錯誤）
```

docker-run 解析实测（node 22，7 cases）：`--network host`→hostLevel ✓、`--privileged ubuntu`→
image=ubuntu＋hostLevel ✓（修正前 image=null）、`--gpus all`→hostLevel ✓、`--restart always`→
非 hostLevel ✓、`--network bridge`→非 hostLevel ✓、`--pid host --ipc host`→hostLevel ✓、
一般 `-p/-e`→hostLevel 空 ✓。

## 未解決事項（后端限制，非前端可解）

1. **WS 認証**：`streams.py` 的 `_authorize` 用 `get_principal(websocket, credentials=None)`，
   浏览器 WebSocket 无法带 Authorization header；生产环境（APP_ENV=production）下 WS 会一律 401
   （dev 靠 `X-Test-Sub` header，浏览器同样带不了）。需后端支持 query token 或 cookie 認証，
   前端 UI 已把 4401/4403/4404 错误显示清楚。
2. **日誌／終端為 mock 骨架**：后端 `k8s_exec.MockLogStreamer`／echo，未真接 k8s（任务 1.40
   骨架阶段既定行为）；前端 UI 已如实标注。
3. **重啟／執行 job／即時 CPU 曲線**：后端确无端点，UI 明示「尚未支援」。
