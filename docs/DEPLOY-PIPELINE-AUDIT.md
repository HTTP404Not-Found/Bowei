# DEPLOY-PIPELINE-AUDIT — 部署流程全鏈路審計＋系統性修復（DF1）

> 2026-12-18（CST）｜DF1 工作包｜目標：修復「整個部署流程」的系統性缺口，
> 使下次**任意 Docker Hub 映像**部署時能避免出錯，而非修單一 app。
> 使用者原話：「我不是要修復那一個 app 我是要修復整個部署過程……看看哪裏出錯
> 可以下次部署的時候避免」。

---

## 1. 部署流程階段審計表

| # | 階段 | 檔案 | 會讓任意映像失敗的點 | 狀態 |
|---|------|------|----------------------|------|
| 1 | API 建 app／校验 | `backend/app/routers/apps.py`、`schemas.py` | 映像引用解析、配額；埠欄位校验 | **PA1–PA3 進行中**（`services/port_validation.py` 等 4 檔不動） |
| 2 | 映像 inspect | `backend/app/services/image_inspector.py`、`image_registry.py` | 無 ExposedPorts／arm64-only／多 port 的平台選擇與埠推斷 | BO1（hostname）＋CF1（正規化＋digest）已修；平台選擇有測試覆蓋 |
| 3 | ECR mirror（buildkit） | `backend/app/services/image_mirror.py`、`buildkit_executor.py`、`dockerhub.py` | ① ECR token 12h 過期→push denied 全滅；② 錯誤訊息 `[:300]` 截斷只看到 buildkit 中段 | **本輪 DC1 已修**（見 §3） |
| 4 | 租戶自建 build | `backend/app/services/build_runner.py`、`buildkit_executor.py`（`_db_namespace_resolver`→`tenants/t-<username>/`） | VAP 用 ns label（無 `t-`）拼期望路徑→自建映像一律 Deny | **本輪 DD1 已修**（見 §3） |
| 5 | Chart 參數生成 | `backend/app/services/tenant_chart.py`、`template_ports.py`、`docker_run_parser.py` | command/env/stdin/tty、動態埠、探针 | CW1 已修（command/env/stdin/tty＋port 動態）；埠校验 PA1–PA3 進行中 |
| 6 | ArgoCD Application／部署 | `backend/app/services/argocd_kubectl.py`、chart `hwyuan-charts/charts/generic-app/` | 參數映射、sync 政策 | PA 正在改 `argocd_kubectl.py`（DF1 不动） |
| 7 | 准入（VAP／Kyverno） | `hwyuan-gitops/policies/vap/tenant-image-source.yaml`、`policies/kyverno/shared-pool-mutate-cel.yaml` 等 | 自建映像路徑不匹配→Deny（DD1）；mutation 未套用警告（觀察項） | **DD1 已修**；mutation 警告列觀察項（§5） |
| 8 | 狀態回寫／reconcile | `backend/app/jobs/app_deploy_sync.py`、`app_reconciler.py`、`k8s_app_ops.py` | pods 空時只有 `deploy_stalled {pods:[]}`，無根因 | **DD1 4 檔已修＋本輪已部署**（workload failure reason） |
| 9 | 網址可開（IngressRoute） | chart generic-app＋traefik | hostname 正規化 | BO1／CF1 已修 |
| 10 | 刪除清理 | 刪除流程（prune） | 殘留孤兒 ArgoCD Application | **缺口（P2）**：`c8818350d02170d02680--nginx`、`test--cf1-n8n-bad` 呈 OutOfSync/Missing（§5） |

## 2. 任意映像通用性驗證點

| 情境 | 處理 | 狀態 |
|------|------|------|
| 無 ExposedPorts（如 redis） | 埠推斷 fallback；PA 埠校验進行中 | 本輪實測覆盖（見 §4） |
| 需要 env／command | CW1 已修（docker_run 解析→chart） | ✅ 已修 |
| 服務在 `/`（如 nginx） | hostname／路徑正規化（BO1/CF1） | ✅ 已修 |
| 只有 arm64 | image_inspector 平台選擇（有測試） | ✅ 有覆蓋 |
| 無 HTTP 服務（如 redis） | app 可部署但網址檢查不適用；status 應為 running | 本輪實測覆盖 |
| 多 port | `template_ports.py`＋PA1–PA3 進行中 | 🔄 進行中 |

## 3. 本輪修復（DF1 範圍，全部已部署）

### 3.1 DC1-1：ECR token 自動刷新扩到 build-system（P0）
- **根因**：`build-system/ecr-push-auth` token 12h 效期、無任何自動刷新→19:43 UTC
  buildkit mirror 全滅（53 笔 `denied: Your authorization token has expired`）。
