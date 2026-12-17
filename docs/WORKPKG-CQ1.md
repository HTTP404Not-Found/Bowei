# WORKPKG-CQ1｜Build 收 GitHub subdirectory URL（/tree/<ref>/<path>）→ 解析 ref/context/dockerfile → build 成功

日期：2026-12-18（Asia/Taipei）
範圍：`hwyuan-portal/backend`（`services/builds.py`、`schemas.py`、`services/buildkit_executor.py`、新測試）、`hwyuan-portal/frontend`（`app/builds/page.tsx` 預填）、gitops（backend digest）
關聯：BK3（/builds 前端頁）、CI1（Dockerfile 缺失友善錯誤）、BG1／NZ（buildkit executor／runner 骨架）

---

## 一、問題

使用者在「映像建置」貼瀏覽器網址列的 subdirectory URL：

```
https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io/tree/main/docker
```

`POST /v1/builds` 回 **HTTP 400**：「僅支援公共 GitHub HTTPS URL（https://github.com/<org>/<repo>）」。
旧版 `services/builds.py` 的 `_GITHUB_RE` 只收 repo 根（含選配 `.git`／尾斜線）。
但該 repo 的 Dockerfile 就在 `docker/Dockerfile`，README 明示 build context＝站台根目錄
（`docker build -f docker/Dockerfile -t yhw-personal-site .`）——貼子目錄網址是合理操作，不該拒。

## 二、做了什麼

### 1. URL 驗証放寬＋解析（`app/services/builds.py`）

- 新增 `parse_github_repo_url(url) -> ParsedRepoUrl | None`（dataclass：`repo_url`／`ref`／`subpath`；純字串、零網路）：
  - repo 根：`https://github.com/<org>/<repo>`（可含 `.git`、尾斜線）→ `ref=None, subpath=None`。
  - subdirectory：`https://github.com/<org>/<repo>/tree/<ref>[/<path>]` → 拆出 repo 根＋ref＋子目錄（path 可多層，如 `apps/web`）。
  - 仍拒：非 https、非 github.com、單段路徑、`/tree/` 空 ref、`..` traversal、空白／萬分位元字元（白名單字元集 `[A-Za-z0-9._-]`）。
- `validate_repo_url` 改用 parser；錯誤訊息更新為兩種合法型態。
- `register_build` **正規化後入庫**：
  - `repo_url`＝repo 根（git clone 不吃 `/tree/` 路徑）。
  - `repo_ref`：呼叫端明確給值 ＞ URL `/tree/<ref>` ＞ `main`。
  - `context`／`dockerfile`：呼叫端明確給值 ＞ 從子目錄推導：
    - 末段為 `docker`（不分大小寫）→ `dockerfile=<subpath>/Dockerfile`、`context=.`（repo 根）——對應此類 repo「Dockerfile 在子目錄、context 在根」的慣例（本案正是）；
    - 其他子目錄 → `context=<subpath>`、dockerfile 留空（預設其根目錄 `Dockerfile`）。

### 2. Schema（`app/schemas.py`）

`BuildCreate.repo_ref`／`context` 預設從 `"main"`／`"."` 改 **`None`**（＝「未指定」），讓後端能區分「使用者明確給值」與「預設值」並從 URL 推導；明確給值仍然優先。前端本就 always 送明確值，行為不變。

### 3. Executor 防呆（`app/services/buildkit_executor.py`）

`build_script` clone 前再解析一次 `job.repo_url`：若 DB 內仍有旧／外來 `/tree/` URL，改用 repo 根 clone、ref 以 `job.repo_ref` 優先、URL ref 次之。白名單驗証（`_validate`）不变。

### 4. 前端預填（`frontend/app/builds/page.tsx`）

- 與後端同規則的 `parseTreeUrl`：貼 `/tree/<ref>/<path>` URL 時自動預填「分支或標籤／建置目錄／Dockerfile 路徑」（末段 docker → `docker/Dockerfile`＋context `.`；其他 → context＝子目錄），並顯示提示文字；使用者仍可於「進階設定」修改。
- placeholder／hint 更新为「可直接貼 repo 或 /tree/<分支>/<路徑> 網址」。
- 型別檢查 `tsc --noEmit` 通過。**前端映像未重建**（本包部署範圍＝gitops/backend；後端已 server-side 正規化，即使前端未更新，直接貼 tree URL 走 API 也能正確 build）。

