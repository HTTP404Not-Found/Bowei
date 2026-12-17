# WORKPKG-BZ7｜compose/stacks 真部署＋deploy 非同步 202

日期：2026-12-17（Asia/Taipei）
環境：KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml；集群 v1.37.3+rke2r1

## 一、Review 問題（起點）

1. `POST /v1/stacks` 只寫一筆 Stack status=active，**沒有 Deployment**；`/v1/stacks:convert` 只對映參數（stacks.py L128-143），不會實際部署。
2. direct 模式在 API 請求裡**同步等 rollout 最久 90 秒**（direct_deploy.py L46），請求會 hangs。

## 二、做了什麼

### 後端（真部署管線）
- **新增 `backend/app/services/stack_deploy.py`**（背景部署 worker）：
  - Stack 狀態機：`pending → deploying → running / error`（Deployment 記錄：`pending → deploying → succeeded / failed`）。
  - compose 輸入 → `compose_convert` 轉 services 參數（與 services 輸入同一條路）。
  - 每個 service：image mirror（docker.io → 平台 ECR `docker-hub/...`，digest pin，符合 tenant-images VAP）→ 建立 ArgoCD Application（**與商店部署同一條 argocd_kubectl 路**）→ fan-out 命名 `<tenant>--<stack>-<service>` → ns `t-<username>` → 健康輪詢（240s）→ 更新狀態。
- `models.py`：新增 `StackDeployment` model（stack_deployments 表，main.py 啟動時自動建表）。
- `schemas.py`：`StackCreate`（`services` 或 `compose` 二選一）、`StackCreateAccepted`（202 契約）、`StackDeploymentOut`、`StackServiceIn`（cpu_millicores 50–32000、memory_mb 64–131072、command、container_ports）。
- `routers/stacks.py`：`POST /v1/stacks` → **202** ＋ deployment id，背景 worker 跑部署；`POST /v1/stacks/{id}:deploy` → **202** 非同步重部署；`GET /v1/stacks/{id}/deployments` 回歷史；convert 保留對映。
- 新增 `backend/app/services/image_mirror.py`。
- 測試：新增 `test_workpkg_bz7.py`；更新 `conftest.py`／`test_stacks.py`／`test_workpkg_co.py`／`test_workpkg_nz.py` → **892 passed**。

### 前端
- `lib/api.ts`：createStack/deployStack 改 202 契約＋輪詢 helper。
- `app/compose/page.tsx`：部署狀態輪詢（pending→running/error）＋ deployments 列表。
- `npx tsc --noEmit`：0 errors。

### 部署（gitops）
- backend：ECR `hwyuan-portal-backend@sha256:b4c3b610d55c...f758`（tag bz7-20261217-r1）→ gitops `platform/portal/backend.yaml` → GitHub push `9286e3b` → ArgoCD `platform-portal` Synced@`973f267`（含 BZ3 平行包改動，892 tests 共存 green）→ pod `backend-868f6c8cf4-z82p6` 1/1 Running。
- frontend：**r1（`sha256:31e006b3...`）出包事故，已回溯**——build-arg 經命令列被遮罩成字面佔位符，chunk 內嵌錯誤 clientId，登入報 Invalid client id。處置：① 立即 `kubectl rollout undo` 回 `ca1-20261217` 止血（驗證 chunk 含正確 client-id、/login 200）；② 改用 `scripts/build-frontend.sh`（BM1 固化腳本，3 個 Cognito build-arg 寫在檔內、不經命令列，避免遮罩）重建 **`bz7-20261217-r2`（`sha256:1b1e388a93a5...903`）** → `kubectl set image deploy/frontend`（此 deployment 無 ownerReferences，非 ArgoCD 管理，沿 BQ1 做法）→ rollout successfully，pod `frontend-7645477459-dpsbf` 1/1 Running。驗證：chunk `690-c93be8f6432520c5.js` 含 `43imsqu445q9202lagpnidgnu1`、無遮罩佔位符、無「尚未設定 Cognito」fallback、/login 與 / 皆 HTTP 200。

## 三、驗證（真測）

