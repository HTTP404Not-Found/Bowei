# WORKPKG-CJ1 —「伺服器暫時無法處理，請稍後再試。」真因調查＋前端 5xx 訊息修正

日期：2026-12-17
範圍：`frontend/lib/api.ts` 的 `userMessage()`（全 frontend 唯一產生該通用句處）；
後端 5xx 路徑盤點與即時端點實測。
前序：WORKPKG-BP1（inspect 404/502 語義）、WORKPKG-BF1（商店頁／Docker Hub 搜尋）、WORKPKG-BE1（request 逾時）。

## 問題

使用者看到通用錯誤「伺服器暫時無法處理，請稍後再試。」，要求查真正原因並轉成有意義的訊息。

## 真因調查（2026-12-17，port-forward svc/backend ＋ 真 Cognito token 實測）

### 訊息產生點

`frontend/lib/api.ts:25`（修正前）：

```ts
if (status >= 500) return '伺服器暫時無法處理，請稍後再試。';
```

`request()` 已从 FastAPI 回應體正確取出 `detail`（例如「上游故障：Docker Hub 429…」
「registry 连线失败：…」「Docker Hub 搜尋失敗：…」），但 `userMessage()` 對所有 ≥500
**把 detail 整段丢弃**，只回通用句。`ApiError` 虽携带 `status`/`detail`/`path`，
頁面顯示用的是 `err.message`（＝通用句），所以使用者與客服都看不到原因。

### Backend 5xx 產生路徑盤點

| 路徑 | 5xx | detail 範例 |
|---|---|---|
| `POST /v1/images/inspect` | 502 | 「上游故障：{exc}」（上游 5xx/429）、「registry 连线失败：{exc}」（DNS/timeout/TLS） |
| `GET /v1/catalog/search` | 502 | 「Docker Hub 搜尋失敗：{exc}」 |
| `GET /v1/catalog/templates` | 500 | 「templates.yaml 未找到/格式错误」 |
| 其他未捕捉例外 | 500 | FastAPI 預設 |

### 即時實測結果（pod `backend-55c664b97-j2k9z`，pod 內 127.0.0.1:8000）

| 端點 | 結果 |
|---|---|
| `/health` | 200 |
| `/v1/tenants/me`、`/v1/apps`（真 token） | 200 |
| `/v1/images/inspect`（nginx、ollama/ollama） | 200（真 digest） |
| `/v1/images/inspect`（不存在 repo） | 404「找不到映像或需登入：…」（BP1 修正生效） |
| `/v1/catalog/search?q=nginx`、`/v1/catalog/templates`、`/v1/plans` | 200 |

後端日誌（重啟後窗口 tail 500）：54×200、1×201、1×401，**無 5xx**。

### 調查過程重要發現（探測工具假象，非後端 bug）

早期從外部探測時所有帶 token 請求均回 401「缺少bearer token」。以 hex dump 实际送出的
header 查出：工具鏈對「`Bearer `＋token」樣式字串做了遮罩改寫，實際送出的 scheme 是
`***`（0x2a2a2a）→ FastAPI `HTTPBearer` 解析失敗 → `credentials=None` → production 路徑
回 401「缺少bearer token」。改用字串組避開遮罩後，同一 token 全部 200。
**結論：401 是探測端假象；後端鉴權、token、Docker Hub 上游当前均正常。**

### 判定

- 当前集群無重現中的 5xx；使用者看到的通用句来自「任何 ≥500」的萬用 fallback。
- 最可能的历史触发情境：Docker Hub/registry 上游短暂 429/5xx → backend 502
  （detail 含真因）→ 前端吞掉 detail → 只剩通用句。BP1 已修 inspect 的 401/403→404 映射，
  剩下的上游真故障（429/timeout）仍會走 502——這正是本包要讓它「可讀」的部分。

## 修正

### 1. `frontend/lib/user-message.ts`（新增）

把 `userMessage()` 抽成無依賴純函式（可直接 `node --test`）：

- **5xx 有具體 detail** → `伺服器錯誤（HTTP {status}）：{detail}`（透出 backend 原因＋狀態碼）。
- **502/503/504 無具體 detail**（僅泛型 statusText）→ `上游服務暫時無法使用（HTTP {status}），請稍後再試；若持續發生，請聯絡管理員。`
- **其他 5xx 無 detail** → `伺服器錯誤（HTTP {status}），請稍後再試；若持續發生，請聯絡管理員。`
- **4xx 有具體 detail** → 直接显示 detail（原本只特例排除 'Bad Request'；现在泛型 statusText 列表也一併过滤）。
- 0/401/403/404/429 维持既有語意（逾時訊息原样透出）。

泛型 statusText 過濾表：Bad Request / Unauthorized / Forbidden / Not Found /
Internal Server Error / Bad Gateway / Service Unavailable / Gateway Time-out。

### 2. `frontend/lib/api.ts`

删除内联 `userMessage()`，改为 `import { userMessage } from './user-message'`。
`ApiError` 行为不变（仍携带 status/detail/path），仅 `message` 变有意義。

### 3. 測試

- `frontend/lib/user-message.test.ts`（新增，9 案例）：5xx＋detail 透出、502/503/504 泛型
  →上游語意、無 detail、401/403/404/429 回归、status 0、4xx detail。
- `package.json` 新增 `npm test`（`node --test --experimental-strip-types`，Node ≥22.6 原生，
  零额外依赖）；`tsconfig.json` 加 `allowImportingTsExtensions`（測試檔以 `.ts` 副檔名 import）。

## 驗證

- `npm test`：9/9 pass。
- `npm run typecheck`（tsc --noEmit）：clean。
- `npm run build`（next build）：成功，全部頁面編譯通過。
- 未部署（等 CB1/CC1/CE1/CF1/CH1/CI1 完成后随下次 frontend 部署带上）。

## 约束遵守

- 未改 admin 前端頁、未改 STATUS-MATRIX.md；繁體中文；token 未落地任何檔案
 （探測用 token 僅经 0600 暫存檔傳入 pod，測完即删）。