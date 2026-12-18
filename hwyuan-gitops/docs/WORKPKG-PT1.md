# WORKPKG-PT1：非必要負載移出 KVM 節點（騰 CPU 給租戶 Kata pod）

日期：2026-12-18 ｜ commit：`b1bcedc`（origin/main）｜ 集群：RKE2 v1.37.3+rke2r1

## 需求（使用者原話）

> 清掉兩台上的非必要負載：例如 Prometheus、Loki、Grafana 和 4 個 Kyverno controller 移到非 KVM 節點，騰出 CPU。

背景：兩台 KVM 節點 `ip-172-31-10-44`、`ip-172-31-6-23`（label `node-restriction.kubernetes.io/kvm=true`）
被平台負載佔住 CPU，租戶 namespace `t-c8818350d02170d02680` 的 5 個 Kata pod（nodeSelector 钉
`kvm=true`）全部 Pending（FailedScheduling: 2 Insufficient cpu）。

## 做法

對下列 pod template 加 **required nodeAffinity**：`node-restriction.kubernetes.io/kvm` **DoesNotExist**
（KVM 節點有該 label、三台 t3 worker 沒有 → 只排 worker）。control-plane 有 taint 不會落入。

| 元件 | 原節點 | 新節點 | 備註 |
|---|---|---|---|
| kyverno-admission-controller ×2 | 10-44 / 6-23 | 0-41 | rolling update，旧 pod 已全終止 |
| kyverno-background-controller | 6-23 | 0-41 | |
| kyverno-cleanup-controller | 6-23 | 0-41 | |
| kyverno-reports-controller | 6-23 | 0-41 | |
| loki-0（StatefulSet） | 10-44 | **0-41** | EBS PVC 綁 us-west-2c → 加 `topology.kubernetes.io/zone In [us-west-2c]`；非 KVM 的 2c 節點只有 0-41 |
| loki-gateway | 6-23 | 30-184 | 無 PVC，只避 KVM |
| prometheus-0（StatefulSet，operator 生成） | 10-44 | **0-41** | 同 zone 約束（PVC 2c）；改在 Prometheus CR `spec.affinity` 內插入 nodeAffinity（保留原有 podAntiAffinity weight 100） |
| grafana | 6-23 | 30-184 | |
| prometheus-operator | 6-23 | 30-184 | |
| kube-state-metrics | 10-44 | 30-184 | |

實作細節：
- 直接改 git repo 的 `manifests.yaml`（helm 渲染产物、ArgoCD 實際套用的物件）；ArgoCD 三層
  App 均 `automated: {prune, selfHeal}` → 改集群會被回滚，必須走 git。
- `kyverno/values.yaml`：四組件同步加 `nodeAffinity`（chart 3.10.0 以独立 key 合成 affinity，无覆写风险）。
- `loki/values.yaml`、`kube-prometheus-stack/values.yaml`：加標頭警告——若以 helm template 重渲染
  manifests.yaml，須手動補回相同 nodeAffinity（prometheus/loki-0 另含 zone 約束）。

## 修改檔案（只 add 自己的，commit b1bcedc）

- `platform/kyverno/manifests.yaml`（4 個 Deployment pod template）
- `platform/kyverno/values.yaml`（4 組件 nodeAffinity）
- `platform/loki/manifests.yaml`（single-binary STS + gateway Deployment）
- `platform/loki/values.yaml`（標頭警告）
- `platform/kube-prometheus-stack/manifests.yaml`（Prometheus CR + grafana/operator/ksm Deployment）
- `platform/kube-prometheus-stack/values.yaml`（標頭警告）

## 驗證結果（2026-12-18）

ArgoCD 三 App 均 Synced @ `5be30f0`（含 b1bcedc；hard refresh 觸發）。

**平台負載全數移出 KVM 節點**（旧 pod 已終止：kyverno b5f755d76 ×2 = 0、grafana 86bf46685c = 0）：
- prometheus-0、loki-0：2/2 Running @ 0-41（PVC 同 AZ 重挂载成功）
- loki-gateway、grafana、operator、kube-state-metrics：Running @ 30-184
- kyverno ×4：Running @ 0-41

**騰出 CPU → 租戶 Pending pod 立即排入**：
- `t-c8818350d02170d02680--nginx`：Pending → **Running @ 10-44**（600m = 500m request + 100m kata overhead）
- `t-c8818350d02170d02680--ubuntu5`：Pending → **Running @ 6-23**（600m）
- gitea / ubuntu / ubuntu3：仍 Pending——見下「剩餘缺口」。

**節點 requests 變化**（kubectl describe，含 kata overhead 的 scheduler 視角）：

| 節點 | PT1 前 | PT1 移出後 | 租戶排入後（現在） |
|---|---|---|---|
| 10-44 | 1380m (69%) | ~1110m（-270m：prometheus 100+kyverno 100+loki 50+ksm 20） | **1710m (85%)**（nginx +600 排入；free 290m） |
| 6-23 | 1515m (75%) | ~1015m（-500m：kyverno ×4 400+grafana 50+operator 50） | **1615m (80%)**（ubuntu5 +600 排入；free 385m） |

節點現在以租戶 Kata 負載為主（nginx 600、ubuntu5 600、t-ua9--wave 400、rz-pvc-check 200）——
KVM 節點就是設計來跑這些的；「≤1000m」是過渡中間態，租戶 pod 排入後回升属預期。

## 未移動項目與理由（界線）

- **buildkitd（6-23，250m overhead）**：AA5 釘死 6-23——唯一實測 Kata sandbox 建立成功的節點
  （0-41/30-184 曾 FailedCreatePodSandBox QMP timeout）。移動會弄壞 builds。
- **git-daemon（10-44，50m）**：不在本 repo（git-source ns；仅 `platform/portal/backend.yaml` 引用，
  且該檔由其他工作包在改）。
- **opencost（10-44，20m）／ebs-csi-controller（10-44，50m）**：benefit 不足——即使全移（120m），
  10-44 free 也只到 ~410m < 600m（gitea/ubuntu 仍排不入）；ebs-csi 為存储基建，不动为稳。
- **租戶/測試負載**（t-ua9--wave 400m、rz-pvc-check 200m、demo、velero、hn-peer、t-hf-test）：非平台包範圍。

## 剩餘缺口（需要上层决策）

租戶 ns 总需求 4100m（gitea 600+nginx 600+ubuntu 600+ubuntu3 1100+ubuntu5 600+t-ua9 400+rz-pvc 200，
含 kata overhead）＞ 兩台 KVM 節點扣除系統/平台後可用 ~2500m。已排入 1800m，剩餘 free 675m
（10-44: 290m、6-23: 385m）＜ gitea/ubuntu 各 600m → **任何平台側腾挪都無法再排入**。
选项：(a) 加第三台 KVM 節點；(b) 租戶下修 requests（ubuntu3 1000m 特別大）；(c) 容忍 3 个 Pending。

## 重渲染注意（未来 agent）

`manifests.yaml` 為 ArgoCD 實際套用物。若以 helm template 重渲染 loki/kps 的 manifests.yaml，
**必須手動補回 nodeAffinity**（values.yaml 標頭有警告；kyverno 已寫入 values 故重渲染安全）。
prometheus-0/loki-0 的 zone 約束不可省（EBS PVC 綁 us-west-2c，跨 AZ 挂载會失敗）。
