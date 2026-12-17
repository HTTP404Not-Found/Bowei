# WORKPKG-BL：監控堆疊上叢集（1.9 kube-prometheus-stack ＋ 1.10 Loki）

日期：2026-12-16／執行者：WORKPKG-BL agent

## 結論

兩套元件已部署到 RKE2 叢集（`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）並通過驗證：

- **kube-prometheus-stack**（ns `monitoring`）：9 個 pod 全部 Running（operator、prometheus、alertmanager、grafana、kube-state-metrics、node-exporter×4）。
- **Loki**（ns `logging`，SingleBinary）：`loki-0` 2/2 Running。
- **Prometheus API 驗證**：`/api/v1/targets` 回傳 29 個 target、26 個 up；`up` query 回傳 29 條序列。

## 實際執行的調整（相對 WORKPKG-E 渲染骨架）

### 通用
- 移除所有 control-plane nodeSelector/toleration：控制節點 CPU requests 已達 86%（1730m/2000m），監控元件全部改排 worker。
- 所有元件設定很小 requests/limits（明細見 values.yaml）。
- PVC 一律 `storageClassName: gp3`（叢集唯一 StorageClass）。
- CRD 套用時遇到 `metadata.annotations: Too long`（client-side apply 的 last-applied 限制）→ 改用 `kubectl apply --server-side --force-conflicts` 解決。

### kube-prometheus-stack
| 元件 | requests | limits | 備註 |
|---|---|---|---|
| prometheus-operator | 50m/128Mi | 200m/256Mi | |
| prometheus | 100m/300Mi | 500m/800Mi | retention 15d→5d、retentionSize 40GB→10GB、PVC 50Gi→20Gi gp3 |
| alertmanager | 20m/64Mi | 100m/128Mi | PVC 2Gi gp3（保留） |
| grafana | 50m/128Mi | 200m/256Mi | persistence 關閉（省 PVC） |
| kube-state-metrics | 20m/64Mi | 100m/128Mi | |
| node-exporter | chart 預設 | chart 預設 | DaemonSet，4 節點各一（保留） |

- `prometheus-windows-exporter` 關閉（小 Cluster 不需要）。
- Grafana admin 密碼：沿用 chart 預設 random secret（40 字元），**未寫入 repo、未對外暴露**；如需外部存取再走 external-secrets/ingress 規劃。
- manifests.yaml 已含 CRD（`--include-crds` 渲染），Argo CD 可獨立 apply。

### Loki
- **storage 從 S3 改 filesystem**：原 values 的 S3 bucket 是 placeholder（`<S3_LOG_BUCKET_CHUNKS>`），且叢集無 pod-identity-webhook/IRSA、無 log bucket → 改 `type: filesystem` ＋ PVC 5Gi gp3，schemaConfig `object_store: filesystem`。S3/IRSA 留待有 bucket＋role ARN 再切換（values 已留註解）。
- 關閉 memcached chunks/results/lateral cache（省 2 個 StatefulSet＋sidecar）。
- singleBinary resources：50m/256Mi requests、300m/512Mi limits。
- 踩坑：`compactor.retention_per_stream` 不是 Loki 3.6 有效欄位（pod CrashLoop：`field retention_per_stream not found in type compactor.Config`）→ 移除，只留 `retention_enabled: true`；保留期日後用 deletes API 或改 correct 欄位設定。【第 1 次失敗即修正，未達 3 次停手門檻】

## 驗證證據

```
# monitoring（9 pods 全 Running）
alertmanager-kube-prometheus-stack-0        2/2  Running  ip-172-31-8-178
kube-prometheus-stack-grafana-...           3/3  Running  ip-172-31-38-199
kube-prometheus-stack-kube-state-metrics-... 1/1 Running  ip-172-31-30-184
kube-prometheus-stack-operator-...          1/1  Running  ip-172-31-8-178
kube-prometheus-stack-prometheus-node-exporter ×4  1/1 Running（每節點）
prometheus-kube-prometheus-stack-0          2/2  Running  ip-172-31-8-178

# logging
loki-0  2/2  Running

# PVC（全 gp3 Bound）
alertmanager-...-0  2Gi    prometheus-...-0  20Gi    storage-loki-0  5Gi

# Prometheus targets（port-forward 19090 → svc/kube-prometheus-stack-prometheus:9090）
total: 29  up: 26
up jobs: apiserver(1), coredns(2), kubelet(12), node-exporter(4),
         kube-state-metrics(1), operator/grafana/alertmanager/prometheus 自身(6)
```

## 擋點與未解決事項

1. **kube-controller-manager / kube-scheduler / kube-etcd targets down（3 個）**：RKE2 控制節點元件的 metrics endpoint（10257/10259/2381）bind 在 127.0.0.1 或需憑證，外部 scrape 連接拒絕。屬 RKE2 環境限制，非本次部署錯誤；如需這三類指標須改 RKE2 配置暴露端點【不確定：RKE2 是否支援自訂 bind address，待查】。
2. **memberlist warn**：loki-0 啟動時 `loki-memberlist.logging.svc.cluster.local` 解析失敗警告後仍正常 join（SingleBinary 單節點無影響）。
3. **Argo CD Application 未註冊**：叢集上 `applications.argoproj.io` 無任何資源（applicationset controller 在跑但無 Application CR 資源），故本次為手動 `kubectl apply`；repo manifests 已同步更新，待 Argo CD app 註冊後 will 接管。
4. **Loki S3/IRSA**：bucket 與 role ARN 未交付，维持 filesystem storage。
5. **Alertmanager 通知（SNS webhook/lambda）**：未設定，維持原 TODO。
6. **Grafana 外部存取**：未建 ingress/LoadBalancer，仅 ClusterIP；admin 密碼在 secret `kube-prometheus-stack-grafana`（cluster 內）。

## 檔案異動

- `platform/kube-prometheus-stack/values.yaml`：縮資源、gp3、移除 control-plane 排定、retention 縮小（重寫）。
- `platform/kube-prometheus-stack/manifests.yaml`：以新 values 重渲染（含 CRD）。
- `platform/loki/values.yaml`：filesystem storage、關 cache、縮資源（重寫）。
- `platform/loki/manifests.yaml`：重渲染。
- `docs/WORKPKG-BL.md`：本檔（新）。
- `lab/MONITORING.md`：叢集監控操作文件（新）。
- 未刪除/搬移任何檔案。

## 重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl create ns monitoring logging   # 若不存在
kubectl apply --server-side --force-conflicts -f platform/kube-prometheus-stack/manifests.yaml  # 含 CRD
kubectl apply -f platform/loki/manifests.yaml
# 驗證
kubectl get pods -n monitoring -n logging
kubectl port-forward -n monitoring svc/kube-prometheus-stack-prometheus 19090:9090 &
curl -s localhost:19090/api/v1/targets | jq '.data.activeTargets | length'
```