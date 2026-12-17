# 工作包 AZ：Wave 3 平台第二批（OpenCost／HPA 實測／dind privileged／descheduler）

- 執行日期：2026-12-16（CST）
- 執行環境：RKE2 4 節點（`v1.37.3+rke2r1`），全節點 Ready；control-plane 1 台、worker 3 台（t3.large，各 2 CPU／8GB）
- 前置：WORKPKG-AU（EBS CSI／metrics-server／Kyverno／Argo CD 已裝）、WORKPKG-AX（Phase 3 測試）
- 安全：未碰 kyverno／argocd／metrics-server／ebs-csi／kata 等既有元件；測試只用自建 namespace（`hpa-test`、`dind-test`），測完全數刪除；`opencost`、`descheduler` 依指示保留；所有輸出不含任何金鑰。
- 任務對應：1.44（OpenCost）、1.50（metrics-server 與 HPA 驗證）、1.21b（generic-app chart HPA，模板渲染驗證）、1.23（generic-app chart dind，實測等效 pod）、1.51（descheduler 安裝）

## 結論摘要

| 項 | 結果 |
|---|---|
| 1.44 OpenCost 部署 | **完成**（API 層）：helm chart 2.5.36 安装，2/2 Running；`/allocation?window=1h` 回 **89 筆** per-namespace/pod 成本資料（cpuCost／ramCost／totalCost 等欄位齊全）。AWS 帳單比對未做（cloudCost 停用，無 IRSA role） |
| 1.50 HPA 實測 | **PASS**：nginx（requests cpu 50m）＋HPA（CPU 50%，min1／max5）＋busybox 負載 → `SuccessfulRescale: New size: 3`，實測 replicas 1→3，此後稳定在目標 ~50% |
| 1.23 dind privileged | **PASS（准入＋功能）**：`dind-test`（無 tenant 標籤）建 privileged＋docker.sock emptyDir pod → **未被 Kyverno／VAP 挡下**；dockerd 27.5.1 成功启动，app 容器經 `unix:///var/run/docker/docker.sock` 連線成功（`docker info` OK） |
| 1.51 descheduler | **完成**：CronJob（`*/2 * * * *`）建立，3 個 job 全 Complete，`totalEvicted=0`（節點利用率均低於閾值，未驱逐、符合預期；依指示未深入测驱逐行為） |
| 1.21b chart HPA | **模板驗證**：generic-app `autoscaling.enabled=true` 渲染出 autoscaling/v2 HPA（averageUtilization 50／min1／max5）正確；未經 chart 部署到叢集（叢集層 HPA 已由 1.50 實測） |
| 清理 | `hpa-test`、`dind-test` 已刪除，實查無殘留 |

## 1. OpenCost（1.44）

### 1.1 repo 結構發現

- `platform/opencost` 的 kustomize **只渲染 Namespace＋ServiceAccount**（`values.yaml` 註明「仅作文件參考，不納入 resources」）→ 直接 `kubectl kustomize | apply` 不會建立任何 workload，無 /allocation 可測。
- 真实部署需走 Helm chart（opencost-helm-chart）。本工作包做法：kustomize 套用的 ns＋SA 保留，再以 `helm install`（chart 2.5.36／appVersion 1.121.5，與 values.yaml 版本查證一致）補上實際 workload，SA 用 `serviceAccount.create: false` 复用 repo 已建的 `opencost` SA。

### 1.2 安裝過程（含一次失敗與修正）

1. `kubectl kustomize platform/opencost | kubectl apply` → ns＋SA 建立。
2. `helm install opencost opencost/opencost --version 2.5.36 -n opencost`（values：prometheus internal/external 皆停用、cloudCost 停用、ui 啟用）→ cost-model 容器 **CrashLoopBackOff**：
   `FTL Failed to create Prometheus data source: ... lookup prometheus-server.prometheus-system.svc.cluster.local: no such host`
   （叢集尚無 Prometheus——任務 1.9 未做；cost-model 无資料來源時直接退出。）
