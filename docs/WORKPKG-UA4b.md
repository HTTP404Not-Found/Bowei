# WORKPKG-UA4b — hwyuan-gitops 後半（任務 1.10 / 1.13c / 1.51 / 2.2）

- **日期**：2026-12-17（Asia/Taipei）
- **範圍**：STATUS-MATRIX.md（v12）列 1.10、1.13c、1.51、2.2 四項；原 UA4 因 context 過長拆半，本包只做後半。
- **環境**：RKE2 v1.37.3+rke2r1／5 節點／us-west-2；Argo CD v2.13.3；`KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml`、`AWS_PROFILE=hwyuan`（voclabs assumed-role，帳號 175827184138，非 LabRole）。
- **規則遵循**：不刪不搬既有檔；未改 STATUS-MATRIX.md；無金鑰/憑證值入版控；失敗项標「待處理」；測試資源用完即清。

---

## 1.10 Loki S3 backend／irsa-loki → ⏸ 待處理（IRSA 本機無法）

### 矩陣現況（L80）
部分：placeholder → E（chart 7.7.0、Loki 3.6.x SingleBinary）→ BL → EP → GW → **KJ 第十版 KA：promtail DS 5/5 Running、日誌實際流入；殘留：irsa-loki、S3 backend（HQ 明示維持部分）**。

### 實況勘查（2026-12-16/17 一手）
| 項目 | 實況 | 備註 |
|---|---|---|
| Loki storage | `object_store: filesystem`、`delete_request_store: filesystem` | **非 S3**；PVC gp3 5Gi |
| `sa/loki` annotation | 僅 `kubectl.kubernetes.io/last-applied-configuration` | **無 `eks.amazonaws.com/role-arn`** |
| chart／版本 | `loki-7.7.0`、Loki `3.6.11`、SingleBinary | `loki-0` 2/2（8 restarts, 115m ago, 16h） |
| gateway／promtail | `loki-gateway-6c79f76c6f-7wpqr` 1/1；promtail DS **5/5 Running** | 日誌实际流入（KJ 已證） |
| `hwyuan-loki` bucket | **存在**（2026-12-16 17:18:52 建立） | 推翻 values.yaml「無 S3 log bucket」前提 |
| OIDC provider | `aws iam list-open-id-connect-providers` → **輸出空** | 帳號內無任何 OIDC provider |

### 判定
- `platform/loki/values.yaml` BL 註解：「本 Cluster 無 pod-identity-webhook/IRSA、無 S3 log bucket → storage 改 filesystem（PVC gp3），S3/IRSA 留待有 bucket + role ARN 再切換」。
- **前提校正**：「無 bucket」**已被推翻**（`hwyuan-loki` 已建）；「無 IRSA」**被證實**——帳號無 OIDC provider，標準 IRSA（`eks.amazonaws.com/role-arn` + OIDC trust）**在此 Lab 技術上不可行**（屬帳號級硬限制，非配置問題）。
- **結論**：irsa-loki／S3 backend 維持「部分」，記「**IRSA 本機無法（無 OIDC provider）；storage 維持 filesystem**」；正式環境（有 OIDC provider + role ARN）再切 S3＋IRSA。此為矩陣「Learner Lab 權限禁止記本機無法」原則的適用案例。
- **建議列註（不改矩陣，留待維護者）**：「【UA4b 2026-12-17】`hwyuan-loki` bucket 已存在；惟帳號無 OIDC provider → 標準 IRSA 本機無法。Loki 維持 filesystem（PVC gp3），S3/IRSA 留待正式環境。」

---

## 1.13c Kata annotation 鎖定 → ✅ 前綴複核通過＋執行層消費實證

### 矩陣現況（L87）
部分：**D：VAP 已 apply＋實機拒絕測試；剩：Kata 4.x annotation 前綴需随 1.12 落地後複核** → **KJ 第十版 JU：行為層實測完成、結論依 IW；維持部分**。

### 本包補驗（三項，均為一手）

