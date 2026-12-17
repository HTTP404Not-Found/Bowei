# SCREENSHOT-GUIDE.md — 前端截圖操作指南

> 目的：協助依現有前端頁面（`hwyuan-portal/frontend`，Next.js App Router）逐步截圖，供文件、簡報與驗收使用。
> 對照來源：`docs/FRONTEND-ROUTES.md`（路由×ui-plan 畫面×API 即時狀態）。截圖時請留意「資料來源」欄——部分頁面為 mock，截圖後需標註，避免誤會為即時資料。

## 1. 本機啟動步驟

```bash
cd ~/hwyuan/hwyuan-portal/frontend

# 1. 安裝依賴（以 package-lock.json 精確鎖定版本）
npm ci

# 2. 選擇性：指向後端 API
#    留空（預設）＝相對路徑，適合經 reverse proxy 同源部署
#    若要截「真實 API 資料」的畫面，需後端可達，例如：
#    echo 'NEXT_PUBLIC_API_BASE=https://api.hwyuan.uk' > .env.local

# 3. 啟動開發模式
npm run dev
```

- 啟動後開瀏覽器：<http://localhost:3000>。
- 若只想截 production 樣貌：`npm run build && npm run start`（同樣是 localhost:3000）。
- 不需要任何金鑰或憑證；本機 dev 模式下 `/login` 僅為骨架，送出表單不會真的登入。

## 2. 各頁面應該看什麼

| 路由 | 看什麼 | 資料來源 |
|---|---|---|
| `/` 商店 | Docker Hub 搜尋列、貼映像位址＋私有憑證區塊、分類選單、精選範本卡片 | mock |
| `/deploy` 部署精靈 | 5 步驟精靈（映像解析→設定→資源與擴縮→docker run 進階→確認）＋右側費用預覽（CostPreview） | mock |
| `/apps` 我的應用 | 應用列表、狀態徽章（8 種狀態，ui-plan §4.4）、可用區副本分佈；後端可達時優先顯示真實資料，否則 fallback 到 mock 並出現提示橫幅 | 即時（可 fallback mock） |
| `/apps/[id]` 應用詳情 | 概覽分頁＋擴縮與資源分頁；日誌、終端、attach、CPU 曲線僅佔位 | mock |
| `/billing` 帳單與用量 | 餘額卡（即時 `GET /v1/billing/balance`）、每日費用圖、依應用分攤、交易紀錄（後三者 mock） | 部分即時 |
| `/admin` 營運總覽 | 節點卡片（`GET /v1/admin/nodes`）、稽核日誌（最近 20 筆）；ASG 表、事件時間軸為示意 | 部分即時 |
| `/login` 登入 | Cognito 登入骨架：帳密表單＋提示文字（未串接，送出僅顯示提示） | mock／骨架 |

共通版面：租戶頁有 `AppShell` 導覽列（商店／我的應用／帳單與用量、餘額、通知、帳號）；`/admin` 使用 `AdminShell`（含 MFA 提示文字）。截圖時建議一併框入版面，讓讀者看懂產品架構。

## 3. 截圖清單（對照 ui-plan 畫面）

依 `docs/FRONTEND-ROUTES.md` 的 ui-plan v0.7 畫面对應，建議截圖如下（檔名建議放在 `docs/screenshots/`）：

| # | 檔名建議 | 路由 | 截圖內容 |
|---|---|---|---|
| 1 | 01-store.png | `/` | 商店首頁全貌：搜尋列＋分類＋範本卡片 |
| 2 | 02-deploy-wizard-step1.png | `/deploy` | 部署精靈步驟 1（映像解析），含費用預覽面板 |
| 3 | 03-deploy-wizard-step5.png | `/deploy` | 精靈最後一步（確認），完整設定摘要 |
| 4 | 04-my-apps.png | `/apps` | 應用列表（含狀態徽章、副本分佈） |
| 5 | 05-app-detail.png | `/apps/[id]` | 應用詳情概覽分頁（從 `/apps` 點任一卡片進入） |
| 6 | 06-app-scaling-tab.png | `/apps/[id]` | 應用的「擴縮與資源」分頁 |
| 7 | 07-billing.png | `/billing` | 帳單頁：餘額卡＋費用圖＋交易紀錄 |
| 8 | 08-admin.png | `/admin` | 營運總覽：節點卡片＋稽核日誌 |
| 9 | 09-login.png | `/login` | 登入頁（骨架狀態，可加註「未串接 Cognito」） |

截圖技巧：

- 視窗固定同一尺寸（建議 1440×900 或 1920×1080），縮放一致才不會東缺一塊西缺一塊。
- `/deploy` 精靈逐步驟截圖時，可用「下一步」按鈕逐步前進，每步截一張；或直接截整頁（含進度條）。
- `/apps` 若顯示 fallback 提示橫幅（代表後端不可達），截圖前可先確認是否要呈現真實資料模式。
- `/admin` 需要後端可達且具營運者權限才有即時資料；本機-only 截圖會走 fallback，屬正常。

## 4. 注意事項

- **mock 與即時的區分**：`/`、`/deploy`、`/apps/[id]` 全為 mock；`/apps`、`/billing`、`/admin` 為部分即時。截圖用途為「展示產品輪廓」時無妨，但若用於「證明功能上線」，需改截真實 API 資料模式。
- **不要截到敏感資訊**：本機 dev 模式無真實 token，風險低；但若截 production 或帶真實 JWT 的畫面，請先遮罩 `localStorage` 相關內容與任何憑證、帳單金額明細。
- **文件中的圖一律加說明**：每張截圖在文件中應標註「截圖日期＋路由＋資料來源（mock／即時）」。
- **ui-plan 缺口**：docker-compose 部署（畫面 1-D）、日誌／終端／attach 尚未實作，截圖時不要宣稱存在。
- **build 驗證**：截圖前可先跑 `npm run typecheck` 確認無型別錯誤，避免截到 dev 模式的紅色錯誤覆蓋層。
- **本指南不含 headless 截圖**：以上全部為手動瀏覽器截圖步驟；若需要自動化截圖，另立文件。

## 5. 快速檢查表

- [ ] `npm ci` 成功、`npm run dev` 可開 localhost:3000
- [ ] 9 張截圖依清單命名並存入 `docs/screenshots/`
- [ ] 每張截圖在文件中附路由＋日期＋資料來源標註
- [ ] mock 頁面已加「骨架示意」註記
