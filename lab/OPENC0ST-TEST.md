# OPENC0ST-TEST：OpenCost 部署與 /allocation 實測記錄（工作包 AZ）

- 日期：2026-12-16（CST）
- 叢集：RKE2 `v1.37.3+rke2r1`，4 節點（1 control-plane＋3 worker，t3.large 2CPU/8GB），無 Prometheus（任務 1.9 未做）
- 範圍：任務 1.44 的部署與 API 層驗證；AWS 帳單比對（cloudCost／IRSA）不在本輪
- 摘要文件：`docs/WORKPKG-AZ.md`

## 1. 安裝方式

### 1.1 repo kustomize（只有 ns＋SA）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
cd ~/hwyuan/hwyuan-gitops
kubectl kustomize platform/opencost | kubectl apply -f -
# namespace/opencost created
# serviceaccount/opencost created
```

注意：`platform/opencost/kustomization.yaml` 只收 `namespace.yaml`（內含 Namespace＋SA 兩個物件）；`values.yaml` 是 Helm 骨架文件、不渲染。**只套 kustomize 装不出 workload**。

### 1.2 Helm chart（实际 workload）

```bash
helm repo add opencost https://opencost.github.io/opencost-helm-chart/
helm install opencost opencost/opencost --version 2.5.36 -n opencost \
  -f <values檔> --timeout 3m
```

chart 2.5.36／appVersion 1.121.5（與 repo values.yaml 的版本查證一致）。image：`ghcr.io/opencost/opencost:1.121.5`（节点已预拉，Pulled=already present）。

### 1.3 安裝 values（本輪实际使用）

```yaml
serviceAccount:
  create: false          # 复用 kustomize 已建的 opencost SA
  name: opencost

opencost:
  prometheus:
    internal:
      enabled: false     # 叢集尚無 Prometheus（任務 1.9 未做）
    external:
      enabled: false
  cloudCost:
    enabled: false       # 無 IRSA role，停用 AWS 帳單刷新（不寫任何靜態金鑰）
  exporter:
    apiPort: 9003
    defaultClusterId: hwyuan-main
    # 無 Prometheus → 啟用內建 collector（直接抓 kubelet/cAdvisor，不依赖 Prometheus）
    collectorDataSource:
      enabled: true
      scrapeInterval: 30s
  ui:
    enabled: true
```

**关键修正记录**：
1. 第一版（internal/external 皆停用、无 collector）→ cost-model 容器 CrashLoopBackOff：
   `FTL Failed to create Prometheus data source: failed to query prometheus at http://prometheus-server.prometheus-system.svc.cluster.local:80: ... no such host`
   → cost-model 没有資料來源時直接退出，不會只提供空 API。
2. 第二版把 `collectorDataSource` 放在 `opencost.collectorDataSource` → **無效**（key 位阶错误，pod spec 沒變、没有新 ReplicaSet）。
3. 正确路径是 `opencost.exporter.collectorDataSource`（chart values 4-space 缩排、parent 为 `exporter:`）→ `helm upgrade`（REVISION 3）→ rollout 成功。

### 1.4 就緒狀態

```bash
kubectl get pods -n opencost
# NAME                        READY   STATUS    RESTARTS   AGE
# opencost-7455db55d9-hh7gd   2/2     Running   0          ...
kubectl get svc -n opencost
# opencost   ClusterIP   ...   9003/TCP, 8081/TCP(mcp-server), 9090/TCP(http-ui)
```

2 容器：`opencost`（cost-model，9003）＋`opencost-ui`（nginx，9090）。

## 2. API 驗證

```bash
kubectl port-forward -n opencost svc/opencost 9003:9003 &
```

### 2.1 /healthz

```bash
curl -s -w "\nHTTP:%{http_code}\n" http://localhost:9003/healthz
# HTTP:200
```

### 2.2 /allocation

```bash
curl -s "http://localhost:9003/allocation?window=1h" -o oc-allocation.json
```

| 窗口 | HTTP | 結果 |
|---|---|---|
| `window=10m` | 200 | `{"code":200,"data":[{}]}`（collector 刚启动、窗口内資料不足） |
| `window=1h` | 200 | **89 筆** allocation（12 個 namespace） |
| `window=today` | 200 | 同有資料 |

每筆欄位（实測存在）：`cpuCores／cpuCoreHours／cpuCost／cpuCostIdle／cpuEfficiency／gpuCount／gpuHours／gpuCost／networkTransferBytes／networkCost／pvBytes／pvByteHours／pvCost／ramBytes／ramByteHours／ramCost／totalCost／sharedCost／externalCost／properties{cluster,node,namespace,pod,controller,controllerKind,labels,...}`。本叢集無 GPU、PV 少用量 → 对应值 0 属正常。

### 2.3 1h 窗口各 namespace 成本（美元）

```text
namespace          entries    cpuCost$    ramCost$      total$
argocd                   7    0.000000    0.000000    0.000000
chart-pkg                2    0.000220    0.000040    0.000260
demo                     6    0.000230    0.000000    0.000240
dind-test                2    0.000060    0.000020    0.000090   ← 本輪測試 pod（测完已删）
hpa-test                 4    0.000220    0.000000    0.000240   ← 本輪測試 pod（测完已删）
hwyuan-portal            2    0.000120    0.000040    0.000160
img-compat               5    0.000220    0.000050    0.000270
kube-system             53    0.004120    0.000660    0.004830
kyverno                  4    0.000440    0.000060    0.000500
opencost                 2    0.000020    0.000020    0.000040
site-demo                1    0.000010    0.000000    0.000020
system-upgrade           1    0.000000    0.000000    0.000000
TOTAL entries: 89
```

判读：
- 成本依 namespace 分組正确（DoD 1.44 的「依 namespace 計算」达成）。
- 數值极小属合理：窗口 1h、t3.large on-demand 費率、且節點無 region 標籤 → cost-model 用預設費率（日誌 `Failed to read default region from labels on node ...`、`Found a SUSE Rancher node default, defaulting and skipping math`）。与 AWS 實際帳單的误差【不確定】，待任務 1.45 對帳設計验证。
- `argocd` 7 筆 totalCost=0：【不確定】可能为 idle/共享成本分摊方式所致，未深入。

### 2.4 UI

`http://localhost:9090`（service port `http-ui`）为 OpenCost UI（nginx 代理 cost-model）；本輪未浏览器验页面，API 层已证資料链路通。

## 3. 已知限制與后续

1. **无 Prometheus**：现以 `collectorDataSource` 运行；任务 1.9（kube-prometheus-stack）完成后应改指 internal/external Prometheus，collector 可关。
2. **无持久化**：`/var/configs` mkdir permission denied → collector 回落 in-memory，pod 重启丢历史（WRN 日誌）。可启 `opencost.exporter.persistence`（gp3 SC 已就绪）或修 securityContext。
3. **cloudCost 停用**：IRSA role ARN 是 placeholder（`hwyuan-opencost` role 未建）；AWS 帳單刷新未跑，不寫任何靜态金鑰。
4. **helm values 未入 repo**：本輪 values 存 scratch 暫檔（`~/.hermes/profiles/mian/cache/scratch/opencost-az-values.yaml`）；建議收進 `platform/opencost/` 或改 Argo CD helm source。
5. 重跑驗證：见 `docs/WORKPKG-AZ.md` 末段指令。
