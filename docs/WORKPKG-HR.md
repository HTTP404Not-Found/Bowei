# WORKPKG-HR：1.16 收尾 — DoD 逐項對照與可修項處置

- **日期**：2026-12-16（Asia/Taipei）
- **上游**：WORKPKG-GW（第九版審核，1.16 維持「部分」：副本分佈與 DoD 偏差＋BL-062 mutation gap）
- **範圍**：讀 plan DoD 原文→逐項對照集群現況→修可修的（僅限清楚安全）→本報告
- **證據鏈**：【WORKPKG-E】manifests 完備→【AU】初裝（部分副本 Pending）→【BF】集群手動修正（scale 2/1、去 nodeSelector/tolerations）→【BG】repo 對齊集群→【EH】抽樣驗證→【GF】BL-062 根因診斷→【GW】第九版審核→**【HR】本包**

---

## 一、結論

1. **1.16 維持「部分」**（與 ET／GW 裁決一致）。DoD 三項中：第 1 項（3 副本都在控制節點）**物理上不可達成**，屬刻意偏差且已有完整根因鏈；第 2、3 項配置層面 satisfied、主動測試因平行 agent 環境不安全而延後。
2. **本包完成唯一一項清楚安全的修正**：刪除 stale `kyverno-background-controller` PDB（BG 已預告下次 sync 會 prune，但 Argo CD 現為 0 Application、sync 永不執行，舊 PDB 會永久滯留且 `allowed disruptions=0` 阻塞 node drain）。刪除後驗證：僅剩 admission PDB、endpoints=2、5 Pod 全 Running。
3. **未修項全部屬 owner 裁決範疇**（BL-062 legacy 政策處置、DoD 修訂或控制節點擴容），本包未擅自改寫集群政策、未更動副本數、未做任何破壞性測試。
4. 本包**未刪除或搬移任何檔案**、**未寫入任何金鑰**；唯一集群變更為上述 PDB 刪除（非檔案、可隨時以 `kubectl apply` 重建）。

### DoD 原文（plan/docs/tasks.md:146–147）

> **1.16 Kyverno 安裝（S｜2h）**
> DoD：3 副本（都在控制節點）；webhook 失敗時 fail-closed；控制節點停機時不影響已在跑的租戶 Pod

### 逐項對照表

| # | DoD 要求 | 實測現況（2026-12-16） | 判定 |
|---|---|---|---|
| 1 | 3 副本（都在控制節點） | admission=2、background=1、cleanup=1、reports=1（共 5 Pod），全部排於 worker；無 nodeSelector 釘 control-plane | ❌ **刻意偏差**（見下） |
| 2 | webhook 失敗時 fail-closed | 所有租戶 facing webhook `failurePolicy=Fail`（10 條）；健康路徑實測通過；**主動失敗路徑未測** | ◐ 配置 satisfied、測試延後 |
| 3 | 控制節點停機時不影響已在跑的租戶 Pod | Kyverno 全在 worker（控制節點停機連 Kyverno 都不影響）；租戶 Pod 由 kubelet 獨立維持 | ◐ 架構成立、未實測（破壞性） |

---

## 二、證據

### 2.1 第 1 項：副本分佈偏差 — 根因鏈與物理約束

**集群實測**：

```
$ kubectl get nodes -L node-role.kubernetes.io/control-plane
ip-172-31-8-178   control-plane,etcd   ← 唯一控制節點
其餘 4 節點        <none>              ← 全為 worker

$ kubectl describe node ip-172-31-8-178   （摘要）
Capacity:        cpu=2
Allocatable:     cpu=1600m
CPU requests:    1575m (98%)   ← 剩餘 25m
Taint:           node-role.kubernetes.io/control-plane:NoSchedule
```

控制節點 CPU requests 明細（17 Pod 合計 1575m，前幾名）：

| requests | Pod |
|---|---|
| 250m | rke2-canal、kube-proxy、kube-apiserver（各一） |
| 200m | kube-controller-manager、etcd |
| 100m | rke2-coredns、kube-scheduler、cloud-controller-manager |
| ≤50m | 其餘（monitoring、ebs-csi、kata-deploy 等） |

→ 全是 RKE2 系統組件，**無安全可騰挪空間**；每個 Kyverno 副本需 100m，剩餘 25m **連 1 副本都放不下**，更不用說 3 副本。

**Kyverno Pod 分佈實測**（全 Running、無 Pending）：

```
kyverno-admission-controller-…-n67ch    1/1  ip-172-31-30-184 (worker)
kyverno-admission-controller-…-sz86v    1/1  ip-172-31-38-199 (worker)
kyverno-background-controller-…-7bmwd   1/1  ip-172-31-30-184 (worker)
kyverno-cleanup-controller-…-9l84v      1/1  worker
kyverno-reports-controller-…-spkbl      1/1  worker
```

**偏差歷史（完整根因鏈，非疏失）**：

