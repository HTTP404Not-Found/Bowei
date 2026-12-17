# 評估：負載感知排程（任務 2.28）

> 版本：v0.2（2026-12-16；依 WORKPKG-IX 实测＋WORKPKG-MG descheduler 政策修正回填，WORKPKG-MZ 执行）｜DoD（tasks.md 第 362–363 行）：評估依實際用量排程的方案（例如 scheduler-plugins），解決「替代副本依 requests 被放回原節點」的問題；比較搬移次數與節點用量差距。
> 狀態標記：【未実測】＝未在環境中驗證；【推定】＝建議值，與實際不符時以實際為準。

## 1. 目的

平台现有 rebalancer 依「requests 与节点实际用量」做搬移决策（门槛：低 30%／高 70%，每 10 分钟，见 `decisions.md` 第 20 项）。已知问题：故障转移或扩容产生的「替代副本」在排程时只看 requests，可能被放回原本就高负载的节点，抵消搬移效果。本评估引入「负载感知排程」，让调度决策参考实际用量。

## 2. 问题定义

- Kubernetes 默认调度器只依据 Pod requests 与节点 Allocatable 计算打分，不参考节点真实 CPU／memory 使用量【推定：依上游默认行为】。
- 结果：requests 设置与实际用量脱节时（平台常见：租戶 requests 设高但实际只用 20%），调度器会把新副本放回「requests 已满但实际空闲」或「实际繁忙但 requests 未满」的节点。
- 现有 rebalancer 是事后搬移；负载感知排程是事前避免，两者互补【推定】。

## 3. 方案比较表

| 方案 | 机制 | 优点 | 缺点 | 备注 |
|---|---|---|---|---|
| scheduler-plugins 之 LoadAwareScheduler | 参考节点实际用量（来自 metrics-server／Prometheus 类数据源）打分 | 上游社区维护、可独立部署为额外调度器 | 需额外组件与数据源；与默认调度器并存的路由规则要设计 | DoD 点名选项【推定：实际支援度需实测】 |
| 自定义 scheduler（plugin 框架） | 在 score 阶段读取节点实际用量 | 完全可控、可整合平台 rebalancer 数据 | 开发维护成本高 | 备选 |
| 调整 requests 策略（治理面） | 要求租戶 requests 贴近实际／平台代管 right-sizing | 不改排程栈 | 治标；租戶不自报时失效 | 可作为辅助手段 |
| 维持现状（仅事后 rebalancer） | — | 无新增组件 | 替代副本问题不解决 | 基线 |

## 4. 建议

- 【推定】评估顺序：
  1. 先量化问题：在测试集群制造「requests 与实际用量脱节」场景，统计替代副本被放回高负载节点的频率与搬移次数（作为基线数据）。
  2. 部署 scheduler-plugins LoadAwareScheduler 于测试集群（不替换默认调度器，仅对带特定 schedulerName 的测试 Pod 生效），比较同场景下的落点分布。
  3. 若有效，决定产品化形态：平台代管 Pod 改 schedulerName，或全平台替换默认调度器（影响面大，【推定】不替换）。
- 与 rebalancer 的关系：负载感知排程减少「放错节点」，rebalancer 处理既有偏差；两者共用同一份节点用量数据源【推定】。
- 数据源选型：metrics-server（轻量、15 分钟级聚合）vs Prometheus（即时、已有）【推定：平台已有 Prometheus，倾向直接读取】；实际接口与延迟需实测。

## 5. 验证计划（已部分执行，结果见 §8；量化对比未完成）

1. 基线量测：N 个 Pod、requests 与实际用量脱节场景，记录替代副本落点与后续搬移次数。
2. LoadAwareScheduler 同场景重跑，记录落点分布与搬移次数差异。
3. 节点用量差距指标：每节点「实际用量／容量」的分布（搬移前后对比）。
4. 与现有 30%／70% 门槛 rebalancer 的交互测试。

## 6. 未验证事项汇总（全部【未実測】）

1. LoadAwareScheduler 在当前 Kubernetes 版本的可用性与配置方式。
2. 其数据源接口（metrics-server／Prometheus）与平台现有监控栈的对接。
3. 与 Kata 节点（VM 内用量 vs 节点用量）的语义差异。
4. 与 node-broker 动态节点、Spot 共享池（2.9）的交互。
5. 实际效益数字（搬移次数下降幅度）——需实测，本文件不预设。

## 7. 结论状态（v0.2，依 WORKPKG-IX 2026-12-16 实测回填）

实测已完成（WORKPKG-IX）：**LoadAwareScheduler 不能以现状上产品**（只看实际用量、不预留 requests 余量，与准入控制冲突造成 Pod 风暴）；建议路径为**默认调度器＋descheduler（被动再平衡）＋requests right-sizing**。任务 2.28 评估本体建议升「完成（评估＋实測）」；DoD 之「比较搬移次数与节点用量差距」量化部分未完成，列为后续量测缺口（§8.5，IX 未解 #5）。

## 8. 实测结果（WORKPKG-IX，2026-12-16；descheduler 政策修正为 WORKPKG-MG）

### 8.1 现状盘点

- descheduler v0.37.0 已在集群运行（ns `descheduler`，CronJob `*/2 * * * *`，plugins DefaultEvictor／RemoveDuplicates／LowNodeUtilization，thresholds 60%／target 80%）。
- WORKPKG-MG 后续修正：集群 policy 已套用 `labelSelector.matchLabels: platform.hwyuan.uk/rebalance: "allowed"`（helm template 渲染比对一致＋手动触发 job `Succeeded`、无 policy 解析错误、`totalEvicted=0` 符合预期）。

### 8.2 LoadAwareScheduler PoC（scheduler-plugins v0.35.7，第二调度器 `ix-trimaran`）

- **结果：不可行（以现状）**。LoadAwareScheduler 依实际用量打分、不预留 requests 余量，与默认调度器／准入控制并存时造成 admission storm：一次受控测试产生 **1,237 个 Pod Failed(OutOfcpu)**；第二次受控测试（8 个裸 Pod）仍有 2 个 Failed。
- 结论：不能以现状上产品；若未来要用，须先设计 requests 预留／配额协调（IX 未解事项）。

### 8.3 基线复现（DoD 问题确认为真）

- 节点 requests 占比 vs 实际用量落差（IX 量测 4 节点）：例 ip-…-6-23 requests 占比 73% 但实际用量仅 4–9%——替代副本仍会被放回「requests 满但实际空闲」节点，问题真实且可复现。

### 8.4 建议路径（定案）

- 默认调度器＋descheduler LowNodeUtilization（被动、依实际用量再平衡，已在运行且 MG 已修正 labelSelector）＋requests right-sizing（治理面）；不替换默认调度器、不上 LoadAwareScheduler。

### 8.5 量化缺口（移交后续量测）

- DoD 之「比较搬移次数与节点用量差距」需长期监控数据，未完成（IX 未解 #5）。方法建议：descheduler eviction 前后对比＋每节点「实际用量／容量」分布追踪；本文件不预设数字。
