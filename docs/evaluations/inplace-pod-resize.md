# 評估：原地調整資源（In-Place Pod Resize）（任務 2.27）

> 版本：v0.2（2026-12-16；依 WORKPKG-IX 實測回填，WORKPKG-MZ 執行）｜DoD（tasks.md 第 360–361 行）：測試 In-Place Pod Resize（Kubernetes 1.35 起 GA）在 Kata Pod 上是否生效；可行則讓「只改 CPU」的手動調整不必重建副本，並決定如何與 Argo CD 期望狀態同步。
> 狀態標記：【未実測】＝未在環境中驗證；【推定】＝建議值，與實際不符時以實際為準。

## 1. 目的

现有「手动调整资源」会触发副本重建（rolling update）。若 In-Place Pod Resize 可用，则「只改 CPU／memory」的调整可直接生效，减少中断。本评估确认该能力在平台运行时（Kata）上是否生效，并设计与 Argo CD 的同步策略。

## 2. 背景事实

- In-Place Pod Vertical Scale：Kubernetes 上游特性，允许不重建 Pod 直接修改 `resources`；上游在 1.27 引入 alpha、后续版本逐步推进；GA 版本与条件以官方文件为准【推定：DoD 写 1.35 起 GA，本平台使用的 Kubernetes 版本需确认是否达到】。【未実測】
- 平台现状：资源调整目前走「改 Deployment spec → 重建副本」路径【推定：依既有设计】。
- Kata：VM 级运行时；resize 需 hypervisor 配合（CPU/内存热插拔）。Kata 是否支持 in-place resize【未実測】，这是本评估的核心问题。
- feature gate：`InPlacePodVerticalScaling` 需确认集群版本与开关状态【未実測】。

## 3. 方案比较表

| 面向 | 现状（重建副本） | In-Place Resize（若可行） |
|---|---|---|
| 中断 | 有（副本重建） | 无（不重启容器）【推定】 |
| 适用变更 | 任意 spec 变更 | 仅 resources（CPU／memory）【推定】 |
| 运行时要求 | 无 | Kata 需支持热调整【未実測】 |
| 与 Argo CD 关系 | 期望状态一致 | 需处理「平台改了 live resize，Git 期望状态未改」的漂移 |
| 实现复杂度 | 低（既有） | 中：需准入与同步逻辑 |

## 4. 建议

- 【推定】先做最小验证：在测试集群（相同 Kubernetes 版本＋Kata）开 feature gate，对一个 Kata Pod 执行 `kubectl` resize（patch `resources.limits.cpu`），观察：
  1. Pod 是否不重建（restart count、AGE 不变）。
  2. 容器内实际 CPU quota 是否变化（`cpu.max` cgroup 值）。
  3. Kata VM 内是否反映（VM 内 `nproc`／cgroup）。
- 若 Kata 不支持：维持现状（重建副本），并在文件记录结论；若支持：
  - 「只改 CPU／memory」的手动调整改走 resize API（patch pod resources），不产生新 ReplicaSet。
  - memory 缩小可能失败或需重启【推定：上游语义，缩小 memory 通常要求重启】，故第一版只开放 CPU 与 memory 上调。
- 与 Argo CD 同步策略（二选一，【推定】倾向 A）：
  - A. 平台调整资源时同时更新 Git（portal-api 写回 Git），Argo CD 保持唯一期望状态来源；resize 只是让生效方式变为原地。
  - B. 允许 live resize 与 Git 漂移，Argo CD 标记为 OutOfSync 但不自动回滚 resources 欄位（需 selfHeal 排除，复杂）。
- 风险：resize 后 Argo CD health/sync 判定、Kata 热插拔失败的回退路径【未実測】。

## 5. 验证计划（已部分执行，结果见 §8）

1. 确认集群 Kubernetes 版本与 feature gate 状态。
2. 对 Kata Pod 做 CPU 上调 resize 测试（上述 §4 三点）。
3. 对 memory 上调／缩小各测一次，记录行为。
4. 若通过，实作 portal-api 的 resize 路径＋Git 回写，跑端到端测试。

## 6. 未验证事项汇总（全部【未実測】）

1. 平台 Kubernetes 版本是否达到 In-Place Resize GA 条件（DoD 称 1.35）。
2. Kata 运行时是否支持 CPU／memory 热调整。
3. resize 失败时的回退行为。
4. Argo CD 对 live resize 的 sync 判定与 selfHeal 交互。
5. 与现有 rebalancer／自动搬移逻辑的交互（resize 是否影响排程决策）。

## 7. 结论状态（v0.2，依 WORKPKG-IX 2026-12-16 实测回填）

实测已完成（WORKPKG-IX，RKE2 v1.37.3+rke2r1 测试集群，测试 ns `ix-wp9` 测后已清除）：**In-Place Pod Resize 在 runc 与 Kata 上均生效、Pod 不重建**，「只改 CPU／memory 上调」不必重建副本可行；Argo CD 同步策略定案为方案 A（Git 回写、单一期望状态来源）。任务 2.27 评估本体建议升「完成（实測通過）」；产品侧 resize 路径（portal-api＋Git 回写实作）属后续工作包（IX 未解 #6）。

## 8. 实测结果（WORKPKG-IX，2026-12-16）

### 8.1 环境与 feature gate

- 集群：RKE2 v1.37.3+rke2r1。`InPlacePodVerticalScaling`＝GA、预设开启；`InPlacePodLevelResourcesVerticalScaling`＝BETA=1；`InPlacePodVerticalScalingInitContainers`＝1。

### 8.2 runc Pod（受控基线）

- patch `resources.limits.cpu` 200m→600m、memory 128Mi→256Mi：**立即生效，Pod 不重建**（uid／restarts 不变）；容器内 cgroup `cpu.max` `20000 100000`→`60000 100000`、`memory.max` `134217728`→`268435456`；`status.resize` 状态正常更新。

### 8.3 Kata Pod（DoD 核心问题）

- resize **生效**（cgroup 层同上），但**无 vCPU hotplug**：guest 内 `nproc` 维持 1，CPU quota 变化只影响 cgroup 限流、不增加 vCPU 数量。
- 两项上游限制（写进产品侧设计约束）：
  1. QoS class 不可变：跨 QoS 变更报 `Pod QOS Class may not change as a result of resizing`。
  2. 节点满载时 `PodResizePending=True`／`Deferred`（例：`Node didn't have enough resource: cpu, requested: 200, used: 1830, capacity: 2000`），不驱逐、等容量释放。

### 8.4 Argo CD 同步策略（定案）

- **采用方案 A**：平台调整资源时同步回写 Git，Argo CD 保持唯一期望状态来源；resize 只改变生效方式（原地）。方案 B（允许 live 漂移＋selfHeal 排除 resources）因复杂度高弃用。

### 8.5 残余缺口（移交后续包，不影响本评估结论）

- 产品侧 resize 路径（portal-api patch pod resources＋Git 回写＋端到端测试）未实作（IX 未解 #6）。
- 观测工具层：`status.resizedResources` 观测为 None、informer RBAC forbidden（IX 未解事项）。
- 第一版只开放 CPU 与 memory 上调（§4 设计约束，维持）。
