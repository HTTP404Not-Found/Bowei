# WORKPKG-PS1 工作報告（唯讀診斷）

> 包 PS1｜查為何「10-44 有 ~620m free」仍報 Insufficient cpu、`NotTriggerScaleUp` 原因、`shared-pool-mutate-cel` fail
> 執行時間：2026-12-17 ~22:30–22:35 UTC（2026-12-18 早上，Asia/Taipei）
> 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（kube API 經 SSM tunnel `127.0.0.1:16443 → 172.31.8.178:6443`）
> 範圍：**唯讀診斷**——全程只 `get/describe/logs/events`，未改任何集群資源（無 patch/scale/delete/label/taint/annotate）。

## 結論速覽

| 問題 | 結論 |
|---|---|
| 為何 620m free 仍 Insufficient cpu？ | **前提已過時**。10-44 現用到 **1710m/2000m（85%，free 仅 290m）**、6-23 **1615m（80%，free 385m）**。Pending pod 需 600m（gitea/ubuntu）/1100m（ubuntu3）→ 600m > 290m 且 > 385m，**「Insufficient cpu」屬實**，非 scheduler 錯誤、非 overhead 雙計。 |
| `NotTriggerScaleUp` 原因？ | **CA 搵唔到任何 ASG**（`ASG names: []`、`queried instance requirements for 0 ASGs`），且節點 providerID 係 `rke2://` 而非 `aws:///`（`wrong id`）→ 無 node group 可扩 → 理由列表空白。 |
| `shared-pool-mutate-cel` fail 意義？ | **非阻塞**。pod 仍帶 nodeSelector（FailedScheduling 已按 selector 滤走 3 節點）、Running pod 正確喺 kata 節點；`mutation is not applied` 係 `kyverno-scan` 背景掃描 artifact，**唔係** Pending 原因。真正 blocker 係 cpu 容量。 |

---

## 一、做了什麼（唯讀）

### 1. 節點 cpu 核算（scheduler 視角，任務 #1/#2）
- 方法：`kubectl describe node` 的 allocated vs 全部非終結 pod 的 `spec.containers[].resources.requests.cpu` + `spec.overhead.cpu`（kata +100m）逐節點加總。
- **10-44**：pod 加總 = **1710m** == describe `cpu 1710m (85%)` → **完全吻合，零差额**。排除咗：Terminating/殭屍 pod 佔額、initContainers、pod-level `spec.resources`、隐藏未列出 pod、overhead 雙計。
- **6-23**：describe `cpu 1615m (80%)`。
- 両節點 allocatable 均 `2 (2000m)` → free **290m（10-44）/ 385m（6-23）**。

### 2. Pending pod 實際需求（正確 JSON key，任務 #1）
- `gitea` / `ubuntu`：container `app` req `500m` + overhead `100m` = **600m**
- `ubuntu3`：container req `1`（1000m）+ overhead `100m` = **1100m**
- 600m > 290m（10-44 free）且 > 385m（6-23 free）；1100m 更大 → **兩節點都塞唔落任何一個 pending pod** → `2 Insufficient cpu` 正確。
- （備註：先前子代理腳本用錯 key `c.get("requests")` 令 request 讀成 `None`，係工具 bug；改用 `resources.requests.cpu` 後数與 describe 吻合。）

### 3. FailedScheduling event 時效（任務 #2）
- 最新 event `lastTimestamp=2026-12-17T22:31:21Z`（量測時 now≈22:31）→ **fresh，非 stale message**。scheduler 而家仍係咁報，訊息同任務描述一致（`1 untolerated taint, 2 Insufficient cpu, 3 node affinity/selector`）。

### 4. 當前排程結果（pod churn 佐證）
- `nginx`（600m）已 **Running on 10-44**、`ubuntu5`（600m）**Running on 6-23** → 佢哋喺容量尚可時排入，**消費咗原本 620m 嘅 headroom**。
- `gitea` / `ubuntu` / `ubuntu3` 仍 Pending。
- 共享 kata 池只有 **2 節點 ×2000m**，且同 system pod（kube-proxy 250m、rke2-canal 250m、kyverno controller ×4 各 100m…）及其他租戶（`t-ua9--wave` db/web、`t-test`）共用 → c88 五個服務總需 ~3500m ≫ 池可用量。

### 5. `NotTriggerScaleUp` 根因（任務 #4，cluster-autoscaler log）
- `auto_scaling_groups.go: Regenerating instance to ASG map for ASG names: []`
- `aws_wrapper.go: Successfully queried instance requirements for 0 ASGs`
- `clusterstate.go:1266 "Failed to check cloud provider has instance" err="wrong id: expected format aws:///<zone>/<name>, got rke2://ip-172-31-10-44"`（30-184 / 38-199 同）
- `klogx.go: failed to find place for .../ubuntu...: couldn't find a matching Node with passing predicates`
→ CA **無任何 ASG/node group**，又識別唔到 RKE2 節點嘅雲實例（providerID `rke2://`）→ 無嘢可扩 → `pod didn't trigger scale-up:`（理由空白，因無任何 filter 通過/失敗紀錄可列）。

