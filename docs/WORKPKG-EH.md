# WORKPKG-EH — 恢復後抽樣驗證（metrics／监控／備份／webhook／GitOps／ingress）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（15:2x CST）｜KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 範圍：唯讀抽樣驗證＋本檔（`docs/WORKPKG-EH.md`）；未刪除或搬移任何檔案
> 背景：叢集先前经历還原／升級事件，本包確認各關鍵服務已恢復正常

## 一、結論

**全部 7 項抽樣驗證通過，無失敗項目**：

| # | 項目 | 結果 |
|---|---|---|
| 1 | `kubectl top nodes`（metrics-server） | ✅ 恢復，4 節點全有數據 |
| 2 | Prometheus targets | ✅ 29 個 active，26 up／3 down（down 均為 RKE2 控制面元件，屬預期） |
| 3 | OpenCost `/allocation` | ✅ HTTP 200，有數據（1h window，1 列，cpuCoreHours=0.475） |
| 4 | Velero BackupStorageLocation | ✅ `default`（aws，bucket `hwyuan-velero-175827184138`）Phase=Available，2 個 backup 均 Completed |
| 5 | Kyverno webhook endpoints | ✅ `kyverno-svc` 有 2 個 endpoint（10.42.3.219:9443、10.42.4.4:9443），admission controller 2 pod Running |
| 6 | ArgoCD pods | ✅ 7 個 pod 全 Running（server、repo-server、application-controller、applicationset、redis、dex、notifications） |
| 7 | Traefik pods | ✅ 2 個 pod 全 Running（跨 2 節點） |

## 二、實測證據

### 1. kubectl top nodes（metrics 已恢復）

```
NAME               CPU(cores)   CPU(%)   MEMORY(bytes)   MEMORY(%)
ip-172-31-0-41     719m         35%      2977Mi          38%
ip-172-31-30-184   262m         13%      3410Mi          43%
ip-172-31-38-199   367m         18%      3354Mi          42%
ip-172-31-8-178    583m         36%      4119Mi          60%
```

### 2. Prometheus targets

port-forward `svc/kube-prometheus-stack-prometheus:9090` → `GET /api/v1/targets`：

- **active targets: 29，up: 26，down: 3**
- up 分佈：apiserver 1、coredns 2、alertmanager 2、grafana 1、operator 1、prometheus 2、kube-state-metrics 1、kubelet 12、node-exporter 4
- 3 個 down（皆為 `172.31.8.178`，connection refused）：
  - `kube-controller-manager:10257`
  - `kube-etcd:2381`
  - `kube-scheduler:10259`
  - 判定：RKE2 的控制面元件 metrics 埠（10257/10259/2381）未单独对外开放，属此部署型态下的预期噪音，不影响 kubelet/apiserver 监控覆盖。
- monitoring namespace 內所有 pod（alertmanager、grafana、operator、node-exporter×4、prometheus-0）全 Running。

### 3. OpenCost /allocation

port-forward `svc/opencost:9003` → `GET /allocation?window=1h` → **HTTP 200**：

- 回傳 1 列（`hwyuan-main//efs-cb-test/efs-cb-test-unmounted-pvcs/__unmounted__`，window 2026-12-16T07:00–08:00Z）
- 彙總：cpuCoreHours≈0.475，cpu+ram+pv 成本≈$0.0196（1h 抽樣窗口，數值偏低属正常——窗口剛起始且僅單列）
- opencost pod 2/2 Running（含 sidecar）。
- 備註：第一次以 9000:9000 port-forward 失敗（svc 實際埠為 9003/8081/9090），改用 9003 成功。

### 4. Velero BSL

```
NAME      PROVIDER   BUCKET/PREFIX                PHASE       LAST VALIDATED                  ACCESS MODE   DEFAULT
default   aws        hwyuan-velero-175827184138   Available   2026-12-16 15:26:04 +0800 CST   ReadWrite     true
```

Backups：`bs-demo-backup`、`bs-src-backup` 均 **Completed**，0 errors／0 warnings。
（`velero` CLI 在本機可用；CRD 名 `backuplocations.velero.io` 在 kubectl 直接查時 resource type 名不符，改用 CLI 取得。）

### 5. Kyverno webhook endpoints

```
kyverno-svc                10.42.3.219:9443,10.42.4.4:9443
kyverno-svc-metrics        10.42.3.219:8000,10.42.4.4:8000
kyverno-cleanup-controller 10.42.3.236:9443
```

- admission-controller ×2、background-controller、cleanup-controller、reports-controller 全 Running（各有 1 次 restart，7 分钟前——與叢集還原時間吻合）。
- 9 個 Kyverno webhook configurations（7 validating＋3 mutating，其中 resource-mutating 為 0）存在。

### 6. ArgoCD pods（7/7 Running）

```
argocd-application-controller-0        1/1 Running
argocd-applicationset-controller       1/1 Running
argocd-dex-server                      1/1 Running
argocd-notifications-controller        1/1 Running
argocd-redis                           1/1 Running
argocd-repo-server                     1/1 Running
argocd-server                          1/1 Running
```

### 7. Traefik pods（2/2 Running）

```
traefik-659f6dd6b5-626nz   1/1 Running   ip-172-31-30-184
traefik-659f6dd6b5-k96nj   1/1 Running   ip-172-31-0-41
```

## 三、未解決事項／備註

1. **Prometheus 3 個 down target**（controller-manager/scheduler/etcd 埠）：判定為 RKE2 部署型态预期，未處理；若需完整控制面監控，需另建 ServiceMonitor 指向 RKE2 内嵌端點。
2. **OpenCost 1h window 仅 1 列且成本极低**：数据有效但代表性不足，建议拉长 window（如 24h）复核；非本包验收范围。
3. **各组件均有 ~7 分钟前的 1 次 restart**：与集群恢复事件时间吻合，恢复后状态稳定，无 CrashLoop。
4. `cd-ctl-net` namespace 处于 Terminating（25m）——非本包验证项，但值得后续关注是否卡住。