### 5. 測試（新檔 `tests/test_workpkg_cq1.py`，27 條）

解析（根／.git／尾斜線／tree 各變體／12 種拒絕形态含 traversal）、API 正規化（本案 URL → repo 根＋main＋`.`＋`docker/Dockerfile`；其他子目錄→context；明確給值優先；空 ref 400）、executor（正規化 job 過 `_validate`、script 帶 `--opt filename=docker/Dockerfile`＋根 context、旧 tree URL 防御性正規化 clone）。

## 三、改了哪些檔

| 檔 | 動作 |
|---|---|
| `backend/app/services/builds.py` | ＋`ParsedRepoUrl`／`parse_github_repo_url`；`validate_repo_url` 放寬；`register_build` 正規化 |
| `backend/app/schemas.py` | `BuildCreate.repo_ref`／`context` 預設改 None |
| `backend/app/services/buildkit_executor.py` | `build_script` clone URL 防御性正規化 |
| `backend/tests/test_workpkg_cq1.py` | 新增（27 條） |
| `frontend/app/builds/page.tsx` | ＋`parseTreeUrl`＋onChange 預填＋hint／placeholder |
| `hwyuan-gitops/platform/portal/backend.yaml` | image digest → `cq1-20261218`（commit `7406cd1`） |
| `docs/WORKPKG-CQ1.md` | 本文件 |

## 四、驗證結果

### 1. 測試

- CQ1＋build 相關（wpv／bg1／nz）：**82/82 passed**。
- 全量回歸：**950/950 passed**（45.7s；旧基數 923＋新 27）。
- 前端 `tsc --noEmit`：0 錯誤。

### 2. 部署

- 映像 `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:cq1-20261218`
  ＝digest `sha256:fcaefe2af3a2…764`（buildx linux/amd64、push、gitops `7406cd1`）。
- ArgoCD `platform-portal` Synced@`7406cd1`、Healthy；backend rollout 完成，新 pod `backend-869854bd49-qfkh9` 1/1 Running。

### 3. 線上重試（production pod 內、真 code path）

使用者租戶 `9d7f21a0…`（namespace `t-c8818350d02170d02680`），貼原案 URL：

```
runner backend: buildkit
validate: None                              ← 400 已修復（驗証通過）
registered: a7a70d54 | https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io
              | main | . | docker/Dockerfile   ← 全部自 /tree/main/docker URL 推導
final: succeeded | sha256:2b62b88e5988ba7a9172f5731dd0e2634d37408844aadddf5956651440d4889b
```

- ECR 控制面比對：`describe-images --image-ids imageTag=a7a70d54d59a4c97932484337e151b2a`
  → `imageDigest=sha256:2b62b88e…` **與 job.image_digest 一致** → **DIGEST_MATCH_OK** ✅
- 附帶：先前殘留的 queued 孤兒 job（`8e905062…`，離線脚本未接 runner 所致）已 cancel，DB 乾淨。
- 備註：使用者先前兩次失敗（`dockerfile=docker` 目錄非檔→CI1 友善錯誤；`docker/Dockerfile`→push 時 ECR repo 不存在）——repo 現已存在，本次一次通過。image_name 用 `app`（該 tenant 僅有此 ECR repo 存在；`yhw-personal-site` 倉庫不存在，如需請先建立）。

### 4. 限制／未做

- 前端預填需重建 frontend 映像才在使用者瀏覽器生效（後端正規化已兜底，功能不依赖前端更新）。
- 线上重試经 pod 內 service-layer 脚本发起（無使用者 Cognito 凭據）；HTTP API 路径（`POST /v1/builds`）的 400 修復由 `validate_repo_url` 通過＋production 映像部署双確認。
- Lab 02:13 到期前完成全部部署＋build；AWS 凭據经 `awslab-sync` 刷新。