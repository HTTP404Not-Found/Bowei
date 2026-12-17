# WORKPKG-CX：1.13–1.15 Kata KVM 阻塞研究與最終決策

> 日期：2026-12-16。范围：本檔＋`lab/KATA-KVM-OPTIONS.md`（皆新檔；未修改、未刪除、未搬移任何既有檔案）。
> 上游：`docs/WORKPKG-AV.md`（1.12 完成；1.13–1.15 阻塞於「t3.large 無 /dev/kvm」）、`docs/RKE2-FINAL-DECISION.md`。
> 詳細技術矩陣見 `lab/KATA-KVM-OPTIONS.md`；本檔為結論與決策。

## 一、結論

**Lab 內存在可行路徑，1.13–1.15 不应直接关闭。**

1. **推翻旧假设**：WORKPKG-AV 解鎖選項①假設「現行 Nitro 型號不支援嵌套虛擬化、只有 .metal 可以」——**错误**。AWS 已於 2026 年起讓**虚拟 EC2 实例**支援巢狀虛擬化（Nitro L0 將 Intel VT-x 直通给 L1，官方文件明言 "the Nitro System passes the processor extensions, such as Intel VT-x, to instances"），且**无额外费用**。
2. **可行机型**：`m8i.large` 与 `m7i.large` 的 `ProcessorInfo.SupportedFeatures` 实测含 `nested-virtualization`，且两者在 phase0 DryRun 中均为 Lab ALLOWED。开启方式：launch 时 `--cpu-options "NestedVirtualization=enabled"`（或既有实例 `modify-instance-cpu-options`）。
3. **无 `/dev/kvm` 的真因修正**：t3.large 无 KVM 是**机型本身不支援**（t3/m5/c5/m6i 的 SupportedFeatures 为空），不是 launch 参数问题；但换成 m7i/m8i 世代＋NV 参数即可解。
4. **`.metal` 路径确认不可行**：us-west-2 供给的 131 种裸金属最小为 48 vCPU（m5zn.metal），全部超过 Lab「xlarge 以上 explicit deny」政策。
5. **最终决策**：
   - **决策 A（采纳）**：以 `m8i.large`（备选 m7i.large）＋ `NestedVirtualization=enabled` 新增一台 worker（或替换一台现有 worker），验证 `/dev/kvm` 后重跑 1.13–1.15。**前提**：Lab session 恢复＋Lab policy 允许 `--cpu-options`（见未解事项 1、2）。
   - **决策 B（后备，若决策 A 被 Lab 政策挡下）**：依 WORKPKG-AV 解鎖選項②，将 1.13–1.15 标记「設計驗證完成、實測待硬件」并结案——1.12 交付（kata-deploy 部署＋RC/DS 就绪）已完整，Kata 配置本身已在真实集群验证到 QEMU 启动阶段，唯一缺口是硬件虚拟化扩展。
   - **不采纳**：TCG 软模拟（Kata 4.x runtime-rs 无 TCG 后备，WORKPKG-AV 已实机证伪）；t2.*（不在官方 NV 支援清单）。

## 二、证据

### 2.1 AWS 官方文件（2026-12-16 抓取）

- 来源：<https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/amazon-ec2-nested-virtualization.html>；公告 <https://aws.amazon.com/about-aws/whats-new/2026/02/amazon-ec2-nested-virtualization-on-virtual/>
- 支援机群：GP = M7i/M7i-flex/M8i/M8id/M8i-flex；CO = C7i/C7i-flex/C8i/C8id/C8i-flex；MO = R7i/R7iz/R8i/R8id/R8i-flex/X8i；SO = I7i/I7ie。
- L1 hypervisor：KVM、Hyper-V。「There is no additional cost for using nested virtualization.」
- 启用语法（文件原文）：`aws ec2 run-instances --instance-type r8i.4xlarge --cpu-options "NestedVirtualization=enabled" ...`；既有实例用 `modify-instance-cpu-options`（本机 CLI aws-cli/1.46.1 已验证命令存在）。

### 2.2 目录 API 实测（凭证撤销前取得，us-west-2）

