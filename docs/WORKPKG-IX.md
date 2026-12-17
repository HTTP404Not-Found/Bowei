# WORKPKG-IX 報告：2.27 In-Place Pod Resize 實測＋2.28 負載感知排程評估

日期：2026-12-16
範圍：集群實測（RKE2 v1.37.3+rke2r1，5 節點各 2 vCPU／8GB）；本檔不含任何金鑰、憑據、token 內容。
測試資源：专属 namespace `ix-wp9`（已於測試後全數清除：deployments、pods、ClusterRole/Binding、namespace 均刪除；未觸碰其他工作包資源）。
kubeconfig：`lab/kubeconfig.yaml`（內容不在此呈現）。

## 結論

### 2.27 In-Place Pod Resize（DoD：tasks.md 360–361）

- **實測通過：v1.37.3+rke2r1 上 in-place resize 可用，且在 runc 與 Kata 兩種运行时皆生效、Pod 不重建。**
  - feature gate：`InPlacePodVerticalScaling`＝已啟用（stage 空值、value 1，即 GA 預設开启）；`InPlacePodLevelResourcesVerticalScaling`（BETA）＝1；`InPlacePodVerticalScalingInitContainers`＝1。
  - `kubectl patch --subresource=resize` 端點存在且被 apiserver 接受；uid、restartCount 全程不變（0 restarts）。
  - **runc**：CPU limit 200m→600m、memory limit 128Mi→256Mi 上调後，容器內 `/sys/fs/cgroup/cpu.max` 由 `20000 100000` 變為 `60000 100000`、`memory.max` 由 `134217728` 變為 `268435456`；再下调回原值亦即時生效，同樣無重啟。
  - **Kata**：相同上调在 VM 內生效（cpu.max `60000 100000`、memory.max `268435456`、restarts 0）。**注意：Kata 不做 vCPU hotplug——guest 內 `nproc` 維持 1，CPU 变化仅体现为 cgroup quota**。對「只改 CPU 不必重建副本」的 DoD 而言：limit/request 調整可行，但若应用依賴 `nproc`／core count 则需重建。
- **兩個實測到的限制（寫入產品決策）**：
  1. **QoS class 不可因 resize 改變**：只改 limits 不改 requests（跨 QoS）會被 apiserver 拒絕：`Pod QOS Class may not change as a result of resizing`。resize patch 必須 requests＋limits 同步改。
  2. **節點 requests 滿載時 resize Deferred**：在 CPU requests 已 2.03/2.0 的節點（ip-172-31-30-184）上调，apiserver 接受 patch、Pod 不重建，但 condition `PodResizePending=True`、reason `Deferred`、訊息 `Node didn't have enough resource: cpu, requested: 200, used: 1830, capacity: 2000`——cgroup 套用需等節點騰出空間。
- **Argo CD 同步策略（DoD 要求決定）**：維持評估草稿方案 A——**Git 回写、Argo CD 單一来源**。實測已證明 resize 是 live-spec 變更且不會重建 Pod，若允許手動 resize 而不回写 Git（方案 B），selfHeal 會把線下變更 revert 回 Git 值，反而造成漂移震盪；故手動調整流程應為：resize → 回写 Git → Argo CD 同步收敛。第一版只开放 CPU 與 memory 上调（下調 memory limit 若低於實際用量有 OOM 風險，本次實測下調雖成功但不在產品路徑開放）。

### 2.28 負載感知排程（DoD：tasks.md 362–363）

- **集群現況盤點**：metrics-server 正常（`kubectl top nodes/pods` 可用）；**descheduler v0.37.0 已部署**（ns `descheduler`，CronJob `*/2 * * * *`，plugins：DefaultEvictor／RemoveDuplicates／LowNodeUtilization，thresholds cpu・memory・pods＝60%、targetThresholds＝80%）——即**被動式（reactive）负载感知再平衡已在運行**，實測期間目睹其驱逐空閒 busybox Pod（節點實際用量 40%＜60% 門檻，事件 `Killing pod/resizer-runc`）。scheduler-plugins／LoadAwareScheduler 原本未部署。
- **requests 與實際用量的落差确实存在且大**（量測快照，節點容量皆 2 CPU）：

  | 節點 | CPU requests | 實際 CPU 用量 |
  |---|---|---|
  | ip-172-31-0-41 | 1.54／2.0（77%） | 27–37% |
  | ip-172-31-30-184 | 1.455／2.0（73%） | 14–20% |
  | ip-172-31-38-199 | 1.95／2.0（97.5%） | 21–22% |
  | ip-172-31-6-23 | 1.455／2.0（73%） | **4–9%** |
  | ip-172-31-8-178 | 1.575／2.0（79%） | 31–42% |

