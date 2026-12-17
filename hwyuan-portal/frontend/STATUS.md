# STATUS：tasks.md 1.41–1.43c 前端骨架達成度

> 範圍聲明：本任務只做「前端骨架＋mock data」，非完整 DoD 達成。以下逐條對照。

## 1.41 前端：版面與商店頁（DoD：ui-plan 畫面 1；AppShell 與 AdminShell；Cognito 登入；搜尋、範本卡片、映像詳情、貼上映像位址與私有憑證選擇）
- ✅ AppShell、AdminShell：`components/AppShell.tsx`、`components/AdminShell.tsx`
- ✅ 商店頁 `/`：搜尋框、貼映像位址＋私有憑證下拉、分類列、精選範本卡片（TemplateCard）
- ⚠️ 部分：映像詳情僅在部署精靈步驟 1 呈現解析結果，商店頁「詳情」連結導向 `/deploy` → **已修正**（WORKPKG-MV 2026-12-16 回填）：範本卡「詳情」改為開啟商店頁映像詳情 modal（catalog 原始欄位：映像／持久性／環境變數／卷／連接埠／digest 說明；`components/TemplateCard.tsx` 新增選用 `onDetails` prop，向後兼容），「部署」仍導向精靈步驟 2
- ❌ 未做：Cognito 登入（僅以 `alice`／`admin（MFA）` 文字呈現）→ **部分修正**（後續工作包＋WORKPKG-MV 回填）：`lib/auth.ts`＋`/login` 頁已實作 Hosted UI implicit flow（WORKPKG-BI）；MV 补 `Dockerfile` 之 `NEXT_PUBLIC_COGNITO_DOMAIN／CLIENT_ID／SCOPES` build ARG（先前建映像無法帶入 Cognito 設定，`.env.example` 同步補文件）。端到端登入仍需 infra 端於租戶池 console client 啟用 implicit flow＋回呼 `https://console.hwyuan.uk/login`（現有 client 僅啟用 SRP，`lab/COGNITO-TEST.md`）；未設定時 `/login` 如實退回開發模式

## 1.42 前端：部署精靈（DoD：畫面 1-A／1-B／1-C 五步驟；步驟 3 含方案、每副本資源滑桿、副本數、自動擴縮、自動搬移、費用預覽；步驟 4 含 docker run 參數與貼上指令解析）
- ✅ 五步驟：`app/deploy/DeployWizard.tsx`（1 映像 → 2 設定 → 3 資源與擴縮 → 4 進階 → 5 確認），步驟列可點擊跳轉
- ✅ 步驟 1：digest／OS 架構／大小／連接埠／卷／健康檢查／執行身分／派送結果，含「專屬節點」提示文字（畫面 1-A）
- ✅ 步驟 3：方案選擇、每副本 CPU／記憶體／暫存（以數字輸入代替滑桿）、副本數 +/-、自動擴縮（最少／最多／指標／目標）、自動搬移開關、CostPreview 費用預覽（畫面 1-B）→ **已修正**（WORKPKG-MV 2026-12-16 回填）：每副本 CPU／記憶體／暫存改滑桿＋數字輸入雙控制（DoD 原文「每副本資源滑桿」）；自動擴縮最少／最多／目標／指標改控制式輸入並反映到步驟 5 確認頁與 CostPreview 上限（原固定 `hourly*3`／6 副本）；建立成功後立即 `PATCH /v1/apps/{id}`（AppUpdate 收 autoscaling／rebalance，任務 1.53）——先前 POST /v1/apps 不收擴縮欄位，步驟 3 設定會被丟棄
- ⚠️ 部分：步驟 4 docker run 參數表與貼上指令欄位存在，「解析」按鈕未實作功能 → **已修正**（WORKPKG-IL 2026-12-16 回填）：解析按鈕實際已接通（`handleParse()` → `parseDockerRun()`，`lib/docker-run.ts`，7 組指令實測通過）；IL 進一步修正 `handleDeploy()`：解析成功時以 `parsed.image` 為部署映像來源（原本只用步驟 1 的 `initialImage`，解析結果未反映到部署）
- ✅ 步驟 5：摘要、網址、費用、餘額可用天數、同意政策勾選（畫面 1-C）
- ❌ 未做：畫面 1-D docker-compose 部署（不在本任務四畫面範圍）→ **其後已做**（WORKPKG-DW 2026-12-16 回填；任務 1.63）：`app/compose/page.tsx` 存在，上傳／貼上 compose＋.env（`lib/dotenv.ts` 解析 `${VAR}`／`${VAR:-預設}`）→ 轉換並檢查；專案壓縮檔路徑待 1.56 compose-normalizer 接入

