# WORKPKG-BP1 — /v1/images/inspect 錯誤語義修正（不存在／私有映像 → 404，不再包 502）

日期：2026-12-17
範圍：`POST /v1/images/inspect`（部署精靈步驟 1 的真資料來源）錯誤語義＋可用性。
前序：WORKPKG-BH1（端點建立；已知限制明文記載「Docker Hub 對不存在 repo 回 401 → 映射 502」）。

## 問題

使用者於 `/deploy` 步驟 1 遇到：

> API /v1/images/inspect 失敗（HTTP 502）：registry 错误 HTTP 401：需要認證或拒絕存取（公開映像請確認引用正確）

兩個毛病：

1. **語義錯誤**：「找不到／私有映像」被包成 502（上游錯誤），使用者無所適從。
   正確語義應為 404「找不到映像或需登入」。
2. **可用性**：detail 是 registry 原始字串（還帶簡體「错误」），沒有可執行指引。

## 現況調查（2026-12-17 16:32–16:40，port-forward svc/backend ＋ 真 token 實測）

| 案例 | BP1 前回應 | 判定 |
|---|---|---|
| `nginx` | 200（真 digest／ports／entrypoint） | ✅ 正常 |
| `ollama/ollama` | 200 | ✅ 正常 |
| `hwyuan-bp1-nonexistent-xyz123/img`（不存在 repo，Docker Hub） | **502「registry 错误 HTTP 401」** | ❌ 根因案例 |
| `library/definitely-not-real-98765` | **502「registry 错误 HTTP 401」** | ❌ 同上 |
| `nginx:bp1-no-such-tag-xyz`（repo 存在、tag 不存在） | 404「映像或 manifest 不存在」 | ✅ 但 detail 未含引用 |
| `ghcr.io/hwyuan-bp1-nonexistent-xyz123/img:latest` | **502「registry 错误 HTTP 403」** | ❌ ghcr 回 403 |
| 無 token | 401「缺少bearer token」 | ✅ 平台鉴權（應保留） |
| `127.0.0.1:5000/secret/app`（私網） | 422（SSRF 守衛） | ✅ 保留 |
| 空引用 | 422 | ✅ 保留 |

### 根因

1. **Docker Hub 對「不存在或私有」repo 的匿名 token 請求回 401**（token 端點不簽 token；
   匿名存取下「不存在」與「私有」無法區分）；ghcr.io 等回 403。router（`images.py`）
   把「非 404」一律壓成 502，於是上游 401/403 變成使用者看到的 502。
   → 使用者貼的應為「不存在或私有的映像引用」。
2. **附帶發現（RED 測試確認）**：`image_registry.py` 單一平台 image manifest 路徑
   `entries` 未初始化 → `UnboundLocalError: cannot access local variable 'entries'`
   （`image_registry.py:312`）→ 合法單平台映像會回 502「registry 连线失败：name
   'entries' is not defined」。

## 做法（錯誤語義分流）

**router 層（`backend/app/routers/images.py`）**——HTTP 語義由路由層決定：

| 上游情况 | HTTP | detail |
|---|---|---|
| 404（映像／tag／manifest 不存在） | **404** | `找不到映像：{ref}（registry 回 404：{message}，請確認映像引用與 tag 正確）` |
| 401／403（匿名被拒：不存在或私有） | **404** | `找不到映像或需登入：{ref} — registry 拒绝匿名存取（HTTP {code}；映像可能不存在或为私有，私有映像请确认引用正确并具 pull 权限）` |
| 5xx／429／非 JSON（真故障） | **502** | `上游故障：registry 错误 HTTP {code}：{message}` |
| 網路層（DNS／timeout／TLS） | 502 | `registry 连线失败：{exc}`（不變） |
| 引用不合法／SSRF／Schema 拒絕 | 422 | 不變 |
| 平台鉴權 401（缺 bearer／token 過期） | 401 | auth 依赖处理，**不进 handler**（不变） |

**service 層（`backend/app/services/image_registry.py`）**：

- `RegistryUpstreamError` 新增 `.message` 屬性（保留上游原始原因；router 组合最终語義，
  service 不再決定 HTTP code）。
- `entries: list[Any] = []` 初始化（修單平台路徑 UnboundLocalError；多平台 manifest list
  路径行为不变）。

**前端（`frontend/app/deploy/DeployWizard.tsx` `runImageInspect`）**：

- 404 分支：直接显示後端 detail（已含引用＋原因＋指引，比 `API … 失敗（HTTP 404）：` 外殼干净）。
- 401 分支：保留「映像解析需要登入」提示（平台 token 语义）。
- 其餘：`e.message` 不变。

## 改了哪些檔

| 檔 | 改動 |
|---|---|
| `backend/app/routers/images.py` | 錯誤映射重寫（404/401/403→404；5xx/429/格式→502「上游故障」）＋docstring |
| `backend/app/services/image_registry.py` | `RegistryUpstreamError.message`；`entries` 初始化 |
| `backend/tests/test_images_inspect.py` | `FakeRegistryClient` 扩展（`token_status`／`single_manifest`／`TokenNonJsonClient`）；新增 8 個錯誤語義測試；404 測試加 detail 断言 |
| `frontend/app/deploy/DeployWizard.tsx` | `runImageInspect` 404 错误分支 |
| `deploy/lab-override/backend.yaml` | 映像 digest 同步（020790f9 → 950c0ad6，與 gitops 一致） |
| `docs/WORKPKG-BP1.md` | 本文件 |

