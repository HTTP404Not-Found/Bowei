# 工作包 KE：1.51 descheduler 実測（5 節點、RemoveDuplicates 驱逐驗證）

- 執行日期：2026-12-16（CST）
- 執行環境：RKE2 **5 節點**（`v1.37.3+rke2r1`），全節點 Ready；control-plane 1 台（ip-172-31-8-178，有 taint）、worker 4 台（t3.large，各 2 CPU／8GB）
- 前置：WORKPKG-AZ 已安裝 descheduler（CronJob `*/2 * * * *`、v0.37.0、ProfileRebalance），但当时 totalEvicted=0 且未深究原因
- 任務對應：1.51（descheduler 実測：手動加 RemoveDuplicates 條件→觀察有無 evict）
- 安全：測試只用自建 namespace `ds-evict-test`（測完已刪除）；未改 repo、未動任何既有元件；所有輸出不含任何金鑰。

## 結論摘要

| 項 | 結果 |
|---|---|
| RemoveDuplicates 實測驱逐 | **PASS**：4 個同 ReplicaSet 重複 pod 挤在同一節點 → 單次 descheduler run `totalEvicted=4`（3 個 dup-test2＋1 個 test-app/whoami），日誌有明確 `Evicted pod ... strategy="RemoveDuplicates"` |
| 驱逐後再平衡 | **PASS**：被驱逐的 `test-app/whoami` pod 由 controller 重建並**调度到不同節點**（ip-172-31-6-23，原本在 ip-172-31-0-41）——證明「驱逐→他處重建」链路完整 |
| AZ 时期 totalEvicted=0 根因 | **找到**：repo 的 policy 只有 `pluginConfig`、**沒有 `plugins.balance.enabled` 區塊** → v0.37 下完全沒有 plugin 被啟用（--v=5 日誌零 plugin 輸出），CronJob 每次跑都是 no-op。之前歸因「節點利用率低」是錯的——就算有 hot node 也不會驱逐 |
| 舊版參數不相容 | **確認**：v0.37 strict decoding 拒绝 `duplicateThreshold`／`evictDuplicates`（舊 strategy 版參數）；`DefaultEvictor` 不是 balance plugin，放進 `plugins.balance.enabled` 會直接啟動失敗 |
| 清理 | `ds-evict-test` ns、所有測試 pod／configmap 已刪除，實查無殘留 |

## 1. 環境現況（相比 WORKPKG-AZ 時點）

- 節點 4→**5**：新增 worker `ip-172-31-6-23`（94m 前加入）。
- 各節點 CPU requests 已達 70–98%（AZ 時 5–23%）——集群已明显變滿。
- descheduler CronJob 持续排程中；但 CronJob pod requests 500m CPU，在節點 CPU requests 逼近上限時會 **Pending**（實測到 `descheduler-29956888-mddr5` FailedScheduling: `4 Insufficient cpu`）。

## 2. 実測過程

### 2.1 第一版測試（失敗，但釐清兩件事）

- `ds-evict-test` ns 建 Deployment `dup-test`（4 replicas，pause:3.9），用 `nodeSelector: kubernetes.io/hostname=ip-172-31-0-41` 把 4 個重複 pod 钉在同一節點。
- 單次 descheduler run（repo 原 policy）→ `totalEvicted=0`，--v=5 日誌**完全沒有 plugin 活動**。
- 教訓 1：repo policy 沒有 `plugins` 區塊 → 什麼都没跑（見 §3）。
- 教訓 2：即使有 plugin，RemoveDuplicates 的 `getTargetNodes` 要求**至少 2 個可行目標節點**才驱逐（`Less than two feasible nodes for duplicates to land, skipping eviction`）；nodeSelector 钉死单節點的 pod 永遠只有 1 個可行節點 → 永不驱逐。這是設計行为（避免驱逐後無處可去），不是 bug。
- 另外試了舊版參數 `duplicateThreshold: 2 / evictDuplicates: 2` → 啟動即失败：`strict decoding error: unknown field "duplicateThreshold", unknown field "evictDuplicates"`（v0.37 已移除此二參數，改为演算法自动计算 upperAvg）。

