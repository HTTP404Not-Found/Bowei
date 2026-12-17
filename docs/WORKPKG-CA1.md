# WORKPKG-CA1 — UI 重寫 patch 套用（33 修改檔＋4 新檔，含 4 檔衝突手動合併）

> 日期：2026-12-17。來源：使用者提供之 `hwyuan-portal-ui-rewrite` zip
> （README.md＋`hwyuan-portal-ui-rewrite.patch`，基準 commit `0ccc3b9`，2026-12-17 18:09 快照）。
> 範圍：僅 `hwyuan-portal/frontend`（後端／Helm／IaC 未動）。

## 1. 套用方式與衝突分析

Patch 為對 `0ccc3b9` 的完整 diff（37 檔：33 修改＋4 新檔）。當前工作樹已含
BZ 波變更（BZ1 next 15.5.31 升級、BZ7 非同步部署、BZ9 admin API 攔截等），
與基準相差 11 檔，其中 **4 檔與 patch 重疊**：

| 檔 | 即時樹（ours）新增 | Patch（theirs） | 合并結果 |
|---|---|---|---|
| `lib/api.ts` | BZ7：`createStack` 回 `deployment_id`、`deployStack`、`fetchStackDeployments`、`ApiStackDeployment` | `userMessage()` 錯誤人性化、FastAPI 422 陣列 detail 轉「欄位：原因」 | 自動合并成功，兩邊皆保留 |
| `app/compose/page.tsx` | BZ7：建立後輪詢部署狀態（150s deadline、3s 間隔、running/error 終止） | 新 UI（PageHead/Section/Notice…）、建立訊息文案 | 保留 BZ7 輪詢邏輯＋patch 新 UI；patch 的同步版建立訊息被 BZ7 輪詢取代 |
| `app/billing/page.tsx` | BZ1/A14：移除儲值 UI、文案「尚未開發：A14 拍板…」 | 新 UI；儲值區改「線上儲值尚未開放。」 | 採 patch 新 UI（儲值區用 patch 文案）；docstring 合并保留 BZ1 事實註記（無 daily 明細端點、無交易端點、low_balance_alert 唯讀、金流待選型） |
| `app/login/page.tsx` | 簡繁混用修正＋自助註冊文案 | 整頁重寫（含註冊說明） | 採 patch 版（重寫已涵蓋注册文案，且為使用者設計稿） |

其餘 33 檔（含 4 新檔 `components/ui.tsx`、`Console.tsx`、`AppState.tsx`、
`PhoneVerification.tsx`）即時樹與基準一致，直接採用 patch 版本。

**未受 patch 影響、完整保留的基準後變更**：`Dockerfile`（BZ1 fail-fast Cognito
build-arg 檢查）、`middleware.ts`＋`next.config.mjs`（BZ9 admin API 404 攔截、CSP）、
`package.json`／`package-lock.json`（next 15.5.31、react 19.3.1、postcss override）。

合併工具：`git merge-file --diff3`（base=`0ccc3b9`、ours=即時樹、theirs=patch files/），
衝突區域逐檔手动解決；套用前已備份即時樹（scratch `backup-live/frontend-pre-ca1.tgz`）。

## 2. 验证

- `npm run typecheck`（tsc --noEmit）→ **通過**（修正一處合并殘留的重複 docstring 後）。
- `npm run build`（next 15.5.31）→ **通過**，24 路由全数生成（含 `/compose` 21.7 kB、
  `/deploy` 11 kB、`/apps/[id]` 12.4 kB）。
- 部署：`scripts/build-frontend.sh ca1-20261217`（含 3 個 Cognito build-arg）→ ECR
  `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:ca1-20261217`。
- `kubectl -n hwyuan-portal set image deploy/frontend` → rollout → 页面驗證見 §4。

## 3. 与并行 BZ 包的竞态_note

套用期間（20:11）偵測到 BZ7 包正在對同一 frontend 目錄跑 docker buildx
（tag `bz7-20261217-r1`）。BZ7 的映像上下文可能包含部分已合并的 CA1 檔案；
本包於 BZ7 build 完成後才建映像並 rollout，最終上線映像為 `ca1-20261217`。
若 BZ7 其後另行 rollout，需確認其映像已含 CA1 合并結果（或重跑本脚本）。

## 4. 上線驗證（2026-12-17 20:2x，KUBECONFIG=lab/kubeconfig.yaml）

- `kubectl -n hwyuan-portal set image deploy/frontend frontend=…:ca1-20261217`
  → `rollout status` 成功；running pod `frontend-65bb6fdfc4-fwmcl` 1/1 Ready，
  image 確認為 `ca1-20261217`（ECR digest `sha256:9a84127f…`）。
- `curl -s https://console.hwyuan.uk/login | grep -c '尚未設定 Cognito'` → **0**
  （login 頁 JS chunk 含「學校信箱」「註冊」新文案，Cognito build-arg 已內嵌）。
- 主要页面 HTTP 狀態全數 **200**：`/`、`/apps`、`/deploy`、`/compose`、`/builds`、
  `/domains`、`/registries`、`/account`、`/usage`、`/billing`、`/report`。
- `/billing` 页面内容含新版文案「線上儲值尚未開放。」（patch 版儲值區已上線）。
- 附註：`/api/v1/admin/*`、`/v1/admin/*` 由 console 網域取得 **403**（非 middleware
  的 404）——403 來自集群前緣（ALB/WAF 層），属既有行為，與本包無關；frontend
  middleware 的 BZ9 攔截邏輯未改动。

## 5. 后续注意

- BZ7 包的映像（`bz7-20261217-r1`，20:11 開始 build）上下文取自合并進行中的树，
  可能缺少 4 個衝突檔的合并結果。若 BZ7 其後 rollout 其映像，會覆盖本包上線內容；
  届时應以含完整合并的樹重跑 `scripts/build-frontend.sh` 再 rollout（本包映像
  `ca1-20261217` 可直接复用，只要 frontend 树不再变动）。
