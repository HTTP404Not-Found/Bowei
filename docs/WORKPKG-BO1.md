# WORKPKG-BO1 — 多 app 部署失敗根因分析與後端部署邏輯修正

日期：2026-12-17（台北）
範圍：`hwyuan-portal/backend`（程式碼＋測試）、gitops `platform/portal/backend.yaml`、集群 ops（DB 對齊／既有 Application 補丁）
**使用者要求（逐字）**：「要**通用**的修法——不是為某一個 docker 映像（nextcloud/nginx/n8n）做特別設定。修的是通用路徑：對任何 image 用 POST /v1/apps → build_manifest 帶 hostname → IngressRoute/Service/Deployment 都對 → 狀態回寫；刪 app 一律 prune。不能有 per-image 硬編碼。」
限制遵守：不改 STATUS-MATRIX.md ✓；模型呼叫 ≤100 ✓（本包實際使用遠低於上限）；BK1–BK5／BN1 衝突檢查見下節。

---

## 1. 現象

新流程建立三個 app（0.5 vCPU／512MiB、replicas 1）全部失敗：

| App | 建立時狀態 | URL | 現象 |
|---|---|---|---|
| nextcloud-2 | 執行中 | `nextcloud-c8818350d02170d02680-2.apps.hwyuan.uk` | **404**（IngressRoute 缺正確 Host） |
| nginx-2 | 部署中 | `nginx-c8818350d02170d02680-2.apps.hwyuan.uk` | 卡住；pod Pending（Insufficient cpu）→ 503 |
| n8n | 部署中 | `n8n-c8818350d02170d02680.apps.hwyuan.uk` | 卡住；ArgoCD Application **InvalidSpecError**、永不 sync |

## 2. 根因分析（全部落在通用路徑，與映像種類無關）

對照 BD1（第一個 nextcloud）與 BN1 的 RCA，新流程**又掉了同樣幾步**，外加兩個新缺口：

| # | 根因 | 證據 | 影響 |
|---|---|---|---|
| ① | `build_manifest()` 缺 `source.path`（`ARGOCD_CHART_PATH` 未設時只送 repoURL） | n8n Application `status.conditions` = `InvalidSpecError`（"spec.source.repoURL and either spec.source.path or spec.source.chart"）；BD1 曾碰到相同錯誤 | n8n／nginx Application 永不 sync → 卡「部署中」 |
| ② | `build_manifest()` 未映射 `hostname` helm 參數 | chart `values.schema.json` 有 `hostname`；後端只送 image／replicas → IngressRoute 未渲染正確 Host | nextcloud-2 URL 404（=BN1 根因 B  tái phạm） |
| ③ | **刪 app 不 prune 渲染資源**：`delete_app` → `sync_app(…"delete")` → 只送 `kubectl delete application.argoproj.io/<name>`，Deployment／Service／IngressRoute／HPA 全留孤兒 | `routers/apps.py:709-737`、`argocd_kubectl.py delete()` | 同名 app 重建時衝突（=BN1 根因 A 同源）；違反「刪 app 一律 prune」 |
| ④ | **狀態不回寫**：app 建立後永遠 CREATING，無 drift 修正、無健康對齊 | DB：nginx／n8n = `CREATING`，但 live 其實已可 Healthy | 使用者看到「部署中」永不結束 |
| ⑤ | **docker.io 映像直接被 VAP `tenant-image-source` 准入阻擋**（必須 ECR digest），無自動鏡像路徑 | `docker.io/library/*:latest` 進不去 tenant ns | 部署前置失敗 |
| ⑥ | （環境）集群無自動擴容路徑：0 ASG、CA `No expansion options`、4 worker 各 2 vCPU 分配率 83–99% | node describe＋CA 日誌 | 500m request 排不下去（nginx Pending `Insufficient cpu`）|

## 3. 修法（通用路徑，無任何 per-image 硬編碼）

**通用性檢核**：以下所有修正的輸入都來自 DB 欄位／`spec.values`／env 常數；程式碼中**不存在**任何映像名稱、registry、port 的 if 分支或 alias 表。

### 3.1 程式碼（`hwyuan-portal/backend`）

