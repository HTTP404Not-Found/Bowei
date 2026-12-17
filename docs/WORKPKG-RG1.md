# WORKPKG-RG1｜修 RF1／RF2 發現的後端問題

- **日期**：2026-12-17（Asia/Taipei）
- **範圍**：hwyuan-portal 後端（缺測試、openapi 過期、mock 後端改真 k8s）
- **上游**：WORKPKG-RF1（端點覆蓋／openapi 落後）、WORKPKG-RF2（live 實測發現 mock 後端）
- **约束遵守**：未碰 `hwyuan-portal/frontend/**`、未碰 auth 相關檔（`app/auth*.py`、`app/security*.py`、`app/routers/auth*.py`）；未改 STATUS-MATRIX.md。

---

## 1. 補 `GET /v1/tenants/{username}` 測試（RF1）

**檔案**：`hwyuan-portal/backend/tests/test_tenants.py`（既有檔，新增 2 個測試）

| 測試 | 情境 | 期望 |
|---|---|---|
| `test_get_tenant_by_username` | 已註冊租戶以 username 查詢 | 200＋租戶資料 |
| `test_get_tenant_by_username_not_found` | 不存在的使用者 | 404、detail「租戶不存在」 |

**結果**：`tests/test_tenants.py` 23 passed；全量 `pytest -q` **643 passed, 0 failed**（原 641＋新增 2）。

> 備註：全量測試曾在 agent 環境出現 2 個 `ModuleNotFoundError: No module named 'tests.test_catalog_router'`（test_workpkg_ak.py），根因為 PYTHONPATH 混入 `/home/ubuntu/.hermes/hermes-agent`（其 `tests/` 套件遮蔽本專案 `tests/`）。以 `env -u PYTHONPATH` 清淨重跑即全過；**非程式碼回歸**，本機 CI 不受影響。

## 2. 重新生成 `openapi.json`（RF1）

- 方法：`app.main.app.openapi()` 直接匯出（script：`scratch/regen_openapi.py`，非 commit 資產）。
- **結果**：`hwyuan-portal/backend/openapi.json` 由 56 條路徑 → **73 條路徑、89 個端點**，與 live OpenAPI 一致（RF1 實測 live 為 73 唯一路徑／89 端點）。

## 3. 真 k8s 後端接線（RF2 發現②）

### 3.1 「backend 選擇」環境變數盤點（grep `app/`）

| 變數 | 控制对象 | 預設 | 可切真值 |
|---|---|---|---|
| `PORTAL_CLUSTER_BACKEND` | 叢集操作（cordon/drain/rebalance） | `mock` | `kubectl` |
| `K8S_LOG_BACKEND` | pod 日誌串流 | `mock` | `kubectl` |
| `K8S_EXEC_BACKEND` | exec/attach（網頁終端） | `mock` | `kubernetes` |
| `ARGOCD_BACKEND` | ArgoCD 應用 | `memory` | （本次未接） |
| `CATALOG_CACHE_BACKEND`／`ROUTE53_BACKEND`／`ABUSE_ALERT_BACKEND`／`CERT_BACKEND`／`SECRETS_MANAGER_BACKEND`／`TRUST_SYNC_BACKEND` | 各子系統 | 多為 mock/in-memory | （本次未接，非 RF2 發現範圍） |
| `METRICS_*` | **不存在**（grep 無結果） | — | — |

- **metrics 結論**：`GET /v1/apps/{app_id}/metrics`（`app/routers/apps.py:393`）由 portal DB `usage_records` 聚合，**無叢集後端開關**——屬「portal reads its own DB only」設計（工作包 1.43／MJ），非缺陷，不在本次接線範圍。
- **deployment 現況**：live `hwyuan-portal/backend` Deployment 原先**未設任何** `K8S_*`／`PORTAL_CLUSTER_BACKEND` → 全部走 mock（與 RF2 觀察一致）。

### 3.2 接線變更

| 檔案 | 變更 |
|---|---|
| `hwyuan-portal/backend/Dockerfile` | 於 `USER appuser` 前加入 **kubectl v1.37.3** binary（依 dpkg arch 選 amd64/arm64/arm，來源 `dl.k8s.io`；對齊集群 RKE2 apiserver v1.37），`kubectl version --client` 驗證 |
| `hwyuan-portal/deploy/lab-override/rbac.yaml` | **新檔**：ServiceAccount `backend`＋ClusterRole `hwyuan-portal-backend`＋binding。最小权限：pods get/list、pods/log get、pods/exec create、pods/attach create、pods delete、nodes get/list/patch/update、policy evictions create、poddisruptionbudgets get/list（租戶 namespace 動態建立＋node 為叢集資源，故用 ClusterRole） |
| `hwyuan-portal/deploy/lab-override/backend.yaml` | ＋`serviceAccountName: backend`；＋env `K8S_LOG_BACKEND=kubectl`、`PORTAL_CLUSTER_BACKEND=kubectl`、`K8S_EXEC_BACKEND=kubernetes`；映像换新 digest `sha256:21bf5769…`（含 kubectl 層） |
| `hwyuan-gitops/platform/portal/` | **新目錄**（gitops 補件）：`kustomization.yaml`、`namespace.yaml`、`rbac.yaml`、`backend.yaml`（與 lab-override 同步、Namespace 拆出避免重複資源）。`kubectl kustomize platform/portal/` 通過 |

