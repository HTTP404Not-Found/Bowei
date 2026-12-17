# WORKPKG-KA — 任務 1.10：Loki 日誌收集代理 DaemonSet（promtail）部署＋實測

- **日期**：2026-12-16
- **範圍**：新目錄 `hwyuan-gitops/platform/loki-collector/`（不动 `platform/loki/` 本體）＋本文件
- **上游**：WORKPKG-HQ（1.10 收尾：確認全叢集無收集代理，DoD 缺口）、WORKPKG-E（loki manifests）、WORKPKG-BL（filesystem 偏差決策）、WORKPKG-EP／FS（loki-gateway 修復）
- **環境**：KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；ns `logging`；Loki 3.6.11 SingleBinary＋loki-gateway（多租戶，`auth_enabled: true`）

## 1. 結論

**1.10「收集代理」缺口已補上**：grafana/promtail 3.6.11 DaemonSet 已部署於 ns `logging`，5/5 節點 Running，日誌經 loki-gateway 實測進入 Loki（租戶 `platform`），可依 namespace 查詢真实集群日誌（非人工 push 探測資料）。

## 2. 交付內容

### 2.1 檔案（`hwyuan-gitops/platform/loki-collector/`）

| 檔案 | 內容 |
|---|---|
| `kustomization.yaml` | namespace=logging，組合下列資源 |
| `rbac.yaml` | SA `promtail`＋ClusterRole（get/list/watch nodes/namespaces/pods/pods/log）＋Binding |
| `configmap.yaml` | promtail 配置：kubernetes_sd role=pod、docker pipeline、relabel 出 namespace/pod/container/node_name/job=kubernetes-pods、`__path__=/var/log/pods/*$1/*.log` |
| `daemonset.yaml` | DaemonSet `promtail`（image `docker.io/grafana/promtail:3.6.11`，與 Loki 3.6.11 同版） |

### 2.2 關鍵設計決策

1. **租户**：gateway 多租戶（需 `X-Scope-OrgID`）。收集代理統一用租戶 **`platform`**，與 WORKPKG-HQ 探測用的 `tenant-1` 及租戶測試租戶區隔；查询時带 `X-Scope-OrgID: platform`。
2. **租戶專屬節點排除（1.10 DoD）**：nodeAffinity `requiredDuringScheduling`，`node-restriction.kubernetes.io/pool NotIn [dedicated, dedicated-x86, dedicated-gpu, dedicated-arm64, dedicated-windows-2022]`。目前集群 5 節點均為 shared／無池標籤 → 全覆蓋；将来出现 dedicated 池節點時自動不排。另容忍 `node-role.kubernetes.io/control-plane:NoSchedule` 以收齊 control plane 日誌。
3. **resources request 降為 cpu 10m**：control-plane 節點 CPU requests 已 1585m/1600m（99%，見 WORKPKG-CF NODE-RESERVE-TEST 副作用記錄），50m request 會 `Insufficient cpu` Pending；10m 可排入且 promtail 實際用量遠低於此（limit 200m 不变）。
4. **hostPath 唯讀** `/var/log` 與 `/var/lib/docker/containers`；positions 用 emptyDir（節點重啟後重掃，可接受）。
5. **部署方式**：直接 `kubectl apply -k`（本集群 ArgoCD ApplicationSet 指向 `REPLACE_OWNER` 佔位 repoURL、無实际 Application 物件，gitops 目錄為交付基準，待 repo 接通後由 platform ApplicationSet 自動接管）。

### 2.3 修正記錄（同步驟未達 3 次失敗）

- 第 1 次 apply：promtail 3.x 已移除 clients 的 `batch_size`/`batch_wait` 欄位 → config 解析失敗、5 pod CrashLoop。**修正**：移除該兩欄（默认值即可）。
- 第 2 次：control-plane 節點 pod Pending（Insufficient cpu，見決策 3）。**修正**：request 50m→10m。
- 第 3 次：`job` 標籤未出現（series 查詢 `job="kubernetes-pods"` 為空）。**修正**：relabel 显式注入 `job: kubernetes-pods`（ promtail 不会自動加 job 標籤到 stream）。

## 3. 實測證據（2026-12-16 17:4x CST）

### 3.1 DaemonSet 狀態

```
kubectl get ds -n logging promtail
NAME       DESIRED   CURRENT   READY   UP-TO-DATE   AVAILABLE
promtail   5         5         5       5            5
```
5 pod 分佈：ip-172-31-0-41／30-184／38-199／6-23（shared worker）＋8-178（control-plane），全 1/1 Running、0 restart。

### 3.2 日誌進入 Loki（经 loki-gateway，X-Scope-OrgID: platform）

- `GET /loki/api/v1/label/namespace/values` → 22 個 namespace：argocd, chart-pkg, demo, descheduler, external-secrets, hwyuan-portal, img-compat, img-kf-special, ix-wp9, jf-test, kube-system, kyverno, logging, monitoring, opencost, site-demo, staging, system-upgrade, test-app, traefik, velero, vxlan-ii-test
- `GET /loki/api/v1/series?match[]={job="kubernetes-pods"}` → status=success，多條 stream（例：kube-system/ebs-csi-controller、kube-system/rke2-canal calico-node 等，labels 含 namespace/pod/container/node_name/filename）
- `query_range` `sum(count_over_time({job="kubernetes-pods"}[10m]))` → 單點 **132,3xx 行**（rollout 後約 2 分鐘內穩定成長，語意為 10m 滾動計數）
- 樣本真实日誌行（`{namespace="kube-system"}`）：calico-node felix status_combiner 日誌，timestamp 2026-12-16T09:41:20Z（UTC）＝集群本地時間，內容為真实容器 stdout（含 ka-probe2 pod 自身被 felix 記錄的事件 → 鏈路双向印證）

### 3.3 查询指令（重現用）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl port-forward -n logging svc/loki-gateway 18080:80 &
curl -s -H 'X-Scope-OrgID: platform' \
  'http://127.0.0.1:18080/loki/api/v1/query_range?query={namespace="kube-system"}&limit=5'
```

## 4. 1.10 DoD 對照更新

| 要件 | 狀態 |
|---|---|
| 可依 namespace 查日誌 | ✅（WORKPKG-HQ 已證；本包補真实日誌流） |
| Loki（S3 後端） | ❌ filesystem 偏差（WORKPKG-BL 決策，維持） |
| `irsa-loki` | ❌ 無 IRSA（同上，留待有 bucket＋role ARN） |
| **收集代理（不在租戶專屬節點上執行）** | ✅ **本包達成**（DaemonSet＋pool NotIn affinity；5/5 節點） |

## 5. 未解決事項／后续建議

1. **gitops 自動接管**：`bootstrap/applicationset-platform.yaml` repoURL 為 `REPLACE_OWNER` 佔位；接通真实 repo 後 `platform/loki-collector` 會自動成為 Application（ApplicationSet git generator 扫 `platform/*`）。
2. **租戶隔離查詢語意**：目前所有集群日誌集中在 `platform` 租戶；若需要「租戶只能看自己日誌」，需在 gateway 层（nginx）做 orgID 路由或改每租戶一個 collector 設定——超出本包範圍。
3. **retention**：Loki compactor `retention_enabled: true` 但未設 per-stream retention；集群日誌無限累積需后续加 `compactor.retention_period`（需重渲染 loki chart values）。
4. **control-plane 節點 CPU 緊張**（1585m/1600m）：任何新增平台元件都需先確認排程空間（WORKPKG-CF 已記錄）；建議后续整併或擴容。