- **基線（default scheduler，12 Pods × 100m requests）**：落點 0-41:2、38-199:6、6-23:4——只按 requests 平衡；实际用量最低（4%）的 6-23 仍收到 4 個 Pod。這正是 DoD 所述「替代副本依 requests 被放回（用量低但 requests 有空隙的）節點」問題的再現。
- **LoadAwareScheduler 實測（scheduler-plugins v0.35.7，第二排程器 `ix-trimaran`，`LoadVariationRiskBalancing` score plugin、`KubernetesMetricsServer` 資料源、safeVarianceMargin 1／safeVarianceSensitivity 2）**：插件成功加载（日志確認 registered），但**直接在現集群启用会产生严重冲突**：
  - 第一次測試（12 Pods × 100m）：全部被 assign 到实际用量最低（4% CPU）的 ip-172-31-6-23，但該節點 **requests 已近滿載**（kubelet admission：`used: 1955, capacity: 2000`）→ Pod 全數 `Failed (OutOfcpu)` → ReplicaSet 控制器不斷重建 → **約 2 分鐘內堆出 1,237 個 Pod 的风暴**，以 scale 0 止血後清理。
  - 第二次受控測試（8 個裸 Pod × 50m）：30-184:4 Running、0-41:2 Running、**6-23:2 Failed（OutOfcpu）**——同一冲突模式在「实际冷、requests 滿」節點重現。
- **结论／建議**：LoadAwareScheduler 的分數函数只看实际用量、不預留 requests admission 餘裕；在本集群「requests ≫ 實際用量」的分佈下會把 Pod 集中丢到实际最冷的節點再被 kubelet 拒绝，形成 Failed＋重建风暴，**不能以現狀上產品**。建議路徑：
  1. **短期**：維持 default scheduler＋既有 descheduler LowNodeUtilization（已被證明會根據实际用量被動再平衡）。
  2. **根本解**：先做 requests right-sizing（如 VPA recommendation 模式）讓 requests 貼近实际用量——這同時消除「替代副本被放回原節點」與「LoadAware 撞 admission」兩個問題。
  3. 若仍要引入 LoadAwareScheduler：需先确认其 Filter（NodeResourcesFit）在 scheduler 预热完成後確實挡住超配 assign（本次首測伴隨大量 informer RBAC forbidden 錯誤，快照可能未同步，見未解事项 #4），並以小规模、低 requests 的 Pod 灰度。

## 證據

### 2.27 resize 實測明細（ns ix-wp9，2026-12-16）

環境確認：

```
kubectl version → Server v1.37.3+rke2r1
apiserver /metrics → kubernetes_feature_enabled{name="InPlacePodVerticalScaling",stage=""} 1
                     kubernetes_feature_enabled{name="InPlacePodLevelResourcesVerticalScaling",stage="BETA"} 1
```

成功的 resize 指令（runc 與 Kata 相同写法；Pod `resizer-a`／`resizer-kata`，busybox:1.36，nodeName 钉在 ip-172-31-6-23）：

```
# 上调（requests＋limits 同步，維持 Burstable）
kubectl -n ix-wp9 patch pod resizer-a --subresource=resize --type=merge \
  -p '{"spec":{"containers":[{"name":"c","resources":{"requests":{"cpu":"300m","memory":"128Mi"},"limits":{"cpu":"600m","memory":"256Mi"}}}]}}'
# 下调回原值
kubectl -n ix-wp9 patch pod resizer-a --subresource=resize --type=merge \
  -p '{"spec":{"containers":[{"name":"c","resources":{"requests":{"cpu":"100m","memory":"64Mi"},"limits":{"cpu":"200m","memory":"128Mi"}}}]}}'
```

| 測試 | 结果 |
|---|---|
| runc 上调（cpu lim 200m→600m、mem lim 128Mi→256Mi） | ✅ cpu.max `20000`→`60000 100000`、memory.max `134217728`→`268435456`；uid 不變、restarts 0 |
| runc 下调回原值 | ✅ cpu.max 回 `20000 100000`、memory.max 回 `134217728`；restarts 仍 0 |
| Kata 上调（同 patch） | ✅ VM 內 cpu.max `60000 100000`、memory.max `268435456`；restarts 0；**`nproc` 維持 1（無 vCPU hotplug）** |
| 只改 limits（跨 QoS） | ❌ apiserver 拒絕：`Pod QOS Class may not change as a result of resizing` |
| 節點 requests 滿載時上调 | ⚠️ patch 接受、Pod 不重建，但 `PodResizePending=True/Deferred`：`Node didn't have enough resource: cpu, requested: 200, used: 1830, capacity: 2000`；cgroup 未变 |
| 成功 resize 後的 `status.resizedResources` | 觀測為 None（套用後该欄位未見持续呈現，見未解事项 #3） |

Kata 节点差异（重要）：

- ip-172-31-0-41：新 Kata Pod sandbox 反复失败——`FailedCreatePodSandBox: start vm → timed out waiting for QMP ready: qmp.sock → Connection refused (os error 111)`（handler `kata-qemu-runtime-rs`）。
- ip-172-31-6-23：Kata 正常——本工作包的 `resizer-kata` 在此 Running 且 resize 生效；他包 `chart-ie-dind/ie-dind-*`（runtimeClassName kata）亦在此 Running。**Kata failure 为节点特定问题，非集群性**。