1. 【AU】初裝：values.yaml 釘 `nodeSelector: control-plane=true`＋3 副本 → 部分副本 **Pending/OutOfcpu**（控制節點 CPU 額滿）。
2. 【BF】集群手動修正：`scale admission=2、background=1`＋移除 nodeSelector/tolerations；驗證 ns create/delete 通過、未 lock-down。根因：control-plane CPU 96%（1930m/2000m，當時拓撲）。
3. 【BG】repo 對齊：values.yaml admission 3→2、background 3→1、去 control-plane nodeSelector/tolerations；kustomize 85/6/7 objects 全過、yq 9 檔全過。
4. 【ET】第八版裁決：副本分佈偏差→1.16 維持「部分」。
5. 【GW】第九版：維持「部分」。

**判定**：DoD 第 1 項的前提（控制節點有足夠容量、且拓撲支援多副本分佈）在現時集群（單一控制節點、2 vCPU、CPU requests 98%、NoSchedule taint）**不成立**。強行恢復 3 副本釘 control-plane 會重現 AU 的 Pending 事故。修法只有兩條，皆屬 owner 裁決：
- (a) 修訂 DoD：接受「admission 2＋background 1 分佈 worker」為新基準（集群與 repo 現已一致）；
- (b) 擴容控制節點（更大 instance 或增加 server 節點）後再恢復釘選。

### 2.2 第 2 項：fail-closed — 配置實測

**Webhook failurePolicy 全盤點**（`kubectl get validatingwebhookconfigurations,mutatingwebhookconfigurations`）：

| Webhook | failurePolicy | 性質 |
|---|---|---|
| kyverno-resource-validating（protect-generation-labels.kyverno.svc） | **Fail** | 租戶 facing |
| kyverno-resource-validating（vpol.validate.kyverno.svc-fail） | **Fail** | 租戶 facing（CEL ValidatingPolicy 執行路徑） |
| kyverno-policy-mutating（mutate-policy.kyverno.svc） | **Fail** | 租戶 facing |
| kyverno-policy-validating（validate-policy.kyverno.svc） | **Fail** | Kyverno 政策管理 |
| kyverno-cleanup-validating / kyverno-exception-validating / kyverno-global-context-validating / kyverno-cel-exception-validating | **Fail** | Kyverno 內部管理 |
| kyverno-ttl-validating（cleanup TTL） | Ignore | Kyverno 內部、非政策路徑 |
| kyverno-verify-mutating（monitor-webhooks） | Ignore | Kyverno 內部自檢 |

→ **所有租戶政策執行路徑均為 Fail（fail-closed）**；兩個 Ignore 屬 Kyverno 內部 webhook（TTL 清理、webhook 自檢），不在租戶 DoD 語意內。

**健康路徑實測**：

```
$ kubectl get endpoints kyverno-svc -n kyverno
kyverno-svc   10.42.3.219:9443, 10.42.4.4:9443   ← 2 endpoints 非空
```

【AU】/【BF】已驗證 webhook 健康時 ns create/delete 正常、未 lock-down、未觸發 kill switch。

**主動失敗路徑（webhook 全掛→請求被拒）未測**：需 `scale admission-controller → 0`，窗口內**全集群新 Pod 建立都會被拒**（nsSelector 僅排除 kube-system/kyverno）。當前最多 20 個平行 agent 在跑，此操作非「清楚安全」→ 延後。測試程序已記錄於 §四-3，供 Quiet window 執行。

**關聯發現（mutation gap，BL-062 直接證據）**：`kyverno-resource-mutating-webhook-cfg` 含 **0 個 webhook**（key 不存在）——因 4 條 legacy ClusterPolicy（dedicated/shared-mutate/validate）在 Kyverno v1.20.0 全 `READY=False`（「legacy kyverno.io policies are no longer supported」），mutation 面完全未執行。CEL 替代（tenant-images ValidatingPolicy `READY=true`）只覆蓋 validation 面。【GF】PoC 已 server-side dry-run 驗證但未落地，**待 owner 拍板**，本包未動。

### 2.3 第 3 項：控制節點停機不影響租戶 Pod

- **架構層面成立**：執行中的 Pod 由節點 kubelet 獨立維持，不依賴 API server；且 Kyverno 現全在 worker，控制節點停機連准入服務本身都不受影響（比 DoD 要求更強）。
- **租戶現況**：`t-hf-test` 的 hf-legal、hf-legal2 1/1 Running 於 worker ip-172-31-6-23；`t-fb-test` 存在（空）。
- **未實測**：集群僅 1 個控制節點，停機＝整個 API 面下线，會中斷所有平行 agent 與监控→ 破壞性、非安全，延後。

### 2.4 本包修正：刪除 stale background PDB

**問題**：集群残留 `kyverno-background-controller` PDB（minAvailable=1、**allowed disruptions=0**）。【BG】已明確預告：chart 僅在 `replicas>1` 時渲染 PDB，background 缩至 1 副本後新 manifests 無此 PDB、下次 Argo sync 會 prune 它（單副本解除 eviction 阻塞，符合 BF 意圖）。

