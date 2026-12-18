# WORKPKG-QE4｜/apps 頁加「堆疊服務」區（GET /v1/stacks）

日期：2026-12-18（Asia/Taipei）
環境：KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml；frontend deployment `hwyuan-portal/frontend`

## 一、背景（起點）

- 使用者：「然後我想放 https://console.hwyuan.uk/apps ??」——要把 compose 堆疊（my-stack，web/cache/db 三服務）放到「我的應用」頁。
- QE2 確認：/apps 頁只吃 `GET /v1/apps`（apps 表），全頁無 stacks。
- 後端 shape（backend/app/routers/stacks.py＋schemas.py StackOut）：`GET /v1/stacks` 回 `StackOut[]`，已滤 `deleted_at IS NULL`；欄位 `id/tenant_id/name/definition/status/created_at/updated_at`，**`definition = {services:[...], volumes:[...]}` 內含服務名單**（建立時經 StackServiceIn 正規化：name/image/replicas/cpu_millicores/memory_mb/…）→ 不必再打 `GET /v1/stacks/{id}` 拿 detail。
- 前端 `lib/api.ts` 已有 `fetchStacks()`／`ApiStack`（compose 頁用過），直接复用，不動 api.ts。

## 二、做了什麼（只改前端）

### 新增 `frontend/lib/stacks.ts`
- `stackServices(definition)`：從 definition 防御性抽服務清單（name/image/replicas/cpu_millicores/memory_mb）；definition 缺失、services 非陣列、元素非物件或無 name → `[]`；缺欄位回落 schema 預設（QD1：100m／256MiB／1 副本）。
- `STACK_STATUS_LABEL`／`stackStatusTone()`：堆疊狀態（running/pending/deploying/error/active 旧預設）→ 中文標籤＋狀態燈 tone。

### 新增 `frontend/lib/stacks.test.ts`
- 4 條測試：正常抽取＋缺欄位預設、怪 shape 回空陣列、非法數值回落、狀態標籤/tone。

### 改 `frontend/app/apps/page.tsx`
- useEffect 內**平行** fetch `fetchStacks()`（加值資訊：失敗只設 `stacksError`、只影響「堆疊服務」區，不影響應用表；未登入时與 apps 同路径不出請求）。
- 應用表下方加 `<Section title="堆疊服務">`，表頭與 apps 表同構：堆疊／服務｜狀態｜網址｜副本｜每個副本｜本月費用。
- **堆疊列**：名稱（纯文字，非 Link）＋「展開服務／收合服務」按鈕＋sub 行「N 個服務 · 最後更新 …」；狀態燈（stack status）。
- **服務子列**（預設展開，可收合）：名稱＋映像 sub 行、狀態（跟隨堆疊部署狀態）、網址＝—、副本數、vCPU·MiB、本月費用＝———似 app 列但**不 link `/apps/{id}`**（堆疊不在 apps 表，連了會 404）。
- 區 actions「到 Compose 管理堆疊」＋空态引導链接 → `/compose`；`stacksError` 用 `Notice tone="err"`；載入中顯示「堆疊載入中…」。

### 改 `frontend/app/globals.css`
- `.table tr.table__subrow td`（子列浅底）、`.table td.table__indent`（縮排 1.75rem）。

## 三、驗證（真測）

| # | 項目 | 結果 |
|---|---|---|
| 1 | `npx tsc --noEmit` | 0 errors |
| 2 | `npm test` | **32 passed／0 failed**（原 28＋新 4） |
| 3 | build 前 `pgrep` 確認無他人 build-frontend | 無（QE3 在建 backend，不同 component） |
| 4 | pre-check：線上舊 chunk 無「堆疊服務」 | `page-2d3d9d7eec7d7d43.js`：「我的應用」×1、「堆疊服務」×0 |
| 5 | `scripts/build-frontend.sh qe4-20261218` → ECR | **成功**，manifest list `sha256:829086573bf16a23f85fbe4769b62c2034244a362e63541945685004829ea9f1` |
| 6 | `kubectl set image`＋rollout | **successfully rolled out**，pod `frontend-77d9f8dfd4-cjcxq` 1/1 Running |
| 7 | 線上新 chunk grep「堆疊服務」 | `page-6f3f6980ba16bbf4.js`：「堆疊服務」×1、「到 Compose 管理堆疊」×1；共享 chunk `621-*.js` 含 `/v1/stacks` ×1 |
| 8 | Cognito build-arg（BZ7 r1 事故檢查） | chunk `690-*.js` 含正確 client-id `43imsqu…gnu1`、無遮罩佔位符；`/login` 無「尚未設定 Cognito」fallback（×0） |
| 9 | `/`、`/apps`、`/login` HTTP 狀態 | 200／200／200 |

## 四、備註／後續

- **服务级状态跟随堆疊部署状态**：StackOut 无 per-service live status；deployment 历史（`GET /v1/stacks/{id}/deployments`）的 per-service 结果是部署时点快照（applied/failed），非即时健康，故服务列沿用堆叠状态，hint 已说明。
- **compose 頁 `STACK_STATUS` 缺 `running` 標籤**（BZ7 状态机后 running 堆疊在 /compose 显示 raw "running"）——超出 QE4 范围，建议后续包复用 `lib/stacks.ts` 的 `STACK_STATUS_LABEL`。
- lab/*.txt token 已过期（`GET /v1/stacks`、`/v1/apps` 皆回 401 未授權），live API shape 未实打；以 backend 代码（StackOut＋definition.services）为准。
- 此 deployment 无 ownerReferences（非 ArgoCD 管理），沿 BQ1／BZ7 做法直接 `kubectl set image`。