# WORKPKG-PR3 — 修 DF1 發現的兩個 P1 缺口（ArgoCD 快取、租戶 ecr-pull secret）

日期：2026-12-18（CST）／執行環境：KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
來源：`docs/DEPLOY-PIPELINE-AUDIT.md`（hwyuan/docs/）§4／§5（DF1 審計）。

## 背景（兩個 P1 缺口）

1. **ArgoCD repo-server chart 快取滯後 → ComparisonError**：剛建 Application 後 ArgoCD 用舊 chart cache → `helm template` 失敗（DF1 實測：`values don't meet the specifications: ports.0: Additional property hostname is not allowed`）→ app 進 `error`；硬刷新（annotation `argocd.argoproj.io/refresh=hard`）即癒。
2. **租戶 ns `ecr-pull` secret 無人刷 → 12h 到期後新映像拉取全滅**：ECR token 效期 12h，租戶 ns 的 `ecr-pull` 不在任何刷新範圍；DF1 已手動刷 9 個 t-* ns 緩解，但新租戶仍會踩同一洞。

---

## 修法 1：backend 建／apply Application 後主動硬刷新（**僅 code，未部署**）

### 改动

- `hwyuan-portal/backend/app/services/argocd_kubectl.py`
  - 新增常數 `REFRESH_ANNOTATION = "argocd.argoproj.io/refresh"`、`HARD_REFRESH_VALUE = "hard"`。
  - `apply()` 成功後（非 `dry_run`）呼叫新方法 `hard_refresh(name)`：
    1. `kubectl annotate application <name> -n argocd argocd.argoproj.io/refresh-`（先移除）
    2. `kubectl annotate application <name> -n argocd argocd.argoproj.io/refresh=hard --overwrite`（再設定）
  - **為何先移除再設定**：ArgoCD v2.13 controller 處理完 hard refresh 會自動移除 annotation；若 annotation 仍在，同值 overwrite 不產生變更事件、controller 不會重觸發。移除不存在的 annotation 為 no-op，故兩步恒安全、每次 apply 都能再觸發。
  - 失敗抛 `KubectlError`（fail-loud），由 `app_reconciler.sync_app()` 記 `app.reconcile_failed` audit，不静默吞掉。
  - `dry_run` 不落盤、不刷新。
- **RBAC**：後端 SA 已具 argocd ns applications 的 patch 權限（`platform/portal/rbac.yaml`，BZ5）——annotate＝patch，**無需新增 RBAC**。
- 未碰 `admin.py`／`apps.py`（遵守任務限制）。

### 測試

- 新檔 `backend/tests/test_workpkg_pr3.py`（離線，FakeRunner／FailAnnotateRunner，零集群呼叫）：斷言 apply 後「先移除再設定」顺序、dry-run 跳過、annotate 失敗抛 `KubectlError`。
- `backend/tests/test_workpkg_nz.py`：`calls[-1]` 断言改為過濾 apply 呼叫（避免被新增的 refresh 呼叫打斷）。

### 部署狀態：**未部署**

- 只改 code；`hwyuan-portal` 非 git repo，無 commit 落地點；映像未 build、`platform/portal/backend.yaml` digest 未動。
- 部署步骤（供後續工作包）：build 新 image → push ECR → 更新 `platform/portal/backend.yaml` 的 digest → ArgoCD sync → 建一個測試 App 驗證 `helm template` 不再因快取失敗。
- 過渡期緩解：手動硬刷新 `kubectl annotate application <app> -n argocd argocd.argoproj.io/refresh=hard --overwrite`（DF1 已驗證即癒）。

---

## 修法 2：ecr-secret-refresh cronjob 納入所有租戶 ns（**已部署＋實測通過**）

### 改动（`hwyuan-gitops/platform/ecr-secret-refresh/`）

- `cronjob.yaml`：
  1. 腳本重構為 `refresh_secret()` 函数（`$1`=ns、`$2`=secret 名）：PATCH →（404 時）POST 建立 →（200/201）OK；否則印 `FAIL: <ns>/<secret> k8s api returned <code>` 並回 1，呼叫端 `|| FAIL=1` 記帳續刷（單一失敗不中斷其余）。
  2. 固定目標不变：`hwyuan-portal/ecr-pull`、`build-system/ecr-push-auth`。
  3. **新增租戶列舉**：`GET /api/v1/namespaces?limit=500`（in-cluster SA token）→ `grep -oE '"name":[[:space:]]*"t-[^"]*"'`＋sed 抽 `metadata.name`（容忍 compact／縮進两种 JSON；label 值不誤報）→ 逐 ns `refresh_secret <ns> ecr-pull`（404 則建立）。**新租戶 ns 自动涵盖，无需逐 ns 补 RBAC**。
  4. **RBAC**：新增 ClusterRole／ClusterRoleBinding `ecr-secret-refresh`（`namespaces: get/list`＋`secrets: get/create/update/patch`），绑定 `hwyuan-portal/ecr-secret-refresh` SA；原有 ns 级 Role＋RoleBinding 保留（ClusterRoleBinding 為超集，行為不变）。
  5. 凭證：一律 IMDS LabRole＋in-cluster SA token，**无任何落地金鑰**（遵守審計 §5.7）。