3. 改用 chart 內建 **collectorDataSource**（`opencost.exporter.collectorDataSource.enabled: true`，直接抓 kubelet/cAdvisor，不依赖 Prometheus）：
   - 第一次 upgrade 把 key 放錯層（`opencost.collectorDataSource`）→ 無效（pod 未重建）。
   - 正确路徑為 `opencost.exporter.collectorDataSource` → `helm upgrade`（REVISION 3）→ **2/2 Running**，rollout 成功。
4. 安裝用 values 存 `~/.hermes/profiles/mian/cache/scratch/opencost-az-values.yaml`（暫檔；建議後續收進 repo 或改 Argo CD helm source，見未解決事項）。

### 1.3 API 驗證（port-forward svc/opencost 9003）

| 端點 | 結果 |
|---|---|
| `/healthz` | HTTP 200 |
| `/allocation?window=10m` | HTTP 200，`data:[{}]`（collector 刚启动、10m 窗口尚無完整資料） |
| `/allocation?window=1h` | HTTP 200，**89 筆** allocation，12 個 namespace（argocd／chart-pkg／demo／dind-test／hpa-test／hwyuan-portal／img-compat／kube-system／kyverno／opencost／site-demo／system-upgrade） |
| `/allocation?window=today` | HTTP 200，同樣有資料 |

每筆含 `cpuCost／ramCost／totalCost／cpuCoreHours／ramByteHours／pvCost／networkCost／gpuCost` 等欄位（本叢集無 GPU、PV 用量少，對應值為 0 属正常）。1h 窗口各 ns 成本抽樣（美元，t3.large 費率下數額极小属合理）：kube-system 53 筆 total $0.004830、kyverno 4 筆 $0.000500、img-compat 5 筆 $0.000270、chart-pkg 2 筆 $0.000260。

详细測試記錄（含重跑指令）：`lab/OPENC0ST-TEST.md`。

## 2. HPA 實測（1.50）

- namespace `hpa-test`：nginx Deployment（`nginx:1.27-alpine`，requests cpu 50m／mem 64Mi）＋Service＋HPA（autoscaling/v1，targetCPUUtilizationPercentage 50，min1／max5）＋loadgen Deployment（busybox:1.36 ×3，緊循环 wget 打 nginx）。
- **第一版失敗教訓**：loadgen 打 `http://nginx-hpa/` 但**未建 Service** → DNS 解析失败、wget 静默失败，HPA 長期 `cpu: <unknown>`／0%。補建 ClusterIP Service 並改為每 pod 3 條平行 wget 循环後生效。
- 實測時間線（`kubectl get hpa`）：
  - t+0：`cpu: <unknown>/50%`，replicas 1（metrics-server 暖機，Events 有 2 次 `FailedGetResourceMetric` 属正常）
  - t+50s：`cpu: 152%/50%` → **REPLICAS 3**
  - 其後：54%→48%→50%→48%，replicas 稳定 3（HPA 把负载摊平到目标附近）
- 关键證據（`kubectl describe hpa`）：
  `Normal SuccessfulRescale 2m22s ... New size: 3; reason: cpu resource utilization (percentage of request) above target`
  Conditions：`ScalingActive=True (ValidMetricFound)`、`AbleToScale=True`。
- **1.50 判定：PASS**（metrics-server 供數正常、HPA 依 CPU 目标自動扩縮）。縮縮（scale-down stabilization 300s）未測。
- 1.21b 附加驗證（本機 `helm template`，未上叢集）：generic-app chart `autoscaling.enabled=true` 渲染 autoscaling/v2 HPA，`averageUtilization: 50`／min1／max5／scaleTargetRef 指向 Deployment——模板正確。

## 3. dind privileged 測試（1.23）