**未碰（BO1 的檔）**：`backend/app/main.py`、`services/app_reconciler.py`、
`services/argocd_kubectl.py`、`jobs/app_deploy_sync.py`、`services/image_mirror.py`、
`tests/test_workpkg_bo1.py`（BO1 約 16:57 停止編輯；本包全程未碰其檔，build 前以
15 分鐘靜默窗口把關）。本包所有改动檔均为 BH1 原有檔案＋前端精靈一处錨點＋lab-override digest 鏡像。

## 驗證

### 单元／整合測試（TDD RED→GREEN）

- RED（修正前）：`test_images_inspect.py` 7 failed（含 `UnboundLocalError` 实证、
  token 401/403、manifest 401 全部错包 502）。
- GREEN（修正后）：**17/17 passed**。
- 全後端 suite：build 前最終 **833/833 全綠**（初跑 829＋4 failed 為 BO1 WIP 測試，
  BO1 其後自行修好；與本包無關）。
- `tsc --noEmit`（frontend）：passed。

### 部署

**部署途徑（重要发现）**：backend Deployment 由 ArgoCD `platform-portal` 管理
（`automated: prune＋selfHeal`，來源 `git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`
path `platform/portal`、branch main）——直接 `kubectl set image` 会在数秒内被 selfHeal 改回
（17:02、17:06 两次实测）。**必须走 gitops commit**：kubectl exec 进 `git-daemon` pod
（git-source ns）→ clone `/git/hwyuan-gitops.git` 到 /tmp → sed 改 digest → commit → push origin main。
frontend 不在 GitOps 範圍（BE1 文件已載明），依 usual `kubectl set image`。

- backend 映像：`{ECR}/hwyuan-portal-backend:bp1-20261217` →
  `sha256:950c0ad604dc2ef5eebcd4017cd855515630d77e10a7d91bcfdd1a44da0e7164`
- frontend 映像：`{ECR}/hwyuan-portal-frontend:bp1-20261217` →
  `sha256:63ed865dab80744dc918cab322a022ebcdb56d88ad61d4d70a865a414fedf342`
- gitops commits：`159cc34`（BP1 換映像——**失误**：`aws ecr describe-images
  --query imageDetails[0].imageDigest` 输出含 `sha256:` 前缀（71 字元），替换后成
  `@sha256:sha256:` 无效引用；ArgoCD 未及套用即被修正提交覆盖，集群未受影響）→
  `e844d9c`（去重複前綴修正；ArgoCD 60 秒內 Synced，revision=e844d9c）。
- rollout：`backend-7764586867-w4hw2` 1/1 Running（950c0ad6）；
  `frontend-658449c956-gvcvm` 1/1 Running（63ed865d）。
- 本地鏡像 `deploy/lab-override/backend.yaml` 同步釘 950c0ad6（kustomization 註明兩處需同步）。

**坑與教訓**：
1. `aws … imageDigest` 輸出含 `sha256:` 前綴；字串替換／set image 前必須先剝前綴
   （`${DIGEST#sha256:}`），否則產生 `@sha256:sha256:` 无效映像引用。
2. 64 位 hex digest 绝不可手打字面量進指令（會經省略號字元遮罩污染成 `e280a6` 位元組，
   frontend 第一次部署失败即此因）；一律用命令替換取得，下指令後以 `xxd` 驗純 ASCII。
3. ArgoCD selfHeal 管理下的 Deployment：`kubectl set image` 無效，必须走 gitops commit。

### 線上實測（部署後 17:25，port-forward svc/backend ＋ 真 token，9 案例）

| 案例 | 回應 | 判定 |
|---|---|---|
| `nginx` | 200（真 digest／platforms／size） | ✅ |
| `ollama/ollama` | 200 | ✅ |
| `hwyuan-bp1-nonexistent-xyz123/img` | **404**「找不到映像或需登入：… — registry 拒绝匿名存取（HTTP 401；映像可能不存在或为私有，私有映像请确认引用正确并具 pull 权限）」 | ✅ 新語義 |
| `library/definitely-not-real-98765` | **404** 同上格式 | ✅ |
| `nginx:bp1-no-such-tag-xyz` | **404**「找不到映像：nginx:bp1-no-such-tag-xyz（registry 回 404：映像或 manifest 不存在，請確認映像引用與 tag 正確）」 | ✅ 含引用＋指引 |
| `ghcr.io/hwyuan-bp1-nonexistent-xyz123/img:latest` | **404**「找不到映像或需登入：…（HTTP 403…）」 | ✅ |
| `nginx` 無 token | 401「缺少bearer token」 | ✅ 平台鉴權保留 |
| `127.0.0.1:5000/secret/app` | 422「拒絕私網位址: 127.0.0.1」 | ✅ SSRF 守衛保留 |
| 空引用 | 422「映像引用不合法：映像引用不可為空」 | ✅ |

**9/9 符合预期**：「找不到映像」类一律 404＋可执行指引（含引用、原因、pull 权限提示）；
平台鉴權 401 与上游故障 502 语义明确区分。使用者原贴的 502「registry 错误 HTTP 401」
场景（不存在／私有映像）现已回 404 清楚说明。

## 已知限制

- **匿名存取下「不存在」與「私有」無法區分**（Docker Hub 皆回 401、ghcr 回 403）：
  统一映射 404，detail 同時說明兩種可能＋pull 权限指引。要更精確需支援 registry
  凭證（本端點現為匿名抓取）。
- 全強制鉴權的 registry（不支援匿名 pull）：所有映像都会回 404「找不到映像或需登入」
  ——detail 已含「需登入」语义，可接受。
- 上游 429（Docker Hub 匿名限流）维持 502「上游故障」（可重試语义）；若后续要区分
  「限流请稍后再试」可加 Retry-After 解析。
- `entries` 初始化为附带修正（單平台映像路径）；多平台 manifest list 行为不变
  （`index_digest` 仅多平台时非 None）。