**但**：【HR】實測 Argo CD `applications.argoproj.io` → **No resources found**（0 Application，GitOps 管線未接入）→ sync 永不執行 → 舊 PDB 會**永久滯留**，持续阻塞 node drain（`kubectl drain` 時 background Pod 不可-evict）。

**處置**：手动刪除，對齊 repo 意圖。刪除 PDB 不影響任何運行中工作负载（仅移除 eviction 保護）。

```
$ kubectl delete pdb kyverno-background-controller -n kyverno
poddisruptionbudget.policy "kyverno-background-controller" deleted from kyverno namespace

# 刪除後驗證（全部通過）：
$ kubectl get pdb -n kyverno
kyverno-admission-controller   MIN=1  ALLOWED=1   ← 仅存 admission PDB，與 repo 渲染一致
$ kubectl get endpoints kyverno-svc -n kyverno
10.42.3.219:9443, 10.42.4.4:9443                  ← endpoints 未受影響
$ kubectl get pods -n kyverno                     ← 5 Pod 全 1/1 Running
```

**附帶观察**：5 個 Kyverno Pod 各曾 restart 1 次（2026-12-16T07:19:39–40Z、exit 255、reason Unknown、**同一時間窗口**）→ 集群級事件（節点/containerd 或 API 面重啟），非 Kyverno 自身問題；此後約 1.5 小時無再發生，現況穩定。

### 2.5 Repo／集群一致性（本包確認，未修改）

| 項 | repo（hwyuan-gitops/platform/kyverno） | 集群實測 | 一致？ |
|---|---|---|---|
| admission replicas | 2（values.yaml，BG 對齊後） | 2 | ✅ |
| background replicas | 1 | 1 | ✅ |
| control-plane nodeSelector/tolerations | 已移除 | 已移除 | ✅ |
| nodeSelector | 渲染 `kubernetes.io/os: linux` | 無（BF 直接 patch 未補） | ◐ 等價差異；Argo 0 Application → 無 sync 漂移風險 |
| background PDB | 不渲染（replicas=1） | ~~残留~~ → **本包已刪除** | ✅（修正後） |
| failurePolicy | values.yaml `Fail` | 租戶路徑全 Fail | ✅ |
| manifests.yaml:91819 cleanup `replicas:`（空值） | Helm template 渲染行為（未設＝預設 1） | cleanup 1 副本 Running | ✅ 非缺陷 |

---

## 三、與 STATUS-MATRIX／統計的影響

- 1.16 状态：**維持「部分」**，證據鏈追加【HR】：DoD 逐项對照完成；第 1 項物理不可行（控制節點 CPU 98%、剩 25m＜100m/副本）屬 owner 裁決；第 2、3 項配置 satisfied、主動測試延後；stale background PDB 已清除。
- 第九版統計（完成 21／部分 135／未開始 7／本機無法 3＝166）**不變**：本包未達成任何升等條件（BL-062 未解、DoD 第 1 項未满足）。
- 本包未修改 STATUS-MATRIX.md、plan、BACKLOG（範圍限制：只寫本檔）。

---

## 四、未解決事項（移交）

1. **BL-062（owner 拍板）**：4 條 legacy ClusterPolicy 改寫 CEL 或退役。mutation gap（mutating webhook cfg 0 webhooks）因此未解；【GF】CEL PoC 已 dry-run 驗證可供參考。拍板前不得改寫集群政策。
2. **DoD 第 1 項裁決（owner）**：(a) 修訂 DoD 接受 2＋1 worker 分佈為新基準；或 (b) 擴容控制節點（現剩 25m，連 1 副本都放不下）後恢復 3 副本釘選。两案集群／repo 現已一致於「2＋1 worker」，選 (a) 零工成本。
3. **fail-closed 主動測試（需 Quiet window）**：程序＝`kubectl scale deploy kyverno-admission-controller -n kyverno --replicas=0`→於非排除 ns 建立測试 Pod 預期被拒（`failed calling webhook`）→`--replicas=2` 恢復→驗證 endpoints 回 2。**不可**在平行 agent 活躍時執行（窗口內全集群新 Pod 建立被拒）。
4. **控制節點停機測試（破壞性）**：单控制節點＝停機即 API 全下线，會中斷所有平行工作；建议留到集群整併／演練窗口，或以「架构論証＋Kyverno 不在控制節點」替代（本報告 §2.3）。
5. **Argo CD 0 Application**：GitOps 管線未接入（root app 未建、AU 記 repoURL 為 placeholder）；repo 變更不會自動同步、集群手動修正也不會被打回。BG 的 repo 對齊屬防未來回归。接入管線屬其他工作包範疇。
6. **新節點 ip-172-31-6-23**（量測時 AGE ~40m）疑即【GG】/BL-057 之 `hwyuan-worker-kvm`（AGE 吻合、t-hf-test Pod 已排其上），**未以節點名稱／標籤實証**，移交確認。

---

*本報告由 WORKPKG-HR 產出；所有集群指令均加 `--request-timeout=20s`；未寫入任何金鑰；唯一集群變更为 §2.4 之 PDB 刪除。*