> ⚠️ `hwyuan-gitops/` 本機目錄**無 `.git`**（非 git checkout），檔案已置入 working copy；commit/push 由 repo owner 處理。ArgoCD bootstrap（ApplicationSet）尚未實際套用至集群（repoURL 為 placeholder），故無即時 sync 衝突。

### 3.3 Live 驗證（port-forward 打 API）

程序：ECR 推送新映像（`hwyuan-portal-backend:rg1-20261217`）→ `kubectl apply` rbac＋backend → rollout 完成 → `kubectl port-forward svc/backend 18000:8000` → SRP 認證（test@example.com，token 僅記憶體）→ 建租戶／應用 → `kubectl run` 建真 pod（label `hwyuan.uk/app-id`、ns `tenant-<tid>`）→ 打 API。

**結果（script：`scratch/rg1_live_verify.py`）**：

| 項目 | 結果 |
|---|---|
| `GET /v1/apps/{id}/logs`（有 pod） | **200、count=18、全為真 nginx pod 日誌**（`/docker-entrypoint.sh…` 帶時間戳，0 行 `[mock]`）✅ |
| `GET /v1/apps/{id}/logs`（無 pod） | 200、0 行（kubectl `-l` 無匹配時 rc=0→空串流；**非 5xx**）✅ |
| pod 內 factory 類型 | `KubectlClusterExecutor`／`KubectlLogStreamer`／`KubernetesExecClient`（全真）✅ |
| pod 內 `kubectl get nodes` | 5 nodes（in-cluster SA＋RBAC 生效）✅ |
| 清理 | app 204、租戶刪除任務 200、namespace 已終止、DB 測試列已清 ✅ |

**過程中異常（已排除，記錄供參考）**：
1. 集群於驗證前約 55 分鐘經歷一輪抖動（多節點 pod 短暫 Unknown、`ip-172-31-6-23` 短暫 NotReady），其後自行恢復；`kyverno-svc` endpoints 短暫為空導致一次 deployment apply 被 VAP webhook（failurePolicy=Fail）超時阻擋，重試即過。
2. 首次 ECR push 回 403（瞬時），重新登入後推送成功。
3. 第一輪驗證 logs 回 502：根因為 port-forward 仍連到**舊（Terminating）pod**（無 kubectl binary）；舊 pod 退出後重跑即回真日誌。教訓：rollout 後應重啟 port-forward 再驗證。

## 4. RF2 發現①③ 的處理說明

- **① `console.hwyuan.uk/api/*` 404**：屬 frontend／nginx 代理範疇（`/api` rewrite 未設），依任务约束（RB2 正在改 frontend、不碰 `frontend/**`）**不在 RG1 範圍**，僅記錄。
- **③ `/healthz`、`/api`、`/v1/me`、`/v1/domains` 不存在**：任務書路徑與實作不符（實作用 `/health`、`/v1/tenants/me` 等）。是否补别名路徑需任務書作者確認，未擅改（涉及路由公開面，且可能與 RB2 的 frontend 改動衝突）。

## 5. 驗證總結

| # | 验收点 | 状态 |
|---|---|---|
| 1 | `GET /v1/tenants/{username}` 有測試（200/404） | ✅ 23 passed（tenants） |
| 2 | 全量 pytest | ✅ 643 passed, 0 failed |
| 3 | openapi.json 路徑數＝live | ✅ 73 paths／89 endpoints |
| 4 | 真 k8s 接線（deployment env＋RBAC＋gitops） | ✅ apply 完成、gitops kustomize 通過 |
| 5 | live 驗證 logs 回真 pod 日誌 | ✅ 18 行真日誌、0 mock |
| 6 | 未碰 frontend／auth、未改 STATUS-MATRIX | ✅ |

## 6. 遺留／建議

- `hwyuan-gitops` working copy 需由 repo owner commit/push；bootstrap ApplicationSet 套用後 `platform/portal` 會自動納管（sync＋selfHeal）。
- sqlite `/tmp/dev.db` 為 ephemeral（pod 重啟即清空）——lab 現況，非 RG1 範圍；production 化時需換持久化 DB。
- `K8S_EXEC_BACKEND=kubernetes` 已接，但網頁終端（attach）未接入 WS 路由（回 501，`k8s_exec_real.py` 現況）；exec 路徑已可用，attach 待後續工作包。
- RF2①（console 404）與 RF2③（路徑别名）移交：①歸 RB2／frontend；③需任務書作者裁決。