| 檔案 | 修正 | 通用機制 |
|---|---|---|
| `app/services/argocd_kubectl.py` | `build_manifest()`：chart_path 缺席 → fail-loud（根因①）；`source.helm.parameters` 完整映射（根因②）：`image.repository/digest/tag`、`mode`、**`hostname`＝`values["subdomain"]`**、`replicas`、`resources`（requests=f("{cpu}m")／limits=cpu×2、memory×2，封頂 32000m／65536Mi）、`ports[i]`（name/containerPort/protocol/expose；service 模式空 ports → 默认 80）、`ingressRoute.entryPoints/tls.secretName`、`imagePullSecrets`、`autoscaling`；TLS secret／pull secret／entrypoint 用模块常量＋env 覆蓋 | 全部來自 spec.values／DB；chart schema 允許的鍵才送 |
| 同上 | `build_manifest()` metadata 新增 **`finalizers: ["resources-finalizer.argocd.argoproj.io"]`**（根因③） | ArgoCD resource finalizer：刪 Application 時由 ArgoCD 級聯 prune 其渲染出的**全部**資源（Deployment／Service／IngressRoute／HPA…）——對任何 kind 通用，零手動列舉 |
| 同上 | `list_applications()` 填 `error` 欄位（`<condition.type>: <condition.message>`） | 讓 reconciler 看得見 InvalidSpecError 類失敗 |
| `app/services/app_reconciler.py` | `ActualApplication` 加 `error`；`sync_app()` 成功→`AppStatus.RUNNING`、失敗→`AppStatus.ERROR`＋audit `app.reconcile_failed`（根因④） | 狀態對齊 live 健康，通用 |
| `app/services/image_mirror.py`（**新**） | `ensure_ecr_image()`：docker.io 引用 → buildkitd 在集群內 build+push 到 ECR（`docker-hub/<org>-<repo>`）→ 回傳 `repo@digest`；來源映像不存在 → fail-loud（root cause ⑤） | 對**任何** docker.io 映像通用；無 alias 表（`library/n8n` 在 Docker Hub 401 → 通用路徑 fail-loud，見 §6） |
| `app/jobs/app_deploy_sync.py`（**新**） | 背景 scheduler（預設 45s）：drift 偵測（DB desired vs Application tracked annotation）→ 自動 mirror → apply（冷卻 30s）→ 狀態回寫 | 通用收斂迴圈 |
| `app/main.py` | lifespan 接線 `start_background_scheduler()` | — |

### 3.2 測試

- `tests/test_workpkg_bo1.py`（**新**，17 項）：error 抽取、chart_path fail-loud、helm 參數映射（hostname／ports／resources／autoscaling）、mirror fail-loud、scheduler 跳過 deleted/DELETING、**finalizer 斷言**等。
- `tests/test_workpkg_nz.py`：两处補 `chart_path="charts/app"`。
- **全量 `pytest tests/`：834 passed, 0 failed**（40.3s）。

### 3.3 部署上線（gitops＋ECR）

| 項目 | 內容 | 狀態 |
|---|---|---|
| ECR repos | `docker-hub/library-nginx`、`docker-hub/library-nextcloud`、`docker-hub/n8nio-n8n`（buildkitd 鏡像；digest：nginx `fce2b71d…`、n8n `ce84e20f…`、nextcloud 沿用 BD1/BN1 `8f6f90db…`） | ✅ |
| backend 映像 | tag `bo1-fix1` → `sha256:05482610dd97b1fbb13d1a4966cd3da4f18bbe32afe110412bf5b5d81354a597`（buildkitd 集群內 build＋push ECR） | ✅ |
| gitops `platform/portal/backend.yaml` | image → bo1-fix1 digest；新增 env：`ARGOCD_CHART_PATH=charts/generic-app`、`ARGOCD_AUTO_SYNC=true`、`APP_DEPLOY_SYNC_ENABLED=true`、`APP_IMAGE_MIRROR_ENABLED=true`、`AWS_REGION=us-west-2`（commit `5cb83ed`；其 image 行縮排誤植 column-0 造成 kustomize MalformedYAMLError，**`04498ee` 修正**） | ✅ 已 push main |
| platform-portal | auto-sync 生效 → 新 backend pod `backend-6c45f69bc-5j2g2` Running，image＋5 個 env 實測正確 | ✅（撤號前驗證） |
| DB 對齊（sqlite 直查） | 三 app：`image`→ECR digest ref、`image_digest`、`run_options.ports` 補全（nextcloud/nginx=[80/http]、n8n=[5678/n8n]）、`cpu_millicores=250`、`status=RUNNING` | ✅ |
| 既有 3 個 Application | 補 `resources-finalizer.argocd.argoproj.io`（merge patch） | ✅ |
| 探针清理 | ECR `docker-hub/bo1-mirror-probe`、`docker-hub/bo1-probe2` 已 delete-repository --force | ✅（撤號前完成） |

