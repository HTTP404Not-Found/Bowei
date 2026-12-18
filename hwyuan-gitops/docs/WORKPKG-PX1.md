# WORKPKG-PX1：部署 PN1——backend 新映像＋RBAC（pods/jobs delete）＋pod-cleanup CronJob

日期：2026-12-18（台北） commit：`fe4e866`（gitops）
狀態：**完成並驗證（§6）**——admin「清理」按鈕（dry-run→execute）真可用

## 1. 背景

PN1 代碼已寫好但未部署：`backend/app/services/pod_cleanup.py`＋`app/jobs/pod_cleanup.py`
＋`routers/admin.py` 的 `POST /v1/admin/cleanup`＋frontend `admin/page.tsx` 清理區
＋`gitops platform/pod-cleanup/` CronJob。PX1 目標＝把成果真正上線：

1. backend 映像重建（含 pod_cleanup 模組）→ ECR → gitops digest 更新 → ArgoCD sync。
2. RBAC：lab backend SA 因 BZ5 收窄無 delete 權（`auth can-i delete pods` → no），
   cleanup 端點在 backend pod 內以 kubectl 跨 ns 删除，候選可落在任何非系統 ns
   （含非租戶 ns），per-tenant Role（Kyverno `portal-tenant-rbac`）覆蓋不到
   → delete 必须回到集群級 ClusterRole。
3. `platform/pod-cleanup/` CronJob 入 gitops（专属 `pod-cleanup` SA＋ClusterRole
   `hwyuan-pod-cleanup`，不复用 backend SA——PN1 原設計）。

## 2. 代碼完好性驗證（build 前 gate）

- `python -m compileall app` → exit 0（有其他 PR 包 in-flight 改 backend，先驗無壞）。
- `.venv/bin/python -m pytest tests/test_pod_cleanup.py -q` → **13 passed**。
- 映像內驗證：`docker run --rm --platform linux/amd64 <image> python -c 'import app.services.pod_cleanup'`
  → `module ok 3600`（服務與 CronJob 共用的模組確在映像內）。

## 3. backend 映像

- `docker buildx build --platform linux/amd64 -t …/hwyuan-portal-backend:px1-20261218 --push .`
  （`hwyuan-portal/backend/Dockerfile`；layer 快取命中，45s 完成）。
- **digest**：`sha256:aac2647c5ca6174f5875e99921393afc31d8c19b863d85f91de60c2b4bf01520`
  （manifest list；ECR tag `px1-20261218`）。

## 4. gitops 改動（commit `fe4e866`）

| 檔 | 改動 |
|---|---|
| `platform/portal/backend.yaml` | image digest 447118e4…→aac2647c…（PX1 映像） |
| `platform/portal/rbac.yaml` | ClusterRole `hwyuan-portal-backend`：pods ＋`delete`；新增 batch/jobs `get/list/watch/delete`（cleanup 規則 4）；apps/replicasets、statefulsets、daemonsets＋replicationcontrollers 唯讀 `get/list`（規則 2 孤兒檢查只验证 owner 存在性）。頭部註解第 8 點記錄取捨：僅限 cleanup 四條規則所需，nodes patch／secrets／applications 等其他 BZ5 收窄項不動 |
| `platform/pod-cleanup/`（新入 git） | PN1 原 untracked：cronjob.yaml＋kustomization.yaml。CronJob image 由 `:latest`（舊映像，會 ModuleNotFoundError）钉选为 `px1-20261218`；`POD_CLEANUP_DRY_RUN=false`（PN1 原設計：每 30 分鐘實刪一輪） |

另同步 `hwyuan-portal/deploy/lab-override/backend.yaml` digest（該檔為未接線快照，
實際生效來源是 gitops；見 WORKPKG-BZ5 註）。frontend 不在 gitops（見 §5）。

ApplicationSet `platform`（generator `platform/*`）自動生成 Application
`platform-pod-cleanup`（automated prune＋selfHeal），无需手动建 Application。

## 5. ArgoCD sync 坑：push 後 4 分鐘無動靜 → hard refresh

push `fe4e866` 後 ~4 分鐘，`platform-portal` 仍追舊 revision（991cfb1）、
appset 未生成新 Application（repo 輪詢延遲）。解法（無 argocd CLI 時）：

```bash
kubectl -n argocd annotate application platform-portal argocd.argoproj.io/refresh=hard --overwrite
kubectl -n argocd annotate applicationset platform argocd.argoproj.io/refresh=hard --overwrite
```

annotate 後 ~15s 內：portal sync 到 fe4e866（backend Deployment Recreate 換新 pod）、
`platform-pod-cleanup` 生成且 Synced/Healthy。

frontend 清理區：running 映像 `pf1-20261218` 與 lab-override 所指 `pj1-20261218`
（05:08 build）都早於 PN1 前端改動（page.tsx 05:42）→ bundle 無清理區。
用 `scripts/build-frontend.sh px1-20261218`（含 3 個 Cognito build-arg）重建＋
`kubectl set image` 部署（frontend 為手動 kubectl 管，不在 ArgoCD）。

## 6. 驗證結果（全部通過）