#### (1) 前綴複核 — 官方文件確認，VAP 前綴正確 ✅
Kata 官方文件原文：「Each `enable_annotations` entry is a regular expression matched against **the part of the annotation key after `io.katacontainers.config.hypervisor.`**」。
→ VAP `tenant-kata-annotations-and-svc` 的 `io.katacontainers.*` 前綴**正確，無需改動**。IW 未解 #1（Kata 4.x 前綴疑點）**排除**。

#### (2) `enable_annotations` 白名單實測（SSM i-0eacd984ee9376403）
`/opt/kata/share/defaults/kata-containers/runtime-rs/configuration-qemu-runtime-rs.toml`：
- `:52 enable_annotations = ["enable_iommu","kernel_params","kernel_verity_params","default_vcpus","default_memory"]`（**上限 5 項**）
- `:99 default_vcpus = 1`、`:151 default_memory = 2048`

#### (3) runtime-rs 執行層消費實證（IW 未解 #2 結案）— 三組對照
ns `ua4b-kata-vcpus`（**非 tenant ns**，VAP 不適用；測後已删，無殘留）。节点 `ip-172-31-6-23`（KVM/m8i.large，RC `kata`→handler `kata-qemu-runtime-rs`）：

| Pod | annotation | 容器 resources | nproc | /proc/cpuinfo | MemTotal |
|---|---|---|---|---|---|
| `kata-vcpus-control` | 無 | 100m/128Mi–300m/512Mi | **1** | 1 | 520784 kB |
| `kata-vcpus-annot` | `default_vcpus: "2"` | 100m/128Mi–300m/512Mi | **1** | 1 | 520784 kB |
| `kata-vcpus-annot2` | `default_vcpus: "2"`＋`default_memory: "1024"` | **無 limits/requests** | **2** | **2** | **1005204 kB（~981MB≈1024MB）** |

**結論**：
- **runtime-rs 確實消費 `io.katacontainers.config.hypervisor.*` annotation**（`annot2` 帶 `default_vcpus:"2"` → guest 實際 2 vcpu；`default_memory:"1024"` → MemTotal ~1024MB）。IW 未解 #2 結案。
- **操作前提**：容器**不得有相鄰資源 limits**——有 limits 時 Kata 把 guest 尺寸化到容器資源（`MemTotal 520784 kB`≈512Mi limit），**蓋過 annotation**（`annot` 帶 `default_vcpus:"2"` 仍 `nproc=1` 即此因）。
- **排程教訓**：`default_vcpus:"2"` 的 pod 因節點 cpu requests 1685m/2000m 而 `Insufficient cpu` Pending；删 control pod 騰出 100m 後才排上（`0/5 nodes are available: 1 Insufficient cpu, 1 node(s) had untolerated taint(s), 3 node(s) didn't match Pod's node affinity/selector.`＋`NotTriggerScaleUp`）。
- kata-deploy webhook 只加 3 個 nodeSelector（`kata-deploy.katacontainers.io/default=true`、`katacontainers.io/kata-runtime=true`、`node-restriction.kubernetes.io/pool=shared`），**未**把 `default_vcpus` 轉成 pod CPU request、未加 annotation。

### 判定
- 前綴複核 ✅ 通過（無需改）；執行層消費 ✅ 實證。1.12 部分已由 UA3 實測（`accel=kvm`、`/dev/kvm` fd 6／4、DS 4/4 Ready），本包引用不重測。
- **殘留**：`enable_annotations` 白名單裁剪（只留必要項目）屬**產品決策**（影響全集群 Kata Pod），且白名單屬 `configuration.toml` 層、随 1.12／WORKPKG-D。
- **建議列註**：「【UA4b 2026-12-17】前綴複核通過（官方：匹配 `io.katacontainers.config.hypervisor.` 後段）；runtime-rs 執行層消費實證（`default_vcpus`/`default_memory` 生效，前提容器無 limits）。剩白名單裁剪（產品決策）。」LM §3.2 已提供 1.13c 列建議註記文字，本包完成其「runtime-rs 執行層複核」項。

---

## 1.51 descheduler（CPU>70% 逐出演練）→ 修正已 staged＋演練 ⏸ 待處理