## 1.43 前端：我的應用（DoD：畫面 2／2-A；列表、狀態徽章（§4.4）、各可用區副本分佈、CPU 曲線、事件、日誌、終端、attach、重啟、執行 job、刪除）
- ✅ 列表 `/apps`：名稱、狀態徽章、副本、可用區分佈、方案、費用、網址
- ✅ 狀態徽章：8 種狀態完整實作於 `StatusBadge.tsx`（§4.4 定義）
- ✅ 詳情 `/apps/[id]`：分頁導覽（概覽／擴縮與資源／日誌終端 attach／設定事件）、可用區副本分佈
- ✅ 日誌／終端／attach／事件（WORKPKG-DW 2026-12-16 回填；後續工作包已做）：`app/apps/[id]/page.tsx` 已接 WS `/v1/apps/{id}/logs`、`/v1/apps/{id}/terminal`（backend `streams.py`；骨架為 mock 串流／echo）與 SSE `GET /v1/events/stream`（`lib/sse.ts` fetch 串流，因 EventSource 無法帶 Authorization header）
- ❌ 未做：CPU 曲線、重啟、執行 job、刪除（後端無端點，UI 顯示「尚未支援」說明）→ **部分修正**（WORKPKG-IL 2026-12-16 回填）：刪除已接 `DELETE /v1/apps/{id}`（WORKPKG-AF）；日誌新增 REST 快照 `GET /v1/apps/{id}/logs`（「抓取日誌快照」按鈕）；attach 新增 `POST /v1/apps/{id}/attach`（「attach（REST）」按鈕，k8s exec 未接線時後端回 501，前端如實顯示 detail）；CPU 曲線以當月用量聚合（`GET /v1/usage/summary?app_id=`）呈現，即時曲線後端無 metrics 端點；重啟／執行 job 後端確認無端點，維持「尚未支援」說明 UI

## 1.43a 前端：擴縮與資源分頁（DoD：畫面 2-B；手動改副本數與每副本 CPU／記憶體、自動擴縮設定、自動搬移開關；送出前顯示費用變化與配額檢查結果）
- ✅ `/apps/[id]` 含「擴縮與資源」區塊：手動副本數與每副本 CPU 輸入、自動擴縮設定、自動搬移開關、CostPreview
- ❌ 未做：送出前費用變化（變更前→變更後）與配額檢查結果 → **已修正**（WORKPKG-IL 2026-12-16 回填）：「預覽變更」走 `POST /v1/apps/{id}:preview`（費用 delta＋配額檢查顯示），「套用變更」走 PATCH；自動擴縮（HPA 開關／最少／最多副本）與自動搬移開關已可編輯並經 `PATCH /v1/apps/{id}` 送出（後端 AppUpdate 已接受 autoscaling／rebalance，任務 1.53）

## 1.43b 前端：帳單與用量（DoD：畫面 4；餘額、本月已用、預估月底、每日費用圖、依應用費用表、交易紀錄、低餘額提醒設定、CSV 匯出）
- ✅ `/billing` 全部版面元素：4 張 KPI 卡、每日費用長條圖（30 天 mock）、依應用費用表、交易紀錄、低餘額提醒設定
- ⚠️ 部分：「匯出 CSV」按鈕存在但未實作下載功能

