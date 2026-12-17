# KATA-KVM-DECISION：任務 1.13–1.15 阻塞的最終決策文件

> 產生日期：2026-12-16（Asia/Taipei）｜工作包 FH
> 狀態：**定案（文件層）**。
> 上游證據：`docs/WORKPKG-AV.md`（1.12 完成；1.13–1.15 實測阻塞根因）、`docs/WORKPKG-CX.md` 與 `lab/KATA-KVM-OPTIONS.md`（機型巢狀虛擬化矩陣）、`docs/WORKPKG-D.md`（repo 端渲染）、`docs/RKE2-FINAL-DECISION.md`（正式環境定案）、`lab/KATA-TEST.md`（實測腳本與結果）。
> 範圍規則：本檔與 `docs/WORKPKG-FH.md` 皆為新檔；未修改、未刪除、未搬移任何既有檔案。

## 一、結論

**Lab 現況對任務 1.13／1.13a／1.13b／1.13d（實測部分）／1.14／1.15 判定「不可行」，全數結案為「設計驗證完成、實測待硬件」（CX 決策 B 為現行生效決策）。**

判定依據三層：

1. **軟件面已完備**：kata-deploy 4.4.0 已部署至 Lab 集群（DS 4/4 Ready、RC `kata`／`kata-qemu-runtime-rs` 就绪、4 節點均有 `katacontainers.io/kata-runtime=true`、客體 kernel `vmlinux-6.18.62-211`＋`kata-ubuntu-resolute.image` 已就位）。配置、渲染、安裝、准入接口（VAP／Kyverno 錨定 RC 名稱 `kata`）全部驗證通過。
2. **硬件面在 Lab 不可行**：Lab worker 為 t3.large，無 `/dev/kvm`、`/proc/cpuinfo` 無 `vmx`；Kata 4.x runtime-rs 硬編碼 `accel=kvm`＋`-cpu host`，**無 TCG 後備**（WORKPKG-AV 源碼查証＋節點實測雙重证伪「TCG 軟模擬」預期）。此為机型能力缺失，非配置錯誤、非 repo bug。
3. **Lab 內唯一理論路徑已不可執行**：CX 發現的 NV 機型路徑（m8i.large／m7i.large＋`NestedVirtualization=enabled`，見 `lab/KATA-KVM-OPTIONS.md` §3）在目錄層面成立，但 **Lab session 凭证已撤銷**（`voc-cancel-cred` explicit deny，含 DryRun 探针），且 `--cpu-options` 是否被 Pvoclabs2 政策允許**從未验证**。沒有可用凭证，該路徑在 Lab 現況下無法執行——故 Lab 判定不可行。

**正式環境（正式帳號＋Terraform 已定案之 `hwyuan-infra/terraform/lab-cluster/`）不存在上述阻塞**：無 xlarge 尺寸限制、可自建 IAM role、可自由选择 NV 支援机群或裸金属。解鎖條件見 §四。

## 二、證據

### 2.1 AV 實測（KVM 阻塞根因，`docs/WORKPKG-AV.md` ③、`lab/KATA-TEST.md`）

- `runtimeClassName: kata` pod 卡 ContainerCreating：`FailedCreatePodSandBox: failed to create shim task: start vm → timed out waiting for QMP ready: qmp.sock → Connection refused (os error 111)`。
- 節點查証：`ls /dev/kvm` → No such file；`/proc/cpuinfo` 無 `vmx`／`svm`（t3.large 不支援嵌套虛擬化）。
- 節點 journal（`kata[]` unit）QEMU 實際命令列：`-machine q35,accel=kvm,kernel_irqchip=on,...`＋`-cpu host,pmu=off`；stderr：`Could not access KVM kernel module: No such file or directory` → `failed to initialize kvm` → QEMU 立即退出。
- TCG 後備不存在：源碼查証（kata-containers main `cmdline_generator.rs`：`Machine { accel: "kvm".to_owned(), ... }` 硬編碼）＋節點實驗（改 `configuration-qemu-runtime-rs.toml` 的 `machine_accelerators = "tcg"` 後 qemu 仍报 KVM 錯誤；實驗後已還原）。cloud-hypervisor／dragonball shim 同样需硬件虛擬化。
- 各任務狀態：1.12 ✅ 完成；1.13／1.13a／1.13b／1.14／1.15 ⛔ 阻塞；1.13d 🔶 部分（官方 `overhead.podFixed` 320Mi/250m 已落地，真實校準需 VM）；1.13c 属 F 包（VAP 已在集群、實機拒絕測試通過）。