### 2.28 量測明細

- descheduler 現況：ns `descheduler`、CronJob `*/2 * * * *`、image `registry.k8s.io/descheduler/descheduler:v0.37.0`、policy `descheduler/v1alpha2`（DefaultEvictor：podProtections.defaultDisabled=[PodsWithLocalStorage]、extraEnabled=[PodsWithPVC]；RemoveDuplicates；LowNodeUtilization：thresholds 60/60/60→targetThresholds 80/80/80）；每次 run ~5s 完成。
- 部署方式（重現用）：scheduler-plugins `as-a-second-scheduler` chart 的等價手工 manifest——SA＋ClusterRole（含 `metrics.k8s.io` nodes/pods get/list/watch；另需補 resource.k8s.io／storage.k8s.io／topology informers 否则日志刷 forbidden）＋ConfigMap（`KubeSchedulerConfiguration`，`schedulerName: ix-trimaran`、score enabled `LoadVariationRiskBalancing`、`metricProvider.type: KubernetesMetricsServer`、leaderElect false）＋Deployment（image `registry.k8s.io/scheduler-plugins/kube-scheduler:v0.35.7`）。
- 基線落點（default scheduler，`la-baseline` 12×100m）：`0-41:2、38-199:6、6-23:4`。
- LoadAware 落點（`ix-trimaran`）：
  - Run1（12×100m Deployment）：12/12 assign 到 ip-172-31-6-23（实际 4% CPU）→ 全数 Failed `OutOfcpu`（kubelet：`requested: 100, used: 1955, capacity: 2000`）→ RS 重建风暴，2 分鐘內 1,237 pods；scale 0 止血。
  - Run2（8×50m 裸 Pod）：`30-184:4 Running、0-41:2 Running、6-23:2 Failed(OutOfcpu)`。
- 清理驗證：ns `ix-wp9` deleted；`ix-trimaran*` ClusterRole／ClusterRoleBinding／kube-system RoleBinding 刪除；節點 Pod 数回落到測試前水位。

## 未解決事項

1. **ip-172-31-0-41 的 Kata sandbox QMP 失敗**（qmp.sock connection refused）：节点特定，需節點層排查（containerd-shim/kata 日志、QMP socket 残留、是否曾有 VM 未清干净）；本環境無節點 SSH，无法 further。建议另开工作包处理。
2. **Deferred 下调未見自動套用**：满載節點上把 resize 改回原值後，观察窗口内 condition 时间戳未更新、cgroup 未變（该 Pod 随后被 descheduler 驱逐，无法继续观察）。需在有空闲容量的节点重测「Deferred→容量释放→自動套用」的完整路径。
3. **`status.resizedResources` 欄位**：成功套用後觀測為 None，未見持续呈现；需对照上游 1.37 行为确认该欄位语义（可能仅 pending 期间存在）。
4. **LoadAwareScheduler 的 Filter 行为**：Run1 全数 assign 到 requests 已满的节点，NodeResourcesFit 理应挡下；但 scheduler 启动初期伴随大量 informer RBAC forbidden（resourceclaims 等），node/pod 快照可能未同步完成即开始 scoring。需在 RBAC 补全、scheduler 预热后重测，确认是快照时序还是真实缺口。
5. **2.28 DoD 的「搬移次数與節點用量差距」量化未完成**：需较长时间窗口收集 descheduler 驱逐事件＋Prometheus 用量数据（本集群尚无 Prometheus 抓取 node metrics 的长期曲线可查）；本次仅取得单次快照与两次调度落点对比。
6. **Argo CD 同步策略**：建议已定（方案 A：Git 回写），但产品侧（portal-api resize 路径＋Git 回写实作）尚未落地，属后续工作包。
7. **回填动作不在本工作包範圍**：`STATUS-MATRIX.md` 2.27／2.28（第 179–180 行，現為「部分」）与 `docs/evaluations/inplace-pod-resize.md`、`docs/evaluations/load-aware-scheduling.md` 的實測结果回填，由母任务决定执行方式；本檔可直接作为回填来源。

## 建议回填摘要（供母任务参考）

- STATUS-MATRIX 2.27：「部分」→可升「完成（實測通過）」，註記：runc＋Kata in-place resize 生效、不重建；限制＝QoS 不可变、節點滿載 Deferred、Kata 無 vCPU hotplug；Argo CD 策略定為 Git 回写。
- STATUS-MATRIX 2.28：「部分」→「完成（評估＋實測）」，註記：LoadAwareScheduler 現狀不可直接用（admission 冲突风暴）；建議 descheduler＋requests right-sizing 路徑；量化比较（搬移次数）留待有长期监控数据后补。
- `evaluations/inplace-pod-resize.md` §5 驗證計劃：已執行項目可標記完成，新增「Kata 节点特定 QMP 失败」与「Deferred 语义」两节。
- `evaluations/load-aware-scheduling.md`：补记 descheduler 已在运行、LoadAwareScheduler PoC 结果与建议路径。