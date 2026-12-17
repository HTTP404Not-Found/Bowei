# KATA-TEST：Kata Containers 集群實測記錄（WORKPKG-AV）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

- 日期：2026-12-16
- 集群：RKE2 v1.37.3+rke2r1、4×t3.large（us-west-2）、containerd 2.3.7
- 安装版本：kata-deploy 4.4.0（`hwyuan-gitops/platform/kata-deploy/` 渲染版）
- 結果摘要：**1.12 安装完成並驗証；1.13–1.15 因 t3.large 無 KVM 全部阻塞**（詳見 `docs/WORKPKG-AV.md` ③）

## 1. 安装（1.12）— ✅ 完成

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
# 节点标记（RC nodeSelector 需要 pool=shared；勿加 taint——DS 无 tolerations 会被挡）
kubectl label node ip-172-31-0-41 node-restriction.kubernetes.io/pool=shared
kubectl apply -k ~/hwyuan/hwyuan-gitops/platform/kata-deploy/
kubectl -n kube-system rollout status ds/kata-deploy --timeout=300s
```

實际結果：

| 检查 | 結果 |
|---|---|
| apply | 7 資源 created（SA/ConfigMap/ClusterRole/ClusterRoleBinding/DS/RC kata/RC kata-qemu-runtime-rs） |
| DS rollout | 4/4 Ready，約 2.5 分鐘（<300s timeout） |
| RC handler | `kata` → `kata-qemu-runtime-rs`（**非** 旧版 `kata`；`platform/runtimeclasses/kata.yaml` 的 handler: kata 未套用，屬 3.x 假設） |
| 節點 label | 4/4 `katacontainers.io/kata-runtime=true`、`kata-deploy.katacontainers.io/default=true`（installer 自動） |
| 磁盘 | `/opt/kata` 678M/節點；根碟 29G 用 39%，無 DiskPressure |
| overhead | RC `kata` 含 `podFixed: 320Mi/250m`（官方起點值，真實校準待硬件） |

RC 衝突判定：只套用 `platform/kata-deploy/`；`platform/runtimeclasses/kata.yaml`（handler `kata`、無 overhead）**未套用**。Argo 現無 Application，無同步互打；若日後 Argo 同步 runtimeclasses 目錄需先处理该檔（任务 2.17/E 包）。

## 2. Kata VM 驗証（1.13 前置）— ⛔ 失敗：無 KVM

測試 pod（`runtimeClassName: kata`、busybox:1.36、排至 ip-172-31-0-41）：

```bash
kubectl apply -f - <<'EOF'
apiVersion: v1
kind: Pod
metadata: {name: kata-vmcheck, namespace: kata-test}
spec:
  runtimeClassName: kata
  containers:
  - name: c
    image: busybox:1.36
    command: ["sh","-c","uname -a; sleep 600"]
EOF
```

結果：卡 `ContainerCreating`，kubelet 事件反復：

```
FailedCreatePodSandBox: failed to create shim task:
  0: start vm
  1: timed out waiting for QMP ready: qmp.sock
  2: Connection refused (os error 111)
```

### 根因查証（priv 节点诊断 pod＋nsenter，已清理）

1. `ls /dev/kvm` → 不存在；`grep vmx|svm /proc/cpuinfo` → 無（t3.large 無嵌套虛擬化）。
2. 節點 journal（kata unit）QEMU 命令列：`-machine q35,accel=kvm,kernel_irqchip=on,...`、`-cpu host,pmu=off`。
3. qemu stderr：`Could not access KVM kernel module: No such file or directory` → `failed to initialize kvm` → QEMU 立即退出。
4. 源碼：kata-containers `src/runtime-rs/crates/hypervisor/src/qemu/cmdline_generator.rs` 硬編碼 `accel: "kvm"`，無設定可切 TCG。
5. 節點實驗：`machine_accelerators = "tcg"` → 仍失敗（`-cpu host`＋`kernel_irqchip=on` 强制 KVM；該欄位只是附加 options）。**已还原**（`machine_accelerators = ""`）。
6. `enable_annotations` 不含 hypervisor 路径／accel 相关欄位，annotation 也無法繞過。

→ **Kata 4.x 在無 KVM 環境完全不可行**（WORK-BREAKDOWN 預期「TCG 軟模擬极慢」不成立）。1.13／1.13a／1.13b／1.13d 實測／1.14／1.15 全部阻塞，解鎖需 `.metal` 或支援嵌套虛擬化的執行個體。

## 3. 各任務實測狀態

| 任務 | 状態 | 記録 |
|---|---|---|
| 1.13 privileged | ⛔ 阻塞 | 需 sandbox Running；無 KVM 無法建 kata pod |
| 1.13a 卷語意 | ⛔ 阻塞 | 同上（gp3 SC 已存在，但 PVC 挂 kata pod 需 sandbox） |
| 1.13b 客體核心 | ⛔ 阻塞 | 客體 kernel 已部署：`vmlinux-6.18.62-211`＋`kata-ubuntu-resolute.image`（/opt/kata/share/kata-containers/）；host kernel 7.0.0-1021-aws vs 客體 6.18.62 的差异**無法實測**（VM 開不了）【僅文件層查証】 |
| 1.13d overhead | 🔶 部分 | 官方 320Mi/250m 已落地 RC；真實校準需 VM，阻塞 |
| 1.14 效能 | ⛔ 阻塞 | 同上 |
| 1.15 EBS＋CNI | ⛔ 阻塞 | gp3 StorageClass（ebs.csi.aws.com）就绪；CNI（canal）就绪；但 kata pod 无法启动，整合不可測 |

## 4. 清理

- `kata-test` namespace 全删（含 10+ 诊断 pod）。
- 節點 kata 設定还原（`machine_accelerators = ""`，grep 查証）。
- 保留：kata-deploy 安装（DS/RC/SA/RB/ConfigMap）、`ip-172-31-0-41` pool=shared label、installer 自動 label。
- 未動既有 namespace（kyverno/argocd/metrics-server/ebs-csi/t-* 等）。

## 5. 重驗方法（硬件到位後）

```bash
# 1. 確認節點有 KVM
ls /dev/kvm && grep -o -m1 -E 'vmx|svm' /proc/cpuinfo
# 2. 重跑第 2 節的 kata-vmcheck pod；预期 uname -a 显示客體 kernel 6.18.6（vs host 7.0.0）
# 3. 依序：privileged pod（1.13）→ PVC gp3 挂載（1.13a/1.15）→ overhead 實測（1.13d）→ fio/sysbench（1.14）
```