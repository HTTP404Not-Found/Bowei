# WORKPKG-IL：前端剩餘佔位功能接真 API（1.43 收尾＋1.42 步驟 4）

日期：2026-12-16　範圍：`hwyuan-portal/frontend/`＋本檔（未改 backend、未改 STATUS-MATRIX.md、未刪除或搬移任何檔案）

## 結論

1.43 剩餘佔位已逐項接到真實端點或如實標示限制：日誌新增 REST 快照
（`GET /v1/apps/{id}/logs`）、attach 新增 REST 入口（`POST /v1/apps/{id}/attach`，k8s exec
未接線時後端回 501，前端如實顯示 detail）、刪除確認已接 `DELETE /v1/apps/{id}`、CPU 曲線
以當月用量聚合（`GET /v1/usage/summary?app_id=`）呈現、重啟／執行 job 確認後端無端點維持
「尚未支援」說明 UI。1.43a 的 HPA／rebalance 面板解鎖為可編輯並經 `PATCH /v1/apps/{id}`
送出（後端 AppUpdate 已接受 autoscaling／rebalance，任務 1.53）。1.42 精靈步驟 4「解析」
按鈕本已接通（matrix 記載過時），IL 進一步修正 `handleDeploy()`：解析成功時以 `parsed.image`
為部署映像來源（原本解析結果未反映到部署）。WS 認證文案更新為 HD 修正後狀態。
`npx tsc --noEmit` 與 `npm run build` 均 exit 0（10 routes 全部生成）。

## 逐項內容

### 1. 日誌（1.43／1.40）— 補 REST 快照
- WS 串流（AF 已接）之外，新增「抓取日誌快照（REST）」按鈕：`fetchAppLogs(id, {tail:100})`
  → `GET /v1/apps/{id}/logs?tail=100`，顯示 `count` 行快照；k8s 讀取失敗（HTTP 502）顯示
  後端 detail。`lib/api.ts` 新增 `ApiLogsSnapshot` 型別與 `fetchAppLogs()`。