- `describe-instance-types`：1,394 型中 **166 型** `SupportedFeatures` 含 `nested-virtualization`；全部在 us-west-2 有 AZ 级供给。
- Lab 尺寸上限（≤ large）内的 NV 机型共 **18 型**（c7i-flex/c7i/c8i-flex/c8i/c8id/i7i/i7ie/m7i-flex/m7i/m8i-flex/m8i/m8id/r7i/r7iz/r8i-flex/r8i/r8id/x8i `.large`），全为 2 vCPU。
- 关键对照：`m7i.large`、`m8i.large` → `['nested-virtualization','metal-compatibility']`；`t3.large`、`m5.large`、`c5.large`、`m6i.large` → `SupportedFeatures` 空。
- Lab DryRun 记录（phase0-baseline §0.2）：m7i.large、m8i.large ALLOWED；t3.xlarge/m5.xlarge/c5.xlarge/m8i.xlarge/g4dn.xlarge DENIED（Pvoclabs2）。
- 裸金属：131 型供给，最小 48 vCPU → 全超 Lab 尺寸上限。

### 2.3 实机证据（承 WORKPKG-AV）

- t3.large worker 上：`ls /dev/kvm` → No such file；`/proc/cpuinfo` 无 `vmx`/`svm`；kata shim 报错 `Could not access KVM kernel module` → `failed to initialize kvm`；QEMU 命令列 `-machine q35,accel=kvm,...`、`-cpu host,pmu=off`。
- kata-deploy DS 4/4 Ready、RC `kata-qemu-runtime-rs` 就绪、4 节点均有 `katacontainers.io/kata-runtime=true` label——软件面已完备，只缺硬件虚拟化扩展。

### 2.4 对既有文档的更正记录（未改档）

- `docs/phase0-baseline.md` §0.2 line 24「t3、m5、m6i、m7i、m8i 世代均支援巢狀虛擬化」**有误**：实测仅 m7i/m8i（及 c7i/c8i/r7i/r8i/i7i/x8i）支援；t3/m5/m6i 不支援。DryRun 通过 ≠ 支援 NV。建议后续工作包更正（本包范围规则禁止修改既有档案）。

## 三、未解决事项

1. **Lab 凭证已撤销**：本任务中途 EC2 API 全部被 `voc-cancel-cred` identity policy explicit deny（含 DryRun 探针），疑似 Lab session 结束/过期。执行决策 A 前需先恢复 Lab session（重新开启 lab 并取得新凭证）【不確定恢复方式与时点】。
2. **`--cpu-options` 的 Lab policy 许可未验证**：DryRun 探针被凭证撤销挡下，无法确认 Pvoclabs2 是否允许带 `NestedVirtualization=enabled` 的 `RunInstances`／`modify-instance-cpu-options`。若被拒 → 转决策 B。
3. **Lab 预算**：m8i.large 相对 t3.large 的单价差【不確定】（Pricing API 下载失败，公开价格页未取得）；NV 功能本身官方明示无额外费用。新增第 5 台节点 vs 替换一台 worker 的成本差异同样【不確定】。
4. **AMI/内核兼容**：ami-07c8d811e6ed3823c（Ubuntu 24.04.5）在 m8i 上开机、kvm_intel 模组加载、`/dev/kvm` 出现——推论可行但【未实机验证】。
5. **NV 实例性能折损**：L1-in-L0 嵌套的虚拟化开销会影响 1.14 效能基准与 1.13d overhead 校准的代表性；量测结果须标注「NV 虚拟实例」语境，不可与裸金属直接对比。
6. **phase0-baseline.md 更正**：见 2.4，需后续工作包处理（本包不得改档）。

## 四、建议执行序列（供决策 A 使用，待 Lab 恢复后）

1. 恢复 Lab session → `aws ec2 describe-instance-types --region us-west-2 --filters "Name=processor-info.supported-features,Values=nested-virtualization"` 复核目录（确认凭证恢复后 API 可用）。
2. DryRun：`run-instances --dry-run --instance-type m8i.large --cpu-options "NestedVirtualization=enabled" ...`；若 `Pvoclabs2` 拒绝 → 改试 `m7i.large` → 仍拒 → 转决策 B。
3. 正式 launch m8i.large（根碟 ≥50GB gp3 encrypted、与现有 worker 同 subnet/SG、同 key-pair），加入 RKE2 worker（token 取自控制节点，不写入 repo）。
4. 节点内验证：`grep -c vmx /proc/cpuinfo` ≥1、`ls /dev/kvm` 存在。
5. 重跑 `lab/KATA-TEST.md` 1.13/1.13a/1.13b/1.13d/1.14/1.15 于该节点（或替换一台旧 worker 后全节点重测）。
6. 结果回写 WORKPKG-AV／phase 文档，标注 NV 语境。

—— 工作包 CX 完（2026-12-16）。产出：本檔＋`lab/KATA-KVM-OPTIONS.md`。未修改任何既有档案。