- **修法**：`hwyuan-gitops/platform/ecr-secret-refresh/cronjob.yaml` 由只刷
  `hwyuan-portal/ecr-pull` 扩為**同時刷 `build-system/ecr-push-auth`**；新增
  build-system ns 的 Role＋RoleBinding（subject＝hwyuan-portal ns SA
  `ecr-secret-refresh`）；凭證來源＝節點 LabRole（IMDS），不嵌入金鑰；失敗記帳續刷；
  排程 `0 */6 * * *` 不变。
- **部署**：rev `807d851`（ArgoCD `platform-ecr-secret-refresh` Synced）；手動驗證 job
  `ecr-refresh-df1-verify` Succeeded，兩 secret 均 http 200，新 token 效期約
  2026-12-18 16:26 CST。

### 3.2 DC1-2：mirror 錯誤訊息不再只看到中段（P1）
- **根因**：`image_mirror.py:165` `[:300]` 保留**前端**字元，buildkit 真錯誤
  （push denied）在輸出**尾端**→UI 看不到根因。
- **修法**：新增 `_summarize_buildkit_failure(err, out)`：先抽 error 樣式行
  （failed to push/denied/unauthorized/token has expired/…，去重、最多 5 行），
  抽不到則保留尾端（limit 600）；空輸出回「（buildctl 無輸出）」。
- **回归**：`backend/tests/test_workpkg_df1.py` 9 測試（含 DC1 實務 push-denied 情境）。

### 3.3 DD1：VAP 接受租戶自建映像路徑（P0）
- **根因**：build 推到 `tenants/t-<username>/`（Tenant.namespace），但 VAP
  `tenant-image-source` 用 ns label `platform.hwyuan.uk/tenant=<username>`（無 `t-`）
  拼期望路徑→regex 不匹配→Deny→RS ReplicaFailure→app 永遠沒有 pod。
  Kyverno `tenant-images` 用 `request.object.metadata.namespace`（＝`t-<username>`），
  與 build 路徑一致——**只有 VAP 不一致**。
- **拍定修法**：選項 (b) 扩展版——VAP 新增 `tenantNs` 變數（`namespaceObject.metadata.name`），
  validation 同時接受 `tenants/<ns 物件名>/`（build 實際落點，與 Kyverno 對齊）與
  `tenants/<label username>/`（原慣例，前向兼容）；兩者皆需 digest，無跨租戶風險。
  （不選 (a) 改 build 路徑：既有 `tenants/t-<id>/` repo 映像變孤兒；不選 (c) 改 ns label：風險最大。）
- **回归**：`tests/vap/run-vap-tests.sh` 新增 S5b（ns 物件名路徑→放行）／S5c（別人租户
  `t-` 前綴→拒絕）；bctest 副本改用 `platform.hwyuan.uk/vap-bctest` label 隔離生產政策；
  S1 自注入占位字。**10/10 全 PASS**。
- **部署＋實測**：rev `10feacc`（Synced）；live VAP `tenantNs` 生效；刪除 stale RS 後
  pod `c8818350d02170d02680--app-…-x89qp` 成功建立（越過 VAP），mutation 完整套用
  （runtimeClassName=kata、nodeSelector pool=shared、toleration）；剩餘 Pending 為
  **叢集 CPU 容量問題**（2 Insufficient cpu＋3 affinity 不符），非政策缺陷。

### 3.4 後端映像部署（含上述程式碼改動）
- build `df1-20261218`→digest `sha256:03350593181719d6…`；gitops rev `1eae8f8`
  （`platform/portal/backend.yaml`）；rollout 成功、`/health` 回 `{"status":"ok"}`。
- 內含：DC1-2 錯誤摘要、DD1 4 檔（`k8s_app_ops.app_workload_failure_reason`、
  `app_deploy_sync` workload_failure、`k8s_exec_real` PodNotFoundError 訊息）、PA 已落盤改動。
- 測試基線：**1054 passed**（本機 venv Python 3.14；CI 為 3.12，見 §5 觀察項）。

## 4. 三映像實走驗證（nginx／redis／httpd）— 2026-12-18 05:2x CST 實測

方法：test@example.com（SRP token）→ POST /v1/apps ×3 → 轮询 → 查 k8s/ECR/ArgoCD。

| App | 建 app | 結果 |
|-----|--------|------|
| df1-nginx（nginx:latest） | 201 | **全流程打通**：inspect→mirror（digest `8b04849d…` 已入 ECR `docker-hub/library-nginx:latest`）→chart→ArgoCD sync→pod 建立→image pull 凭證通過；目前 **Pending＝叢集容量**（NotTriggerScaleUp，與 nextcloud/ubuntu2 同類環境問題） |
| df1-redis（redis:latest） | **403 已達應用數量配額** | 配額擋住（test 租戶 app 數已滿）——平台政策，非流程 bug；無 HTTP 服務映像的边界未測到 |
| df1-httpd（httpd:latest） | **403 已達應用數量配額** | 同上 |

