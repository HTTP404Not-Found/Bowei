# 工作包 QQ1｜rolling-update 死結根治＋200m gap 調查報告

- **日期**：2026-12-18（Asia/Taipei）
- **範圍**：租戶 `t-c8818350d02170d02680` 6 個 deployment（gitea／my-stack-app／my-stack-redis／ubuntu3／ubuntu4／ubuntu5）＋ chart `generic-app` 預設 strategy＋节点 CPU「幽靈佔用」調查
- **結論**：**全部通過**——死結根治（chart 預設改 `maxUnavailable:1 / maxSurge:0`，ArgoCD 自动 sync，6/6 apps Running 1/1、0 Pending）；200m gap 確認為 **kata RuntimeClass overhead（100m/pod） legitimate 計數**，非幽靈佔用、非 kube-reserved。

---

## 1. 死結根因（QP1 回報确认）

6 個 deployment 全部 `replicas: 1`＋`strategy: RollingUpdate {maxSurge: 25%, maxUnavailable: 25%}`：

- Kubernetes 對百分比 **無條件捨入（round down）**：`maxUnavailable: 25%` × 1 replica → **0**；`maxSurge: 25%` → 1（無條件進位）。
- 結果：舊 RS pod（1000m／500m requests）永不終止；新 RS 的 250m pod 因共享池 CPU 不足（`Insufficient cpu`）永远 Pending → **死結**。
- 實測事件佐證：`FailedScheduling: 0/6 nodes are available: … 3 Insufficient cpu`；`OutOfcpu: requested: 350, used: 1835, capacity: 2000`。

## 2. ArgoCD 管理確認（决定修法）

- 6 個 deployment 全部由 ArgoCD Application `c8818350d02170d02680--*`（ns `argocd`）管理，`syncPolicy.automated: {prune: true, selfHeal: true}` → **manual patch 會被 selfHeal 刷掉**，必須改 chart 源。
- **Chart 源查證**：Application `spec.source` = `repoURL: ssh://git@github.com/HTTP404Not-Found/hwyuan-gitops.git`、`path: charts/generic-app`、`targetRevision: main` → **ArgoCD repo-server 直接從 hwyuan-gitops repo 拉 chart**（非 ECR OCI、非独立 chart repo）。
- 本地 `/home/ubuntu/hwyuan/hwyuan-charts/` 係離線鏡像（非 git repo，且已落後——缺 BZ3 runtimeClassName 改動），**唔係** ArgoCD 源；本次只改 gitops repo（鏡像重同步屬另行處理項，見 §6）。

## 3. 修法（chart 根治，2 個 commit）

### commit `22723ff` — 預設 strategy 按副本數決定

- `charts/generic-app/values.yaml`：`updateStrategy.maxSurge/maxUnavailable` 預設由 `"25%"` 改為**留空（nil）**＋註解。
- `charts/generic-app/templates/deployment.yaml`：nil 判斷分支——
  - 顯式設值（含 0）永遠優先（保留原 nil-check，唔可用 `| default`：整數 0 在 Go template 係 falsy）；
  - nil 時：有效副本 ≤1（含 `mode: interactive` 强制 1）→ `maxSurge: 0 / maxUnavailable: 1`（先殺舊再起新）；副本 >1 → 維持 `"25%" / "25%"`。
- `charts/generic-app/tests/deployment_test.yaml`：補 4 例（replicas=1 預設 0/1、replicas=3 維持 25%、interactive 强制 1 → 0/1、顯式 25% 優先）＋快照更新。**helm unittest：76/76 pass、5 快照 pass**。

### commit `33d29f0` — schema 允许 null

- 首 push 後 ArgoCD 報 `ComparisonError: updateStrategy.maxSurge: Invalid type. Expected: [string,integer], given: null` → `charts/generic-app/values.schema.json` 両欄 type 加 `"null"`。本地 `helm template`（ replicas=1 全套 Argo 參數）渲染正確 `maxSurge: 0 / maxUnavailable: 1`。

### 生效過程（無 manual patch）

push 後对 6 個 Application 落 `argocd.argoproj.io/refresh` annotation 触发 refresh → automated sync 自动拉到 `33d29f0` → deployment strategy 变 `0/1` → 舊 RS pod 終止、CPU 释放 → 原本 Pending 的 250m pod 被 scheduler 排入。**全程沒有手动 patch deployment**（selfHeal 安全；下次 sync 唔會回滚——chart 源本身已改）。