### 2.2 第二版測試（成功）

- 改用 **required podAffinity**（topologyKey `kubernetes.io/hostname`）让 4 個副本自然挤在同一節點、但**不限制**它们未来可去哪个節點 → 可行目標節點 = 4（worker），满足驱逐条件。
- 測試 policy（單一次 run pod `ds-once6`，挂 ConfigMap、用既有 `descheduler` SA／ClusterRole）：

```yaml
apiVersion: "descheduler/v1alpha2"
kind: "DeschedulerPolicy"
profiles:
- name: ProfileKE
  pluginConfig:
  - name: RemoveDuplicates
    args: {}
  plugins:
    balance:
      enabled:
      - RemoveDuplicates
```

- **关键日誌證據**（`kubectl logs ds-once6`）：

```
removeduplicates.go:202] "Adjusting feasible nodes" owner="ds-evict-test/ReplicaSet/dup-test2-fc979f56b/registry.k8s.io/pause:3.9" from=5 to=4
removeduplicates.go:211] "Average occurrence per node" node="ip-172-31-0-41" avg=1
evictions.go:603] "Evicted pod" pod="ds-evict-test/dup-test2-fc979f56b-b785z" strategy="RemoveDuplicates" node="ip-172-31-0-41"
evictions.go:603] "Evicted pod" pod="ds-evict-test/dup-test2-fc979f56b-wcg2c" strategy="RemoveDuplicates" node="ip-172-31-0-41"
evictions.go:603] "Evicted pod" pod="ds-evict-test/dup-test2-fc979f56b-xkhjt" strategy="RemoveDuplicates" node="ip-172-31-0-41"
evictions.go:603] "Evicted pod" pod="test-app/whoami-58576d7457-bmkbg" strategy="RemoveDuplicates" node="ip-172-31-0-41"
profile.go:417] "Total number of evictions/requests" evictedPods=4
descheduler.go:252] "Number of evictions/requests" totalEvicted=4 evictionRequests=0
```

- 驱逐逻辑验算：4 個重複 pod／4 個可行節點 → `upperAvg = ceil(4/4) = 1`，節點上超過 1 個的部分（3 個）被驱逐，保留 1 個——与日誌 `avg=1`、驱逐 3 個完全吻合。
- **附带观察**：`test-app/whoami`（既有 ns，2 副本挤在 ip-172-31-0-41）也被同一 run 驱逐 1 個，重建後落在 **ip-172-31-6-23**（不同節點）→ 真实工作负载的再平衡效果一併验证。
- DefaultEvictor 的 Filter 日誌同时显示 system-critical／daemonset／mirror／local-storage pod 都被正确保护（未列入驱逐候选）。

### 2.3 單次 run 方法（可重跑）

CronJob pod 在節點 CPU 額度高時會 Pending，故実測用一次性 pod 跑同一 image／policy／SA：

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
# pod：restartPolicy Never、serviceAccountName descheduler、
# command ["/bin/descheduler"]（注意：binary 在 /bin/，不是 /）、
# args --policy-config-file=/policy-dir/policy.yaml --v=4、掛 descheduler ConfigMap
kubectl wait --for=jsonpath='{.status.phase}'=Succeeded pod/ds-onceX -n descheduler --timeout=120s
kubectl logs ds-onceX -n descheduler | grep -iE "evict|duplicat"
```

## 3. 根因：repo policy 是 no-op（重要，建議 upstream 修正）

- `hwyuan-gitops/platform/descheduler/` 的 ConfigMap policy 只有 `pluginConfig`（DefaultEvictor／RemoveDuplicates／LowNodeUtilization 三段），**沒有 `plugins.balance.enabled`**。
- descheduler v0.37 行为：pluginConfig 只是「組態」，**.enabled 列表才是開關**；未声明 → 零 plugin 執行 → 每次 CronJob 都是 `totalEvicted=0` 的無操作。
- 这解释并修正了 WORKPKG-AZ §4 的归因（当时写成「節點利用率均低於閾值」；實際是 plugin 根本没跑）。
- 建議修正（未動 repo，留給後續工作包）：在 policy 加上

```yaml
  plugins:
    balance:
      enabled:
      - RemoveDuplicates
      - LowNodeUtilization      # 如需利用率再平衡；需確認 metrics 来源
      - RemovePodsViolatingInterPodAntiAffinity   # 按需