## 1.43c 前端：營運節點與容器分配總覽（DoD：畫面 3；三個可用區欄位、節點卡片（要求與實際用量並列、容器方塊）、KPI、ASG 表、重新平衡面板、事件時間軸；畫面數字與 kubectl 查詢一致）
- ✅ `/admin`（AdminShell）：4 張 KPI、控制節點卡、3 個可用區欄位各含節點卡片（要求／實際用量並列、容器數、封鎖／排空按鈕）、ASG 表、事件時間軸
- 🔶 部分（WORKPKG-DW 2026-12-16 回填）：重新平衡面板已接 `POST /v1/admin/rebalance`（advisory 方案＋稽核日誌，`app/admin/page.tsx`）；「數字與 kubectl 一致」仍不適用（資料來自後端 API，未直連叢集查詢）
- 🔶 部分（WORKPKG-OF 2026-12-16 補缺口，對照後端 WORKPKG-MF）：重新平衡面板補 `moves`／`moved_nodes` 顯示（`ApiRebalanceMove` 新型別；逐節點利用率、已封鎖／已排空、status、error，failed 標紅）；execute 成功後靜默刷新節點清單；execute 選項與來源註解更新為「實際 cordon→drain」（原「記錄執行意圖／由 descheduler 執行」已過時）。`npx tsc --noEmit` 與 `npm run build` 均 exit 0。未修缺口（屬後端）：數字與 kubectl 一致（cluster→DB 同步無寫入者）、容器方塊依租戶著色（無 per-node pods 端點，僅 pod_count）、控制節點區固定示意（無端點）、ASG 表靜態（無 list 端點，僅單組 GET／PATCH）
- 🔶 部分（WORKPKG-UA10 2026-12-17 收尾）：前端側缺口已收斂——①節點卡新增「要求用量」列：如實顯示「—＋後端缺口註記」（NodeOut 無 requests 欄位，不做假數據）；②節點卡新增「容器方塊」格線（依 pod_count 渲染、中性色、>30 溢出＋N、hover 說明缺口 UA10-B2）；③API 可連線但 nodes 表空 list 時顯示誠實空狀態 banner＋KPI 0（不再落入 mock 示意數字混排）；④ASG 表 API 模式改為查詢結果驅動（查詢／PATCH 成功後 upsert 列；node_ids 與節點清單交叉對照顯示名稱＋可用區 tooltip；空表提示無 list 端點），重新平衡 ASG 輸入加已查詢名稱 datalist；⑤控制節點區明確標註「靜態示意·無後端端點」＋不得作為營運決策依據。`lib/api.ts` 註記修正（ApiNode 無 requests／pods 欄位、fetchAdminNodes production 實測回空、fetchAsg 無 list 端點）。`npx tsc --noEmit` 與 `npm run build` 均 exit 0（10 routes，/admin 9.23 kB）；本機 smoke（暫態後端掛真實 admin router＋seed 4 節點/1 ASG，production build `next start`）實測：空狀態 banner、節點卡數字／容器方塊 17 格（6+2+4+5）、要求列、ASG 查詢列（含節點名稱交叉對照）與 datalist 全部正確渲染。殘餘缺口全屬後端（UA10-B1～B5，規格見 `docs/WORKPKG-UA10.md`）：cluster→DB 同步寫入者、requests 欄位、per-node pods、控制節點狀態、ASG list；「數字與 kubectl 一致」前端側無法閉合。註：`next dev`＋WORKPKG-RO nonce CSP 不相容（dev HMR 用 eval 被擋），本機驗證須用 production build（`next start`）
- ✅ 分頁真路由化（WORKPKG-UA10 第二期，2026-12-17，擴大範圍指示）：AdminShell 五個死連結拆成真路由＋`usePathname` 高亮——營運 `/admin`（KPI、控制節點區、重新平衡面板、事件時間軸 SSE＋audit-logs、邀請表單）、節點總覽 `/admin/nodes`（AZ 欄＋節點卡含容器方塊／要求列／cordon／uncordon／drain、ASG 查詢表）、租戶 `/admin/tenants`（清單缺口如實顯示 UA10-B6＋依 username 查詢 GET /v1/tenants/{username}）、濫用處理 `/admin/abuse`（GET /v1/admin/abuse-reports＋:resolve 結案／駁回）、稽核 `/admin/audit`（GET /v1/admin/audit-logs）。**MOCK_NODES／MOCK_EVENTS／MOCK_ASGS 與全部 mock fallback 分支移除**，各頁只有 loading／error（如實錯誤＋重試）／empty（如實尚無資料）／data 四態（共用 `components/AdminStates.tsx`）。`lib/api.ts` 新增 ApiAdminTenant／fetchTenantList（405 已知缺口）／fetchTenantByUsername／ApiAdminAbuseReport／fetchAdminAbuseReports／resolveAdminAbuseReport；全部經 request() 帶 Authorization。`npx tsc --noEmit`＋`npm run build` exit 0（12 routes）；本機 smoke 五頁全渲染正確（含 cordon、結案兩條寫入路徑）；**已建映像 `hwyuan-portal-frontend:ua10-20261217`（digest sha256:2e9bbe…）push ECR＋`kubectl set image` rollout（frontend 非 Argo 管理）＋經 traefik 真路徑復驗：六頁全 200、真 token（租戶池 SRP、operators 群組）`/v1/admin/nodes` 200、`/v1/admin/audit-logs` 200 真實資料、無 token 401**。詳見 `docs/WORKPKG-UA10.md` 第二期。ALB 前門瀏覽器 E2E（Cognito＋MFA）仍需用戶/TA 實測。