### 6. `shared-pool-mutate-cel`（任務 #5，Kyverno）
- background-controller log：`policy created kind=MutatingPolicy name=shared-pool-mutate-cel`（22:28:24，recently recreated）。
- PolicyViolation event source = `kyverno-scan`（背景/API 掃描），訊息 `mutation is not applied`。
- **但 pod 已有 nodeSelector**：FailedScheduling 講 `3 node(s) didn't match Pod's node affinity/selector` → selector 存在並滤走 3 個非 kata 節點；Running pod（nginx/ubuntu5）亦正確喺 kata 節點。
- policy 嘅 `jsonPatch.expression` 用咗非標準 syntax（`Object.spec.tolerations{...}`、`JSONPatch{...}` struct-literal 風），掃描時 CEL evaluate 失敗 → 報 `mutation is not applied`；惟 admission 路徑已令 pod 带上所需欄位（runtimeClassName/nodeSelector/toleration/overhead），**對排程無实质影響**。

---

## 二、改了哪些檔 / 資源

- **新增檔案**：`/home/ubuntu/hwyuan/docs/WORKPKG-PS1.md`（本報告）。
- **輔助腳本**（scratch，非集群、非 repo）：`~/.hermes/profiles/mian/cache/scratch/ps1_podspec.py`、`ps1_nodeusage.py`。
- **集群資源**：**零改動**（全程只讀）。
- **未改**：Kyverno policy、Deployment、node label/taint、SSM tunnel（16443 listener 存活，**無重啟**；`ssm-k8s-tunnel.sh status` 報 pidfile DEAD 但 listener 實際存活、kubectl 正常，故唔郁佢）。

---

## 三、是否通過驗證

### ✅ 核心矛盾已釐清（非 scheduler 錯誤）
- 10-44 pod 加總 **1710m == describe 1710m** → 核算吻合，**排除** overhead 雙計 / 隐藏 pod / Terminating 佔額 / initContainers / pod-level resources。
- free 290m（10-44）/ 385m（6-23）< Pending 所需 600m/1100m → `Insufficient cpu` **屬實**。
- 「620m free」係舊快照（10-44 先前 1380m/69%）；其後 `nginx`（600m）排入 10-44、`ubuntu5`（600m）排入 6-23，令節點升到 1710m/1615m，headroom 被消费。

### ✅ `NotTriggerScaleUp` 根因確認
- CA log 三處獨立證據（`0 ASGs` / `ASG names: []` / `rke2:// wrong id`）→ CA 無 node group 可扩，理由空白屬合理。

### ✅ `shared-pool-mutate-cel` 定性為非阻塞
- pod 帶 nodeSelector（event 佐證）、Running pod 喺 kata 節點 → mutation 失败**唔阻**排程；真正 blocker 係容量。

### ⚠️ 遗留（本包唯讀，未處置）
- 見「四、建議」。

---

## 四、結論與建議

**為何 Pending（根因）**：共享 kata 池僅 2 節點 ×2000m，已被 system pod + 其他租戶 + c88 自己（nginx/ubuntu5 各 600m，已 Running）用到 80–85%；剩餘 `gitea`/`ubuntu`（600m）/`ubuntu3`（1100m）塞唔落剩余 290–385m → scheduler 報 Insufficient cpu（**正確**）。cluster-autoscaler 因**無 ASG + 節點 providerID 係 `rke2://`** 而無法自動扩 Node，故 pod 長期卡 Pending。`shared-pool-mutate-cel` 的 `mutation is not applied` 係掃描 artifact，**唔係** Pending 原因。

**建議（供 PM/上級，本包唯讀未執行）**：
1. **扩容 kata 節點池（根本）**：現池 free 仅 290m/385m，任何一個 c88 pending pod（最細 600m）都塞唔落。需多扩 1–2 個 2vCPU kata 節點，或调降各服務 requests（500m→250m 等），令總需求落到池容量內。
2. **修 cluster-autoscaler 發現**：要嘛接好 AWS ASG（令 `ASG names` 非空、`instance requirements` >0），要嘛改用可識別 RKE2 節點嘅 provider（providerID `rke2://` → CA 話 `wrong id`）；否则 `NotTriggerScaleUp` 會一直空白、無法自動扩，扩容只能人手。
3. **修 `shared-pool-mutate-cel` 嘅 `jsonPatch.expression`**：改用合法 CEL（唔好寫 `Object.spec.tolerations{...}` / `JSONPatch{...}` struct-literal），令 kyverno-scan 不再報 `mutation is not applied`（雖非阻塞，但會洗版 event、干扰診斷）。
4. **與 PM3 銜接**：PM3（22:05）曾以「scheduler node cache 陈旧」解释 ubuntu5/nginx 排不到；本包（22:31）fresh 量度顯示 10-44 已真係用到 1710m（sum==describe），故**當前** Insufficient 屬實容量問題、非 cache bug。PM3 嘅 cache 假設反映較早 transient 狀態；此後 nginx/ubuntu5 已排入、headroom 被消费。若日後再見「actual free 足够但 scheduler 話不够」，先查 scheduler cache/重啟；但**現在**係容量不足。

---
*報告產出：PS1 子代理（唯讀診斷）。全程零集群改動；核心矛盾（「620m free 仍 Insufficient」）已用 fresh 量度釐清為「前提過時、節點現已真滿、scheduler 判斷正確」。*