# Kata × KVM：Lab 機型巢狀虛擬化支援矩陣與選項

> 工作包 CX 產出（2026-12-16）。關聯：`docs/WORKPKG-AV.md`（1.13–1.15 阻塞根因）、`docs/WORKPKG-CX.md`（最終決策）、`docs/phase0-baseline.md` §0.2（機型 DryRun 記錄）。
> 資料快照時間：2026-12-16（Lab 憑證於任務中途被撤銷前的完整目錄）。

## 1. 背景：為何需要 /dev/kvm

- Kata Containers 4.x（runtime-rs）將 QEMU 硬編碼為 `accel=kvm` + `-cpu host`，**無 TCG 後備**（WORKPKG-AV §③ 實測：`Could not access KVM kernel module: No such file or directory`、QMP `Connection refused (os error 111)`）。
- 现行 Lab 集群为 4× t3.large；实机确认 t3.large 無 `/dev/kvm`、`/proc/cpuinfo` 無 `vmx` → 1.13–1.15 阻塞。
- 旧假设（WORKPKG-AV 解鎖選項①）：只有 `.metal` 裸金属能跑 KVM，且全被 Lab 政策挡。**此假设已被下列发现推翻**——AWS 现已支援在「虚拟实例」内跑 KVM。

## 2. 关键发现：AWS 虚拟实例巢状虚拟化（2026）

AWS 允许**虚拟（非裸金属）EC2 实例**内部运行 hypervisor（KVM／Hyper-V）：Nitro System（L0）将 Intel VT-x 等处理器扩展直通给实例（L1），官方文件原文："the Nitro System passes the processor extensions, such as Intel VT-x, to instances"。

- 官方文件（主要来源）：<https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/amazon-ec2-nested-virtualization.html>
- 公告：AWS What's New（2026-02，依 URL 路径）：<https://aws.amazon.com/about-aws/whats-new/2026/02/amazon-ec2-nested-virtualization-on-virtual/>
- **无额外费用**（官方文件："There is no additional cost for using nested virtualization."）

官方支援机群（Considerations 节）：

| 用途 | 机群 |
|---|---|
| General Purpose | M7i、M7i-flex、M8i、M8id、M8i-flex |
| Compute Optimized | C7i、C7i-flex、C8i、C8id、C8i-flex |
| Memory Optimized | R7i、R7iz、R8i、R8id、R8i-flex、X8i |
| Storage Optimized | I7i、I7ie |

支援的 L1 hypervisor：KVM、Hyper-V。**Graviton（ARM）不在清单**（VT-x 直通为 x86 机制）。

## 3. Lab 机型 × NV 支援矩阵（实测）

数据来源：`aws ec2 describe-instance-types --region us-west-2` 完整目录（1,394 型，`ProcessorInfo.SupportedFeatures` 栏位）＋ `describe-instance-type-offerings`（AZ 级供给）。

### 3.1 phase0 DryRun 允许机型（docs/phase0-baseline.md §0.2）对照

| 机型 | SupportedFeatures（实测） | 结论 |
|---|---|---|
| t3.medium / t3.large | （空） | ❌ 无 NV——现行集群机型，实机确认无 /dev/kvm |
| m5.large / c5.large | （空） | ❌ 无 NV |
| m6i.large | （空） | ❌ 无 NV |
| **m7i.large** | `nested-virtualization`、`metal-compatibility` | ✅ **有 NV 且 Lab DryRun ALLOWED** |
| **m8i.large** | `nested-virtualization`、`metal-compatibility` | ✅ **有 NV 且 Lab DryRun ALLOWED** |

### 3.2 Lab 尺寸上限（≤ large）内全部 NV 机型（us-west-2 有供给，共 18 型）

```
c7i-flex.large   c7i.large   c8i-flex.large   c8i.large   c8id.large
i7i.large        i7ie.large  m7i-flex.large   m7i.large   m8i-flex.large
m8i.large        m8id.large  r7i.large        r7iz.large  r8i-flex.large
r8i.large        r8id.large  x8i.large
```

全部 2 vCPU；内存 4 GiB（c 系）～32 GiB（x8i）。其中仅 **m7i.large、m8i.large** 有 phase0 DryRun ALLOWED 记录；其余机型的 Lab 权限【不確定】（未做 DryRun）。

