# WORKPKG-BK3｜Builds UI＋Stacks diff/update UI（前端接線 6 條 API）

日期：2026-12-17（Asia/Taipei）
範圍：`hwyuan-portal/frontend`（新頁 `/builds`、`/compose` 堆疊編輯、`lib/api.ts`、導航）
後端：`backend/app/routers/builds.py`（任務 2.7）、`backend/app/routers/stacks.py` 之 `:diff`／`:update`（任務 1.63 延伸）——皆已存在，本包只補前端。

## 一、做了什麼

後端 6 條 API 早已實作但前端完全沒接（BJ1 盤點）。本包：

1. **`lib/api.ts` 新增 6 條 client 函式＋型別**（照既有 `request<T>()` 模式：15s AbortController 逾時、`ApiError(status, detail, path)`、Bearer token；冒号動作路徑直接拼接，同 BK2 `:verify` 前例）：

   | 函式 | 端點 | 備註 |
   |---|---|---|
   | `fetchBuilds()` | GET /v1/builds | 當前租戶列表 |
   | `fetchBuild(jobId)` | GET /v1/builds/{job_id} | 404＝不存在或跨租戶 |
   | `createBuild(payload)` | POST /v1/builds | 400＝repo_url 格式不符；同步派工 |
   | `cancelBuild(jobId)` | POST /v1/builds/{job_id}:cancel | 僅 queued 可取消，其餘 409 |
   | `diffStack(id,payload)` | POST /v1/stacks/{id}:diff | 預覽不落庫 |
   | `updateStack(id,payload)` | PATCH /v1/stacks/{id}:update | 回 StackOut |

   型別：`ApiBuild`（BuildOut 13 欄）、`BuildCreatePayload`（BuildCreate 5 欄）、`StackUpdatePayload`（欄型逐欄對照 `StackServiceIn`／`StackVolumeIn`，避免非預期 changed）、`StackDiffOut`（added／removed／changed{name,before,after}／volume_added／volume_removed）。

2. **新頁 `/builds`（映像建置，`app/builds/page.tsx`，338 行）**：
   - 列表（id 縮短／repo_url／ref／image_name／status／digest／建立時間）；四態 loading／未登入／empty／error＋重試，無 mock。
   - 建立表單：repo_url 必填（僅公開 GitHub HTTPS）、repo_ref 預設 main、context 預設 `.`、dockerfile 可空、image_name 預設 `app`。
   - 詳情展開（含 error_message 如實顯示）；取消按鈕僅對 queued 顯示（後端 409 detail 仍如實呈現）。
   - 進行中任務（queued／building／pushing）每 5 秒自動刷新。
   - 頁頭誠實標註：POST 為同步派工、可能超過前端 15 秒逾時（逾時≠失敗，重新整理即見結果）；未接 runner 時 job 維持 queued。

3. **`/compose`「5. 我的堆疊」加 diff／update**：
   - 每列「編輯定義（diff／update）」按鈕 → 編輯面板（`definition` 的 services／volumes 轉成可編輯 JSON，`openStackEditor()`）。
   - 「預覽變更」→ POST `:diff`，渲染 added／removed／changed（before→after）／volume_added／volume_removed。
   - 「套用更新」→ PATCH `:update`，顯示結果並重抓堆疊清單；「關閉」返回列表。
   - JSON 格式錯誤前端先擋；services 空陣列（後端 min_length=1 會 422）前端先擋。
   - 尾註補兩端點來源＋「映像建置」`/builds` 連結。

4. **導航**：`AppShell` NAV 加「映像建置」→ `/builds`（「自訂網域」之後；patch 前重讀最新檔，BK1／BK2 條目不动）。

## 二、改了哪些檔

| 檔 | 動作 |
|---|---|
| `frontend/lib/api.ts` | ＋Stacks 進階段（2 函式＋2 型別）、＋Builds 段（4 函式＋2 型別） |
| `frontend/app/builds/page.tsx` | 新增（租戶頁，AppShell） |
| `frontend/app/compose/page.tsx` | imports／state／4 個 handler／編輯器 UI／尾註 |
| `frontend/components/AppShell.tsx` | NAV ＋1 條（映像建置）；既有條目不动 |
| `docs/WORKPKG-BK3.md` | 本文件 |

未改：STATUS-MATRIX.md（照指示）、STATUS.md（對照 BK2 前例未動）、後端任何檔、`AdminShell.tsx`（本包無管理頁需求）。

## 三、驗證

### 3.1 型別檢查＋建置
- `npm run typecheck`（tsc --noEmit）→ **通過（exit 0）**（含 sibling 包改動後之最終複驗）。
- `npm run build` → **通過**，輸出含 `/builds` 路由。
- 繁簡用字：BK3 新增內容grep 過一遍，殘留簡體字（不变更／当前）已改繁體（純註解，不影響 production bundle）。

