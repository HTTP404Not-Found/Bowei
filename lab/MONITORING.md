# MONITORING：監控與日誌堆疊操作指南

更新：2026-12-16（WORKPKG-BL 部署完成後）

## 元件總覽

| 元件 | Namespace | 版本 | 模式 |
|---|---|---|---|
| kube-prometheus-stack | `monitoring` | chart 96.2.2（Prometheus v0.95.x 系、Grafana、Alertmanager） | operator 管理，Prometheus 單副本 |
| Loki | `logging` | chart 7.7.0（Loki 3.6.x） | SingleBinary，filesystem storage |

GitOps 來源：`hwyuan-gitops/platform/kube-prometheus-stack/`、`platform/loki/`（values.yaml＋渲染後 manifests.yaml，含 CRD）。目前 Argo CD 尚未註冊 Application，部署為手動 apply；manifests 已同步。

## 存取方式

### Prometheus（無外部 exposure，用 port-forward）
```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl port-forward -n monitoring svc/kube-prometheus-stack-prometheus 9090:9090
# 浏览器 http://localhost:9090
```

### Grafana（ClusterIP，未建 ingress）
```bash
kubectl port-forward -n monitoring svc/kube-prometheus-stack-grafana 3000:80
# admin 密碼在 secret 內（chart 預設 random，未寫入 repo）：
kubectl get secret kube-prometheus-stack-grafana -n monitoring -o jsonpath='{.data.admin-password}' | base64 -d
```
⚠️ 密碼屬 sensitive，勿 commit、勿貼對外頻道。

### Alertmanager
```bash
kubectl port-forward -n monitoring svc/kube-prometheus-stack-alertmanager 9093:9093
```

### Loki（查询 API）
```bash
kubectl port-forward -n logging svc/loki 3100:3100
curl -s localhost:3100/ready   # 期望 "ready"
# 标签查询：
curl -s localhost:3100/loki/api/v1/labels
```

## 當前狀態（2026-12-16 部署驗證）

- Prometheus targets：29 個、26 up。
  - up：apiserver、coredns、kubelet×12、node-exporter×4、kube-state-metrics、stack 自身组件。
  - **down（已知，環境限制）**：kube-controller-manager(10257)、kube-scheduler(10259)、kube-etcd(2381) — RKE2 控制節點元件 metrics 端點不对外暴露。
- PVC：prometheus 20Gi／alertmanager 2Gi／loki 5Gi，全 gp3 Bound。
- 排定：監控元件全部在 worker 節點（控制節點 CPU requests 已 86%，刻意回避）。

## 日誌收集（Promtail/Alloy → Loki）【待辦】

Loki 本體已上線，但**尚無日誌收集代理**部署：
1. 決定代理（Grafana Alloy 或 OpenTelemetry Collector，避免 Promtail 已 EOL 路線）。
2. DaemonSet 收集 `/var/log/pods/*`，排除租戶專屬節點上租戶 workload 的日誌（租戶層 policy 限制）。
3. 寫到 `http://loki.logging.svc.cluster.local:3100/loki/api/v1/push`。
4. 建議放 `platform/` 新目錄（如 `platform/logging-collector/`），走同一 GitOps 流程。

## 保留期與容量

| 項目 | 值 | 说明 |
|---|---|---|
| Prometheus retention | 5d | `prometheusSpec.retention` |
| Prometheus retentionSize | 10GB | 磁碟上限，超過會開始刪除最舊數據 |
| Prometheus PVC | 20Gi gp3 | |
| Loki chunks | filesystem PVC 5Gi gp3 | retention_enabled=true；刪除用 Loki deletes API【不確定：未設自動保留期，PVC 滿需手動清理或加 compactor 設定】 |
| Alertmanager PVC | 2Gi gp3 | |

小 Cluster 调整依据：4×t3.large（32GB），控制節點 CPU 已滿。

## 后续待辦

- [ ] Alertmanager 通知渠道（SNS webhook → lambda）
- [ ] Loki S3 storage＋IRSA（需先建 log bucket＋role ARN；目前 filesystem）
- [ ] 日誌收集代理（Alloy DaemonSet）
- [ ] Grafana ingress／外部存取規劃（含密碼經 external-secrets 注入）
- [ ] Argo CD Application 注册（接管 platform/kube-prometheus-stack、platform/loki）
- [ ] RKE2 控制面元件 metrics 暴露（controller-manager/scheduler/etcd）評估

## 疑難排解

```bash
# operator 日誌（CR 未生效先看這個）
kubectl logs -n monitoring deploy/kube-prometheus-stack-operator
# Prometheus 未 Ready：檢查 PVC 綁定與節點資源
kubectl get pvc -n monitoring
kubectl describe pod -n monitoring prometheus-kube-prometheus-stack-0
# Loki 未 Ready
kubectl logs -n logging loki-0 -c loki
kubectl describe pod -n logging loki-0
# 重套（server-side apply 避免 CRD annotation 過長問題）
kubectl apply --server-side --force-conflicts -f hwyuan-gitops/platform/kube-prometheus-stack/manifests.yaml
kubectl apply -f hwyuan-gitops/platform/loki/manifests.yaml
```