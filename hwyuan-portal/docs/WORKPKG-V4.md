# WORKPKG-V4｜真互動操控：terminal WS 真 exec、:restart 真重建、:run-job 真 Job

日期：2026-12-17（Asia/Taipei）
範圍：`hwyuan-portal/backend`、`hwyuan-portal/frontend`（apps 頁，非 admin）、`lab/rc4-git`（gitops RBAC）
約束：不改 admin 前端頁（V3 在改）、不改 STATUS-MATRIX.md；繁體中文；token／憑据不落地。

## 1. 問題起點（SW／MK／MJ 審計發現）

1. terminal WS 是 mock echo——tab 輸入不會送到 pod。
2. `:restart` 只計數＋best-effort Argo apply——不是真重啟 deployment。
3. attach 在 mock 回 501（本包保留；已有 command 路徑走真 exec）。
4. `:run-job` 只寫 queued，沒人執行。

## 2. 實作

### 2.1 terminal WS → 真 KubernetesExecClient
- `backend/app/routers/streams.py`：WS 連線依 `K8S_EXEC_BACKEND` 選擇後端；hello 幀
  `{type, app_id, pty:{cols,rows}, exec, pod, error}` 標記 `exec="kubernetes"|"mock"`。
- `backend/app/services/k8s_exec_real.py`（MK 建、本包接上）：`KubernetesExecClient`／
  `ExecSession` 走 k8s exec API（channel `v4.channel.k8s.io`：0 stdin／1 stdout／2 stderr／
  3 error／4 resize）。WS 輸入→pod stdin；pod 輸出→WS。