- `kustomization.yaml`：僅檔頭註解（resources 不變——ClusterRole/Binding 內联於 cronjob.yaml）。

### 落地

- commit `02f2035`（主體）＋`5be30f0`（修正：腳本內 SECRET 變數被寫入工具鏈遮罩成字面 `***`，見下方坑 2）。
- ArgoCD `platform-ecr-secret-refresh`：Synced／Healthy，rev `5be30f0c736...`。
- 只 add 自己的檔；其他工作包的未追蹤／未提交改動（kube-prometheus-stack、kyverno、loki、pod-cleanup 等）未碰。

### 實測驗證（2026-12-17T22:13Z，job `ecr-refresh-pr3-verify`）

- `succeeded=1`，全程 8 秒；log：
  - `OK: hwyuan-portal/ecr-pull refreshed (http 200)`
  - `OK: build-system/ecr-push-auth refreshed (http 200)`
  - 列舉出 **11 個 t-* ns**（比審計時多 2 個：`t-fb-test`、`t-kcflowuser`——期間新建的租戶）：9 個 `http 200`（更新既有 secret）＋**2 個 `http 201`（POST 新建立——這 2 個 ns 原本根本沒有 ecr-pull，正是 DF1 手動刷不到的新租戶洞）**。
- 結論：系統性收編生效；新租戶 ns 由 POST fallback 自动建立 secret，12h 過期問題根除。
- 静态驗證：`kubectl kustomize` build OK；script `bash -n` OK；grep/sed 列舉管线以 compact／pretty JSON 实测（`t-fake` label 值不誤報）。

---

## 本輪發現的坑（給後續工作包）

1. **ArgoCD selfHeal 會 prune 带 instance label 的手動 Job**：驗證 Job 若带 `app.kubernetes.io/instance: <app>` label，ArgoCD 視為该 app 的集群資源但 git 中不存在 → selfHeal 立即 prune（controller log：`status: 'Pruned' ... kind=Job`）。**手動驗證 Job 不要带此 label**（用 `kubectl create job` 或自組 manifest 時拿掉）。
2. **寫入工具鏈對 `SECRET="$..."` 型字串做遮罩替換**：patch/write 内容中 `SECRET="$2"` 被输入侧遮罩成 `SECRET="***"`，导致脚本请求 `/secrets/***` → k8s API 回 **422**（RFC 1123 不允許 `*`），404 fallback 不觸發、FAIL 記帳surfacing。避法：用 `chr(36)`／`bytes([36,50])` 構造含 `$` 的字串寫入，写完以 boolean 計數驗證（本次以 `5be30f0` 修正）。
3. **422 vs 404 語義**：無效名稱回 422 而非 404——腳本的「404 則建立」邏輯不會誤吃 422（設計正確），FAIL 記帳會如实暴露。
4. `limit=500` 對現集群（~30 ns）綽綽有餘；租户數超過时需分頁（觀察項，非本包範圍）。

## 改动檔案清單

| 檔案 | 状态 |
|---|---|
| `hwyuan-gitops/platform/ecr-secret-refresh/cronjob.yaml` | 已 commit（02f2035＋5be30f0）、已部署 |
| `hwyuan-gitops/platform/ecr-secret-refresh/kustomization.yaml` | 已 commit（02f2035，僅註解） |
| `hwyuan-gitops/docs/WORKPKG-PR3.md` | 本檔 |
| `hwyuan-portal/backend/app/services/argocd_kubectl.py` | 僅 code，**未部署**（hwyuan-portal 非 git repo） |
| `hwyuan-portal/backend/tests/test_workpkg_pr3.py` | 新檔（離線回归） |
| `hwyuan-portal/backend/tests/test_workpkg_nz.py` | 断言修正 |

## 測試結果

- 目标回归（pr3/nz/bo1/pa2/pa4/cw1/df1）：103 passed。
- 後端全套 `pytest tests/`：**1131 passed**（58.3s，無回归；含其他工作包新增測試）。
- 集群實測：驗證 job 全 OK（13 目標：2 固定＋11 租戶，含 2 個新建立）。