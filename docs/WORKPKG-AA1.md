# WORKPKG-AA1｜1.31／1.38／1.49 集群內 RBAC＋env 收尾

- **日期**：2026-12-17（Asia/Taipei）
- **範圍**：STATUS-MATRIX 1.31（portal-api 骨架）、1.38（應用 CRUD 與 app-reconciler）、1.49（信任分級與檢舉）三列的「集群內 RBAC＋env 缺失」殘留（Y1 第十三版註記，承 WORKPKG-UA7 §2.5／§5.1／§5.2）。
- **红线遵守**：STATUS-MATRIX.md 未改；未寫入任何金鑰／憑據（token 僅存 0600 檔、密碼僅存程序記憶體）。
- **結果**：三列的集群內接線全部補齊並 live 驗證通過（真 token API 測試＋真集群标签下發）。

## 一、現況查證（動手前）

| 項目 | 查證結果 |
|---|---|
| ClusterRole `hwyuan-portal-backend`（集群實態＝gitops `platform/portal/rbac.yaml`） | 有 pods/nodes/deployments/services/namespaces(get,list,create)/traefik 等；**無** `argoproj.io/applications`、namespaces **無 patch**、**無 secrets** |
| backend Deployment env（23 個） | `ARGOCD_BACKEND=direct` 已有；`TRUST_SYNC_BACKEND` **完全不存在**；`ARGOCD_REPO_URL` 不存在 |
| 程式 factory | `app_reconciler.get_argocd_client()`（memory/kubectl/kubernetes/direct）、`trust.get_namespace_label_syncer()`（memory/kubernetes）皆已實作完毕，只欠 RBAC＋env |
| 集群基態 | git-daemon（git-source ns）供 `git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`；AppProject `default` destinations `*/*`；租戶 ns `t-test` 存在；argocd ns 無 managed-by Application |

## 二、變更內容

### 2.1 `platform/portal/rbac.yaml`（gitops，ClusterRole `hwyuan-portal-backend`）

1. **＋`argoproj.io/applications`：`get,list,create,update,patch,delete`**（1.38）
   - `KubectlArgoCDClient` 以 kubectl 子程序對 argocd ns 的 Application CR 做 CRUD。
   - `patch` 為必要：`kubectl apply` 對**既有**物件走 PATCH（update 路徑）；初版漏列，第二個 commit 補上（live 驗證 PATCH 路徑時确认）。
   - 未採 UA7 §5.1 的 Role＋RoleBinding（argocd ns 收窄）替代方案：本集群沿用单一 ClusterRole 慣例；權限僅一種資源、無萬用字元。
2. **namespaces：`get,list,create` → ＋`patch`**（1.49）
   - `trust_k8s.py` 以 strategic-merge-patch 下發 `hwyuan.trust-level` 标签到租戶 ns。
3. **＋`secrets`：`get,list`**（最小唯讀）
   - UA7 §2.5 缺口清單之列。現有程式碼路徑未讀 k8s Secret 物件（`:run-job` 只把 `K8S_JOB_PULL_SECRET` 名稱寫入 imagePullSecrets，由 kubelet 拉取）；此為 pull secret 存在性檢查／未來 registry 憑證流預留，**不含** create/update/delete（can-i 实測 create=no）。

### 2.2 `platform/portal/backend.yaml`（env）

| env | 变更 | 用途 |
|---|---|---|
| `ARGOCD_BACKEND` | `direct` → **`kubectl`** | 1.38 真 Argo CD client（KubectlArgoCDClient）集群內接線；承 UA7 §5.1 |
| `ARGOCD_REPO_URL` | **＋** `git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git` | Application source repoURL（與 platform-portal Application 同源；未設會 fail-loud） |
| `TRUST_SYNC_BACKEND` | **＋** `kubernetes` | 1.49 信任标签真下發（patch_namespace）；承 UA7 §5.2 |

### 2.3 git 交付（W7d／X1 做法）

- 工作樹 `lab/rc4-git/work`：分支 `aa1`（基點＝pod repo HEAD `c6a3280`）→ commits **`da5643c`**（RBAC＋env 收尾）＋ **`baa64bd`**（applications ＋patch）。
- `git bundle` → `kubectl -n git-source cp` → pod 內 `git fetch /tmp/aa1*.bundle aa1:refs/heads/main`（两次均 FF：`c6a3280..da5643c`、`da5643c..baa64bd`）。
- 并行包 AA6 的 `9ee4e11`（ServiceMonitor fix）交錯其間，FF 鏈仍保持線性：`c6a3280→da5643c→9ee4e11→baa64bd`；pod repo main＝本地 main＝`baa64bd`，已核对一致。
- Argo CD `platform-portal` auto-sync → **Synced／Healthy @ `baa64bd`**；backend Deployment（Recreate）重啟，新 pod `backend-5d7865f9bc-h7j58` Ready、0 restarts。

## 三、驗證（全部實測）

### 3.1 部署態

- 新 pod env：`ARGOCD_BACKEND=kubectl`、`ARGOCD_REPO_URL=git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`、`TRUST_SYNC_BACKEND=kubernetes`（printenv 实測）。
- ClusterRole 实態：`namespaces|get,list,create,patch`、`applications|get,list,create,update,patch,delete`、`secrets|get,list`。
- `kubectl auth can-i`（backend pod 內、自身 SA）：applications create/list/delete/get/update **yes**；namespaces patch **yes**；secrets list **yes**、create **no**（最小权限符合預期）。
- `kubectl kustomize platform/portal/` render OK。

### 3.2 1.38 Argo CD 路徑（真 token API）