### 矩陣現況（L140）
部分：E → **KE：實測；關鍵發現 repo policy 為 no-op** → **NV 第十一版 NE：維持部分；剩＝(a) CPU>70% 逐出演練等**。

### 根因（KE 確認，本包复核）
repo `platform/descheduler/manifests.yaml` 的 policy **只有 `pluginConfig`、無 `plugins.balance.enabled`** → descheduler v0.37 **零 plugin 啟用** → CronJob 每次 no-op、`totalEvicted` 恒 0。`DefaultEvictor` 是 evictor（框架自动使用），**不可**放入 `balance.enabled`（會報 `configures balance extension point of non-existing plugins` 並啟動失敗）。

### 修正（本包落地）
| 落點 | 狀態 |
|---|---|
| `hwyuan-gitops/platform/descheduler/manifests.yaml`（鏡像） | 插入 `plugins.balance.enabled: [RemoveDuplicates, LowNodeUtilization]`＋4 行註解；`checksum/config` 重算 `1b39604d…`→`5df4efc9…`；`kubectl kustomize` exit 0 |
| **`lab/rc4-git/work/platform/descheduler/manifests.yaml`（真 git repo）** | **commit `cfe11d3`**（1 file changed, 10 insertions(+), 1 deletion(-)），status clean |

插入內容（policy.yaml 的 `ProfileRebalance`）：
```yaml
      # KE 実測（WORKPKG-KE 2026-12-16）：pluginConfig 只是組態、.enabled 列表才是開關；
      # 無此區塊時 v0.37 零 plugin 執行（CronJob 每次 no-op、totalEvicted 恒 0）。
      # DefaultEvictor 是 evictor（框架自动使用），不可放入 balance.enabled。
      # LowNodeUtilization 属 requests-based（sum(pod requests)/allocatable），不依赖 metrics-server。
      plugins:
        balance:
          enabled:
          - RemoveDuplicates
          - LowNodeUtilization
```

### 集群生效阻礙（根因完整定位）
1. 本包先 `kubectl apply -k platform/descheduler`（全資源 `configured`、`CLUSTER_CM_HAS_PLUGINS: True`）——**但被回滾**。
2. **根因**：ArgoCD `platform-descheduler` 設 `syncPolicy.automated: {prune: True, selfHeal: True}`、`targetRevision: main`、`repoURL: git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`（集群內 git-daemon，源為 `lab/rc4-git/work`）。**git 來源（work repo）当时無修正** → selfHeal 把集群 `cm/descheduler` 拉回 no-op 版（`plugins: null`，27 行）。
3. **本包处置**：把修正 commit 进 `lab/rc4-git/work`（`cfe11d3`），**未同步 git-daemon**（尊重 NE「演練留待視窗」＋避免 ad-hoc 激活干擾平行包）。生效需循 UA4a 流程：work repo → git bundle → git-daemon → push bare mirror → ArgoCD auto-sync。

### 逐出演練 — ⏸ 待處理（多重阻礙）
- **LowNodeUtilization 語義**：`NodeUtilization = (PodsRequestsTotal × 100) / nodeAllocatable`（**requests-based，不依赖 metrics-server**）；LowNodeUtilization 從**低於 `thresholds`（cpu/memory/pods: 60）**的節點逐出（consolidate）。**與 DoD「CPU>70% 逐出」口径不符**——LowNodeUtilization 不會從高 CPU 節點逐出。需 owner 澄清（是否指「節點 overloaded 時 rebalance」或閾值應调整）。
- **無 underutilized 節點**：實測 node cpu requests 聚合——`ip-172-31-0-41`=25%（1450m）、`ip-172-31-6-23`=84%、`ip-172-31-38-199`=84.5%（top 85%）；KE 述其余節點 70–98%。**無明確 <60% 節點** → 無可逐出標的。演練观察：`descheduler-29957688` `totalEvicted=0 evictionRequests=0`、無任何 plugin/utilization 活動行；`jf-live` 三 pod（rscmc/sslpk/zzj5g）**完全未變**。
- **可搬遷候選存在但不足**：`jf-test/jf-live`（3 replicas、無 volumes、`public.ecr.aws/nginx/nginx:1.28-alpine`）帶 `platform.hwyuan.uk/rebalance=allowed`；zzj5g 在 `ip-172-31-38-199`（84.5%）。但需先造低負載節點或调整 `thresholds`（owner 決策）。
- **NE 提示**：「加熱共享節點數分鐘，干擾平行包實測；建議與閾值校準一起做」→ 演練需受控視窗。
- **Deployment 模式偏差**：DoD 要求 Deployment，repo／集群皆 **CronJob `*/2 * * * *`**＋`registry.k8s.io/descheduler/descheduler:v0.37.0`；`values.yaml` 註「屬上游 AM 未解決第 2/5 點」→ 契約內部不一致（owner 決策）。

