# WORKPKG-BK5：7 條 dead API 函式接回 UI

日期：2026-12-17（台北）
範圍：`hwyuan-portal/frontend`（BJ1 §5 ❌B 點名之 7 條「lib/api.ts 有函式、但沒有頁面使用」之 wrapper）
約束遵守：未改 STATUS-MATRIX.md；全程繁體中文。

## 一、逐條接線

| # | 函式（lib/api.ts） | 端點 | 接到頁面 | UI 行為 |
|---|---|---|---|---|
| 1 | `fetchHighRiskImages()` | GET /v1/abuse/high-risk-images | `/deploy` 精靈步驟 1 | 挂载時 best-effort 抓取 deny list；既有三態提示（檢制中／命中／未命中）之外，新增 `<details>`「高風險映像 deny list（N 條規則，部署時命中將被拒絕 HTTP 403）」逐條顯示 `pattern：reason` |
| 2 | `fetchCatalogTemplate(id)` | GET /v1/catalog/templates/{id} | `/`（商店）詳情 modal | modal 開啟時改抓權威單筆（404／失敗 fallback 回列表快取 `rawById`）；來源註記動態顯示「權威單筆／列表快取／載入中」 |
| 3 | `checkSubdomain(label)` | GET /v1/subdomains/check/{label} | `/deploy` 精靈步驟 2（命名欄） | 以 `${appName}-${tenantUsername}` 防抖 500ms 檢查；未登入只顯示提示不發請求；四態：未填／檢查中／✓ 可用／⚠ 不可用（含 reason）；網址格式列同步改用 `‹帳號›` 佔位 |
| 4 | `checkAbuseAlerts(payload)` | POST /v1/abuse/alerts/check | `/admin/abuse` | 標頭下新增 `<details>`「告警門檻檢制（egress／cpu）」：指標下拉＋數值＋cpu 時長欄；結果區顯示 alerted（⚠ 已觸發告警門檻：alert_type／threshold／value）或未達門檻；錯誤如實顯示 401／404／422 |
| 5 | `checkQuota(kind,size)` | POST /v1/quotas/check | `/deploy` 精靈步驟 1＋步骤 3 | 步驟 1「大小」欄：映像解析後以 MB 送 `kind='image'` 檢查（401/404 顯示提示）；步驟 3 暫存空間：防抖 400ms 以 GiB 送 `kind='volume'`（需已登入取 tenantUsername）；兩處均三態 ✓／⚠ 超出配額／錯誤 |
| 6 | `convertCompose(compose)` | POST /v1/stacks:convert | `/compose` | 新增「基本轉換」按鈕（與 BI1 的 convert-advanced 並存、不动 `handleConvert`/`handleCreate`/`hasBlocked`）；結果區以表格顯示 services（name/image/replicas/cpu_millicores/memory_mb）＋volumes |
| 7 | `validateCompose(compose)` | POST /v1/stacks:validate | `/compose` | 新增「僅驗證」按鈕；結果區顯示 `ok` 判定＋blocked 清單（service.field：detail）＋可映射／提醒欄位 `<details>`；錯誤以 `（status）message` 顯示 |

設計原則：所有 BK5 新增呼叫皆 best-effort（沿用 DeployWizard 既有「失敗不擋流程」模式）；每處改动加 `// WORKPKG-BK5：` 註解供後續死碼審計辨識。

## 二、改了哪些檔（4 檔，全部 frontend）

- `app/deploy/DeployWizard.tsx`：imports（＋fetchHighRiskImages/checkSubdomain/checkQuota＋型別 ApiHighRiskImage/SubdomainCheckOut/QuotaCheckResult）、10 個新 state、`fetchMyTenant()` 補 `setTenantUsername`、4 個新 useEffect（deny list 挂载抓取／子網域防抖 500ms／image 配額／volume 配額防抖 400ms）、步驟 1 大小欄＋deny list details、步驟 2 子網域檢查、步驟 3 volume 配額、錯字修正（will be→將被）。
- `app/compose/page.tsx`：imports（＋convertCompose/validateCompose＋型別 ComposeValidateOut/StackConvertOut）、3 個新 state（validation/plainConvert/validateError）、`handleValidate()`＋`handlePlainConvert()`、按鈕區「僅驗證」「基本轉換」、驗證／基本轉換結果顯示區。
- `app/page.tsx`（商店）：imports（＋fetchCatalogTemplate）、`authoritative`/`authLoading` state、modal 開啟時單筆抓取 effect（含 fallback）、`rawDetail` 改優先權威資料、modal 來源註記。
- `app/admin/abuse/page.tsx`：imports（＋checkAbuseAlerts/ApiAlertCheck/ApiError）、6 個新 state、`runAlertCheck()`、告警門檻檢制 `<details>` 面板（含 alert-error/alert-result）。