| 項 | 結果 |
|---|---|
| backend pod | `backend-5f6d54986c-*` 1/1 Running，image `…backend:px1-20261218`（digest aac2647c…） |
| `/health` | 200 |
| RBAC（as `hwyuan-portal/backend` SA） | `can-i delete pods` → **yes**；`can-i delete jobs.batch` → **yes**；`get jobs.batch` → yes |
| `POST /v1/admin/cleanup {"dry_run":true}`（port-forward svc/backend 18000＋admin token） | **200** `{"dry_run":true,"candidates":[],"deleted":[],"errors":[],"audit_log_id":"56c76672…"}`——errors 空陣列＝`get pods -A`／`get jobs -A` 跨 ns 讀取全部成功（RBAC 生效的直接證據）；候選空＝lab 集群現時無 >1h Failed/Succeeded、孤兒、卡 Terminating、失敗 Job |
| 反例：無 token | **401** |
| audit | `GET /v1/admin/audit-logs` 最前一筆 `action=admin.cleanup`（actor＝operator sub） |
| CronJob | `platform-pod-cleanup` app Synced/Healthy；cronjob `pod-cleanup` 已建（schedule `*/30 * * * *`、SA `pod-cleanup`、image `px1-20261218`） |
| frontend 清理區 | 見 §7 |

**只做 dry-run 驗證，无任何实际删除发生**（CronJob 排程实删属 PN1 原设计，首轮
*/30 自動跑；如需觀察期可把 cronjob.yaml `POD_CLEANUP_DRY_RUN` 改 true）。

## 7. frontend 清理區驗證（通過）

- running 映像 `pf1-20261218` 與 lab-override 所指 `pj1-20261218`（05:08 build）都早於
  PN1 前端改動（page.tsx 05:42）→ bundle 無清理區。用 `scripts/build-frontend.sh
  px1-20261218`（含 3 個 Cognito build-arg）重建：digest
  `sha256:915db89a1510582a39db6980dba714268337dfb9116da6a899aa801dbf4d270c`。
- `kubectl set image deploy/frontend`（frontend 不在 ArgoCD，手動管）→ rollout 成功。
- bundle 驗證：admin page chunk `page-f9ddaff07de3d5da.js` 含「殭屍 Pod 清理」區
  （`cleanup-dryrun-btn`「預覽清理清單」／`cleanup-execute-btn`「執行清理（N 筆）」／
  `cleanup-table`／`cleanup-summary`／`cleanup-errors` testid）；API 路徑
  `/v1/admin/cleanup` 在共用 chunk `621-ac30a9021cff566e.js`（`lib/api.ts` 的
  `runCleanup()`，page chunk import 它）。
- lab-override `frontend.yaml` image 同步改 px1-20261218（防文件與集群漂移）。

## 7b. CronJob 首輪實刪（通過）

`pod-cleanup` 首個排程 2026-12-18 06:30（台北）觸發：Job `pod-cleanup-29959110`
**Complete 1/1**（46s）——證明 `px1-20261218` 映像內 `python -m app.jobs.pod_cleanup
--once` 可跑（無 ModuleNotFoundError）、专属 SA＋ClusterRole `hwyuan-pod-cleanup`
的真實 kubectl 路徑通。`POD_CLEANUP_DRY_RUN=false` 為 PN1 原設計（每 30 分鐘實刪）；
如需觀察期把 cronjob.yaml 該 env 改 `true`。

## 7c. 插曲：lab session 中途停止（已恢復）

驗證 frontend 期間 lab session 到期（全部 EC2 stopped、ECR `GetAuthorizationToken`
被 `voc-cancel-cred` explicit deny）。处置（依 aws-learner-lab skill 流程）：
`awsacademy start`（XDG_CONFIG_HOME=…/bot-desktop/xdg，同 watchdog 路径）刷新creds
→ `awslab-sync` → `ec2 start-instances`（6 台）→ 等 SSM agent Online → 重建
SSM port-forward tunnel（`AWS-StartPortForwardingSessionToRemoteHost`，控制節點
i-089739bd5c907ece9 私網 172.31.8.178:6443 → 本機 16443；私網 IP 跨 stop/start
不變，kubeconfig `tls-server-name` 无需改）→ 6 nodes 全 Ready → 完成 frontend
部署與重驗（backend dry-run 重打仍 200）。

## 8. 坑與備註

1. **坑①（ArgoCD）**：git push 後 Application 未必即時追新 revision（本例 4 分鐘
   未動）；`argocd.argoproj.io/refresh=hard` annotation 可強制 hard refresh。
2. **坑②（BZ5 取捨）**：PX1 把 pods/jobs delete 加回集群級 ClusterRole，與 BZ5
   「收窄」方向相反——理由：cleanup 候選跨 ns（含非租戶 ns），per-tenant Role
   無法覆蓋。範圍刻意僅限 cleanup 所需（pods delete、jobs get/list/watch/delete、
   owner 資源唯讀）；nodes patch 等其余收窄不动。CronJob 路徑另用专属 SA，
   即使 backend SA 将来再收窄，CronJob 仍可跑。
3. **坑③（frontend 不在 gitops）**：frontend Deployment 由 `deploy/lab-override/
   frontend.yaml`＋手動 `kubectl set image` 管（PF1/PJ1 同款）；改 frontend 映像
   后须同步该档，否则文件与集群漂移（本次 pj1 档 vs pf1 集群即漂移实例）。
4. CronJob 的 `ecr-pull` imagePullSecret 已存在（backend 同用），无需新建。

## 9. 回滚方式

- backend：`platform/portal/backend.yaml` image digest 改回 `447118e4…` → sync。
- RBAC：revert `fe4e866` 中 rbac.yaml 改动（或 `kubectl` 直接改回 ClusterRole）。
- CronJob：删 Application `platform-pod-cleanup`＋从 appset generator 排除
  （或 `kubectl delete -k platform/pod-cleanup/`）＋git revert。