- namespace `dind-test`（**無** `platform.hwyuan.uk/tenant` 標籤），pod spec 等效重現 generic-app chart `runOptions.dockerSocket: true` 的產物（本機 `helm template -f examples/dind.yaml` 確認渲染一致）：
  - dind 容器：`docker:27-dind`、`privileged: true`、args `--host=unix:///var/run/docker/docker.sock`
  - 共享卷：`dind-socket`（emptyDir，掛 `/var/run/docker`）、`dind-lib`（emptyDir，掛 `/var/lib/docker`）
  - app 容器：`DOCKER_HOST=unix:///var/run/docker/docker.sock`，无 2375/2376 TCP 埠
- **准入結果：未被挡下**。pod 直接建立並 Running（2/2）。原因：
  - Kyverno 目前**沒有任何 ClusterPolicy／Policy**；只有 1 個 ValidatingPolicy `tenant-images`（policies.kyverno.io/v1），其 CEL 只對 `t-*` 前缀 namespace 强制映像規則 → `dind-test` 不在范围。
  - VAP `tenant-host-isolation` 等的 binding 虽无 namespaceSelector，但 VAP 自身 `matchConstraints.namespaceSelector` 要求 `platform.hwyuan.uk/tenant` 标签存在 → `dind-test` 不受管。
  - 对比 WORKPKG-AX：带 tenant 标签的共享池 ns 内 privileged／hostPath 会被 Deny（P1／D1）——即「共享池挡、非租户 ns 放行」的现状設計如此。若未来要把 dind 纳入租戶體系，需要在 tenant ns 提供 kata runtimeClass 或專屬節點路径（VAP 既有例外），或為 dind 建 PolicyException。
- **功能結果：dind 實際可用**。dind 容器日誌：`Daemon has completed initialization`、`API listen on /var/run/docker/docker.sock`（docker 27.5.1、storage-driver=overlay2）；app 容器日誌首行 `DOCKER_OK`（`docker info` 經共享 socket 成功）。containerd 節點上跑 dind 無障碍（AX 的 D2 只測到「掛載成功但節點無 docker daemon」，本測補足了「pod 內自建 daemon」这一半）。
- 注意：dockerd 日誌顯示亦監聽 `[::]:2376`（chart 宣稱「無任何 TCP 埠」指的是 pod spec 未 exposed；容器網路層仍聽 2376，集群內其他 pod 可連——属 docker:27-dind 預設行為，【不確定】是否需 `--tls=false --host` 收紧，建议列入 1.23 后续）。

## 4. descheduler（1.51）

- `platform/descheduler` kustomize **缺 Namespace 物件**（與 kyverno 同問題，WORKPKG-AU 已記錄同類 repo 缺陷）→ 先 `kubectl create ns descheduler` 再 apply，全部資源建立成功（SA／ClusterRole／ClusterRoleBinding／ConfigMap／CronJob）。
- CronJob：`descheduler`，schedule `*/2 * * * *`，concurrencyPolicy Forbid，image `registry.k8s.io/descheduler/descheduler:v0.37.0`，policy：DefaultEvictor（PodsWithPVC extraEnabled）＋RemoveDuplicates＋LowNodeUtilization（thresholds 60%／targetThresholds 80%）。
- 实跑觀测（未干預）：至清理完成時已有 3 個 job 全 `Complete`（每次 ~4-5s）；job 日誌 `totalEvicted=0 evictionRequests=0`——4 節點 CPU 利用率 5–23%，全數低於 LowNodeUtilization 的 60% 閾值，無候選節點可搬移，故零驱逐（安全且符合預期）。
- **1.51 判定：安装＋排程＋执行链路验证完成**；「实际驱逐再平衡」行為未測（需制造热点节点，超出本工作包范围，且任務指示「別等它真的驱逐」）。

## 5. 清理

- `hpa-test`、`dind-test` 已删除；实查 `kubectl get ns`／`kubectl get pods -A` 無殘留。
- 保留：`opencost`（helm release `opencost`，REVISION 3）、`descheduler`（CronJob 持续排程）。
- 未动其他任何 namespace／元件。

## 遇到的問題與處置

