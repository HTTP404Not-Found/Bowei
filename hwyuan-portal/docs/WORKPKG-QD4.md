# WORKPKG-QD4：/deploy 步驟 1「從已建置映像選擇」

日期：2026-12-18（Asia/Taipei）
範圍：僅 `frontend/app/deploy/DeployWizard.tsx`。未改 `lib/api.ts`（既有 `fetchBuilds`／`ApiBuild` 直接复用）、未改後端、未改 builds 頁、未改 STATUS-MATRIX.md。

## 問題

使用者要求：部署頁面（/deploy step 1）可以直接選擇「已經建置」的映像，不用手貼 ECR URI。
先前 build → deploy 只有單向 link（builds 頁「以此映像部署」→ `/deploy?image=…`），
deploy 頁本身没有任何選擇器，映像欄是純手動 `<input id="image">`。

## 現況調查（做什麼）

1. `lib/api.ts` 已有（BK3／CU1）：
   - `fetchBuilds(token?)` → `GET /v1/builds`（`ApiBuild[]`）。
   - `ApiBuild.image_uri?: string | null`——CU1 欄位：成功建置的**完整 ECR 映像引用**
     （`<registry>/tenants/<ns>/<image_name>@<digest>`，digest 已釘選）；其他狀態為 null。
   - `getAuthToken()`——判斷是否登入（builds 頁同一用法）。
2. 後端 `routers/builds.py::_build_out()`：`status == SUCCEEDED` 且 `image_digest` 存在時
   才組 `image_uri`。**前端不需要拼接**——直接用 `image_uri`；舊後端無此欄時退回
   `image_name`（與 builds 頁 `deployHref()` 同一退回規則）。
3. `DeployWizard.tsx` 步驟 1：映像 input（`imageRefInput`）＋「讀取映像」按鈕；
   Enter／按鈕都會走 `runImageInspect()`＋`runImageCheck()`。既有 `onKeyDown` 逻辑為对照基準。

## 做法（全部在 DeployWizard.tsx）

1. **imports**：加 `fetchBuilds`、`getAuthToken`、`type ApiBuild`。
2. **module helpers**：
   - `builtImageName(b)`：GitHub repo 短名（owner/repo），與 builds 頁 `repoShort` 同規則；
     非 GitHub URL 退回完整 URL。
   - `shortDigest(digest)`：`sha256:`＋前 12 字元（清單顯示用）。
3. **state**：`builtImages`（`ApiBuild[] | null`；null＝尚未載入、[]＝無成功建置）、
   `builtImagesLoading`、`builtImagesError`、`pickedBuiltId`（下拉目前揀選的 build）。
4. **fetch effect**（`useEffect`，dependency `[step]`）：進入 step 1 時執行——
   - 未登入（`!getAuthToken()`）：不發請求，提示「登入後才能讀取已建置映像。」
   - 已登入：`fetchBuilds()` → 只留 `status === 'succeeded'` → 按 `created_at` desc
     （同字串再按 `id` desc 稳定排序，最新在上）。
   - 401 → 「登入後才能讀取已建置映像。」；其他錯誤 → 顯示原因。**載入失敗不擋手動輸入。**
   - cleanup：`cancelled` flag，避免 step 切換後的过期 setState。
5. **`handlePickBuiltImage(buildId)`**：找到该 build → `ref = b.image_uri || b.image_name` →
   `setImageRefInput(ref)` ＋ `runImageInspect(ref)` ＋ `runImageCheck(ref)`
   ——與手動輸入＋Enter 完全相同流程（digest／平台解析、abuse check、port 預選、
   shell 映像自動開終端等既有逻辑全部复用）。
6. **UI**（映像 input 下方、`!hasImage` 提示上方）：「從已建置映像選擇」`field`：
   - 載入中 → `Loading`；錯誤 → `Notice tone="err"`。
   - 空清單 → caption「尚未有已建置映像——可手動輸入映像，或到映像建置從 GitHub repo 建置。」
   - 有清單 → `<select id="built-image">`：placeholder「— 選擇已建置映像 —」＋
     各 option「repo 短名 ＠ sha256:…（短 digest）」；`field__hint` 說明只列完成映像、最新在上。
7. **手動輸入保留**：input `onChange` 時 `setPickedBuiltId(null)`（手動改映像→清空揀選，
   避免下拉顯示过期揀選）。CV1「不預填映像」行为不变：清單只是多一個填入口。

## 驗證

- `npx tsc --noEmit`：通過（exit 0，無錯誤）。
- `npm test`：28/28 通過（`lib/*.test.ts`，node --test）。
- 建置：`scripts/build-frontend.sh qd4-20261218`（QD3 的 `qd3-20261218` build 完成後才開始，
  避免同 tree  competing build）→ ECR `hwyuan-portal-frontend:qd4-20261218`。
- 部署：`kubectl -n hwyuan-portal set image deploy/frontend frontend=…:qd4-20261218`
  → `kubectl rollout status`。
- 線上验证：curl deploy 頁 chunk grep「從已建置映像選擇」。

（結果见下方「实际结果」節。）

## 实际结果

- `npx tsc --noEmit`：exit 0，無錯誤。
- `npm test`：28 tests，28 pass，0 fail。
- 建置排程：第一次 build 與 QD3 的 `qd3-20261218` build 撞期（QD3 19:01 開始），
  等 QD3 push 完成（ECR 見 `qd3-20261218`）且無 build 進行中後，才建 `qd4-20261218`。
- ECR：`175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:qd4-20261218`
  （manifest list `sha256:6000ed5b…`）push 成功。
- 部署：`kubectl -n hwyuan-portal set image deploy/frontend frontend=…:qd4-20261218`
  → `rollout status`：`deployment "frontend" successfully rolled out`；
  pod `frontend-677b8db5bc-fcfmc` 1/1 Running，image 確認為 `qd4-20261218`。
- 線上验证：`curl https://console.hwyuan.uk/deploy` → chunk
  `/_next/static/chunks/app/deploy/page-86cf7cf5ed09b029.js` grep 到：
  「從已建置映像選擇」「尚未有已建置映像」「built-image」「登入後才能讀取已建置映像」
  「選擇已建置映像」各 1 次。全部命中。

## 边界与不做的事

- 未改後端：`image_uri` 已由 CU1 提供完整引用，前端零拼接。
- 未改 builds 頁（QD3 同時在改該頁排序，避免冲突）。
- 未登入／無 token：不發 `GET /v1/builds`，顯示提示而非錯誤紅字以外的多餘請求。
- 手動輸入、CV1「不預填映像」、Enter→inspect 行为全部保留；揀選只是額外的填入口。
- 清單只读：不在 deploy 頁做任何 build 操作（要建映像去 /builds）。