### 2.2 CX 機型矩陣（`docs/WORKPKG-CX.md`、`lab/KATA-KVM-OPTIONS.md`）

- AWS 官方（2026-12-16 抓取）：虚拟 EC2 实例支援巢狀虛擬化，Nitro L0 將 Intel VT-x 直通给 L1（"the Nitro System passes the processor extensions, such as Intel VT-x, to instances"），**无额外费用**；L1 hypervisor 支援 KVM、Hyper-V。
- 目录实测（us-west-2，1,394 型）：**166 型** `SupportedFeatures` 含 `nested-virtualization`；Lab 尺寸上限（≤large）内 **18 型**（全為 2 vCPU）；其中仅 **m7i.large、m8i.large** 有 phase0 DryRun ALLOWED 記錄。
- 关键对照：`m7i.large`／`m8i.large` → `['nested-virtualization','metal-compatibility']`；`t3.large`／`m5.large`／`c5.large`／`m6i.large` → `SupportedFeatures` 空。**DryRun 通过 ≠ 支援 NV**。
- 排除路径：`.metal` 裸金属（us-west-2 供給 131 型，最小 48 vCPU）全超 Lab「xlarge 以上 explicit deny」；t2.*、Graviton 不在官方 NV 清单；TCG 软模拟已被 AV 实机证伪。
- 既有文档更正記錄（未改档）：`docs/phase0-baseline.md` §0.2「t3、m5、m6i、m7i、m8i 世代均支援巢狀虛擬化」**有誤**——实测仅 m7i／m8i（及 c7i／c8i／r7i／r8i／i7i／x8i 机群）支援。更正属后续工作包（本包范围规则禁止修改既有档案）。

### 2.3 Lab 不可執行的直接原因（`docs/WORKPKG-CX.md` 未解事项 1、2）

- Lab session 凭证于 CX 任务中途被撤銷：全部 EC2 API 呼叫（含 DryRun）被 `voc-cancel-cred` identity policy explicit deny。
- `--cpu-options "NestedVirtualization=enabled"` 的 RunInstances／`modify-instance-cpu-options` 是否被 Lab 政策允许，**未验证**（探针被凭证撤銷挡下）。
- Lab 预算（m8i.large 相对 t3.large 价差）、AMI/内核兼容（Ubuntu 24.04 AMI 在 m8i 上 `kvm_intel` 加载、`/dev/kvm` 出现）均【不確定／未实机验证】。

## 三、判定：Lab 不可行；各任务结案口径

| 任务 | 结案状态 | 口径 |
|---|---|---|
| 1.12 kata-deploy 安装 | ✅ 完成 | DS 4/4 Ready、雙 RC 就緒、4 節點 label＋`/opt/kata` 678M；交付完整 |
| 1.13 privileged | ⛔ 结案 | 設計驗證完成、實測待硬件（需 KVM 之執行個體） |
| 1.13a 卷語意 | ⛔ 结案 | 同上；gp3 StorageClass 已就緒，PVC 挂入 kata pod 需 sandbox |
| 1.13b 客體核心 | ⛔ 结案 | 同上；客體 kernel／image 已部署，VM 開不了無法比對 `uname -a` |
| 1.13c annotation 鎖定 | 🔶（F 包范围） | VAP `tenant-kata-annotations-and-svc` 已在集群、實機拒絕測試通過；RC 名稱錨定不变 |
| 1.13d overhead 校準 | 🔶 部分结案 | 官方 320Mi/250m 已落地 RC 作校準起點；真實校準待硬件 |
| 1.14 效能基準 | ⛔ 结案 | 同上；且即使解鎖，NV 虚拟实例量测须标注语境，不可与裸金属直接对比 |
| 1.15 Kata＋EBS＋CNI | ⛔ 结案 | gp3 SC＋canal 就緒；kata pod 无法启动，整合不可測；另有 0.25 Calico 决策偏差（RKE2-FINAL-DECISION §4） |

**不采纳的替代方案**：TCG 软模拟（已证伪）；t2.*（不在官方 NV 清单）；fake/mock sandbox（非 DoD 原意，WORKPKG-AV 解鎖選項③）。

## 四、正式環境解鎖條件（具體、可執行）

正式環境（正式帳號；Terraform 代码已定案於 `hwyuan-infra/terraform/lab-cluster/`，未 apply）满足全部前置，解鎖條件如下：

