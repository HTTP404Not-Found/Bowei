# WORKPKG-BZ5 — portal backend RBAC 收窄（P1）

日期：2026-12-17（Asia/Taipei）
執行：hermes-bz5（agent@hwyuan.uk）
狀態：**完成並驗證通過**（GitHub main `7ba650b`，ArgoCD Synced）

---

## 1. Review 發現（收窄前）

review 目標：`hwyuan-portal/deploy/lab-override/rbac.yaml` L38-79（該檔為未接線副本，實際生效的是 GitOps repo 內 `platform/portal/rbac.yaml`，兩者規則同源）。

live 現行 RBAC（收窄前）：

| 物件 | 內容 | 問題 |
|---|---|---|
| ClusterRole `hwyuan-portal-backend` | pods get/list/**delete**、pods/log、pods/exec **create**、pods/attach、**nodes get/list/patch/update**、PDB+evictions、deployments/replicasets/jobs/services/ingressroutes/**applications** CRUD、namespaces RLCU、**secrets get/list** | 近乎全叢集：任何 ns 的 pod 都可 exec/attach/delete；nodes 可 patch/update（cordon/drain）；secrets 可讀 |
| ClusterRole `hwyuan-portal-backend-exec-get` | pods/exec get+create（label `hwyuan.uk/managed-by: portal-v4-workaround`） | V4 為補 exec upgrade 以 verb=get 校驗而手動新增的 workaround，**不在 git**，造成 live≠repo drift |
| ClusterRoleBinding ×2 | 均綁 SA `hwyuan-portal/backend` | — |

backend 實際需要的操作（程式碼實證）：

- `k8s_app_ops.py`：delete pod（restart，L129-130/L507/L516）、create_job（run-job，L526-540）、deployments/replicasets/services/ingressroutes CRUD（direct_deploy V1b L250-269 明確依賴 apps/deployments delete）
- `k8s_exec*.py` / `cluster_executor.py`：pod exec（terminal）、attach（BR1）
- `node_sync.py` L185 / `admin.py` L123：跨 ns `kubectl get pods`（唯讀）
- `argocd_kubectl.py` L247：`applications.argoproj.io` CRUD @ **argocd ns**（38 個 Application 全在 argocd ns）
- `buildkit_executor.py` L86/L117：`build-system` ns pods get/list + exec（buildkitd）
- `tenants.py` / `trust_k8s.py`：creates ns `t-<user>`、patch ns labels（namespaces create/patch）
- CronJob（ecr-secret-refresh 等） uses **专屬 SA**，不受 backend 收窄影響
- 无任何代碼路径读取 k8s Secret（grep 確認）→ secrets get/list 移除安全

## 2. 設計

### 2.1 ClusterRole `hwyuan-portal-backend`（收窄至最小集）

```yaml
rules:
- apiGroups: [""]            # 列出/建立/標記 ns（_ensure_namespace、trust_k8s）
  resources: [namespaces]
  verbs: [get, list, create, patch]
- apiGroups: [""]            # nodes 唯讀（node_sync）
  resources: [nodes]
  verbs: [get, list, watch]
- apiGroups: [metrics.k8s.io]
  resources: [nodes]
  verbs: [get, list]
- apiGroups: [""]            # 跨 ns pods 唯讀（node_sync/admin 巡檢）
  resources: [pods]
  verbs: [get, list, watch]
```

cluster-scoped 資源（namespaces/nodes）無法下放，保留最小 verbs；**pods delete/exec/attach、deployments、jobs、services、ingressroutes 全部移出 ClusterRole**，改由每租戶 ns 的 Role 覆蓋（见 2.2）。

### 2.2 每租戶 ns Role — Kyverno GeneratingPolicy `portal-tenant-rbac`

新檔 `policies/kyverno/portal-tenant-rbac.yaml`（`policies.kyverno.io/v1` GeneratingPolicy，v1.20 Stable）：

- **trigger**：namespaces CREATE/UPDATE ＋ `matchConditions`：`object.metadata.labels["platform.hwyuan.uk/tenant"]` 存在（Exists 過濾；repo 內無一致 tier label 可用）
- **generate[].template**（`interpolate: cel`，注入 `(( object.metadata.name ))`）：雙文件 YAML → Role `hwyuan-portal-backend` ＋ RoleBinding（綁 SA `hwyuan-portal/backend`），label `hwyuan.uk/managed-by=portal-tenant-rbac`
- Role 規則（= 旧 ClusterRole 的租戶操作部分，逐條对應程式碼路徑）：

| resource | verbs | 用途 |
|---|---|---|
| pods | get,list,watch,delete | restart（delete pod）、terminal 前置 |
| pods/log | get | logs 功能 |
| pods/exec | get,create | terminal（exec upgrade 以 verb=get 校驗，V4 實證；create 為 POST 路徑保留） |
| pods/attach | get,create | BR1 attach |
| deployments | get,list,watch,create,update,patch,delete | direct_deploy V1b、restart |
| replicasets | get,list,watch | 部署狀態查詢 |
| jobs | get,list,watch,create,patch,update | run-job |
| services | get,list,create,update,patch,delete | direct_deploy |
| ingressroutes (traefik.io) | get,list,create,update,patch,delete | direct_deploy |

- **evaluation**：`generateExisting: enabled`（回填既有 14 個帶 tenant label 的 ns）＋ `synchronize: enabled`（人工誤改/誤刪 downstream Role 由 Kyverno 還原）＋ `admission: enabled`（未來新 ns 建立/加 label 即生成）

### 2.3 節點操作拆出 — ClusterRole `hwyuan-portal-nodeops`（刻意不綁）

```yaml
rules:
- apiGroups: [""]
  resources: [nodes]
  verbs: [get, list, watch, patch, update]   # cordon/uncordon/drain
- apiGroups: [policy]
  resources: [poddisruptionbudgets]
  verbs: [get, list, watch]
- apiGroups: [policy]
  resources: [evictions]
  verbs: [create]
```

**未綁任何 SA**（`nodeops bindings to backend SA: NONE`）。任務要求「節點操作拆出去（留最小集）」→ CR 保留為最小集，future 若需 rebalance 功能再綁 dedicated SA（見 §5 取捨）。

### 2.4 特定 ns 靜態 Role（寫死於 `platform/portal/rbac.yaml`）

| ns | Role `hwyuan-portal-backend` | 理由 |
|---|---|---|
| `argocd` | argoproj.io applications CRUD | 38 個 Application 全在 argocd ns（argocd_kubectl.py） |
| `build-system` | pods get,list,watch ＋ pods/exec get,create | buildkitd exec（BG1/buildkit_executor.py） |

各附 RoleBinding 綁 backend SA。

### 2.5 Kyverno 自身 RBAC 補授 — `policies/kyverno/kyverno-gp-rbac.yaml`

部署 GP 時遭遇**兩層** kyverno SA 權限阻塞（helm 預設 `kyverno:background-controller:core` 不足，參見 kyverno/kyverno#7353）：

1. **缺 get/list/watch**：background-controller 無法读取下游 ns 的既存 roles/rolebindings → log 洗版 `cannot get resource "roles" ... in the namespace "t-*"`，生成 0 個。
2. **缺 escalate/bind**：補授後改報 `is attempting to grant RBAC permissions not currently held: {pods [delete]}, {pods/exec [get create]}, {services CRUD}, {deployments CRUD}, {jobs ...}, {ingressroutes ...}` — K8s RBAC 防提權檢查要求建立者自身持有被授權限，或具備 `escalate`(on roles)／`bind`(on rolebindings)。

解法：**附加** ClusterRole `kyverno-gp-rbac-grant` ＋ CRB 給 `system:serviceaccount:kyverno:kyverno-background-controller`（不改動 helm 擁有的 core role，避免 ArgoCD drift 衝衝）：

```yaml
verbs: [get, list, watch, create, update, patch, delete, escalate, bind]
resources: [roles, rolebindings]   # 僅 namespaced；無法借此提權至集群級
```

## 3. 變更清單（GitHub `HTTP404Not-Found/hwyuan-gitops` main）

| commit | 檔案 | 内容 |
|---|---|---|
| `ef1593f` | `platform/portal/rbac.yaml` | ClusterRole 收窄＋nodeops 拆出＋argocd/build-system 靜態 Role |
| `ef1593f` | `policies/kyverno/portal-tenant-rbac.yaml`（新，133 行） | GeneratingPolicy 每租戶 ns 下發 Role/RoleBinding |
| `ef1593f` | `policies/kyverno/kustomization.yaml` | 登記新檔 |
| `fb584ee` | `policies/kyverno/kyverno-gp-rbac.yaml`（新）＋ kustomization | kyverno SA 補授 roles/rolebindings get/list/watch… |
| `7ba650b` | `policies/kyverno/kyverno-gp-rbac.yaml` | verbs 加 escalate/bind |
| （本 commit） | `docs/WORKPKG-BZ5.md` | 本文件 |

另：**live 刪除** workaround ClusterRole＋CRB `hwyuan-portal-backend-exec-get`（V4 手動產物、不在 git；功能已由每 ns Role 的 pods/exec get+create 收編）。

## 4. 驗證證據（2026-12-17，KUBECONFIG=lab/kubeconfig.yaml）

部署：`platform-portal`、`platform-kyverno-policies`、`platform-kyverno` 全部 **Synced @ `7ba650b`**。

### 4.1 生成結果

- `kubectl get role,rolebinding -l hwyuan.uk/managed-by=portal-tenant-rbac -A` → **28 個**（14 ns × Role+RoleBinding）：t-test、t-hn-test、t-kb-test、t-kcflowuser、t-ll-test、t-ua12、t-ua9--argowave、t-ua9--wave、t-fb-test、t-hf-test、t-c8818350d02170d02680、fb-ctl-net、iq-demo、iq-dind-test
- t-test Role rules dump 與設計完全一致（§2.2 表）
- **生命週期實測**：create ns `bz5-lifecycle-test`（無 label）→ 15s 後無 Role ✓；`kubectl label ... platform.hwyuan.uk/tenant=...` → 30s 內 Role+RoleBinding 生成、`can-i get pods/exec → yes` ✓；delete ns → downstream 隨 ns 清除、計數回 28 ✓

### 4.2 can-i 矩陣（--as=system:serviceaccount:hwyuan-portal:backend）

**必須拒绝（全部 no ✓）**：

| 檢查 | 結果 |
|---|---|
| `patch nodes` / `update nodes`（任務指定） | **no** ✓ |
| `create pods/eviction -n t-test` | no ✓（已拆入 nodeops，未綁） |
| `get secrets -n t-test` | no ✓（已移除） |
| `delete pods -n kube-system` | no ✓ |
| `create pods/exec -n kube-system` | no ✓ |
| `get applications.argoproj.io -n t-test` | no ✓（靜態 Role 僅 argocd ns） |

**必須允许（全部 yes ✓）**：get/delete pods、get pods/log、get pods/exec、get pods/attach、patch/delete/create deployments、get replicasets、create jobs、delete services、create/delete ingressroutes（均 -n t-test）；get nodes、get/patch/create namespaces、get pods（cluster，跨 ns 唯讀）；get pods＋create pods/exec -n build-system；create applications -n argocd。

> ⚠️ **kubectl can-i 子資源quirk**：`can-i create pods/exec` 回 no，但這是 kubectl 忽略子資源、改查父資源 `pods` 的 create（Role 未授）所致；Role 實含 `pods/exec [get,create]`（rules dump 為證），且 **live exec 實測 rc=0**（見 4.3）——以 live 實測為準。

### 4.3 live 功能實測（刪除 workaround CR 之后，--as=backend SA）

| 功能 | 測試 | 結果 |
|---|---|---|
| logs | `kubectl --as=$B logs rz-pvc-check-... -n t-test` | rc=0 ✓ |
| terminal | `kubectl --as=$B exec -n t-test <pod> -- true` | **rc=0** ✓ |
| terminal(buildkit) | `kubectl --as=$B exec -n build-system buildkitd-... -- true` | **rc=0** ✓ |
| attach | `kubectl --as=$B attach -n t-test <pod>` | 連接建立（顯示 recording banner），rc=124 為測試端 5s timeout 切斷交互会話，屬预期 ✓ |
| restart | `delete pod --dry-run=server` | `deleted from t-test namespace (server dry run)` ✓（授權通過） |
| run-job | `create job --dry-run=server`（busybox） | 到达 Kyverno `tenant-images` admission 才被子資源政策拒（映像須來自平台 ECR＋digest）→ **RBAC 已通過**；can-i create jobs.batch → yes ✓ |
| delete | `delete pod` / `delete deployment --dry-run=server` | 均 `deleted ... (server dry run)` ✓ |
| patch | `patch deployment --dry-run=server` | `patched (server dry run)` ✓ |
| ns 管理 | `create ns --dry-run=server` | `created (server dry run)` ✓ |

### 4.4 健康檢查

- backend pod：`backend-868f6c8cf4-z82p6` Running 1/1、restarts=0
- `nodeops bindings to backend SA: NONE` ✓（節點寫操作已拆出且未授權）
- workaround CR/CRB：NotFound（已刪除）✓
- kyverno background-controller log：无 RBAC error

## 5. 已知取捨與風險

1. **rebalance（cordon/uncordon/drain）功能中斷**：nodes patch/update 已自 backend SA 移除，`hwyuan-portal-nodeops` CR 刻意未綁 → `cluster_executor.py` 相關端點将回 502（DB 不變）。任務驗證清單未含 rebalance；若需恢復，建立 dedicated SA（如 `hwyuan-portal/nodeops`）并綁 nodeops CR，由后端以该 SA 执行（需代碼改動，另案）。
2. **新 ns 競態**：`_ensure_namespace` 创建 ns → GP 異步生成 Role（實測 ≤30s）。创建后立即对同一 ns 做 pod 操作可能短暂 403，重試即成功（實測生命周期測試中 label→生成→can-i yes 链路正常）。租戶建立流程（DB 寫＋ns 创建）與生成之间本就有秒級间隔，實際影響極小。
3. **secrets get/list 已移除**：grep 確认 backend 无读取 k8s Secret 路径；原檔注释自承為 AA1 预留。若未來需要，應改為 per-ns Role 而非恢復集群級。
4. **三个非租戶 ns 也被生成 Role**（fb-ctl-net、iq-demo、iq-dind-test 带 `platform.hwyuan.uk/tenant` label）：无害（backend 不对其做寫操作），且符合 label 语义；若需排除，收緊 matchConditions 為 `t-*` 前缀（CEL：`object.metadata.name.startsWith('t-')`）。
5. **synchronize=true**：generated Role 為 Kyverno 所有，人工 kubectl 修改会被還原（防 drift）；如需临时调整請改 GP 模板并經 git 提交。

## 6. 與 BR1／BZ3／BG1 的互補關系

- **BR1**（attach 修復）：每 ns Role 含 `pods/attach [get,create]`，live attach 連接建立 ✓
- **BG1**（buildkit）：build-system 靜態 Role 含 pods get/list＋exec get/create，live exec rc=0 ✓。BG1 文檔中引用的 `hwyuan-portal-backend-exec-get` workaround CRB 已過时（本包刪除），功能由靜態 Role＋每 ns Role 覆蓋
- **BZ3／trust_k8s**：namespaces patch 保留于 ClusterRole，ns label 寫入不受影響 ✓
- 旧 ClusterRole 的跨 ns pods 唯讀保留 → node_sync/admin 巡檢不受影響 ✓

## 7. 回滾方式

```bash
cd <gitops-clone> && git revert 7ba650b fb584ee ef1593f   # ArgoCD selfHeal 自動恢復旧 ClusterRole
# 如需恢復 V4 workaround（不建议）：
kubectl apply -f - <<'EOF'
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: hwyuan-portal-backend-exec-get
  labels: {hwyuan.uk/managed-by: portal-v4-workaround}
rules:
- apiGroups: [""]
  resources: [pods/exec]
  verbs: [get, create]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: hwyuan-portal-backend-exec-get
roleRef: {apiGroup: rbac.authorization.k8s.io, kind: ClusterRole, name: hwyuan-portal-backend-exec-get}
subjects:
- kind: ServiceAccount
  name: backend
  namespace: hwyuan-portal
EOF
```

注：回滾 ClusterRole 后每 ns Role 仍在（多余但无害）；如需完全還原請一并刪除 GP `portal-tenant-rbac`。

## 8. 指令備忘（踩過的坑）

- GeneratingPolicy 短名：`kubectl gpol`（`namespacedgeneratingpolicies`=`ngpol`）；`gp` 不是合法短名
- GP template 内 CEL 變數為 `object.*`（trigger 資源），與 admission 型政策的 `request.object.*` 不同
- kyverno CLI：PATH 上為 v1.19.2（无法驗證 GeneratingPolicy 新类型）；v1.20.0 在 `~/.hermes/profiles/mian/cache/scratch/he-cli/kyverno`
- 驗證用 `kubectl apply --dry-run=server` 可同时通過 kyverno webhook 的 CEL 编譯檢查
- `kubectl auth can-i` 对子資源（pods/exec 等）的 create 判定不可靠（查父資源）；以 live 實測為準