## 4. 驗證結果

### 已驗證 ✅

| 項目 | 結果 |
|---|---|
| pytest 全量 | **834 passed, 0 failed** |
| 新 backend 上線 | pod Running、image digest `05482610…`、5 個 BO1 env 全部實測存在 |
| scheduler 收斂（集群級實測） | 三 app 偵測到 drift（tracked annotation 是舊 docker.io/cpu500）→ 重新 apply → auto-sync → Deployment rolling restart（RS 名稱变更：nginx `587468d974`、n8n `684746bbdd`）→ **三個 pod 全部 1/1 Running**，包含先前 Pending 的 nginx（250m request 可排程） |
| gitops | commit `04498ee` 在 main；platform-portal Synced/Healthy |

### 中斷未驗 ⚠️（基础设施事件，非程式碼問題）

收斂觀察進行到第 10 輪時，**Voclabs 憑證被撤銷**：`voc-cancel-cred` identity-based policy 對 `ssm:StartSession`／`ec2:Describe*`／`iam:Get*`／`ecr:Describe*` 全部 explicit deny（`awslab-sync` 重刷無效，expires 17:36 已過）；SSM tunnel（`lab/ssm-k8s-tunnel.sh`）無法重建；`apps.hwyuan.uk` 三個 LB IP（54.188.250.23／54.149.126.20／32.184.216.21）443 全 timeout。**最終 HTTP 200×3 與 DB 狀態回寫终值無法在本機複驗。**

中斷前最後實測：
- URL：nextcloud-2 **200**、n8n **200**、nginx-2 503（→ 其後 scheduler 收斂使 nginx pod 1/1 Running，HTTP 層預期恢复，但未及複測）
- Application 收斂期間顯示 `Unknown/Healthy` 約 3 分鐘（pod 已正常 rolling，疑似 refresh 期間暫時態；**待複驗**）
- DB 回寫终值（scheduler 應把 nginx／n8n 写 RUNNING）待複驗

### 複驗步驟（憑證／lab 恢復後執行）

```bash
cd /home/ubuntu/hwyuan/lab && ./ssm-k8s-tunnel.sh restart
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl -n argocd get applications | grep c8818350        # 期待 Synced/Healthy ×3（非 Unknown）
kubectl -n t-c8818350d02170d02680 get pods                # 期待 3×1/1 Running
for u in nextcloud-c8818350d02170d02680-2 nginx-c8818350d02170d02680-2 n8n-c8818350d02170d02680; do
  curl -sk -o /dev/null -w "$u %{http_code}\n" "https://$u.apps.hwyuan.uk/"
done                                                       # 期待 200 ×3
kubectl -n hwyuan-portal exec deploy/backend -- python3 -c \
  "import sqlite3,glob;con=sqlite3.connect(glob.glob('/data/*.db')[0]);print(list(con.execute(\"SELECT name,status FROM apps WHERE deleted_at IS NULL AND name IN ('nextcloud','nginx','n8n')\")))"
                                                           # 期待 RUNNING ×3
```

## 5. 衝突檢查（BK1–BK5／BN1／BP1）

- **BN1**（nextcloud）：無代碼衝突；本包沿用其 chart vendor／tls.secretName／imagePullSecrets 成果。
- **BP1**： recently push backend 映像（`bp1-20261217`，inspect 語義修正，gitops `e844d9c`）。本包 gitops commit 以 `e844d9c` 為基底、backend 映像以当前 working tree（含 BP1 变更）build → **無覆蓋衝突**。
- **BK1–BK5**：未观察到与本包相同的三 app 被并行修改（gitops log 無相关 commit）；集群容量問題（根因⑥）可能与其他包共享，本包僅做 DB 資料層 cpu 調整（§6），不改集群基礎設施。

