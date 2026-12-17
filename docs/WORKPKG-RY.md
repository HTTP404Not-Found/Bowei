# WORKPKG-RY｜Argo CD auto-sync 端到端補驗＋Grafana 密碼明文修正

日期：2026-12-17（Asia/Taipei）
集群：RKE2 v1.37.3+rke2r1（5 nodes Ready）｜Argo CD v2.13.3｜git source：集群內 `git-daemon`（唯讀，`git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`）
KUBECONFIG：`~/hwyuan/lab/kubeconfig.yaml`

---

## 1. 做了什麼

### 1.1 Step 4 補驗：改 repo 檔 → Argo CD 自動同步（通過）

1. 在 git source 副本 `lab/rc4-git/work/platform/test-app/namespace.yaml` 加上無害 annotation `hwyuan.lab/ry-autosync-verify: step4-20261217`。
2. commit `8da5cfa` → push 到集群內 bare repo → 以 `tar | kubectl exec` 投遞到 git-daemon pod（集群 git daemon 為唯讀，更新走集群外投遞，符合 RC4 紅線）。
3. Argo CD（automated sync，`prune/selfHeal`）自動偵測新 revision 並同步：
   - **前 rev**：`f89fed1c0ae6d4d47fd6c5336393312e84279dea`（RZ portal backend）
   - **後 rev**：`8da5cfaeb8e84beb01de0c4a3a94134e627899fa`
   - `platform-test-app`：`sync=Synced`、`health=Healthy`、`operationState.phase=Succeeded`（`startedAt=2026-12-16T18:48:26Z`、`finishedAt=2026-12-16T18:48:37Z`、automated）
   - live Namespace 上可讀到该 annotation，證明是 Argo 套用的。

### 1.2 Grafana admin 密碼明文修正（通過）

**問題**：`work/platform/kube-prometheus-stack/manifests.yaml`（helm template 渲染产物）中，Secret `kube-prometheus-stack-grafana` 含 `admin-password` base64 明文寫死在版控；三個容器（grafana、grafana-sc-dashboard、grafana-sc-datasources）的 `GF_SECURITY_ADMIN_PASSWORD`／`GRAFANA_API_PASSWORD` 都 secretKeyRef 指向它。

