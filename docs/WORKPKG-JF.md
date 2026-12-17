# WORKPKG-JF：1.52 generic-app 分佈與搬移預設 — 真集群實測

日期：2026-12-16。範圍：`hwyuan-charts/charts/generic-app/`（chart 原始碼未改动，僅實測＋本文件）。
KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3，5 節點：4 工作＋1 control-plane）。

## DoD 對照（plan/docs/tasks.md:254）

「〈介面定義 15〉的 topologySpreadConstraints、PDB、搬移標籤、滾動更新參數；3 副本應用在三台工作節點上各有 1 個」

| 項目 | 狀態 | 實測證據 |
|---|---|---|
| topologySpreadConstraints | ✅ | helm render：`maxSkew:1 / kubernetes.io/hostname / ScheduleAnyway / labelSelector=selectorLabels`；集群 3 Pod 实际分佈 |
| PDB | ✅ | `policy/v1 PodDisruptionBudget`，`maxUnavailable:1`，`desiredHealthy=2`；eviction API 實測阻擋生效 |
| rebalance label | ✅ | Pod label `platform.hwyuan.uk/rebalance: "allowed"`（3/3 Pod 都有；僅無持久卷時渲染，helm unittest 斷言覆盖） |
| rolling update 預設 | ✅ | Deployment `strategy.rollingUpdate: maxSurge 25% / maxUnavailable 25%`；`helm upgrade` 换 tag 滚动完成 |
| 3 副本三節點各 1 個 | ✅ | 見下方分佈實測 |

## 實測程序與證據

### 1. 部署（ns `jf-test`，release `jf-live`）

values：`mode: service`、3 replicas、nginx 1.27-alpine、topologySpread enabled（默认）、rebalance.enabled: true、PDB enabled（maxUnavailable 1）、updateStrategy 25%/25%。values 檔：`~/.hermes/profiles/mian/cache/scratch/jf-values.yaml`；helm render 輸出：同目錄 `jf-render.yaml`。

`helm install jf-live` → deployed，`--wait` 通過。

### 2. 三節點各 1 副本

```
jf-live-…-ckkh9  node=ip-172-31-30-184
jf-live-…-jb4vj  node=ip-172-31-6-23
jf-live-…-mncfm  node=ip-172-31-0-41
```

3 個 Pod 落在 3 台不同工作節點，各 1 個 ✅（集群有 4 台工作節點；ScheduleAnyway 下調度器自然散開）。

### 3. rebalance label

每个 Pod `metadata.labels` 含 `platform.hwyuan.uk/rebalance: "allowed"`（jsonpath 实取 3/3）。标签名对齐 `plan/docs/architecture.md` 動態調整分配表與 descheduler policy 語義（WORKPKG-AM 已修正原推定名 `hwyuan.uk/rebalance: "true"`）。

### 4. PDB eviction 實測

- 第 1 次 eviction API（`POST /pods/<pod>/eviction`）→ 201 Success（3 副本、maxUnavailable 1，允许 1 個驱逐；ReplicaSet 立即補新 Pod）。
- 随后连续两次 eviction：第一笔 201，第二笔被挡：
  `Error from server (TooManyRequests): Cannot evict pod as it would violate the pod's disruption budget.` ✅
- PDB status：`desiredHealthy=2, currentHealthy=3`。

### 5. Rolling update 實測

`helm upgrade --set image.tag=1.28-alpine` → REVISION 2，`--wait` 通過。
`status: 3/3 updated`，strategy 保持 `25%/25%`。新 Pod（RS `jf-live-84564458d9`）分佈：

```
…-rscmc  ip-172-31-30-184
…-sslpk  ip-172-31-6-23
…-zzj5g  ip-172-31-38-199
```

滚动后仍维持三节点各 1（topologySpread 对 new RS 同样生效）。

### 6. chart 单元测试

`helm unittest charts/generic-app` → 全過（含 `rebalance_test.yaml` 4 tests、snapshots 5/5）。

## 未解決事項

1. **descheduler policy 尚無 labelSelector**：`kubectl get cm descheduler -n descheduler` 的 policy.yaml 只有 LowNodeUtilization/DefaultEvictor/RemoveDuplicates，**没有** `platform.hwyuan.uk/rebalance` labelSelector 过滤。即 chart 侧标签已就位，但 descheduler 实际驱逐范围尚未按标签收敛（与 WORKPKG-AM/1.51 同一缺口）。属 gitops repo（`hwyuan-gitops/platform/descheduler`）范围，本工作包唯读未改。
2. **DiskPressure 驱逐风险**（STATUS-MATRIX 1.52 列已记）：PDB 只防自愿驱逐（eviction API），防不了 kubelet 资源驱逐；测试 ns 资源需求小，未刻意制造 DiskPressure 场景。
3. descheduler 以 CronJob（`*/2 * * *`）运行而非 Deployment 模式（1.51 DoD 要求 Deployment 模式）——属 1.51 范围，此处仅记录观察。

## 環境殘留

- ns `jf-test`（release `jf-live`，3 Pod Running）保留作为证据，未删除（遵守「不删除/不搬移」规则）。