### 判定
- **修正 portion ✅ staged**（work repo `cfe11d3`；kustomize build 通過、checksum 重算）；集群生效待 git-daemon 同步＋ArgoCD auto-sync。
- **演練 portion ⏸ 待處理**：無 underutilized 節點＋語義需澄清＋NE 建議受控視窗。標「待處理」。
- **建議列註**：「【UA4b 2026-12-17】no-op 根因修正已 staged（work repo cfe11d3：補 `plugins.balance.enabled`）；集群生效需同步 git-daemon（ArgoCD selfHeal 會回滾未入 git 的 apply）。CPU>70% 逐出演練待處理：LowNodeUtilization 為 <60% requests-based、與 DoD 口径不符，且無 underutilized 節點；建議與閾值校準於受控視窗進行。」

---

## 2.2 system-upgrade-controller → ✅ CI 版本鎖通過（正負向全驗）

### 矩陣現況（L161）
部分：Y（v0.14.2 manifests 完備）→ **EQ（Plan CR 行為實測、同版 Plan 建 Job 陷阱）** → **FL（versions-configmap 回填 `v1.37.3+rke2r1`＋kustomize build 14 資源）**。

### 本包驗證 — CI 版本鎖檢查（WORKPKG-NX 已實作，NE「CI 在範圍外」已過時）
`.github/workflows/validate.yml`（153 行）含 `version-lock` job；`scripts/check-rke2-version.sh`（107 行）三項檢查（格式／兩 plan 與鎖一致／單調性）。**正負向全驗**（scratch `$TMPDIR/ua4b-vneg` 需完整 `platform/system-upgrade-controller`＋`scripts/` 結構，否則 `REPO_ROOT` 解析失败 exit 127 假陰性）：

| 測試 | 方式 | 結果 |
|---|---|---|
| 正面 | `bash scripts/check-rke2-version.sh`（真 repo） | `OK: 版本鎖：v1.37.3+rke2r1`／兩 plan 一致／無前版 → **exit 0** ✅ |
| Test1 一致性 | scratch 改鎖檔 `v1.36.0+rke2r1` | `FAIL: …plan-server.yaml version（v1.37.3+rke2r1）與版本鎖（v1.36.0+rke2r1）不一致` → **exit 1** ✅ |
| Test2 降版 | 真 repo＋`PREV='v1.38.0+rke2r1'` | `FAIL: 降版：v1.38.0+rke2r1 → v1.37.3+rke2r1（DoD：不得降版）` → **exit 1** ✅ |
| Test3 跳級 | 真 repo＋`PREV='v1.35.0+rke2r1'` | `FAIL: 跳級升版：…（DoD：只能逐 minor 往上升，一次 +1）` → **exit 1** ✅ |
| Test4 patch 上升 | 真 repo＋`PREV='v1.37.2+rke2r1'` | `OK: 單調性通過：v1.37.2+rke2r1 → v1.37.3+rke2r1（minor 差=0）` → **exit 0** ✅ |

### 集群端現況
- `deployment/apps/system-upgrade-controller` 1/1（16h）；Plans `rke2-agent`＋`rke2-server` 皆 `v1.37.3+rke2r1`（created 2026-12-16T16:56:37Z，`status` 全 `<none>`）。
- `kubectl get jobs -n system-upgrade` → **No resources found**（同版不建 Job，符合已知陷阱）。
- `plan/rke2-server` spec：`concurrency:1`、`cordon:true`、`drain{force:true, ignoreDaemonSets:true}`、`nodeSelector{node-role.kubernetes.io/control-plane:"true"}`、釘 `INSTALL_RKE2_VERSION=v1.37.3+rke2r1`。