真 token：`test@example.com`（租戶測試帳號，SRP 隨機密碼重设後登入；access_token 存 `lab/tenant-token.txt` 0600、sub `28e123b0-…`＝DB tenant `test`）。经 port-forward `svc/backend:8000`：

| 步驟 | 結果 |
|---|---|
| `GET /v1/apps` | **200**（token 有效） |
| `POST /v1/apps`（name=aa1-argocd, image=traefik/whoami:v1.10.2, plan=shared-mini） | **201**，app id `7b969738…` |
| Application CR `test--aa1-argocd`（argocd ns） | 存在：label `hwyuan.uk/managed-by=app-reconciler`、annotation `hwyuan.uk/app-spec`（含 image/replicas/values）、source repoURL＝git-daemon、targetRevision=main、dest `t-test`、project=default、**syncPolicy 空（手動 sync，不自动部署）** |
| `PATCH /v1/apps/{id}`（replicas 1→2） | **200**，CR annotation 同步更新 → **patch verb 実証** |
| `DELETE /v1/apps/{id}` | **204**，CR NotFound、managed-by list 清空 |
| audit | `app.create`／`app.delete` 入帳；**無** `app.reconcile_failed`（sync_app best-effort 鉤子成功路徑） |

### 3.3 1.49 TRUST_SYNC＋信任分級（真服務路徑、集群实態）

OTP 经 MockSmsSender 只記記憶體（不外出），故在 backend pod 內走真实服務函式路徑（與 `phone/start`→`phone/verify` 端點同鏈）：

1. `start_phone_verification(tenant test, +886…)` → OTP 自攔截訊息取出（6 位）。
2. `verify_phone_code` → **trust `new`→`standard`**（合法 1.49 升级流程）。
3. `sync_tenant_trust`（`TRUST_SYNC_BACKEND=kubernetes`）→ **集群实態**：`t-test` ns 标签出现 `hwyuan.trust-level=standard`（read_namespace 实測＋assert）。
4. audit：`abuse.phone_verified {trust_upgraded: true}`、`trust.label_synced {labels: {hwyuan.trust-level: standard}, reason: phone_verified_upgrade}`。

### 3.4 未跑項

- pytest 未重跑：本包**零產品程式碼改動**（僅 gitops YAML），UA7 基線 695 passed 不受影響。

## 四、決策與取捨

1. **`ARGOCD_BACKEND` direct→kubectl**：1.38 的矩陣殘留是「portal 後端真實 Argo CD client 接線未驗」；direct 是 V1 過渡路徑（V1b E2E 已驗證、留為回退）。依 UA7 §5.1 建議切 kubectl 後，真 Argo CD client 成為集群內 production 接線。
   - **回退方式**：backend.yaml 改回 `value: "direct"` 即恢復 V1b 路徑（一行 env）。
   - **語義差异**：kubectl 路徑手動 sync——建 Application ≠ 部署資源；direct 路徑 apply 即真部署。
2. **既有 direct 部署 apps 的 DELETE 殘留**：现存 `v1b-e2e-b`、`z2demo102429`（RUNNING，direct 部署、無 Application CR）。切换後对其 DELETE 会走 kubectl 路徑（CR 不存在→`--ignore-not-found` 成功）但**不會**清掉其 Deployment/Service/IngressRoute。属既有测试殘留，未代为清理（各包 own app 原則）。
3. **secrets get/list**：依任務指示與 UA7 §2.5 缺口清單補上，唯讀最小集合；注記「預留」性質，避免後續包誤認已有讀取路徑。
4. **Application source 無 chart path**（repo 根、`ARGOCD_CHART_PATH` 未設）：租户 app 若真被 sync 會因根目錄無 chart 而失敗——手動 sync 下不影響接線驗證；租户 app 的實際部署鏈（chart 入 gitops）属後續工作包（1.57 等）範圍。

## 五、狀態变化／副作用（如實記錄）

- tenant `test` trust_level **new→standard**（合法 1.49 流程；測試帳號，非生產用戶）。
- `t-test` ns 新增标签 `hwyuan.trust-level=standard`。
- `test@example.com` 密碼已隨機重设（僅存程序記憶體；token 存 `lab/tenant-token.txt` 0600、1h 有效）。
- gitops main 前進 `da5643c`、`baa64bd`（與并行 AA6 `9ee4e11` 交錯、FF 鏈線性）；pod repo 與本地一致。
- 測試殘留：git-daemon pod `/tmp/aa1*.bundle`、backend pod `/tmp/aa1_trust_test.py`（與 W7d／X1 慣例一致，留存）。

## 六、矩陣影响（供整合包參考，本包未改矩陣）

- **1.31**：「集群內 RBAC 缺失（applications／namespaces patch／secrets）」→ 已補齐并 can-i 实測。
- **1.38**：「真實 Argo CD client 接線未驗」→ 集群內 production 接線（kubectl backend）＋真 token CRUD 全鏈验证；V1b E2E（direct 路徑）证据保留為回退路徑验证。
- **1.49**：「集群內 TRUST_SYNC＋env 缺失」→ `TRUST_SYNC_BACKEND=kubernetes`＋namespaces patch＋真标签下發验证（含信任分級 new→standard）。
- 是否升等由整合包（Y1 类）判定。

## 七、关键 identifiers

- commits：`da5643c`（RBAC＋env）、`baa64bd`（＋patch）；基點 `c6a3280`；并行 AA6 `9ee4e11`。
- 新 backend pod：`backend-5d7865f9bc-h7j58`（image digest 未变 `1603f503…`，X1 -build）。
- 測試 app：`aa1-argocd`／id `7b969738815f4d1489f3a3ad1509cf9a`／CR `test--aa1-argocd`（已删）。
- token sub：`28e123b0-30c1-70c4-4a31-5ce4291e0ace`（tenant `test`）。