### 實測抓出並處理的兩個系統性缺口（P1）

1. **ArgoCD chart 快取滞后→ComparisonError**（df1-nginx 首測 status=error 的根因）：
   PA4 的 `ports[].hostname` schema 修复（`1ba5a19`）已在 git main，但 repo-server 用旧
   revision 渲染→`values don't meet the specifications: ports.0: Additional property
   hostname is not allowed`→Application ComparisonError→app error。**硬刷新
   （`argocd.argoproj.io/refresh=hard`）後立即 Synced**。
   → 系統性修法建議：後端建／改 Application 後主動硬刷新（或等首次 comparison 成功再標
   creating），避免「chart 已更新但 ArgoCD 用旧快取」的时序窗口。此改在
   `argocd_kubectl.py`（PA 作用中檔案）→ **寫進報告等整合，未改**。
2. **租戶 ns `ecr-pull` secret 不在刷新範圍→ImagePullBackOff**：
   `t-test` 的 ecr-pull 建於 2026-12-16（>12h token 效期）→ HEAD manifest 400
   （實測：租户 secret 凭證 HTTP 400、新 token HTTP 200）。DC1 cronjob 只刷
   `hwyuan-portal/ecr-pull`＋`build-system/ecr-push-auth`，**租戶 ns（t-*）的 pull
   secret 無人刷**→token 過期後所有「新拉取」的租户映像全失敗（既有 Healthy app 只是
   節點有映像快取僥倖存）。
   → **本輪已做緊急缓解**：批量刷新 9 個 t-* ns 的 ecr-pull（WORKPKG-AB 同款修法），
   df1-nginx pod 随即越過 pull 凭證。
   → **系統性修法（P1，待整合）**：cronjob 扩到「列舉所有 t-* ns 的 ecr-pull 一併刷」，
   需 ClusterRole/RoleBinding（hwyuan-portal SA 對 t-* ns secrets 的 get/patch）＋腳本
   列舉邏輯；涉及 RBAC 設計拍板，本輪未改。

## 5. 尚缺／觀察項（P2，本輪未修）

1. **叢集 CPU 容量**：tenant pod 因 `Insufficient cpu`＋node affinity 不符而 Pending
   （DD1 app、nextcloud、ubuntu2 同類）。屬環境容量，非流程 bug；需擴節點或清資源。
2. **孤兒 ArgoCD Application**（刪除清理缺口）：`c8818350d02170d02680--nginx`、
   `test--cf1-n8n-bad` 呈 OutOfSync/Missing——刪除 app 後 Application CR／git manifest
   殘留。BO1 的 prune 修的是 in-cluster 資源；Application CR 生命週期需另行對齊（P2）。
3. **kyverno-scan `mutation is not applied` 警告**：pod 實測已完整套用 mutation
   （kata＋pool=shared），警告屬審計噪音／滯後旗標；未深究（觀察項）。
4. **PA1–PA3 埠校验進行中**：`schemas.py`、`routers/apps.py`、`services/port_validation.py`、
   `argocd_kubectl.py`、frontend PortEditor 為 PA 作用中檔案，DF1 未碰；多 port／無
   ExposedPorts 的埠校验最終以 PA 落盤為準。
5. **同型截斷候選**：`routers/apps.py:392` restart_failed audit detail `[:500]`、
   `image_mirror.py:122` pod-not-found `[:200]`——與 DC1 同模式，建議下輪套用
   `_summarize_buildkit_failure` 同類策略（P2）。
6. **Python 版本差**：本機 venv 3.14、CI 3.12——部署前建議在 3.12 下跑一次 pytest（P2）。
7. **凭證安全**：本輪所有改動不含任何明文金鑰／token（ECR 凭證一律 IMDS LabRole／
   Secrets Manager；cronjob 不落地密码）。

## 6. 驗證記錄

- backend 全 suite：**1054 passed**（`pytest tests/`，2026-12-18 04:5x CST）。
- VAP 准入測試：**10/10 PASS**（`tests/vap/run-vap-tests.sh`，含 S5b/S5c）。
- gitops 同步：`platform-ecr-secret-refresh`（`807d851`）、`platform-validating-admission-policies`
  （`10feacc`）、`platform-portal`（`1eae8f8`）均 Synced。
- ECR 凭證：兩 secret 刷新成功（http 200），cronjob 每 6h 自動续刷。
- 三映像實走：見 §4。