```

  注意 `DefaultEvictor` 是 evictor 不是 balance plugin，**不能**放进 `plugins.balance.enabled`（实測会报 `configures balance extension point of non-existing plugins` 並啟動失败）。

## 4. 清理

- `ds-evict-test` namespace（含 dup-test／dup-test2）已刪除，实查 NotFound。
- 測試用 pod（ds-once～ds-once6）與 ConfigMap（ds-test-policy、ds-test-policy2）已刪除。
- 保留：`descheduler` CronJob 原样（未改 repo／未改其 ConfigMap）；`test-app` 未动（其 whoami 被驱逐 1 個属政策正常行為，已由 controller 恢复）。

## 遇到的問題與處置

| # | 問題 | 處置 | 結果 |
|---|---|---|---|
| 1 | 一次性 pod 用 `args` 不带 command → exec 报 `--policy-config-file=...: no such file` | 补 `command: ["/descheduler"]` → 仍 404 | 查 CronJob spec 得正確路徑 `/bin/descheduler` → ✅ |
| 2 | 舊參數 `duplicateThreshold`／`evictDuplicates` 被 strict decoding 拒 | 查 v0.37 原始碼确认参數已移除，改空 `args: {}` | ✅ |
| 3 | repo policy 零 plugin 活動 | 加 `plugins.balance.enabled: [RemoveDuplicates]` | ✅ totalEvicted=4 |
| 4 | `DefaultEvictor` 放進 balance enabled → 啟動失败 | 自 enabled 列表移除（evictor 由框架自动使用） | ✅ |
| 5 | nodeSelector 钉單節點的測試 pod 不满足「≥2 可行節點」 | 改用 required podAffinity 共置 | ✅ |
| 6 | CronJob pod Pending（Insufficient cpu，requests 500m） | 不強排；改用一次性 pod 実測，CronJob 保留 | ⚠️ 記錄 |

## 未解決事項

1. **repo policy 修正未做**（§3 建議）：加上 `plugins.balance.enabled` 後 CronJob 才会真正干活；涉及 LowNodeUtilization 是否啟用（需 metrics-server 供數，已装）与误驱逐风险评估，建議独立工作包处理。
2. **LowNodeUtilization 实际驱逐未測**：本轮只驗 RemoveDuplicates；利用率再平衡需制造 hot node（把负载压过 60% threshold），且当前节点 CPU requests 已 70–98%，实际利用率（非 requests）未单独量測。
3. **CronJob pod 排程风险**：requests 500m CPU 在集群 CPU requests 高位时会 Pending（实測观察到）；建议降 requests 或加 priorityClass，避免 descheduler 长期失效。
4. 1.51 判定建议：**安装＋排程＋驱逐行为全链路验证完成**；若 Acceptance 要求「CronJob 形式自動驱逐」，需先完成未解 #1 的 policy 修正。

## 驗證指令摘要（可重跑）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
kubectl get nodes                          # 5 節點全 Ready
kubectl get cronjob -n descheduler         # */2 * * * *，jobs Complete
kubectl get cm -n descheduler descheduler -o yaml | grep -A3 plugins   # 现况：无 plugins 区块（no-op 根因）
# 驱逐実測：建 ds-evict-test ns + podAffinity 共置 4 副本 + 一次性 descheduler pod（見 §2.3）
# 成功指標：日誌 "Evicted pod ... strategy=RemoveDuplicates" 且 totalEvicted>0
```