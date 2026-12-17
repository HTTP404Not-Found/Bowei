# 工作包 IC：1.46 欠費停機與恢復——真实集群實測（2026-12-16）

對應 STATUS-MATRIX 1.46「欠費停機與恢復」缺口：先前（工作包 K／CQ／BJ）只做到狀態機邏輯、
`KubectlClusterClient` 命令層與 FakeRunner 单元测试，**未對真实集群下達任何变更**。
本包在 Lab 集群（RKE2 v1.37.3，KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`）以专用測試 namespace
实际跑完整「欠費 → 停機（缩 0＋撤 HTTPRoute）→ 儲值 → 恢復（還原副本＋重建路由）」流程。

範圍：`hwyuan-operators/billing-worker/`（1 行 bug fix＋新腳本）＋本文件＋`STATUS-MATRIX.md` 1.46 列；
未刪除或搬移任何檔案；集群操作仅限自建測試 ns `ic146-rehearsal`（測毕已刪除）。

## 結論

| 項 | 結果 |
|---|---|
| 1.46 真实集群停機實測 | **完成**：`SuspensionExecutor`＋`KubectlClusterClient`（真 runner，非 FakeRunner）對集群下達 `kubectl scale --replicas=0`，web(2)／api(3) 全部缩 0、5 個 pod 全終止、HTTPRoute `ic146-demo.example.com` 实际删除（`kubectl get httproute` 回空） |
| 1.46 恢复實測 | **完成**：`topup(+10.00)` 使状态机 SUSPENDED→ACTIVE，`on_resume` hook 从快照還原 replicas（api=3、web=2，pod 重新 Running）、`kubectl apply` 重建 HTTPRoute |
| 端到端接线 | **完成**：走完整链路 `BillingStateMachine.check_balance`（负余额→LOW_BALANCE→GRACE_PERIOD→73h 后 SUSPENDED）→ `on_suspend` hook → `attach_suspension` 挂上的 executor.suspend → 真 kubectl；恢复同理经 `topup` → `on_resume` |
| 冪等 | **完成**：已停機时重复 `suspend()` 零 kubectl 呼叫；未停機时 `resume()` 零呼叫（真实 runner 下亦成立） |
| `KubectlClusterClient` bug | **修正 1 处**（见下）；修正后 `pytest tests/ -q` **51 passed** 不变 |
| 演练脚本留存 | `billing-worker/scripts/ic146_rehearsal.py`＋`ic146_rehearsal_output.txt`（可重跑，自建 ns、可重复执行） |

## 1. 发现并修正的 bug（`billing_worker/k8s_client.py`，1 行）

```python
# 修正前（bug）：
runner: Runner = field(default_factory=default_runner)
# 修正后：
runner: Runner = field(default_factory=lambda: default_runner)
```

`default_factory=default_runner` 会让 dataclass 在构造时**呼叫** `default_runner()`（缺 argv 参数），
导致 `KubectlClusterClient()` 不注入 runner 时直接 `TypeError` 无法构造——即真实使用路径
（预设 subprocess runner）从未被验证过。FakeRunner 测试因显式注入 runner 而从未触发的 bug。
本包是第一个以预设 runner 构造真实 client 的使用者，故暴露此问题。修正后 51 个测试全过、无回归。

## 2. 实测过程与证据

### 測試環境

- 集群：Lab RKE2（4 节点，v1.37.3+rke2r1）；HTTPRoute CRD `gateway.networking.k8s.io/v1` 可用。
- 专用 ns `ic146-rehearsal`：Deployment `web`（2 副本）、`api`（3 副本）、Service `web`、
  HTTPRoute `ic146-demo.example.com`（资源名＝hostname，符合 CQ 的命名假设）。
- 演练脚本：`billing-worker/scripts/ic146_rehearsal.py`（12 项断言，全 PASS；输出留存于
  `scripts/ic146_rehearsal_output.txt`）。集群操作只在此 ns 内，测毕 `kubectl delete ns` 清理。

### 状态机推进（backend 逻辑，真实触发）

```
check_balance(-1.00)        → low_balance
check_balance(-1.00, +1h)   → grace_period
check_balance(-1.00, +73h)  → suspended   ← 触发 on_suspend hook
```

### 停機：真实 kubectl 下達（executor 实际发出的命令，依序）

```
$ kubectl get deployments -n ic146-rehearsal -o jsonpath={.items[*].metadata.name}
$ kubectl get deployment/api -n ic146-rehearsal -o jsonpath={.spec.replicas}   # 快照=3
$ kubectl scale deployment/api -n ic146-rehearsal --replicas=0
$ kubectl get deployment/web -n ic146-rehearsal -o jsonpath={.spec.replicas}   # 快照=2
$ kubectl scale deployment/web -n ic146-rehearsal --replicas=0
$ kubectl delete httproute/ic146-demo.example.com -n ic146-rehearsal --ignore-not-found
```

停機後集群實況：`replicas={'api': 0, 'web': 0}`、Running pods=0、`httproutes=[]`、快照 `{'api': 3, 'web': 2}`。

### 恢复：储值转正 → 快照還原＋路由重建

```
$ kubectl scale deployment/api -n ic146-rehearsal --replicas=3
$ kubectl scale deployment/web -n ic146-rehearsal --replicas=2
$ kubectl apply -f - -n ic146-rehearsal   [stdin: 1007 bytes HTTPRoute manifest]
```

恢复后集群实况：`replicas={'api': 3, 'web': 2}`、5 个 pod 全 `1/1 Running`、
HTTPRoute 重建成功。`topup(+10.00)` → balance=10.00、状态机回 ACTIVE。

### 断言结果（12/12 PASS，两次执行皆全过）

1. 停機前副本数 api=3, web=2；2. 停機前 HTTPRoute 存在；3. 状态机进入 SUSPENDED；
4. 所有 Deployment 缩 0；5. pod 已终止；6. HTTPRoute 已撤除；7. 副本快照正确；
8. 重复 suspend() 零 kubectl 呼叫（冪等）；9. 状态机回 ACTIVE；10. 副本数从快照还原；
11. HTTPRoute 重建；12. 未停机时 resume() 零呼叫（冪等）。

### 回归测试

```
$ cd hwyuan-operators/billing-worker && python3 -m pytest tests/ -q
51 passed in 0.14s
```

## 3. 對 1.46 矩陣缺口的影響

STATUS-MATRIX 1.46 原记载「路由撤除實際連動未做／實際集群操作未測」——**本包已補上**：
真实集群上 HTTPRoute 撤除与重建、Deployment 缩 0 与快照還原皆实测通过，且是经完整
billing 状态机 hook 链路触发（非手动直接呼叫 executor）。1.46 可标为「完成（集群實測通过）」。

## 4. 未解決事項

1. **HTTPRoute 命名假设**【不確定】仍未校准：本演练以「资源名＝hostname」建 route 并成功撤除／重建，
   但 portal 实际部署的 route 命名惯例尚未对照确认（沿袭 CQ 未解项）。
2. **manifest 注册来源**：`register_route_manifest` 目前由呼叫端（演练脚本自行 dump route 再生成）
   预注册；正式接线（portal／部署脚本预注册）时机未定。演练用的是「先抓现存 route → 去状态栏位 →
   注册回 apply」的方式，正式系统应由部署端保存原始 manifest。
3. **快照持久化**：`SuspensionExecutor.snapshots` 存内存；worker 重启后快照丢失（persistence.py
   只持久化余额／状态机）。停机中若进程重启，resume 将无法还原副本数——需 DB 后端快照。
4. cron 排程（每 5 分钟预估／每小时对帐）与正式定价：沿袭工作包 K 未做项。
5. 本演练 ns 已删除；正式 tenant namespace 的停機接线（portal backend suspension 调用点）仍待部署端完成。
