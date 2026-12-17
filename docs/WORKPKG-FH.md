# WORKPKG-FH：Kata 1.13–1.15 阻塞最終決策文件

> 日期：2026-12-16（Asia/Taipei）
> 執行者：WORKPKG-FH sub-agent
> 範圍：僅新增兩檔——`docs/KATA-KVM-DECISION.md`（最終決策）＋本檔；**未修改、未刪除、未搬移任何既有檔案**。
> 上游：`docs/WORKPKG-AV.md`（1.12 完成；1.13–1.15 實測阻塞根因）、`docs/WORKPKG-CX.md`＋`lab/KATA-KVM-OPTIONS.md`（機型 NV 矩陣）、`docs/WORKPKG-D.md`（repo 端渲染）、`docs/RKE2-FINAL-DECISION.md`（正式環境定案）、`lab/KATA-TEST.md`（實測記錄）。

## 任務狀態總表

| 步驟 | 狀態 | 摘要 |
|---|---|---|
| 1. 上游證據盤點 | ✅ | 讀畢 AV／CX／D／RKE2-FINAL-DECISION／KATA-KVM-OPTIONS／KATA-TEST／risks-status／DECISIONS-LOG／decisions／WORK-BREAKDOWN-REMAIN／terraform lab-cluster，確認阻塞事實鏈完整 |
| 2. 判定 Lab 可行性 | ✅ | 判定**不可行**：t3.large 無 KVM＋runtime-rs 無 TCG 後備（AV 实机证伪）；CX NV 路徑因 Lab 凭证撤销（`voc-cancel-cred` explicit deny）＋`--cpu-options` 政策未验证而不可执行 |
| 3. 各任務結案口径 | ✅ | 1.12 ✅ 完成；1.13／1.13a／1.13b／1.14／1.15 ⛔「設計驗證完成、實測待硬件」（CX 決策 B 生效）；1.13d 🔶 部分（官方 overhead 起點已落地）；1.13c 属 F 包 |
| 4. 正式環境解鎖條件 | ✅ | 写入 KATA-KVM-DECISION §四：NV 机型（m8i／m7i＋`NestedVirtualization=enabled`）或裸金属；节点验证 `vmx`／`/dev/kvm`；根碟 ≥50GB；RC 冲突修复（`runtimeclasses/kata.yaml` handler）；实测序列与 NV 语境标注 |
| 5. 决策文件产出 | ✅ | `docs/KATA-KVM-DECISION.md`（结论／证据／判定表／解锁条件／未解决事项五节） |

## 關鍵判定與依據（摘要，全文見 KATA-KVM-DECISION.md）

1. **阻塞根因（硬件，非配置）**：Kata 4.x runtime-rs 硬編碼 `accel=kvm`＋`-cpu host`、無 TCG 後備；t3.large 无 `/dev/kvm`、无 `vmx` → 任何 kata sandbox 无法启动（AV 源碼＋節點雙重查証）。
2. **CX NV 矩陣的重點**：166 型支援 NV；Lab ≤large 内 18 型，仅 m7i／m8i.large 有 DryRun ALLOWED；`.metal` 全超 Lab 尺寸上限；t3／m5／m6i 不支援 NV（DryRun 通过 ≠ 支援 NV）。
3. **Lab 不可行的直接原因**：Lab session 凭证已撤销，NV 路径（CX 决策 A）在现况下无凭证可执行、政策许可未验证 → 本决策以 CX 决策 B（标记结案）为生效决策，并完整写下正式环境解锁条件。
4. **与 CX 结论的差异说明**：CX 当时采纳决策 A（待 Lab 恢复后执行 NV 路径）；FH 最终决策改为「Lab 现况不可行、决策 B 生效」，因凭证撤销使决策 A 的前置（Lab session 恢复）不可得且时点不明。若日后 Lab 恢复并验证 `--cpu-options` 许可，决策 A 仍可照 CX §四序列执行——此点已写入 KATA-KVM-DECISION §五-1，不影响本案结案。
5. **正式环境无阻塞**：Terraform（`hwyuan-infra/terraform/lab-cluster/`）已定案未 apply；正式账号无尺寸 deny、可自建 role；解锁只需换 NV 机型或裸金属＋`cpu_options`＋验证 `/dev/kvm`，再依 `lab/KATA-TEST.md` 重跑 1.13–1.15。

## 未解决事项（移交）

1. `docs/phase0-baseline.md` §0.2 机型 NV 叙述有误（t3／m5／m6i 不支援），更正属后续工作包（CX 2.4 已记录）。
2. `platform/runtimeclasses/kata.yaml` handler 冲突（`kata` vs `kata-qemu-runtime-rs`）修复属任务 2.17／E 包，为正式环境重跑 1.13–1.15 的前置。
3. 1.15 另依赖 0.25 Calico 决策（Lab 现况 canal 偏差）。
4. m8i／m7i 价差、Ubuntu 24.04 AMI 在 NV 实例上 `kvm_intel`／`/dev/kvm` 均未实机验证【不確定】。
5. Lab session 恢复方式与时点【不確定】。

## 産物清單

- 新增：`docs/KATA-KVM-DECISION.md`（最終決策文件）
- 新增：本檔 `docs/WORKPKG-FH.md`
- 未改動：任何既有檔案（含 WORKPKG-AV／CX／D、phase0-baseline、runtimeclasses、terraform）；未删除、未搬移任何檔案

—— 工作包 FH 完（2026-12-16）。