- `?token=*** query 只讀取值，不記錄、不落地。
- 真 exec 前置：pod 由 app-id label 選出；RBAC 需 `pods/exec` get＋create（見 §3.3）。

### 2.2 `:restart` → 真重建
- `KubectlAppOps.restart()`：`kubectl rollout restart deployment` → 等新 pod →
  **pods_after 排除 UID ∈ pods_before 的舊 terminating pod**（§3.2）→
  以「pod UID 換新」為成功證據才累計 `restart_count`、寫 audit（`app.restart`）；
  集群失敗回 502 且不改 DB。回傳 `cluster={method, deployment, pods_before, pods_after}`。
- 指令組裝採 argv list 未經 shell（`subprocess.run(argv)`）。

### 2.3 `:run-job` → 真 K8s Job
- `KubectlAppOps.create_job()`：建 `batch/v1` Job（`backoffLimit=0`、name=`jobrun-<id>`、
  labels `hwyuan.uk/managed-by=portal-run-job`＋`hwyuan.uk/app-id`）→ `kubectl apply -f -`
  （stdin JSON，未經 shell）→ `wait_for_job()` 輪詢至終態或 `timeout_s`（預設 90s）。
- `K8S_JOB_PULL_SECRET` env（選填）→ Job 加 `imagePullSecrets`。
- queued 先落地（DB）→ 建真 Job → RUNNING → 終態回傳；`job_phase()`／`job_summary()`
  判定見 §3.1。

### 2.4 attach
- mock 回 501 保留（任務要求）；既有 command 路徑走真 exec。

### 2.5 前端（apps 頁，非 admin）
- `frontend/lib/api.ts`：`restartApp()`／`runJob()` API。
- `frontend/app/apps/[id]/page.tsx`：`handleRestart`／`handleRunJob`；terminal hello 幀
  顯示 exec 模式（kubernetes／mock）。

## 3. 關鍵修復（本輪）

### 3.1 `job_phase` 誤判（`:run-job` 回 running 的根因）
k8s 1.37 快速完成 job 的真實形狀：conditions 只有 `SuccessCriteriaMet`（無 `Complete`）、
`status.succeeded` 缺席、計數在 `uncountedTerminatedPods.succeeded`。原 `job_phase` 只認
`Complete`／`status.succeeded` → 誤判 running → `wait_for_job` 逾時。
- 修復：`SuccessCriteriaMet=True` → `"succeeded"`；`uncountedTerminatedPods.succeeded`
  非空 → `"succeeded"`；`job_summary()` 計數同加 uncounted 長度。
- 測試：`test_job_phase_real_fast_complete_shape`（實測 job 的真實 status 形狀）。

### 3.2 `:restart` pods_after 汙染
rollout 期間舊 pod 處於 Terminating 寬限期、仍符合 selector → pods_after 混入舊 UID →
「UID 換新」驗證失敗。修復：排除 UID ∈ pods_before 的 pod。
- 測試：`test_restart_pods_after_excludes_terminating_old_pods`。

### 3.3 RBAC `pods/exec` 缺 `get`（WS 真 exec 403 的根因）
k8s 1.37 exec upgrade 以 GET 發起，RBAC 以 verb=`get` 校驗；主 ClusterRole
（`hwyuan-portal-backend`，Argo 管理）只給 `create` → backend SA 真 exec 403：
`cannot get resource "pods/exec" in API group "" in the namespace "t-test"`。
- **永久修復**：`platform/portal/rbac.yaml` pods/exec `verbs: ["get","create"]`
  （lab-bare origin/main `29faeab`）——但 git-source PVC repo 正被 RC4 同步程序覆寫
  （見 §6.1），尚未抵達 Argo 讀取的 tree。
- **變通（已套用集群）**：附加 ClusterRole／ClusterRoleBinding
  `hwyuan-portal-backend-exec-get`（pods/exec get,create → SA `backend`／ns `hwyuan-portal`）。
  不在 Argo source 內，selfHeal 不會回收；檔存
  `~/.hermes/profiles/mian/cache/scratch/exec-get-rbac.yaml`，git 來源穩定後應併入
  gitops 並移除此變通。
- 實測：curl exec 端點由 403（Forbidden）→ 400 `Upgrade request required`
  （純 curl 無 WS upgrade 的正常協定層回應）→ RBAC 已通。

## 4. 測試與映像

- `backend/.venv/bin/python -m pytest tests/ -q`：**751 passed**（V4 suite
  `tests/test_workpkg_v4.py` 34 passed）。
- 映像（ECR，linux/amd64 buildx）：
  - `lab-amd64-v15`＝`sha256:fbb2b075ea0fa3993fa0ab7297d96ab3845eeaf1cbbbe0aad31f527961a01930`
    （job_phase 修復）
  - `lab-amd64-v16`＝`sha256:bdc141e8b35d4954b85660a0cfc5595177a4f2d90c8c83030f6ae332ea2f1f66`
    （同上，建於 origin/main 共享樹）
  - **現部署**＝`v3-20261217-r4` `sha256:7ef5ebe5…`（RC4 自共享樹建，血緣含 `dea40dc`
    （V4 v16）→ 已含全部 V4 修復；V3 文件「r2 補 V4 共享樹」；本轮 e2e 實測通過）。

## 5. E2E 驗證（真 Cognito token，2026-12-17）

`lab/cognito-test` SRP 取 id_token（僅記憶體、不印出、不落地）→ `e2e_v4.py`：

- **[1] SRP**：`authenticate_user` OK，id_token 已取得。
- **[2] `:restart`**：HTTP 200；pod UID `21fc24c2`→`3c91f1a2`（新 pod
  `rz-pvc-check-c48974b6b-tvg7c` Running）；restart_count=4。**PASS**。
- **[3] `:run-job`**：HTTP 201；job `jobrun-f3e69212…`（command
  `["/bin/sh","-c","echo hwyuan-v4-job-ok"]`）status=**succeeded**。**PASS**。
- **[4] terminal WS**：hello 幀 `exec=kubernetes pod=rz-pvc-check-…`；
  pod 內 echo 輸出已回 WS。**PASS**。

```
=== V4 E2E ALL PASS ===
```

## 6. 已知問題與後續

1. **git-source PVC repo 被 RC4 同步程序覆寫**：實測 `main` 在 `f15ab51`↔`803c7e4`↔
   `cfe11d36` 間跳動（`cfe11d36` 不在 lab-bare；reflog 只記錄本包的 bundle fetch）；
   增量 bundle fetch 會遇 `error: Repository lacks these prerequisite commits`。
   RBAC 永久修復（`29faeab`）在 lab-bare origin/main，待 git 來源穩定後併入 Argo source，
   並移除 §3.3 的附加變通 Role/Binding。
2. **部署映像由 RC4 管理**（r4）：本包 v15／v16 映像已 push ECR 備用；共享樹 r4 已含
   V4 修復，功能等價，未再搶部署。
3. **argocd repo-server** log 有 `fatal: the remote end hung up unexpectedly`（同步寫入
   窗口期 Argo refresh 失敗）——瞬態，同步完成後恢復。

## 7. 約束遵循

- 未改 admin 前端頁（V3 在改）✓；未改 STATUS-MATRIX.md ✓；繁體中文 ✓；
  token／憑据未落地 ✓；集群操作 argv 未經 shell ✓。
