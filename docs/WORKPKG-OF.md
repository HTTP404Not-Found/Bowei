# WORKPKG-OF｜1.43c 對照＋補缺口（前端）

> 日期：2026-12-16（包 OF）
> 範圍聲明：只改 `hwyuan-portal/frontend/**`（`lib/api.ts`、`app/admin/page.tsx`、`STATUS.md`）與本檔；未改 STATUS-MATRIX.md；未改後端；未刪除或搬移任何檔案；未寫入任何金鑰。
> ⚠️ Lab 集群已於 19:26 中斷：本包未依賴叢集，僅以原始碼比對＋tsc／build 驗證。

## 一、依據輸入

- STATUS-MATRIX.md L128（1.43c，v11／WORKPKG-NV 未觸及該列；最後註記為 KJ 第十版引 IR）：狀態「部分」。
- 最新前端相關 WORKPKG：IR（17:23，`/admin` 接真 API，最後改動 `app/admin/page.tsx` 的包）、MV（18:39，判定 1.43c「維持部分」）、**MF（18:20，後端：execute 實際 cordon→drain 搬移，`RebalanceOut` 新增 `moves`／`moved_nodes`）**。
- DoD（`plan/docs/tasks.md` 1.43c＋`plan/docs/ui-plan.md` 畫面 3）：三 AZ 欄、節點卡（要求與實際用量並列＋容器方塊）、KPI、ASG 表、重新平衡面板、事件時間軸；畫面數字與 kubectl 查詢一致。

## 二、缺口判定

### 前端可修（本包已修）

| # | 缺口 | 修法 |
|---|------|------|
| 1 | `ApiRebalanceResult` 缺 `moves`／`moved_nodes`（後端 MF 已於 execute 回應、稽核 detail、SSE payload 回傳；前端型別未跟進） | `lib/api.ts` 新增 `ApiRebalanceMove` 介面（node_name／utilization_percent／cordoned／drained／status／error，對應後端 `NodeMove.to_dict()`），`ApiRebalanceResult` 補兩選填欄位（plan 時空 list，向後相容） |
| 2 | 重新平衡結果面板未顯示實際搬移結果，只顯示 candidates JSON | `app/admin/page.tsx` 結果區新增搬移區塊：moved_nodes 節點數＋名稱清單；逐 move 顯示利用率、已封鎖／已排空、status、error（`failed` 標紅） |
| 3 | execute 後節點狀態已變（cordoned／draining）但畫面節點卡未刷新 | `runRebalance` 於 `act === 'execute'` 成功後靜默重取 `fetchAdminNodes()`（失敗不影響已顯示結果；mock 模式自動跳過） |
| 4 | 文案過時：execute 選項「記錄執行意圖」、腳註「實際搬移由 descheduler 執行」（MF 後 execute 已實際搬移） | 選項改「execute（實際執行 cordon→drain 搬移）」；腳註改「plan 僅建議；execute 經集群執行器實際 cordon→drain，結果含 moves／moved_nodes」；檔頭註解同步更新 |

### 屬後端缺口（前端無法修，維持「部分」）

1. **「畫面數字與 kubectl 查詢一致」**（DoD 明列）：`GET /v1/admin/nodes` 讀 DB Node 表；全 repo 查無 cluster→DB 用量同步寫入者（MV 已證）。前端僅能如實顯示 API 數字。⚠️ Lab 已中斷，本包無法以 kubectl 對數驗證。
2. **容器方塊依租戶著色＋點擊看 Pod**：無 per-node pods 端點，NodeOut 僅 `pod_count` 聚合；節點卡只能顯示容器數文字。
3. **節點卡「要求用量」側**：NodeOut 無 cpu_requests／memory_requests 欄位，僅實際用量（used／capacity）。
4. **控制節點區**：無端點，維持固定示意文字（IR 未解 #4 同項）。
5. **ASG 表**：無 list 端點（僅單組 `GET`／`PATCH /autoscaling/groups/{asg}`），表格本體為靜態示意＋單組查詢／調整已接真 API（IR 未解 #5 同項）。

## 三、改檔清單

- `hwyuan-portal/frontend/lib/api.ts`：新增 `ApiRebalanceMove`；`ApiRebalanceResult` 補 `moves?`／`moved_nodes?`；execute 註解更新。
- `hwyuan-portal/frontend/app/admin/page.tsx`：execute 後靜默刷新節點清單；結果面板新增搬移結果區塊（含 failed 標紅）；execute 選項與來源腳註、檔頭註解更新。
- `hwyuan-portal/frontend/STATUS.md`：1.43c 節新增 WORKPKG-OF 回填（含未修後端缺口清單）。
- `docs/WORKPKG-OF.md`：本檔。

## 四、驗證

- `npx tsc --noEmit`：exit 0（修改前基線亦 exit 0）。
- `npm run build`：exit 0，lint＋型別檢查通過，11 routes 全數產出（`/admin` 7.22 kB）。
- 未依賴 Lab 叢集（19:26 已中斷）；未改 STATUS-MATRIX.md。

## 五、結論

1.43c 前端可修缺口（MF 搬移結果呈現＋過時文案）已全數補上；DoD 中「數字與 kubectl 一致」、容器方塊、要求用量側、控制節點區、ASG list 均屬後端缺口，前端如實顯示、不做假數據。**維持「部分」**，升「完成」建議留待後端補 cluster→DB 同步與 per-node pods／ASG list 端點後另行判定。