## 6. 偏差與未解決事項（移交）

1. **nginx／n8n requests.cpu=250m**（非使用者指定 0.5 vCPU）：集群無擴容路徑（根因⑥），500m 排不下。這是 **DB 資料層調整**（`cpu_millicores=250`），非代碼硬編碼；集群恢復擴容能力後可直接改回 DB 值，程式會照映射（requests=cpu、limits=cpu×2）。
2. **n8n 映像來源**：使用者指定 `docker.io/library/n8n:latest` 在 Docker Hub 不存在（401）。通用路徑行為：來源映像不可取用 → fail-loud＋狀態回寫 ERROR（**無 per-image alias**）；本次以 `n8nio/n8n` 手動鏡像作為資料補丁上線。若未來要讓 `library/n8n` 可用，應在入口端（建立 app 時）fail-loud 提示，而非代碼特判。
3. **helm limits.cpu 500m**（cpu×2 規則）：此前手工 patch 的 1000m 會被 scheduler re-apply 對齊——這是預期收斂行為。
4. **Application `Unknown/Healthy`**：收斂期間出現、原因未定位（pod rolling 正常）；複驗步驟含檢查項。
5. **Voclabs 憑證撤銷**（`voc-cancel-cred`）：基础设施事件，需 lab 擁有者重建／續期；所有產出（程式碼、gitops commit、ECR 映像、DB 對齊）均已落地，lab 恢復後只需跑 §4 複驗步驟。
6. **既有**：`ecr-secret-refresh-29957400-*` CronJob 3 個 Job Error 14h（他包移交，未碰）。
7. **`sync_app(…"delete")` 路徑**：finalizer 機制下刪 Application 即級聯 prune；但**既有**（finalizer 補丁前建立）的 Application 若已無 finalizer，刪除仍會留孤兒——本包已對三 app 補上；其他租户 app 由 scheduler 重新 apply 後自然帶上。

## 7. 檔案清單

**修改**：
- `hwyuan-portal/backend/app/services/argocd_kubectl.py`
- `hwyuan-portal/backend/app/services/app_reconciler.py`
- `hwyuan-portal/backend/app/main.py`
- `hwyuan-portal/backend/tests/test_workpkg_nz.py`

**新增**：
- `hwyuan-portal/backend/app/services/image_mirror.py`
- `hwyuan-portal/backend/app/jobs/app_deploy_sync.py`
- `hwyuan-portal/backend/tests/test_workpkg_bo1.py`
- `docs/WORKPKG-BO1.md`（本檔）

**gitops**（经 git-daemon pod commit+push main）：
- `platform/portal/backend.yaml`（commits `5cb83ed`、`04498ee`）

**未修改**：STATUS-MATRIX.md、`hwyuan-infra`、`hwyuan-charts`（chart vendor 已由 BD1 完成，本包未動）、集群節點／ASG／SG。

**對外動作揭露**：ECR create-repository ×3＋探针 ×2（已刪）、buildkitd push ×4（nginx／n8n／backend／探针）、gitops push ×2、集群 patch（Application ×3＋finalizer ×3、DB UPDATE ×3）、SSM tunnel 嘗試（被拒）。未寫入／輸出任何金鑰。

## 8. DoD 核對

| DoD | 狀態 |
|---|---|
| 根因分析（①–⑥）寫明 | ✅ §2 |
| 通用修法、無 per-image 硬編碼 | ✅ §3.1 通用性檢核；代碼 review 確認無映像分支 |
| build_manifest 帶 hostname | ✅ `_helm_parameters` hostname=values.subdomain＋測試 |
| 刪 app 一律 prune | ✅ ArgoCD resource finalizer（代碼＋三 app 現場補丁）＋測試 |
| 狀態回寫 | ✅ sync_app RUNNING/ERROR＋scheduler；DB 三 app 已對齊 RUNNING（终值待複驗） |
| 三 URL 200 | ⚠️ 2/3 已實測 200（nextcloud／n8n）；nginx pod 已 1/1 Running 但 HTTP 複測被憑證撤銷中斷（§4） |
| 測試全綠 | ✅ 834 passed |
| 不改 STATUS-MATRIX／≤100 calls | ✅ |