**修法**（commit `afbd362`）：
1. 從 git 的 Secret 定義中**刪除 `admin-password` 明文行**（保留 `admin-user`、`ldap-toml`）。
2. 三处 secretKeyRef 改指**集群外新建的 Secret `grafana-admin`**（ns `monitoring`）：以 `openssl rand` 產生 24 字元隨機密碼，用 `kubectl create secret generic grafana-admin --from-literal=admin-password=*** `grafana-admin` Secret 直接打入集群，**密碼未進版控**（符合「未寫入任何金鑰到版控」紅線）。
3. 順带移除 admission hook Job（`kube-prometheus-stack-admission-create/patch`）的 `ttlSecondsAfterFinished: 60`——這是 RC4 時期 sync 卡在 `waiting for completion of hook batch/Job/...` 的真因：Job 完成後 60 秒被回收，Argo 觀察不到完成事件而永久等待。移除後 Job 留存、hook batch 正常收斂。

### 1.3 同步過程發現並修正：巨型 CRD 超出 annotation 上限（通過）

**問題**：kps App 同步時 6 個 CRD（`alertmanagerconfigs`／`alertmanagers`／`prometheusagents`／`prometheuses`／`scrapeconfigs`／`thanosrulers`.monitoring.coreos.com，單文件 621–859KB）apply 失敗：
`metadata.annotations: Too long: may not be more than 262144 bytes`。
根因：Argo CD client-side apply 會把整個 manifest 塞進 `kubectl.kubernetes.io/last-applied-configuration` annotation，超過 256KB 上限。

**第一次嘗試（失败、已回滾）**：commit `4da52f9` 在 ApplicationSet template 加 app 級 `ServerSideApply=true`。結果 K8s 1.37 的 `status.terminatingReplicas` 新欄位不在 Argo 2.13.3 的 schema 內，15/31 個 App 直接 `ComparisonError: field not declared in schema`，全部同步癱瘓。

**最終修法**（commit `1dd139b`）：回滾 app 級 SSA，改為**只对 6 個巨型 CRD 加 per-resource annotation** `argocd.argoproj.io/sync-options: ServerSideApply=true`。其余資源維持 client-side apply，不受 K8s 1.37 新欄位影響。

### 1.4 最終收斂狀態

- `platform-kube-prometheus-stack`：`sync=Synced`、`health=Healthy`、`operationState=Succeeded`（`startedAt=19:33:41Z`、`finishedAt=19:35:36Z`、syncRevision=`1dd139b`）。
- 全部 31 個 App **ComparisonError 歸零**。
- live Secret `kube-prometheus-stack-grafana` 的 keys 只剩 `admin-user`、`ldap-toml`（明文已自集群移除）。
- 新 Grafana pod `kube-prometheus-stack-grafana-86bf46685c-98dll`：`3/3 Running`、0 restarts（舊 pod 的 readiness 逾時降級一併消除）。
- `grafana-admin` Secret 未被 prune（非 App 管理資源，符合预期）。
- admission ValidatingWebhookConfiguration `kube-prometheus-stack-admission` 存在且正常。

### 1.5 Grafana 登入驗證（通過）

经 `kubectl port-forward svc/kube-prometheus-stack-grafana 13000:80`：

| 測試 | 結果 |
|---|---|
| `POST /login`（admin＋新隨機密碼，来自集群 Secret） | **HTTP 200** `{"message":"Logged in","redirectUrl":"/"}`（0.8s） |
| `POST /login`（錯誤密碼） | HTTP 401（正確拒絕） |
| 带登入 session cookie `GET /api/org` | **HTTP 200** `{"id":1,"name":"Main Org.",...}` |

---

## 2. 改了哪些檔

| 檔案 | 变更 | commit |
|---|---|---|
| `lab/rc4-git/work/platform/test-app/namespace.yaml` | 加 Step 4 驗證 annotation | `8da5cfa` |
| `lab/rc4-git/work/platform/kube-prometheus-stack/manifests.yaml` | 刪 `admin-password` 明文；3 处 secretKeyRef → `grafana-admin`；刪 2 行 `ttlSecondsAfterFinished: 60`；6 個巨型 CRD 加 per-resource SSA annotation | `afbd362`、`1dd139b` |
| `lab/rc4-git/work/bootstrap/applicationset-platform.yaml` | 加 app 級 `ServerSideApply=true`（`4da52f9`）→ 因 ComparisonError 回滾（`1dd139b`），最終與 RC4 原版一致 | `4da52f9`＋回滾 |
| 集群內（非版控） | 新建 Secret `monitoring/grafana-admin`（隨機密碼，僅存集群） | — |

git 歷史（新→舊）：`1dd139b` → `4da52f9` → `afbd362` → `64a0bfd`(RP) → `8da5cfa` → `f89fed1`(RZ)。RP 的 `64a0bfd` 仍在祖先鏈中，無遺失。

**未改**：`STATUS-MATRIX.md`、`hwyuan-gitops/` 原始目錄。

---

## 3. 是否通過驗證

**通過。**

- [x] Step 4：改 repo → commit → push → Argo CD 自動 Synced＋OperationState Succeeded，前後 rev 已記錄（§1.1）。
- [x] Grafana 密碼：版控無明文、改由集群外 Secret 引用、App Synced/Healthy/Succeeded（§1.2、§1.4）。
- [x] Grafana 可登入：新密碼 HTTP 200、錯誤密碼 401、session API 200（§1.5）。
- [x] 紅線：未改 STATUS-MATRIX.md、未改 hwyuan-gitops/ 原始目錄、未寫入任何金鑰到版控。

### 遗留事項（非本包範圍，供后续包參考）

1. `platform-external-secrets` 的 CRD `clustersecretstores.external-secrets.io` 有**同型**「Too long」apply 錯誤（App 本身仍 Synced/Healthy，CRD 已存在集群中）；建议用与本包相同的 per-resource SSA annotation 处理。
2. `platform-alb-controller`、`platform-argocd` 為 OutOfSync/Missing（RC4 既有問題，本包未動）。
3. `platform-kyverno`（hook 等待中）、`platform-traefik`／`platform-traefik-admin`（Progressing）、`platform-metrics-server`（apply 錯誤）属其他包範疇。
4. Grafana 新密碼僅存於集群 Secret `monitoring/grafana-admin`；需要時以 `kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d` 讀取。本地暫存副本已銷毀（shred）。