### 4.1 机型与启用（二选一）

**路徑 A（建議）：NV 虚拟实例**
1. worker 机型改为 NV 支援机群（`lab/KATA-KVM-OPTIONS.md` §3.2 之 18 型任选；建议 `m8i.large` 或 `m7i.large` 起步，基准需求可升 xlarge——正式环境无尺寸限制）：更新 `hwyuan-infra/terraform/lab-cluster/main.tf` 的 `var.worker_instance_type`（现默认 `t3.large`）。
2. Launch Template（worker 與 control 若需）加 `cpu_options { nested_virtualization = "enabled" }`，或 launch 时 `--cpu-options "NestedVirtualization=enabled"`；既有实例用 `aws ec2 modify-instance-cpu-options --instance-id i-xxxx --nested-virtualization enabled`（需先 stop；本机 aws-cli/1.46.1 已验证命令存在）。
3. NV 功能官方明示**无额外费用**；仅机型价差需依正式账号 Pricing 复核【不確定】。

**路徑 B（備援）：裸金属 `.metal`**
- 正式环境无「xlarge 以上 deny」政策，可选任一 `.metal`（如 m5.metal／m7i.metal 系）；原生 VT-x、无需 NV 参数、无嵌套开销，1.14 基准数据最具代表性；成本较高。

### 4.2 节点内验证（解锁的充分条件）

```bash
grep -c vmx /proc/cpuinfo    # 应 ≥ 1
ls -l /dev/kvm               # 应存在（缺失时 sudo modprobe kvm_intel）
```
两项通过即满足 Kata runtime-rs `accel=kvm` 路径的硬件前提。

### 4.3 集群与部署前置

1. AMI：Ubuntu 24.04（`ami-07c8d811e6ed3823c` 同源或正式账号等效 AMI）；`kvm_intel` 模组加载【待实机验证】。
2. worker 根碟 ≥50GB gp3 encrypted（RKE2-FINAL-DECISION §5 教訓；Terraform 已落实）。
3. 新节点加入 RKE2 后确认 kata-deploy DS 自动覆盖（现 DS 无 nodeSelector，装于全体节点）。
4. shared 池打标：`node-restriction.kubernetes.io/pool=shared`（RC nodeSelector 需要）。
5. **解决 RC 冲突**：删除或改写 `platform/runtimeclasses/kata.yaml`（handler `kata`，3.x 假设）——否则 Argo CD 同步时会与已存在的 RC `kata`（handler `kata-qemu-runtime-rs`，4.4.0 实况）互打（WORKPKG-AV ①、WORKPKG-D ③；属任务 2.17／E 包范围）。以 `platform/kata-deploy/` 渲染版为准。

### 4.4 实测序列（解锁后执行）

依 `lab/KATA-TEST.md` 重跑：1.13（privileged pod）→ 1.13a（卷挂載）→ 1.13b（客體 `uname -a`）→ 1.13d（overhead 实测校準回填）→ 1.14（fio/sysbench 基准）→ 1.15（EBS＋CNI 整合）。
- 路径 A 时所有 1.13d／1.14 数据须标注「于 NV 虚拟实例量测」，不可与裸金属／其他环境直接对比。
- 1.15 另需先落定 0.25 Calico 决策（Lab 现况 canal 偏差；正式环境目标 Calico＋WireGuard，RKE2-FINAL-DECISION §4）。

### 4.5 回写

实测结果回写 WORKPKG-AV／phase 文档，并更新 `docs/risks-status.md` R2（Kata 巢狀虛擬化效能開銷）状态。

## 五、未解决事项

1. Lab session 恢复方式与时点【不確定】——若恢复，CX 决策 A（NV 路径）理论上仍可在 Lab 执行，但需先验证 `--cpu-options` 政策许可；本决策不依赖其发生。
2. m8i.large／m7i.large 相对 t3.large 价差【不確定】（Pricing API 下载失败）。
3. Ubuntu 24.04 AMI 在 NV 实例上 `kvm_intel`／`/dev/kvm`【未实机验证】。
4. `docs/phase0-baseline.md` §0.2 机型 NV 叙述更正（CX 2.4 记录在案，待后续工作包处理；本包不得改档）。
5. `platform/runtimeclasses/kata.yaml` handler 冲突修复（§4.3-5，属 2.17／E 包）。

—— KATA-KVM-DECISION 完（2026-12-16，工作包 FH）。