| # | 項目 | 結果 |
|---|---|---|
| 1 | `POST /v1/stacks`（compose 輸入，stack `bz7e2e`） | **HTTP 202**，id=`099445005255447096ec45aa10634328`，deployment=`0aea51e8...`，status=pending |
| 2 | `POST /v1/stacks/{id}:deploy`（非同步重部署） | **HTTP 202**，deployment=`873c18ac...` |
| 3 | `POST /v1/stacks`（services 輸入，stack `bz7e2e2`，64m/128Mi） | **HTTP 202**，id=`00b849aa...`，deployment=`33213222...` |
| 4 | `GET /v1/stacks/{id}/deployments` | 200，StackDeploymentOut（status/error/image/application/ports 完整） |
| 5 | 狀態機 | pending → error 真實轉移（240s 健康逾時→failed，error 訊息完整）；running 轉移由單元測試覆蓋 |
| 6 | **`kubectl get deploy -n t-test`** | **`test--bz7e2e-web`、`test--bz7e2e2-web` 看得到** ✓ |
| 7 | ArgoCD Application | 兩個皆 **Synced**；image mirror 生效（`docker-hub/library-nginx@sha256:1e5f3c5b...`） |
| 8 | 後端測試 | pytest **892 passed** |
| 9 | 前端型別 | tsc 0 errors |
| 10 | 上線 | backend（gitops/ArgoCD）＋ frontend（kubectl set image）皆 Running |

## 四、已知阻塞（集群基礎設施問題，非 BZ7）

e2e 的 **RUNNING happy path 無法實測呈現**，根因在集群排程異常：

- BZ3 kata 收斂後，Kyverno mutation 把所有 t-* ns 的 pod 注入 nodeSelector（`kvm=true` 等 4 labels）→ 只能排到唯一 KVM 節點 `ip-172-31-6-23`（2 vCPU）。
- API 視圖：allocatable=2000m、已配置 1675m（83%）、**free=325m**；但 scheduler 對 **1m** 探针（含無 kata overhead 對照）仍判 `FailedScheduling: Insufficient cpu`。
- 已排除：scheduler 快取（重啟無效）、kubelet 预留（configz 無 cpu reservation）、terminating pod（0 個）、Succeeded/Failed pod（全算上也只 1975m）、節點 taint（無）、事件來源确認=default-scheduler。k8s v1.37.3+rke2r1 之 scheduler 容量記帳與 API 不一致，根因未明。
- **影響範圍＝全集群租户**：商店 apps（nginx/nextcloud/n8n）、by1、rz、ll-probe 等所有新 t-* pod 同樣 Pending（`NotTriggerScaleUp`）。
- 另：`t-test` 有 ResourceQuota `tenant-quota`（limits.cpu 上限 8、已用 6778m），新部署可能撞配额。
- **BZ7 管線本身已全通**：Application 建立且 Synced、deploy 在 t-test 可见、狀態機正確；待 KVM 節點容量問題解決（集群管理員／BZ3 owner），pod 排上後 stack 即會轉 running。

## 五、改動檔案清單

後端：`backend/app/services/stack_deploy.py`（新）、`backend/app/services/image_mirror.py`（新）、`backend/app/models.py`、`backend/app/schemas.py`、`backend/app/routers/stacks.py`、`backend/app/main.py`、`backend/tests/test_workpkg_bz7.py`（新）、`backend/tests/conftest.py`、`backend/tests/test_stacks.py`、`backend/tests/test_workpkg_co.py`、`backend/tests/test_workpkg_nz.py`
前端：`frontend/lib/api.ts`、`frontend/app/compose/page.tsx`
gitops：`platform/portal/backend.yaml`（image digest，commit `9286e3b`）
文件：`docs/WORKPKG-BZ7.md`（本檔）

## 六、traceability

- stack `099445005255447096ec45aa10634328`（bz7e2e）：deployments `0aea51e8f0e2495e936c8d263c31bbe3`、`873c18ac61d0430ead7835e7e4a5c843`
- stack `00b849aa92bb4457be79d12418ed1014`（bz7e2e2）：deployment `33213222796a4de8a4fc623a5e9f17bf`
- Applications：`test--bz7e2e-web`、`test--bz7e2e2-web`（Synced/Degraded-pending）
- backend image：`sha256:b4c3b610d55c3d33f6aa552a9c5607aa65d8a34d3932ae2da0677a348ec4f758`
- frontend image（最終上線，r2）：`sha256:1b1e388a93a5a58e12e44b77f8c996a8c1ddbb3903c5fe33237f6b41098c2903`（tag `bz7-20261217-r2`，經 scripts/build-frontend.sh 重建）；r1 `sha256:31e006b3407c...a65dd` 因 clientId 被遮罩成字面佔位符已報廢回溯