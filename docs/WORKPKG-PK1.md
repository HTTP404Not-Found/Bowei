# WORKPKG-PK1：n8n Deployment 被 Kyverno `tenant-images` 拒——根因調查（唯讀）

日期：2026-12-18｜調查者：Hermes subagent（PK1）｜KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`

## 結論（TL;DR）

**被拒的不是 policy 問題，也不是 gitops 與線上不同步——是那次失敗的 sync 用的是舊 values。**

失敗 operation（2026-12-17T20:45Z，retry #5）的 `syncResult.source` 快照顯示當時 Argo app 的 helm parameters 是：

```
image.repository = n8nio/n8n        ← Docker Hub 裸 repo，非 ECR 前綴
image.tag        = latest           ← tag 參照，無 digest
```

渲染出的 image 字串為 `n8nio/n8n:latest`，**同時違反兩條規則**：非平台快取 ECR 前綴（mirrorRe 不匹配）、非 `tenants/<tenant>/` repo、且無 `@sha256:` digest。namespace `t-c8818350d02170d02680` 以 `t-` 開頭（守衛不放行）、`ecrConfigured=true`（WORKPKG-GB 已填真實 ECR 值，enforcement 生效）→ CEL `containers.all(...)` 為 false → Deny。**policy 行為完全正確。**

其後 app spec 已更新為 ECR + digest（annotation `hwyuan.uk/app-spec`，task 1.38），**目前 sync 已成功**：

- `status.sync=Synced`、`operationState.phase=Succeeded`（"successfully synced"）
- 線上 Deployment `c8818350d02170d02680--n8n` 已存在，image = `175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/n8nio-n8n@sha256:94a60f09...`（python 實測 mirrorRe 匹配 True）
- PolicyReport（2026-12-17T20:50:55Z background scan）：`tenant-images → pass`

Parent 看到的 `OutOfSync/health Missing` + denied operationState 是**過時狀態**（失敗 operation 的残留訊息，retryCount=5 已耗尽）。

## 調查過程與證據

### 1. 線上 ValidatingPolicy vs gitops 檔

`kubectl get validatingpolicy tenant-images -o yaml` 與 `hwyuan-gitops/policies/kyverno/tenant-images.yaml` 逐欄比對：

| 欄位 | 結果 |
|---|---|
| validationActions / matchConstraints | 完全相同 |
| variables（tenant/mirrorRe/tenantRe/ecrConfigured） | 字串完全相同 |
| validations expression/message | 語意相同（唯一差異：live 因 `>-` folded scalar 多一個空白行，CEL 等價） |

→ **線上＝gitops，policy 版本不是原因。**

matchConstraints 只列 `pods`，但 Kyverno autogen 自動產生 Deployment/DaemonSet/StatefulSet/ReplicaSet/Job/CronJob 的對應 config（見 `status.autogen`），webhook 規則已覆蓋 `apps/v1 deployments` 等 → **Deployment 確實會被 match**，這也非原因。

### 2. Webhook `vpol.validate.kyverno.svc-fail-e94d8fa6`

存在於 `validatingwebhookconfiguration/kyverno-resource-validating-webhook-cfg`（failurePolicy=Fail, timeout=10s），rules：`pods` + `apps/{daemonsets,deployments,replicasets,statefulsets}` + `batch/{cronjobs,jobs}`，CREATE/UPDATE。與 tenant-images 的 autogen targets 一致。（同 cfg 另有 7720f24a、410986a5 兩個同形 webhook，分屬其他 vpol policy。）

### 3. 被拒物件全貌

- App：`argocd/c8818350d02170d02680--n8n`，dest namespace `t-c8818350d02170d02680`，helm `charts/generic-app` @ `10feacc`。
- 失敗 sync 的 syncResult：Service=Synced、IngressRoute=Synced、**Deployment=SyncFailed（denied）**。
- 用同一組「当前」values 对本机 `charts/generic-app`（revision 10feacc）跑 `helm template`：只渲染出 **1 個 container**（`app`），無 initContainers、無 sidecar、無 dind → 「image 清單多一個容器」假設排除。
- 失敗 operation 的 source 快照（舊 values）渲染即 `n8nio/n8n:latest` → DENY（python regex 實測）。

### 4. 事件／報告

- `kubectl -n t-c8818350d02170d02680 get events`：n8n 無 admission  denied 事件（Deployment 已成功建立）；同 namespace 的 `--app` app 有歷史 `FailedCreate` 事件，但那是 **VAP `tenant-image-source`**（ValidatingAdmissionPolicy，另一條政策）在 revision 10feacc 修正前拒的，與 n8n／Kyverno vpol 無關。
- PolicyReport `01ef32db-...`（Deployment c8818350d02170d02680--n8n）：`tenant-images=pass`、`windows-validate=pass`、`shared-pool-mutate-cel=fail（mutation is not applied，背景掃描，另一問題）`。

### 5. 與 nextcloud 對照

`c8818350d02170d02680--nextcloud` Deployment：單一 container `app`，image `.../docker-hub/library-nextcloud@sha256:9dc6...`，結構與 n8n 現在完全同構，policyreport `tenant-images=pass`。**兩者現在無差異**——差異只存在於「n8n 失敗那次 sync 的舊 values vs nextcloud 一直是 ECR+digest」。

### 6. CEL 逐條判定（失敗那次）

| 條件 | 值 | 效果 |
|---|---|---|
| `!namespace.startsWith('t-')` | false（ns 是 t- 開頭） | 守衛不放行 |
| `!ecrConfigured` | false（正則無 REPLACE 佔位字） | 守衛不放行 |
| `containers.all(image.matches(mirrorRe) \|\| matches(tenantRe))` | **false**（`n8nio/n8n:latest` 兩條都不匹配） | ← **失敗點** |

## 修法建議

1. **无需改 policy、无需改 chart**——policy 與 chart 都正確。根因是 app values 曾為 Docker Hub tag 參照；已修正為 ECR+digest 且 sync 成功。
2. 若 parent 看到的仍是 OutOfSync/Missing：對 app 下 `argocd app sync` 或等 automated sync（selfHeal=true）刷新即可；failure 訊息只是舊 operationState 残留。
3. **真正的剩餘阻塞**：n8n Pod 現在 `Pending`，原因是 `FailedScheduling`（shared pool 6 節點：2 台 Insufficient cpu、3 台 node affinity/selector 不符、1 台 taint）＋cluster-autoscaler 未觸發扩容——與 admission 無關，属容量/排程問題（建議開獨立 workpkg）。
4. 防呆建議（可選）：app-reconciler 在產生 helm values 時應拒绝非 `175827184138.dkr.ecr.*` 前綴或無 digest 的 image.repository/tag 組合（在送進 Argo 前就擋掉，避免重演「先建 app 後被 admission 拒」的循环）。
5. 顺带观察：`shared-pool-mutate-cel` 对该 Deployment 背景掃描報 `mutation is not applied`（fail）——不挡 admission，但若该 mutate 政策期望注入 mutation（如 runtimeClass/labels），值得另案确认。

## 驗證声明

- 全程唯讀：僅 `kubectl get/describe`、`git show/log`、本机 `helm template`（渲染到 temp dir，未動叢集）。
- 正則判定以 python `re` 實測（mirrorRe/tenantRe × 3 個 image 字串）。
- 线上 policy 與 gitops 檔以程式逐欄 diff（僅 folded-scalar 空白差異）。