### 3.3 排除路径

| 路径 | 排除原因 |
|---|---|
| `.metal` 裸金属（us-west-2 供给 131 型） | 最小非 Mac `.metal` 为 48 vCPU（m5zn.metal）；全部超过 Lab「xlarge 以上 explicit deny」（Pvoclabs2 identity policy）；成本亦过高 |
| t2.*（旧 Xen 世代的传统认知） | 不在官方 NV 支援清单；目录中 166 个 NV 机型全为 Intel 7/8 代 Nitro 机群 |
| Graviton（t4g/c6g/c7g…） | 官方清单仅 Intel 机群 |
| t3 上跑 TCG 软模拟 | Kata 4.x runtime-rs 无 TCG 后备（WORKPKG-AV §③ 实机证伪） |

### 3.4 对 phase0-baseline.md §0.2 的更正（本包未改档，仅记录）

原 line 24「巢狀虛擬化（Intel VT-x / KVM）：t3、m5、m6i、m7i、m8i 世代均支援」**有误**：

- 目录实测：t3／m5／m6i 的 `SupportedFeatures` 为空（无 NV）；仅 m7i／m8i（及 c7i／c8i／r7i／r8i／i7i／x8i 机群）支援。
- **DryRun 通过 ≠ 支援 NV**：t3.large DryRun 通过但实机无 /dev/kvm。
- 建议后续工作包更正该文件（本包范围规则：不得修改既有档案）。

## 4. 启用方式

### 4.1 新实例（建议路径）

```bash
aws ec2 run-instances --region us-west-2 \
  --image-id ami-07c8d811e6ed3823c \
  --instance-type m8i.large \
  --cpu-options "NestedVirtualization=enabled" \
  --key-name <lab-key> \
  --block-device-mappings '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":50,"VolumeType":"gp3","Encrypted":true}}]'
```

### 4.2 既有实例（需先 stop）

```bash
aws ec2 modify-instance-cpu-options --region us-west-2 \
  --instance-id i-xxxx --nested-virtualization enabled
```

（本机 CLI aws-cli/1.46.1 已验证两条命令均存在。）

### 4.3 开机后验证（执行于实例内）

```bash
grep -c vmx /proc/cpuinfo    # 应 ≥ 1
ls -l /dev/kvm               # 应存在
sudo modprobe kvm_intel      # 若 /dev/kvm 缺失时尝试
```

## 5. 对 Kata 1.13–1.15 的影响

- m8i.large／m7i.large ＋ NV 开机后 `/dev/kvm` 存在 → Kata runtime-rs 的 `accel=kvm` 路径可用 → 1.13／1.13a／1.13b／1.13d／1.14／1.15 可实測。
- kata-deploy DaemonSet 现覆盖全部 4 节点（4/4 Ready）；新节点加入后应自动覆盖（执行时复核 DS selector／无 nodeSelector 限制）。
- **基准注记**：NV 实例（Nitro L0 内的 L1）相对裸金属有额外虚拟化开销；1.13d overhead 校准与 1.14 效能数字须标注「于 NV 虚拟实例量测」，不可直接与裸金属／正式环境数字对比。
- 客體核心 vmlinux-6.18.62 ＋ kata-ubuntu image 由 kata-deploy 备妥；Ubuntu 24.04 AMI（ami-07c8d811e6ed3823c）的 kvm_intel 模组应可用【未实机验证】。

## 6. 证据与查询命令

```bash
# 完整目录（含 ProcessorInfo.SupportedFeatures）——本任务于凭证撤销前取得
aws ec2 describe-instance-types --region us-west-2 --output json
# NV 筛选（官方文件推荐查询方式）
aws ec2 describe-instance-types --region us-west-2 \
  --filters "Name=processor-info.supported-features,Values=nested-virtualization" \
  --query "InstanceTypes[].InstanceType"
# AZ 级供给
aws ec2 describe-instance-type-offerings --region us-west-2 --location-type availability-zone
```

⚠️ 注意：本任务中途 Lab 凭证被撤销（`voc-cancel-cred` identity policy explicit deny，全部 EC2 呼叫被拒，含 DryRun 探针）；上述目录为撤销前取得。复核或执行需待 Lab session 恢复。
