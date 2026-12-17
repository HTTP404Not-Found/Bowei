# platform/kata-deploy（任務 1.12：Kata Containers 全套）

> 更新：2026-12-16。来源：Kata Containers 官方 4.4.0 release（2026-11-17 發布）。

## 來源與渲染方式

官方 `kata-deploy` 仓库已整併進主 repo 發布：自 4.x 起以 **Helm chart**（`kata-deploy-<ver>.tgz`）
形式隨 `kata-containers/kata-containers` release 發布，不再有獨立 repo 的 raw YAML。

```bash
# 1. 下載官方 chart
curl -sL -o kata-deploy-4.4.0.tgz \
  https://github.com/kata-containers/kata-containers/releases/download/4.4.0/kata-deploy-4.4.0.tgz
tar xzf kata-deploy-4.4.0.tgz

# 2. 用本目錄 values.yaml 渲染（參數記錄於 values.yaml）
helm template kata-deploy ./kata-deploy -f values.yaml -n kube-system \
  > manifests/kata-deploy.yaml   # 再手動剔除 helm hook 資源（見下）
```

本 repo 只保存**渲染後**的 manifests（chart 含 NFD 子 chart、體積大且本部署停用 NFD，不入 repo）。

## 渲染參數重點（values.yaml）

| 參數 | 值 | 理由 |
|---|---|---|
| `k8sDistribution` | `rke2` | Lab 集群為 RKE2（containerd 配置在 `/var/lib/rancher/rke2/agent/etc/containerd/`） |
| `deploymentMode` | `daemonset` | 預設 `job` 模式靠 helm hook 觸發；GitOps/Argo 期望常駐宣告式資源，故用 DaemonSet 模式 |
| `shims` | 只啟用 `qemu-runtime-rs` | 4.x 預設 shim（Rust runtime-rs）；t3.large 無嵌套虛擬化加速需求，QEMU 即可 |
| `runtimeClasses.createDefault` | `true`、`defaultName: kata` | 建立名爲 **`kata`** 的 RuntimeClass（`shared-pool-mutate` 注入 `runtimeClassName: kata`、VAP 以此為準） |
| `runtimeClasses.overheadEnabled` | `true` | 官方內建 overhead：QEMU shim 320Mi/250m（可作 1.13d 校準起點） |
| `node-feature-discovery.enabled` | `false` | 集群未装 NFD；virtualization 偵測改用 manual labeling |
| `monitor.enabled` | `false` | 最小部署 |

## 剔除的 helm hook 資源

渲染結果含 4 個 `helm.sh/hook: post-delete` 資源（`kata-deploy-sa-cleanup` SA/Role/RoleBinding
與 `kata-deploy-rb-cleanup` Job）。kustomize/Argo 不執行 helm hook，保留只會變成孤立資源，故剔除。

**解除安裝程序**（替代 post-delete hook）：

```bash
kubectl delete -k platform/kata-deploy/          # 或 Argo 删 Application
# DaemonSet pod 終止時會自動 revert 節點上的 Kata 安装（terminationGracePeriodSeconds: 600）
kubectl delete runtimeclass kata kata-qemu-runtime-rs
kubectl delete clusterrolebinding kata-deploy-rb clusterrole kata-deploy-role
```

## RuntimeClass 命名注意（重要）

4.4.0 的 default RuntimeClass `kata` 的 **handler 是 `kata-qemu-runtime-rs`**（不是旧版 3.x 的 `kata`）。
旧 `platform/runtimeclasses/kata.yaml`（任務 2.17 産物）写的 `handler: kata` 與 4.x 实际注册的
handler 不符，且两處都定義名爲 `kata` 的 RuntimeClass 會互相衝突：

- 本目錄的 `kata` RC（chart 渲染）：handler `kata-qemu-runtime-rs`、overhead 320Mi/250m、
  nodeSelector 含 `katacontainers.io/kata-runtime: "true"`、`kata-deploy.katacontainers.io/default: "true"`、
  `node-restriction.kubernetes.io/pool: shared`（符合 1.12 DoD：受限標籤＋kata-runtime 標籤同時要求）。
- ~~`platform/runtimeclasses/kata.yaml`：handler `kata`、無 overhead~~ —— **已處理（WORKPKG-BE，2026-12-16）**：
  該檔已刪除，RC `kata` 單一來源為本目錄 chart 渲染版；集群實測 handler 為 `kata-qemu-runtime-rs`。
  詳見 `platform/runtimeclasses/README.md` 與 `docs/kata-runtimeclass.md`。

## 節點標記（manual labeling，替代 NFD）

kata-deploy DaemonSet 安装完成後會自动打标節點：

- `katacontainers.io/kata-runtime=true`（所有装了的節點）
- `kata-deploy.katacontainers.io/default=true`（default shim 節點）

`pool=shared` 标签需自行打标（集群現況 4 節點皆無任何 pool 標籤）：

```bash
kubectl label node <shared節點> node-restriction.kubernetes.io/pool=shared
kubectl taint node <shared節點> platform.hwyuan.uk/pool=shared:NoSchedule   # 若需隔離
```

## 驗證（集群可用時）

```bash
kubectl apply -k platform/kata-deploy/
kubectl -n kube-system rollout status ds/kata-deploy
kubectl get nodes -l katacontainers.io/kata-runtime=true
kubectl get runtimeclass kata -o yaml   # handler 應為 kata-qemu-runtime-rs
# 功能験証 pod（需節點有 /dev/kvm；t3.large 無 KVM 硬件虛擬化時 QEMU 以 TCG 軟模擬运行，极慢）
kubectl run kata-test --rm -it --image=busybox --overrides='{"spec":{"runtimeClassName":"kata"}}' -- uname -a
```

⚠️ **DiskPressure 風險**：2026-12-16 檢查時 `ip-172-31-38-199`、`ip-172-31-8-178`（控制節點）
DiskPressure=True。apply 前应避开 DiskPressure 節點（DaemonSet 会被排程器略過 tainted 節點，
但控制節點若未 taint 仍可能被打上）；Kata artifacts 装到 `/opt/kata`（每節點約數百 MB～1GB+）。

## 关联任務

- **1.12**：本目錄即 kata-deploy 安装本體＋RuntimeClass `kata` 的 GitOps 落地。
- **1.13/1.13a/1.13b/1.13d**：需集群実証（privileged pod、卷語意、客體核心 `uname -a`、overhead 校準回填）。
- **1.13c**：VAP annotation 鎖定属 F 包（`platform/validating-admission-policies/`），本包只提供被鎖定对象。
- **1.14**：效能基準（fio/sysbench on kata pod）需集群実測。
- **1.15**：Kata＋EBS CSI＋Calico 整合；Calico 決策見 0.25（現況 canal）。