## 總結
- 已做（骨架完整）：1.41 版面與商店、1.42 部署精靈五步驟、1.43 列表與徽章、1.43b 帳單版面、1.43c 營運版面
- 部分：1.41 映像詳情、1.42 docker run 解析、1.43a 費用變化顯示、1.43b CSV 匯出
- 未做（明確列出）：Cognito 登入、CPU 曲線／重啟／執行 job／刪除、1.43a 送出前費用變化
- **WORKPKG-DW（2026-12-16）回填**：原「未做」清單中的日誌／終端／attach（WS）、事件（SSE `lib/sse.ts`）、重新平衡面板（`POST /v1/admin/rebalance`）、1-D compose（`app/compose/page.tsx`）已由後續工作包完成，已分別於 1.42／1.43／1.43c 各節標注。本檔其餘內容仍為骨架期時點記錄。
- **WORKPKG-IL（2026-12-16）回填**：1.42 解析結果反映到部署（`parsed.image` 優先）；1.43 日誌 REST 快照、attach REST（501 如實顯示）、刪除確認已接；1.43a HPA／rebalance 可編輯送出（PATCH autoscaling／rebalance，任務 1.53）；WS 認證文案更新為 HD 修正後狀態（header／`?token=*** 並行支援）；繁簡用字清理（`lib/api.ts`、`lib/docker-run.ts`、`app/apps/[id]/page.tsx`）。`npx tsc --noEmit` 與 `npm run build` 均 exit 0。詳見 `docs/WORKPKG-IL.md`。
- **WORKPKG-MV（2026-12-16）回填**：1.41 商店頁「詳情」改映像詳情 modal（DoD「映像詳情」子項收斂）；`Dockerfile`／`.env.example` 补 `NEXT_PUBLIC_COGNITO_*` build-time 烘入（Cognito 端到端仍待 infra 端租戶池 client 設定）。1.42 步驟 3 每副本資源滑桿、自動擴縮參數控制式並反映到確認頁／費用預覽、建立成功後 PATCH 套用自動擴縮／自動搬移（先前設定被丟棄）。1.43／1.43c 本包無碼改——前端側已閉合：重啟／執行 job／即時 CPU 曲線／真實 exec 無後端端點，UI 如實顯示「尚未支援」；1.43c 數字來自 `GET /v1/admin/nodes`（NodeOut 真實加總），repo 查無 cluster→DB 同步寫入者，「數字與 kubectl 一致」屬後端缺口。`lib/api.ts` `AppAutoscalingIn` 补 `target_utilization`（對應後端工作包 ML 欄位）。`npx tsc --noEmit` 與 `npm run build` 均 exit 0（11 routes）。詳見 `docs/WORKPKG-MV.md`。
- **WORKPKG-UA10（2026-12-17）回填**：1.43c 前端側收尾——節點卡「要求用量」列（如實「—」＋缺口註記）、容器方塊格線（pod_count 驅動、中性色）、API 空 nodes 誠實空狀態（不再混排 mock 示意 KPI）、ASG 表改查詢結果驅動（node_ids 交叉對照節點名稱＋可用區 tooltip、datalist）、控制節點區標註「靜態示意·無後端端點」。`npx tsc --noEmit` 與 `npm run build` 均 exit 0；另以暫態後端＋seed 資料做 production build 執行期 smoke，四項前端改動全部實測渲染正確。殘餘缺口屬後端 UA10-B1～B5（cluster→DB 同步、requests 欄位、per-node pods、控制節點狀態、ASG list），端點規格見 `docs/WORKPKG-UA10.md`。1.43c 維持「部分」（DoD「數字與 kubectl 一致」需後端同步閉合）。