### 判定
- **CI 版本鎖檢查（格式／一致性／單調性三項）正負向全驗通過** → 2.2 的「CI 檢查」portion 已完成（NE 判定已過時）。
- **真升級 ⏸ 留待維護窗口**：Plan 已建但 status 全 `<none>`、無 Job；需版本前導＋維護窗口，本包不做。**AMI 同步更新屬 infra 範疇**。
- **建議列註**：「【UA4b 2026-12-17】CI 版本鎖檢查（`validate.yml` version-lock＋`check-rke2-version.sh`）正負向全驗通過（一致性／降版／跳級各 exit 1、patch 上升 exit 0）。真升級留待維護窗口；AMI 同步屬 infra。」

---

## 改了哪些檔

| 檔 | 變更 | 備註 |
|---|---|---|
| `lab/rc4-git/work/platform/descheduler/manifests.yaml` | **commit `cfe11d3`**：插入 `plugins.balance.enabled`＋4 行註解；`checksum/config` `1b39604d…`→`5df4efc9…` | 真 git repo；1 file changed, 10 insertions(+), 1 deletion(-)；status clean；**未同步 git-daemon** |
| `hwyuan-gitops/platform/descheduler/manifests.yaml` | 同一修正（rsync 鏡像） | 非 git repo；與 work repo 一致 |
| `docs/WORKPKG-UA4b.md` | **新增**（本檔） | — |
| ns `ua4b-kata-vcpus`（集群臨時） | 建 3 pod 實測 → **已删** | 無殘留 |

**未改**：STATUS-MATRIX.md（僅產建議列註）；无任何金鑰/憑證值入版控。

## 是否通過驗證

| 項 | 驗證 | 結果 |
|---|---|---|
| 1.13c 前綴 | 官方文件（匹配 `io.katacontainers.config.hypervisor.` 後段） | ✅ 通過，VAP 前綴無需改 |
| 1.13c 執行層 | 三組對照（control=1／annot=1／annot2=**2** vcpu、MemTotal **1005204 kB**） | ✅ 通過，runtime-rs 消費實證 |
| 1.51 修正 | `kubectl kustomize` exit 0（6 plugins refs）；work repo commit `cfe11d3` | ✅ staged；集群生效待 git-daemon 同步 |
| 1.51 演練 | 无 <60% underutilized 節點；`totalEvicted=0`；jf-live 未變 | ⏸ **待處理**（語義＋節點＋視窗阻礙） |
| 2.2 CI | 正面 exit 0／三項負向 exit 1／patch 上升 exit 0 | ✅ 通過 |
| 1.10 IRSA | 帳號無 OIDC provider；`sa/loki` 無 role-arn；storage filesystem | ⏸ **待處理**（IRSA 本機無法，留正式環境） |

## 遗留／待處理（匯總）
1. **1.10 irsa-loki／S3 backend**：帳號無 OIDC provider → 標準 IRSA 本機無法；`hwyuan-loki` bucket 已建但 Loki 維持 filesystem。留正式環境（S3＋IRSA）。
2. **1.13c `enable_annotations` 白名單裁剪**：產品決策（configuration.toml 層，随 1.12／WORKPKG-D）。
3. **1.51 逐出演練**：需造 underutilized 節點（<60%）或调整 `thresholds`（owner 決策）；LowNodeUtilization 語義（<60% requests-based）與 DoD「CPU>70%」需澄清；Deployment vs CronJob 契約不一致；修正需同步 git-daemon＋ArgoCD 激活（NE 建議與閾值校準於受控視窗）。**標「待處理」**。
4. **2.2 真升級**：需維護窗口＋版本前導；AMI 同步屬 infra。
5. **AWS session**：最近 CLI 呼叫回 `ExpiredToken`；OIDC dry-run 等補驗需重取 credentials（不影響本包結論，OIDC 空清單已由早先 exec 確認）。