## 4. 200m gap 調查结论：**kata RuntimeClass overhead，非幽靈佔用**

- `kubectl get runtimeclass kata -o json` → `overhead: {podFixed: {cpu: 100m, memory: 320Mi}}`（`kata-qemu-runtime-rs` 同）。
- kubelet/scheduler 嘅 `used` ＝ **container requests ＋ RuntimeClass overhead**；QP1 手算 API 加總只計 container requests，漏咗 overhead。
- **算術完全吻合**（事件發生時點）：
  - `ip-172-31-10-44`：事件 `used: 1835` ＝ QP1 API 加總 1635 ＋ **2 個 kata pod（my-stack-redis、ubuntu4-old）× 100m** ＝ 1835 ✓
  - `ip-172-31-5-33`：事件 `used: 1815` ＝ 1715 ＋ **1 個 kata pod（ubuntu3-old）× 100m** ＝ 1815 ✓
  - （两节点当时嘅 25m 差异係 `rke2-coredns-rke2-coredns-autoscaler` pod 事件後先至存在；現已计入，不影響結論。）
- **kube-reserved 排除**：所有 worker 节点 `capacity.cpu = allocatable.cpu = 2`（無 kube-reserved／system-reserved／eviction 预留）；只有 control-plane `ip-172-31-8-178` 係 `2 cap / 1600m alloc`（400m 預留，control-plane 正常設定，同 worker OutOfcpu 事件无关）。
- SSH 直連 `172.31.8.178:22` 超时（呢部 host 無直達路徑），`/etc/rancher/rke2/config.yaml` 未能直接讀；但 API 侧 `allocatable` 数据已足够定論（worker 零預留）。
- **定性：正常行為，唔係 bug、唔係 overhead 重複計、唔需要處理。** 共享池容量规划時应把「每個 kata pod +100m CPU／+320Mi memory」計入（VAP 强制共享池行 kata，見 BZ3）。

## 5. 驗證（2026-12-18 15:3x CST）

| 項目 | 結果 |
|---|---|
| 6 apps ArgoCD 狀態 | 全部 `Synced`（rev `33d29f0`）＋ **`Healthy`**（原本 5 個 Degraded） |
| 6 deployment strategy | 全部 `maxSurge: 0 / maxUnavailable: 1` ✓ |
| 6 deployment 狀態 | DESIRED=1 UPDATED=1 READY=1 AVAIL=1（全部） |
| Pods | **6/6 Running 1/1**（gitea→5-33、my-stack-app→10-44、redis→10-44、ubuntu3→10-44、ubuntu4→5-33、ubuntu5→5-33）；舊 RS pod（ubuntu3-5cf5889dcb、ubuntu4-764f574499、ubuntu5-cc58b7b9）已全部終止消失 |
| Pending pod | **0** |
| Node CPU requests（含 kata overhead，API 口徑） | 5-33：1840→**1690**；10-44：1860→**1760**；6-23：1665→**715**（ubuntu5 搬離）；全部 /2000m，無节点超載 |
| helm unittest | 76/76 pass（快照 5/5） |

## 6. 備註／后续項

1. **`hwyuan-charts` 鏡像落後**：缺 BZ3（runtimeClassName kata 强制）＋本次 QQ1 改動；佢唔係 ArgoCD 源，建议另行全量 resync（或乾脆废弃，以 gitops repo 為单一真源）。
2. **replicas>1 租户唔受影响**：新預設只在副本 ≤1 时改 0/1；>1 副本维持 25%/25%（maxSurge 先起新 pod 唔會有停机窗口问题）。
3. **短暂停机窗口**：replicas=1 apps 而家 rolling update 係「先殺舊再起新」，会有短暂不可用——係共享池容量死结嘅必要取捨（任务指定做法）。若将来想零停机＋排得入，需嘛共享池加容量、嘛俾租户 explicit `updateStrategy`。
4. Kyverno `shared-pool-mutate-cel` PolicyViolation（mutation is not applied）扫描警告仍在——BZ3 已知（chart 已写死 kata，mutation 唔再需要），与本包无关。

## 7. 产物清单

- `hwyuan-gitops`（main）：`22723ff`（values.yaml／deployment.yaml／deployment_test.yaml／2 快照）、`33d29f0`（values.schema.json）——已 push。
- 本報告：`docs/WORKPKG-QQ1.md`。
- 集群改動：只有 ArgoCD sync 产生嘅正常资源变更（strategy 0/1、pod 重排）；**无 manual kubectl patch**。