- 日誌分頁說明文字同步更新：標注 HD 已修 WS 認證（header／`?token=*** 並行，header 優先）。

### 2. attach（1.43／1.40）— 補 REST 入口
- `lib/api.ts` 新增 `ApiAttachResult` 型別與 `attachApp()`（`POST /v1/apps/{id}/attach`，
  可帶 container／command query）。
- 終端分頁新增「attach（REST）」按鈕：成功顯示 `attached=true`；HTTP 501 顯示「後端已受理
  並寫入 audit（app.attach），但真實 k8s exec 尚未接線」＋detail；HTTP 400 顯示「僅限
  interactive 模式」；401／403／404 各自顯示。與 terminal WS（受控 echo）並行存在，互不覆蓋。

### 3. 刪除（1.43）— 確認已接（AF），本次驗證
- `handleDelete()`：confirm → `deleteApp(id)`（DELETE，204）→ 導向 `/apps`；錯誤顯示。無修改。

### 4. 重啟／執行 job（1.43）— 後端無端點，維持說明 UI
- 再次查遍 `backend/app/routers/*.py`（apps.py 僅 CRUD＋`:preview`；builds.py 為映像建置 job，
  非 run-job），無 restart／run-job 端點。詳情頁按鈕維持 disabled＋「（尚未支援）」＋title
  說明（job 模式於建立時指定 `mode=job`）。列為後端工作包需求（見未解決事項）。

### 5. CPU 曲線（1.43）— 當月用量聚合（AF 已接），即時曲線無端點
- 概覽分頁「當月用量」列（CPU core-hours、GB-hours、storage、網路、費用）接
  `GET /v1/usage/summary?app_id=`；即時 time-series 曲線後端無 metrics 端點，UI 文字已說明。
- `app/apps/page.tsx` 列表「本月費用」接 per-app `cost_cents`（AF）。無修改。

### 6. 事件（1.43d）— 確認已接（AF／DW），本次驗證
- 租戶流 SSE `GET /v1/events/stream`（`lib/sse.ts` fetch 串流，上限 50 筆，僅 events 分頁）；
  營運流 `app/admin/page.tsx`。無修改。

### 7. HPA／rebalance 面板（1.43a／1.53）— 解鎖為可編輯
- 後端查證：`PATCH /v1/apps/{id}`（AppUpdate）已接受 `autoscaling`（enabled／min_replicas／
  max_replicas，存入 `run_options["autoscaling"]`）與 `rebalance: bool`（任務 1.53）。
- `lib/api.ts`：新增 `AppAutoscalingIn`；`AppUpdatePayload` 擴充為
  `Partial<AppCreatePayload> & { autoscaling?: AppAutoscalingIn; rebalance?: boolean }`；
  修正兩處「PATCH 尚不接受」的過時註解。
- `app/apps/[id]/page.tsx`：`AutoScalingPanel` 由唯讀灰板改為可編輯（HPA 開關、最少／最多
  副本數字輸入、rebalance 開關、target_utilization 唯讀顯示）＋「儲存 HPA／rebalance 設定」
  按鈕 → `updateApp(id, {autoscaling, rebalance})` → 成功顯示 ✓、失敗顯示 detail（含 HPA
  guard 400 提示）；呼叫端接線 `onSave={saveAutoScaling}`（存完重載詳情）。

### 8. 精靈步驟 4「解析」（1.42）— 按鈕已有功能；修正解析結果未反映到部署
- 查證：matrix「解析按鈕無功能」屬過時記載——`handleParse()` → `parseDockerRun()` 已接通，
  以 `node --experimental-strip-types` 實測 7 組指令全部通過（含 AF 修的 `--privileged`
  吞映像 bug、hostLevel 判定）。
- **IL 修正**：`handleDeploy()` 原本只用步驟 1 的 `initialImage`；改為解析成功且無 error 時
  以 `parsed.image` 優先（`rawImage`），再補齊 `docker.io/library/<name>:latest`；`createApp`
  的 `name` 同步改用 `rawImage`，維持一致。

### 9. 文案／用字清理
- `app/apps/[id]/page.tsx`：L660 過時「X-Test-Sub／query 途徑」文案改為 HD 修正後狀態
  （`_bearer_from_websocket` 支援 header 與 query，header 優先；未登入 close 4401）；終端
  placeholder「骨架阶段回顯 [mock] echo」→「骨架階段為受控回顯」；三處簡體字（只显示／
  未认证请先登入／扩縮删除动作发生後）改繁體。
- `lib/api.ts`：「浏览器」「骨架阶段直接加余额」「拒绝握手」改繁體；`ApiRegistry.secret_ref`
  型別被誤抹為 `***` 導致 tsc 語法錯誤，還原為 `string`。
- `lib/docker-run.ts`：「见 docs／见 ui-plan」「骨架阶段」「仅 KEY（承继环境）呈现」改繁體。
- `app/admin/page.tsx`（他包進行中檔案）：僅修兩處併發造成的編譯錯誤——`secret_ref` 同類
  型別抹除、`onClick={runRebalance}` 把 MouseEvent 當 action 參數（改 `onClick={() => runRebalance()}`）；未動其業務邏輯。

### 10. 文件回填
- `frontend/STATUS.md`：1.42 步驟 4、1.43「未做」清單、1.43a「未做」清單加 IL 回填標注；
  總結新增 WORKPKG-IL 條目。
- `STATUS-MATRIX.md` 不在本包範圍（未改）；建議母任務將 1.42／1.43 列更新為「完成」
  （重啟／job／即時曲線標註後端無端點）。

## 修改檔案

| 檔案 | 變更 |
|---|---|
| `lib/api.ts` | 新增 `ApiLogsSnapshot`／`fetchAppLogs()`、`ApiAttachResult`／`attachApp()`、`AppAutoscalingIn`；`AppUpdatePayload` 擴充 autoscaling／rebalance；還原 `secret_ref: *** 型別；簡體字與過時註解清理 |
| `app/apps/[id]/page.tsx` | 日誌分頁加 REST 快照按鈕；終端分頁加 attach（REST）按鈕（501／400／401／403／404 如實顯示）；`AutoScalingPanel` 解鎖可編輯＋儲存；WS 認證文案更新；頁首註解更新；簡體字清理 |
| `app/deploy/DeployWizard.tsx` | `handleDeploy()`：解析成功時 `parsed.image` 優先為部署映像（1.42 解析結果反映到部署） |
| `lib/docker-run.ts` | 簡體字清理（見／阶段／仅／承继／呈现） |
| `app/admin/page.tsx` | 僅修併發編譯錯誤兩處（型別抹除還原、`onClick` 包 arrow function）；業務邏輯屬他包，未動 |
| `STATUS.md`（frontend/） | 1.42／1.43／1.43a 回填標注＋總結新增 WORKPKG-IL 條目 |

## Build 驗證

```
$ npx tsc --noEmit        → exit 0
$ npm run build           → exit 0
Route (app)
├ ○ /                    4.57 kB / 116 kB
├ ○ /admin               6.89 kB / 118 kB
├ ○ /apps                3.41 kB / 115 kB
├ ƒ /apps/[id]          10.8 kB / 122 kB
├ ○ /billing             4.71 kB / 116 kB
├ ○ /compose            21.2 kB / 133 kB
├ ○ /deploy              7.9 kB / 120 kB
├ ○ /login               2.93 kB / 112 kB
└ ○ /report              3.9 kB / 116 kB
（11 routes（含 _not-found）全部生成成功，無錯誤）
```

docker-run 解析實測（node 22，7 cases，2026-12-16）：全數通過（詳見 WORKPKG-AF.md 記錄；
IL 重跑確認 import 路徑修正後 7/7）。

## 未解決事項

1. **重啟／執行 job／即時 CPU 曲線**：後端確認無端點（apps.py 僅 CRUD＋`:preview`；無
   metrics time-series API；builds.py 為映像建置非 run-job）。需後端工作包新增
   `POST /v1/apps/{id}:restart`、`POST /v1/apps/{id}:run-job`（或复用 builds 語意）、
   metrics 端點後，前端再替換「尚未支援」說明。
2. **attach 真實 exec**：`POST /v1/apps/{id}/attach` 設計性回 501（`NotImplementedExecClient`，
   audit `app.attach` `implemented: False`）；前端已如實顯示，後端接線 k8s `pods/exec` 後
   此呼叫自動變 200，協定不變、前端無需改。
3. **日誌／終端為 mock 骨架**：後端 `MockLogStreamer`／受控 echo（任務 1.40 骨架既定），
   前端已標注。
4. **HPA target_utilization 唯讀**：後端 `AppAutoscaling` schema 無此欄位（僅 enabled／
   min／max），前端顯示 run_options 現值為唯讀；若需可編輯需後端先補欄位。
5. **STATUS-MATRIX.md 1.42／1.43 列更新**：不在本包範圍；建議母任務回填（1.42 解析已通、
   1.43 日誌快照／attach／刪除已接、重啟／job／即時曲線標後端無端點）。
6. **多 agent 併發修改風險**：本包執行期間 `lib/api.ts`、`app/admin/page.tsx` 遭同級工作包
   （IM 等） concurrent 修改，曾造成兩處編譯錯誤（型別抹除、onClick 型別）與一次 build
   `.next` 殘檔衝突；已各自修正／重跑通過。後續工作包建議避開 `app/admin/page.tsx`
   （IM 進行中）或先確認無併發寫入。