未改：`lib/api.ts`（函式本身不动）、`app/report/page.tsx`（高風險映像改落 /deploy，report 页无需动）、STATUS-MATRIX.md。

## 三、驗證結果（全數通過）

1. **tsc**：`npx tsc --noEmit` → exit 0（静止後重跑確認，含其他包 15:40–15:46 改動在內）。
2. **build**：本機 `next build` ✓；Docker buildx `--platform linux/amd64`（QEMU，約 13 分钟）✓ Compiled successfully＋Generating static pages (2/2)。
3. **映像**：ECR `hwyuan-portal-frontend:bk5-20261217`，digest `sha256:f9390b1e13cfdf21e12af4bc0e37737c5b601ed38b01fede6dcea016ec7b6015`，push 成功。
4. **rollout**：`set image deploy/frontend …@sha256:f939…` → `rollout status` successfully → 新 pod `frontend-699c487578-lj8xn` 1/1 Running；deploy image 指針確認為该 digest。
5. **真 token 端點驗證**（SRP 取新 IdToken，`lab/cognito-test/bi1_get_token.py`；api.hwyuan.uk 本機不可達，改 `kubectl port-forward svc/backend 18000:8000`）：
   - GET /v1/abuse/high-risk-images → 200（deny list 陣列，含 pattern/reason/severity）✓
   - GET /v1/catalog/templates/nginx → 200 ✓
   - GET /v1/subdomains/check/testapp-tenantuser → 200 `{available:true}` ✓
   - POST /v1/quotas/check image 100MB → 200 `{ok:true,limit:512,unit:MB}`；volume 2GiB → 200 `{ok:true,limit:5,unit:GiB}` ✓
   - POST /v1/abuse/alerts/check egress 99 → 200 `{alerted:false,threshold:100.0}`；cpu 缺 duration → 422 ✓
   - POST /v1/stacks:convert → 200（services/volumes 結構與 UI 表格欄位一致）✓
   - POST /v1/stacks:validate → 200 `{ok:true,services:[],blocked:[]}` ✓
6. **頁面煙霧**（port-forward svc/frontend 18080）：`/`、`/deploy`、`/compose`、`/admin/abuse`、`/report`、`/builds` 全 HTTP 200；`/compose` SSR HTML 含「僅驗證」「基本轉換」「stacks:validate」；`/admin/abuse` SSR 含「告警門檻檢制」；JS chunk 抽查：deploy chunk 含「高風險映像 deny list」「子網域」「配額」，compose chunk 含 stacks:convert／stacks:validate／僅驗證／基本轉換，商店 chunk 含 catalog/templates/。

## 四、注意事項／遗留

- **token 檔格式**：`lab/tenant-token.txt`／`admin-token.txt` 第 0 行才是完整 JWT（其後另有一行 113 字元非 JWT 內容＋換行），直接 `$(cat …)` 會把換行帶進 Authorization header → h11「Invalid HTTP request received」400。取 token 時請用 `head -1` 或 json 檔（`bi1_token.json`）。
- `bi1_get_token.py` 的 boto3 繼承父環境 region，需 `AWS_DEFAULT_REGION=us-west-2` 才會 SRP 成功（否則 ResourceNotFoundException）。
- 并行包碰撞處理：lib/api.ts 與 compose/page.tsx 於 15:37–15:46 被其他包（BI1/BK3 等）修改，本包每處 edit 前重讀最新檔；buildx 快照前以 `find -newermt` 確認原始碼静止（15:50:37 QUIET）。
- `ecr-secret-refresh-*` 3 個 Error pod 為他人遗留，未動。
- 端點契約备查：`/v1/stacks:convert`、`/v1/stacks:validate`、`/v1/quotas/check`、`/v1/abuse/alerts/check` 均需 Bearer（401 未登入／404 租戶尚未建立）；high-risk-images、subdomains/check、catalog/templates 為公開端點。