### 3.2 真 token API 驗証（2026-12-17 15:39–15:52，kubectl port-forward svc/backend）
token 來源：`lab/cognito-test/bi1_get_token.py`（SRP，test@example.com，租戶 t-test）；token 值不落地（0600、未輸出）。

| # | 呼叫 | 結果 |
|---|---|---|
| 1 | GET /v1/builds | **200**（初始 `[]`；驗收時 6 筆） |
| 2 | POST /v1/builds `{repo_url:"not-a-github-url"}` | **400**「僅支援公共 GitHub HTTPS URL…」 |
| 3 | POST /v1/builds（octocat/Hello-World，無 Dockerfile） | **201**、job failed、error 如實「failed to read dockerfile」 |
| 4 | POST /v1/builds（docker-library/hello-world，`context:"amd64"`，image_name app） | **201**、2.76s、status **succeeded**、digest `sha256:c0c6ed36ae4a…` |
| 5 | GET /v1/builds/{job_id}（#4） | **200** 完整 BuildOut（started／finished／digest 齊） |
| 6 | GET /v1/builds/nonexistent | **404**「建置任務不存在」 |
| 7 | POST /v1/builds/{id}:cancel（failed／succeeded job） | **409**「狀態 … 的 job 不可取消（僅 queued 可取消）」 |
| 8 | ECR 雙向核對 #4 digest | `aws ecr describe-images --repository-name tenants/t-test/app --image-ids imageTag=<job_id>` → digest **一致**（tag＝job_id，32-hex） |
| 9 | POST /v1/stacks（建 bk3-demo：nginx:alpine） | **201**（驗證用前置） |
| 10 | POST /v1/stacks/{id}:diff（新增 api service＋改 web image＋加 volume） | **200** `{added:["api"], changed:[web nginx:alpine→1.27], volume_added:["data"], …}` |
| 11 | PATCH /v1/stacks/{id}:update（同 body） | **200** StackOut，definition 已更新（persistent volume、retained_volumes:[]） |
| 12 | POST :diff 再打（冪等檢查） | **200** 全空差異（added/removed/changed/volume_* 皆 `[]`） |
| 13 | POST :diff／PATCH :update（stack_id=nonexistent） | **404**「堆疊不存在」（both） |

6 條端點全數接通、狀態碼與契約一致；含一次**真 BuildKit end-to-end 成功**（clone→buildctl→push ECR→digest 回傳→ECR API 雙向一致）。

### 3.3 映像→rollout→線上驗証（2026-12-17 15:52–15:56）
- Docker buildx（linux/amd64，QEMU，約 10 分鐘；三值 Cognito build-arg 與執行中映像一致）→ ECR tag **`bk3-20261217`**，digest `sha256:7ba0cfab7554cccd53ab5c441d4ca05be6d324b0e80dc3f2e26837a092e27145`，`BUILD_EXIT=0`。
- `kubectl set image deploy/frontend frontend=…@sha256:7ba0cfab…` → `rollout status` → **deployment "frontend" successfully rolled out**。
- 線上 HTTP 驗證（curl）：
  - `https://console.hwyuan.uk/builds` → **200**，HTML 含導航「映像建置」。
  - `https://console.hwyuan.uk/compose` → **200**。
  - `https://console.hwyuan.uk/` → **200**。
  - 編輯器面板字串（預覽變更／套用更新）未出現在初始 HTML 属預期：堆疊清單為 client-side 抓取，無堆疊時不渲染編輯器。
- 註：3.1 的註解簡繁修正发生在映像 build **之後**，為純註解改動，production bundle 不受影響（build 時註解已 strip）。

## 四、遗留／注意

- **舊 backend pod 之 find_pod 失敗（已隨 pod 輪換消失，根因未明確）**：驗證過程中 backend deployment 被輪換（`backend-776f7d6875` → `backend-5c4cbd9b66`，疑為其他工作包部署）。舊 pod 內 app 之 `find_pod()` 一致回「查詢 buildkitd pod 失敗：index 0, length 0」（kubectl 列表為空），但同一 pod 內手動 exec 相同指令成功、RBAC `can-i list pods` 為 yes、env 與新 pod 一致；新 pod 上同一程式碼路徑完全正常（含真 build 成功）。根因未追究（舊 pod 已不存在，無法復現）；如後續復現，優先檢查舊映像版本與 ServiceAccount token 掛載。
- `:cancel` 的 queued 成功路徑未實測：dispatch 為同步，POST 返回時 job 已非 queued，無法經 API 制造 queued 視窗；409 守衛路徑已驗（failed／succeeded 皆如實拒绝）。
- 建立表單未做 repo 預覽（後端無 dry-run endpoint）；repo_url 錯誤在 POST 後以 400 detail 如實呈現。
- ECR repo `tenants/t-test/app` 為本包驗證時新建（`aws ecr create-repository`）；正式多租戶推送需確認 per-tenant repo 建立流程（後端未自動建 repo，推送不存在的 repo 會失敗）。
- 本包未改 STATUS-MATRIX.md（照指示）；任務 2.7 前端側矩陣更新由父層決定。