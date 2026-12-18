# WORKPKG-QD3 — /builds 頁建置列表「最新在上」（created_at desc）

日期：2026-12-18（Asia/Taipei）
需求來源：使用者「@url:https://console.hwyuan.uk/builds 這個頁面重新規劃時間 應該是越上越高」
→ 建置列表由最新（時間最近）排到最舊；相同時間以 id desc 當 tie-breaker。

## 根因

| 層 | 現況（改前） |
|---|---|
| 後端 `backend/app/routers/builds.py` `list_builds` | `.order_by(BuildJob.created_at)` —— **ascending**，最舊的排最上 |
| 前端 `frontend/app/builds/page.tsx` | `fetchBuilds()` 結果直接 `setBuilds(list)`，**完全沒有 sort**，次序完全吃後端 |

## 改了什麼（程式碼，3 檔）

| 檔案 | 變更 |
|---|---|
| `backend/app/routers/builds.py` | `GET /v1/builds`：`.order_by(BuildJob.created_at)` → `.order_by(BuildJob.created_at.desc(), BuildJob.id.desc())`；module docstring 註明次序 |
| `frontend/app/builds/page.tsx` | 新增 `sortBuildsNewestFirst()`（`Date.parse` 差值 desc；時間相同或不可解析時 `id.localeCompare` desc）；fetch effect 改为 `setBuilds(sortBuildsNewestFirst(list))` —— defensive 双保险，即使打到旧版后端（asc）显示次序也正确 |
| `backend/tests/test_builds_wpv.py` | 新增 `test_list_builds_newest_first`：建立兩筆 job、明確钉住不同 `created_at`，斷言 GET 回傳 `[new, old]` |

部署設定：`hwyuan-gitops/platform/portal/backend.yaml` image digest 更新（見下）。

## 驗證結果

- backend pytest（scratch venv，python 3.14）：
  - `tests/test_builds_wpv.py` + `tests/test_workpkg_nz.py`：**37 passed**（含新次序測試，`-k newest_first` 单独 **1 passed**）。
  - `tests/test_account_export_ua8.py` + `tests/test_cli_compose.py`（另有引用 /v1/builds）：**11 passed**。
- frontend `tsc --noEmit`：**通過**（exit 0）。
- **線上 bundle**：`/_next/static/chunks/app/builds/page-555671b7e70dd194.js` 含 sort logic ——
  `Date.parse(e.created_at)` 差值＋`Number.isFinite(s)&&0!==s`＋`l.id.localeCompare(e.id)`（函式名已 minify，逻辑完整在）。
- **production DB 實測（pod 內唯讀 query，新 order_by）**：20 筆、`created_at` **non-increasing = True**，
  最上為 2026-12-18T05:40:04Z（最新）→ 次序正確。
- 線上 pod 內 `grep order_by app/routers/builds.py` → `.order_by(BuildJob.created_at.desc(), BuildJob.id.desc())` ✓（跑的就是新碼）。
- frontend Cognito build-args 没漏：`curl -s https://console.hwyuan.uk/login | grep -c '尚未設定 Cognito'` → **0** ✓。

## 建置＋部署

1. **backend**：`docker buildx build --platform linux/amd64 -t
   175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:qd3-20261218 --push .`
   → digest `sha256:2eefdd9f889c49cbe213eaf5aec8a434abbb1b001ad9ede3b150c27a31e51d12`
   （ECR `describe-images` 为准，**64 字元已验**，避免 QD1 的截断教訓重演）。
2. **GitOps**：`hwyuan-gitops/platform/portal/backend.yaml` digest 前值 `f44939c0…`（QD1）→ `2eefdd9f…`
   → commit `385384f` → push origin main → ArgoCD `platform-portal`（automated sync，prune+selfHeal）
   → **Synced／Healthy**（rev `385384f`），`backend-6bd4fcc944-fstzh` **1/1 Running**。
3. **frontend**：`scripts/build-frontend.sh qd3-20261218`（含 3 個 Cognito build-arg）→ push ECR
   （digest `sha256:651800a6…`）→ `kubectl -n hwyuan-portal set image deploy/frontend frontend=…:qd3-20261218`
   → `rollout status` **successfully rolled out**，`frontend-7cb6444bd4-q7rhq` **1/1 Running**。
   （Next.js buildx amd64 ~10min，走 background process 等待。）

## 備註

- QC2／QD2 唯讀 probe 同期可能执行；本工作包只改上述 3 檔＋gitops backend.yaml 一行 digest，未动其他资源。
- 前端 sort 为 defensive 层：後端已回正确次序时前端 sort 为 no-op（稳定次序不变）。
- 未跑 backend 全量 pytest（1175+）：改动仅限 builds router 的 order_by，targeted 测试＋线上 DB 实测已覆盖；如需全量可另轮补跑。