| # | 問題 | 處置 | 結果 |
|---|---|---|---|
| 1 | opencost kustomize 無 workload | 补 helm install（chart 2.5.36） | ✅ |
| 2 | cost-model 无 Prometheus → FTL CrashLoop | 启用 `opencost.exporter.collectorDataSource` | ✅ 2/2 Running |
| 3 | collectorDataSource key 放錯層（`opencost.` 而非 `opencost.exporter.`）→ upgrade 無效 | 对照 chart values 缩排修正後再 upgrade | ✅ |
| 4 | HPA 負載打不通（無 Service、DNS 失败静默） | 補建 Service＋平行 wget 循环 | ✅ 1→3 |
| 5 | Kyverno vpol webhook 瞬時故障挡下一次 deployment UPDATE（`vpol.validate.kyverno.svc-fail`，failurePolicy=Fail，`dial tcp 127.0.0.1:9345: connection refused`） | 重試即成功；判定為瞬時（kyverno admission-controller 副本不稳定，見未解決 #4） | ⚠️ 記錄 |
| 6 | descheduler kustomize 缺 Namespace | 先 create ns | ✅ |
| 7 | `kubectl create ns a b` 不接受多名稱 | 分开两次建立 | ✅ |

## 未解決事項

1. **OpenCost 完整 DoD（1.44）未達成部分**：「與 AWS 帳單抽樣比對」未做——cloudCost 停用（無 IRSA role ARN，values 為 placeholder）、無 Prometheus（任務 1.9 未做，现以 collectorDataSource 替代）。collector 因 `/var/configs` 权限不足回落 in-memory（WRN 日誌），pod 重启即丢历史資料；如需持久化可启 `persistence`（gp3 SC 已就绪）。
2. **repo 缺陷（建議 upstream，本工作包未改 repo）**：
   - `platform/opencost` kustomize 只有 ns＋SA，ApplicationSet 走 kustomize 時永遠装不出 workload → 建議補渲染好的 manifests 或改 Argo CD helm source（values.yaml 已备）。
   - `platform/descheduler` kustomize 缺 Namespace 物件（同 kyverno 問題）。
   - helm 安裝用的修正版 values（collectorDataSource）目前只在 scratch 暫檔，需收進 repo。
3. **Kyverno 稳定性（WORKPKG-AU 未解 #1 的延伸）**：admission-controller／background-controller 副本持续 OutOfcpu／Pending／Init 错误（control-plane CPU requests 95%）；本轮实测到 failurePolicy=Fail 的 vpol webhook 瞬时 connection refused，**挡住了一次 deployment UPDATE**（重试恢复）。webhook 不稳时集群写入会被阻塞，建议优先处理（扩 control-plane／降 requests／移 nodeSelector）。
4. **HPA scale-down 未測**（300s stabilization window）；本轮只验证扩缩方向中的 scale-up 与目标收敛。
5. **1.23 后续**：dind 容器默认监听 `[::]:2376`（TCP），与 chart「不暴露 TCP」宣示有落差，建议评估 dockerd 参数收紧；chart example 的 ECR placeholder image（`123456789012...REPLACE...`）无法直接部署，本轮以等效 raw pod 实测。
6. 【不確定】節點無 region/zone 標籤 → OpenCost 日誌 `Failed to read default region from labels`、`Found a SUSE Rancher node default, defaulting and skipping math`，節點計價用預設費率；成本數值与 AWS 實際帳單的誤差【不確定】，待 1.45 對帳設計時验证。

## 驗證指令摘要（可重跑）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
kubectl get pods -n opencost                      # 2/2 Running
kubectl port-forward -n opencost svc/opencost 9003:9003 &
curl -s localhost:9003/healthz                    # 200
curl -s "localhost:9003/allocation?window=1h"     # 89 筆（數值随时间变）
kubectl get cronjob -n descheduler                # */2 * * * *，jobs Complete
kubectl get jobs -n descheduler                   # 1/1 Complete
```
