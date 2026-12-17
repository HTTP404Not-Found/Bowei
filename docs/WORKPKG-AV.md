# 工作包 AV：kata-deploy 叢集安裝＋實測 1.12–1.15

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 日期：2026-12-16
- 執行者：WORKPKG-AV sub-agent
- 範圍：`hwyuan-gitops/platform/kata-deploy/` apply 至實際 RKE2 叢集＋任務 1.12–1.15 實測
- 前置：`docs/WORKPKG-D.md`（repo 端渲染已完成、handler 衝突已標記）

## 任務狀態總表

| 任務 | 狀態 | 摘要 |
|---|---|---|
| 1.12 kata-deploy 安裝 | ✅ **完成** | 7 資源 apply 成功；DS `kata-deploy` 4/4 Ready（<300s）；RC `kata`＋`kata-qemu-runtime-rs` 建立；4 節點皆獲得 `katacontainers.io/kata-runtime=true`；`/opt/kata` 每節點 678M |
| 1.13 privileged | ⛔ **阻塞（硬體）** | Kata sandbox 無法啟動：t3.large 無 `/dev/kvm`，Kata 4.x runtime-rs 硬編碼 `accel=kvm`＋`-cpu host`，無 TCG 後備（見下） |
| 1.13a 卷語意 | ⛔ 阻塞（同上） | 需 sandbox Running 才能測卷掛載 |
| 1.13b 客體核心 | ⛔ 阻塞（同上） | 客體 kernel 檔已就位（`vmlinux-6.18.62-211`、`kata-ubuntu-resolute.image`）但 VM 開不了，無法比對 `uname -a` |
| 1.13d overhead 校準 | 🔶 部分 | RC 已含官方 `overhead.podFixed`（memory 320Mi／cpu 250m）＝校準起點已落地；**真實校準需 VM 實測，阻塞** |
| 1.14 效能基準 | ⛔ 阻塞（同上） | 需 sandbox Running |
| 1.15 Kata＋EBS＋CNI | ⛔ 阻塞（同上） | gp3 StorageClass 已存在（ebs.csi.aws.com），但 PVC 掛入 kata pod 需 sandbox |
| 1.13c annotation 鎖定 | （F 包範圍） | VAP `tenant-kata-annotations-and-svc` 已在叢集；錨定 RC 名稱 `kata`，本次套用後名稱一致、接口不變 |

## ① RuntimeClass 衝突判定（套用前確認）

兩個目錄都定義名爲 `kata` 的 RC：

| 來源 | handler | overhead | 判定 |
|---|---|---|---|
| `platform/kata-deploy/`（chart 4.4.0 渲染） | `kata-qemu-runtime-rs` | 320Mi/250m | ✅ **以此為準（已套用）** |
| `platform/runtimeclasses/kata.yaml`（任務 2.17） | `kata` | 無 | ❌ 3.x 假設，與 4.4.0 實際注册 handler 不符，**未套用** |

- 集群原況確認：套用前 `kubectl get runtimeclass` 只有 crun／nvidia／nvidia-experimental，**無同名衝突殘留**。
- 只 apply 了 `platform/kata-deploy/`（`kubectl apply -k`），未碰 `platform/runtimeclasses/`。
- Argo CD 已装但当前無任何 Application（`kubectl get applications -A` 空），故無 GitOps 同步互打；**風險留記**：若日後 Argo 同步 `platform/runtimeclasses/`（含 `kata.yaml` handler: kata），會與已存在的 RC `kata`（handler `kata-qemu-runtime-rs`）互打。修法属任務 2.17/E 包：删除或改寫 `runtimeclasses/kata.yaml`（本包範囲外、不得改 repo 原始檔）。
- Kyverno `shared-pool-mutate`（注入 `runtimeClassName: kata`）與 VAP 均以 RC **名稱** `kata` 為錨，名稱一致，接口不受 handler 命名影響。

## ② 實際執行內容（1.12）

1. 集群健康確認：4 節點 Ready、DiskPressure 全 False（WORKPKG-D 時期的 DiskPressure 已消除）、根碟 30G 各節點可用 18–23G。
2. 節點標記：`ip-172-31-0-41` 打标 `node-restriction.kubernetes.io/pool=shared`（RC nodeSelector 需要）。
   - 曾加 taint `platform.hwyuan.uk/pool=shared:NoSchedule` 後**移除**：manifest 的 DaemonSet 無 tolerations，taint 會擋住 kata-deploy 安裝本身。label 保留、无 taint。
   - 注意：DS 無 nodeSelector，故 kata 装在全體 4 節點（含控制節點）；每節點 `/opt/kata` 678M、根碟用量 39%， DiskPressure 無風險，但與 README「shared 池單節點」意圖有偏差（chart 渲染版本身無 nodeSelector，属 repo 現況，未改）。
