# WORKPKG-AA4｜2.5 前端用量儀表板 UI（GET /v1/usage/summary）

日期：2026-12-17（Asia/Taipei）
範圍：hwyuan-portal/frontend 新增 `/usage` 用量儀表板頁，接後端 `GET /v1/usage/summary`
（backend UA8 已暴露 `period_start`／`period_end` 查詢參數）。
Y2 註記 대응：2.5 後端統計窗口已閉合；本包補「前端儀表板 UI（DoD 之入口網站顯示部分）」。
**不改 STATUS-MATRIX.md**（依任務指示）。

## 一、做了什麼

### 1. `lib/api.ts`：`fetchUsageSummary` 補窗口參數
- 原签名只有 `appId`；新增 `periodStart`／`periodEnd`（ISO 8601），以 `URLSearchParams` 組 query。
- 與 backend `app/routers/usage.py`（UA8，2026-12-17）對齊：格式錯或 `period_start > period_end` 回 400，前端如實顯示 detail。
- 不帶參數時後端以「當月曆月」為預設窗口（`app/services/usage.py` 合約），向後兼容（`/billing`、`/apps/[id]` 既有呼叫不受影響）。

### 2. 新增 `app/usage/page.tsx`（用量儀表板）
- **窗口選擇**：本月／上月／最近 7 天／最近 30 天／自訂窗口（date inputs，UTC）；自訂窗口起＞訖前端先擋（提示「後端亦會回 400」），輸入不完整不送請求。日期送出時補 `T00:00:00Z`／`T23:59:59Z`——後端過濾用 `period_start<=end`、`period_end>=start`，僅給日期會漏掉當日記錄。
- **KPI 卡**：窗口費用（`totals.cost_cents`）、預估月底（`estimated_total_cents`）、方案（`plan_code`＋`plan_base_price_cents`）、實際統計窗口（後端回傳 `period_start`／`period_end`）。
- **資源總量**：CPU core-hours／記憶體 GB-hours／儲存 GB-hours／流量 GB（`totals.*`）。
- **依應用用量表**：`apps[]` 逐列（應用名連結 `/apps/{id}`、四項計量、費用）＋總計列；已刪除應用顯示後端標註「(已刪除)」。
- **誠實五態，無 mock**：
  - loading（載入中）
  - unauthorized（401 → 登入提示＋`/login` 連結）
  - error（400 等 → 後端 detail 如實顯示＋重試按鈕）
  - empty（`apps[]` 空且 `totals.cost_cents` 0 → 空狀態說明：後端無記錄時仍回零值 summary，本頁如實呈現，不以示意數字填充）
  - data（真數字）
- 無數字處顯示「—」；即時曲線明確標註「後端無 metrics 端點——不在本頁範圍」（與 `/apps/[id]` 註記一致）。
- 頂部註明資料來源端點與「無即時 metrics」限制。

### 3. `components/AppShell.tsx`：主選單新增「用量儀表板」→ `/usage`
（位於「用量與帳單」之後；`/billing` 原有版面不動——它側重餘額／儲值／帳單，本頁側重用量統計窗口。）

### 4. 映像＋rollout
- `docker buildx build --platform linux/amd64`（宿主 aarch64、節點 amd64，QEMU）＋ Cognito 三 build-arg（與執行中映像一致，不退化：`NEXT_PUBLIC_COGNITO_DOMAIN`／`CLIENT_ID`／`SCOPES`，同 WORKPKG-X1 值）。
- tag：`aa4-20261217-r1`（＋`:latest`）→ ECR push（Login Succeeded）。
- digest：**`sha256:561b6470d2f94c4e0a768549e31afef772b0ed67cc20fbc56c6ba1eea105a618`**（`describe-images` 核對一致）。
- `kubectl set image deploy/frontend`（frontend 不在 gitops，同 WORKPKG-X1 模式）→ rollout 完成 → 新 pod `frontend-6bbdd477df-4fzkf` 跑 `561b6470…`。
- 映像內 build route manifest 含 `usage`（`/app/.next/server/app/usage`）；deployment 內 `GET /usage` 200（HTML 含「用量儀表板」「統計窗口」，CSP nonce 正常）；`GET /v1/usage/summary` 經 frontend rewrite proxy 回 401（無 token，如實——頁面顯示登入提示）。

## 二、改了哪些檔

| 檔案 | 變更 |
|---|---|
| `frontend/lib/api.ts` | `fetchUsageSummary` 新增 `periodStart`／`periodEnd` 參數（＋註解） |
| `frontend/app/usage/page.tsx` | **新增**：用量儀表板頁（窗口選擇、KPI、資源總量、依應用表、五態誠實呈現） |
| `frontend/components/AppShell.tsx` | NAV 新增 `/usage`「用量儀表板」 |
| `docs/WORKPKG-AA4.md` | 本文件 |

未改：`app/billing/page.tsx`（既有 /billing 已接 usage/summary，不動）、`STATUS-MATRIX.md`（任務指示）、後端任何檔。

## 三、驗證

### 編譯
- `npx tsc --noEmit` → **exit 0**
- `npm run build` → **exit 0**；route 表含 `ƒ /usage 3.77 kB`（dynamic，共 15 routes）

### 本機 smoke（production build `next start`＋暫態 mock backend，:3100／:18001）
> 依 WORKPKG-UA10 註記：`next dev` 與 nonce CSP 不相容，驗證用 production build。
> mock 僅本機_temp_驗證用（scratch 目錄），**未進映像、未部署**。

- **data 態**：本月窗口 → KPI「窗口費用 $34.50／預估月底 $43.50／方案 starter（基礎月費 $9.00）／實際統計窗口 2026-12-01～2026-12-17」、資源總量（12.5 core-hours 等）、依應用表 2 列（含「(已刪除)」應用）＋總計列，瀏覽器截圖核對正確。
- **empty 態**：上月窗口（mock 回零值 summary）→ 費用 $0.00、預估月底「—」、空狀態說明文字如實顯示。
- **自訂窗口守衛**：起(2026-12-10)＞訖(2026-12-01) → 前端提示「窗口起不可晚於訖（後端亦會回 400）」、不送請求；起訖正確時 → 請求帶 `period_start`／`period_end`、畫面更新為該窗口數字。
- **頁面**：`GET /usage` 200；主選單「用量儀表板」高亮正確。
- 401／error 態：與 `/billing` 同款 ApiError 處理（401 → 登入提示；其他 → detail＋重試）；本機 mock 未模擬 401，程式碼路徑與既有頁面一致。

### 部署後
- `kubectl rollout status deploy/frontend` → successfully rolled out；pod 跑新 digest。
- deployment 內實測：`/usage` 200、`/v1/usage/summary` 401（無 token，正確路徑）。

## 四、缺口／備註
1. **逐日費用圖、交易紀錄**：後端無端點（usage_records 僅聚合），不在本頁；`/billing` 已如實標示「尚未支援」。
2. **即時曲線**：後端無 metrics 端點；本頁只呈現聚合數字。
3. **CSV 匯出**：`/billing` 既有（前端組檔）；本頁未重複做。
4. frontend 仍不在 gitops（`kubectl set image` 管理，同 X1 註記之建議：後續可纳入 `platform/portal`）。