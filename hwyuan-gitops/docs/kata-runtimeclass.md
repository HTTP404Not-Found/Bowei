# Kata RuntimeClass 說明（任務 1.12 配套）

> 更新：2026-12-16（WORKPKG-GN 修補）。來源：hwyuan-cloud-plan v0.11 `docs/tasks.md` 第 130–131 行（任務 1.12 DoD）。
> **重要更正**：本檔原描述 `platform/runtimeclasses/kata.yaml`（handler `kata`、無 overhead）——該檔已於 2026-12-16 由 WORKPKG-BE **刪除**（見 `platform/runtimeclasses/README.md`）。RC `kata` 的唯一來源為 `platform/kata-deploy/`（kata-deploy chart 4.4.0 渲染），已實測套用集群。以下內容已改寫為現況。

## 目的

任務 1.12（安裝 kata-deploy）的 gitops 配套：集群上的 RuntimeClass `kata`，讓共享池租戶 Pod（經 shared-pool-mutate 注入 `runtimeClassName: kata`）只能排程到具備 Kata runtime 的 shared 節點。

## 現況（2026-12-16 實測）

| 項目 | 狀態 |
|---|---|
| RC `kata` | 由 `platform/kata-deploy/` chart 4.4.0 渲染創建；集群實測 `handler: kata-qemu-runtime-rs`、`overhead.podFixed: 320Mi/250m`、nodeSelector 含 `katacontainers.io/kata-runtime: "true"`＋`kata-deploy.katacontainers.io/default: "true"`＋`node-restriction.kubernetes.io/pool: shared` |
| RC `kata-qemu-runtime-rs` | 同為 chart 渲染（shim 同名 RC），集群已存在 |
| `platform/runtimeclasses/kata.yaml` | **已刪除**（WORKPKG-BE）。舊檔為 kata 3.x 假設（handler `kata` 不存在於 4.x、無 overhead），且與 kata-deploy 渲染的同名 RC `kata` 雙來源互打 |
| `platform/runtimeclasses/` 目錄 | 僅含 `windows-2022.yaml`；`kubectl kustomize` 實測通過 |
| Argo CD | 集群現無任何 Application（`kubectl get applications -A` 空），暫無同步互打；`bootstrap/applicationset-platform.yaml` 會把 `platform/*` 各子目錄建成 Application，刪除後 RC `kata` 單一來源為 kata-deploy |

## 欄位說明（以集群現況為準）

- **`metadata.name: kata`**：名稱固定，不可改。
  - `policies/kyverno/shared-pool-mutate.yaml`（任務 1.17）對 `tier=shared` 租戶 Pod 注入 `runtimeClassName: kata`。
  - VAP `tenant-runtimeclass-and-nodes`（任務 1.17a）亦以 `kata` 為準。
  - 名稱錨點與 handler 命名無關：刪除手寫 kata.yaml 不影響 Kyverno／VAP。
- **`handler: kata-qemu-runtime-rs`**：kata-deploy 4.4.0 在節點 containerd 實際註冊的 handler 名（**非** 3.x 的 `kata`）。集群實測確認。
- **`scheduling.nodeSelector`**（任務 1.12 DoD 核心要求，兩個標籤同時必要）：
  - `node-restriction.kubernetes.io/pool: shared` — 受限標籤（node-restriction 准入外掛使用；與 shared-pool-mutate 注入的 nodeSelector 一致）。
  - `katacontainers.io/kata-runtime: "true"` — Kata runtime 節點標記（kata-deploy DS 安裝時自動打標；集群實測 4＋1 節點皆為 true）。
  - `kata-deploy.katacontainers.io/default: "true"` — chart 4.4.0 渲染額外加的 default shim 標記。
- **`overhead.podFixed: 320Mi/250m`**：官方預設值，已落地 RC 作校準起點；真實校準（任務 1.13d）待有 KVM 之硬件後回填。

## 部署方式

RC `kata` 隨 `platform/kata-deploy/` 一併部署，**不再單獨 apply**：

```bash
# 渲染檢查
kubectl kustomize platform/kata-deploy/

# 集群驗證
kubectl get runtimeclass kata -o jsonpath='{.handler}'   # 應為 kata-qemu-runtime-rs
```

## 與其他任務的關係

- **1.12**：RC `kata` 的 scheduling 同時要求受限標籤與 `katacontainers.io/kata-runtime`，已由 chart 渲染版落地（集群實測）。
- **1.17 / 1.17a**：shared-pool-mutate 注入 `runtimeClassName: kata` 與本檔名稱對應；VAP 以 `kata` 為準。
- **1.13d**：overhead 以官方 320Mi/250m 為起點，校準後回填 `platform/kata-deploy/values.yaml`（重新渲染）。
- **2.17**：`platform/runtimeclasses/` 目錄僅保留 `windows-2022.yaml`；若日後要改回手寫 kata RC，條件見 `platform/runtimeclasses/README.md`。

## 未實測事項

1. `katacontainers.io/kata-runtime` 標籤的打標流程已由 kata-deploy DS 自動完成（集群實測）；自定義打標流程未測。
2. `scheduling.nodeSelector` 對既有租戶 Pod 的實際排程行為（需集群實測；Kyverno／VAP 測試案例見 `policies/kyverno/tests/`）。
3. Kata sandbox 實際啟動需節點具 `/dev/kvm`（NV 機型 m7i／m8i＋`NestedVirtualization=enabled`，見 `lab/KATA-KVM-OPTIONS.md`、`docs/KATA-KVM-DECISION.md` §四）。

## 驗證記錄（2026-12-16）

```bash
$ kubectl get runtimeclass
NAME                   HANDLER
kata                   kata-qemu-runtime-rs
kata-qemu-runtime-rs   kata-qemu-runtime-rs
$ kubectl kustomize platform/runtimeclasses/    # 僅 windows-2022，build OK
$ kubectl get applications.argoproj.io -A       # 空（無同步互打）
```