3. `kubectl apply -k platform/kata-deploy/`：7 資源全 created（SA、ConfigMap、ClusterRole、ClusterRoleBinding、DaemonSet、RC `kata`、RC `kata-qemu-runtime-rs`）。
4. `kubectl -n kube-system rollout status ds/kata-deploy --timeout=300s`：**成功**（4/4 Ready，實測約 2.5 分鐘）。
5. 驗證：
   - `kubectl get runtimeclass` → `kata` handler=`kata-qemu-runtime-rs`、`kata-qemu-runtime-rs` handler=`kata-qemu-runtime-rs`。
   - `kubectl get nodes -l katacontainers.io/kata-runtime=true` → 4/4 節點。
   - 節點上 `/opt/kata` 678M（`du -sh`）、containerd shim 日誌確認 qemu 二進位／kernel／image 已部署。

## ③ 1.13–1.15 實測結果：sandbox 無法啟動（關鍵發現）

### 現象

`runtimeClassName: kata` pod（busybox，排至已打标節點 ip-172-31-0-41）卡 ContainerCreating，kubelet 事件：

```
FailedCreatePodSandBox: failed to create shim task:
  start vm → timed out waiting for QMP ready: qmp.sock → Connection refused (os error 111)
```

### 根因（實機查証，非推測）

1. 節點無 KVM：`ls /dev/kvm` → No such file；`/proc/cpuinfo` 無 `vmx`/`svm` flag（t3.large 不支援嵌套虛擬化）。
2. 節點 journal（`kata[]` unit）顯示 QEMU 實際命令列：
   `-machine q35,accel=kvm,kernel_irqchip=on,...` ＋ `-cpu host,pmu=off`
   qemu stderr：`Could not access KVM kernel module: No such file or directory` → `failed to initialize kvm` → QEMU 立即退出 → shim 等 QMP socket 逾時。
3. **TCG 後備不存在**：
   - 源碼查証（kata-containers main 分支 `src/runtime-rs/crates/hypervisor/src/qemu/cmdline_generator.rs`）：`Machine { accel: "kvm".to_owned(), ... }` —— **硬編碼 kvm**，无設定可改。
   - 節點實驗：把 `configuration-qemu-runtime-rs.toml` 的 `machine_accelerators` 改為 `"tcg"` 後重試 → qemu stderr 仍為 KVM 錯誤（`-cpu host` 與 `kernel_irqchip=on` 强制 KVM；`machine_accelerators` 只是附加 options，無法覆蓋 accel）。實驗後已还原設定（`machine_accelerators = ""`，有 grep 查証）。
   - `enable_annotations` 只開 `enable_iommu/kernel_params/kernel_verity_params/default_vcpus/default_memory`，**無法**用 annotation 覆蓋 hypervisor 設定。
   - 其他 shim（cloud-hypervisor、dragonball）同样需硬體虛擬化，無解。

### 結論

**在無 KVM 的 t3.large 上，Kata Containers 4.x（runtime-rs＋qemu shim）無法啟動任何 sandbox。** WORK-BREAKDOWN 预期「TCG 軟模擬、极慢」不成立——實际是**完全不可行**。1.13／1.13a／1.13b／1.13d（實測部分）／1.14／1.15 全部因此阻塞，非配置錯誤、非 repo bug。

### 解鎖選項（供決策，本包未執行）

1. 換支援 KVM 的執行個體：AWS `.metal`（bare metal，如 m5.metal）或确认支援嵌套虛擬化的類型＋AMI 開嵌套（現行 Nitro 類型不支援嵌套）。成本高，lab 預算需評估。
2. 放弃在 lab 集群實測 1.13–1.15，改標「設計驗證完成、實測待硬件」；1.12 交付（安装＋RC）已完整。
3. 若僅需验证 runtime 整合語意（RC/handler/CNI/CSI 挂載路徑），可用 fake/mock 方案，但非 DoD 原意。

## ④ Overhead 校準（1.13d）現況

- 已落地：RC `kata` 含官方 `overhead.podFixed: memory 320Mi / cpu 250m`（chart `overheadEnabled: true` 渲染）。
- 未完成的真實校準（實測 sandbox 内存／開機開銷後回填）需 VM 可启动，阻塞。
- 参考值：QEMU 命令行 `-m 2G`（default_memory 2048＋overhead_memory 32）為 guest 配置，非 host 實际開銷；host 端實際 sandbox 開銷無法在無 VM 下量測。【不確定】官方 320Mi/250m 是否贴切 t3 等级负载，需硬件到位後校準。

## ⑤ 清理與保留

- 已清理：`kata-test` namespace 全删（含所有 diag/test pod）；節點 kata 設定還原。
- 已保留：kata-deploy 安装本體（DS 4/4、SA/RB/ConfigMap、兩個 RC）、`ip-172-31-0-41` 的 `pool=shared` label、各節點 `katacontainers.io/kata-runtime=true`／`kata-deploy.katacontainers.io/default=true` label（installer 自動打上）。
- 未動：kyverno／argocd／metrics-server／ebs-csi、其他測試 namespace。
- 未改：repo 任何原始檔。

## 産物清單

- 新增：本檔 `docs/WORKPKG-AV.md`
- 新增：`lab/KATA-TEST.md`（實測腳本＋結果記錄）
- 集群變更：apply `platform/kata-deploy/`（7 資源）＋1 節點 label
- 阻塞記錄：1.13–1.15 需 KVM 硬件（見 ③）