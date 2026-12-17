# WORKPKG-AA6：2.11 殘留——Argo CD ServiceMonitor＋長期抓取驗證

> 日期：2026-12-17｜包 AA6（2.11 殘留：2,000 App＋ServiceMonitor 長期抓取）
> 前置：Y1 註記 UA14 已回填 2,000 App 壓測（1312Mi、reconcile 0.381s），但「DoD 之 2,000 App＋ServiceMonitor 長期抓取未接入」。本包處理後段：ServiceMonitor 接入＋長期抓取驗證。
> 環境：KUBECONFIG=`lab/kubeconfig.yaml`（經 `lab/ssm-k8s-tunnel.sh` SSM tunnel → control node 6443）。

## 一、調查結果（做之前）

| 檢查項 | 結果 |
|---|---|
| kube-prometheus-stack | ✅ 存在（ns `monitoring`，chart 渲染自 `platform/kube-prometheus-stack/manifests.yaml`；Prometheus scrapeInterval 30s、retention 5d、storage 20Gi gp3） |
| Argo CD metrics Service | ✅ 五個都在（ns `argocd`）：`argocd-metrics`(8082, controller)、`argocd-server-metrics`(8083)、`argocd-applicationset-controller`(8080)、`argocd-notifications-controller-metrics`(9001)、`argocd-repo-server`(8084)；连接埠名一律 `metrics`、路徑 `/metrics`、無鑑權 |
| ServiceMonitor | ❌ **完全沒有**——`kubectl get servicemonitor -A` 只有 13 個 chart 自產的（alertmanager/apiserver/coredns/grafana/kcm/etcd/kube-proxy/scheduler/kube-state-metrics/kubelet/operator/prometheus/node-exporter），`-n argocd` 為 0 個 → Prometheus 从未抓取任何 `argocd_*` 指標 |
| Prometheus selector | `serviceMonitorSelector: matchLabels {release: kube-prometheus-stack}`、`serviceMonitorNamespaceSelector: {}` → 自訂 SM 必須帶 `release: kube-prometheus-stack` label 才會被納管 |

**結論：缺口屬實**（2.11 DoD 的 ServiceMonitor 部分未接入），補一個 ServiceMonitor 檔（含五個元件）进 git。

## 二、改了哪些檔案

Git 來源＝集群內 git-daemon（`git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`），working repo＝`lab/rc4-git/work`（與平行包共用，線性歷史）。

**新增**：
- `lab/rc4-git/work/platform/kube-prometheus-stack/argocd-servicemonitors.yaml`
  - 5 個 ServiceMonitor（monitoring ns）：`argocd-application-controller`、`argocd-server`、`argocd-applicationset-controller`、`argocd-notifications-controller`、`argocd-repo-server`
  - 每个带 `labels: {release: kube-prometheus-stack}`（匹配 Prometheus CR selector）
  - selector 对准对应 Service 的 `app.kubernetes.io/name` label；endpoint `port: metrics`、`path: /metrics`、`interval: 30s`

**修改**：
- `lab/rc4-git/work/platform/kube-prometheus-stack/kustomization.yaml`：resources 新增 `argocd-servicemonitors.yaml`

**未改**：`STATUS-MATRIX.md`、`hwyuan-gitops/` 原始目錄（依 RC4 慣例只動 `lab/rc4-git/work`）、任何憑證。

**Commit**（`lab/rc4-git/work`，已投遞至 git-daemon pod repo）：
- `c6a3280` feat(monitoring): AA6 — Argo CD 5x ServiceMonitor
- `9ee4e11` fix(monitoring): AA6 — 补 `namespaceSelector.matchNames: [argocd]`（見下方坑）
- 集群實際 sync 至 `baa64bd`（其後為平行包 AA1 的 commit，線性包含本包兩個 commit）

## 三、投遞與同步過程（含一個踩坑）

1. `git commit` → 建 bundle → `kubectl -n git-source exec -i <git-daemon pod> -- sh -c 'cat > /tmp/….bundle'` → pod 內 `git --git-dir=/git/hwyuan-gitops.git fetch /tmp/….bundle <sha>:refs/heads/main`（沿用 WORKPKG-W7d 投遞手法；git-daemon 無 receive-pack，不能直接 push）。
   - 注意：`kubectl cp` 對該 pod 回報 NotFound（SPDY 路徑異常），改用 exec＋stdin 管線成功。
2. `kubectl annotate app platform-kube-prometheus-stack argocd.argoproj.io/refresh=<ts>` 触发 hard refresh → Synced。
3. **坑（第一版 c6a3280 踩到）**：SM 放 monitoring ns、抓 argocd ns 的 Service 時，Prometheus operator 生成的 scrape config 其 `kubernetes_sd_configs.namespaces` **只会是 SM 所在 ns**（`names: [monitoring]`）→ job 有、target 永远 0（active/dropped 都查無）。對照 chart 自產的 coredns SM 有显式 `namespaceSelector.matchNames: [kube-system]` 才正常。
   - **修正（9ee4e11）**：每个 SM 加 `namespaceSelector: {matchNames: [argocd]}`。
4. 平行包 AA1 在同一 worktree 上有 commit（`da5643c`、`baa64bd`）；本包修正 `9ee4e11` 在線性歷史中被一併投遞，Argo CD sync 至 `baa64bd`（含本包全部變更）。

## 四、驗證結果（通過）

**Prometheus target（port-forward 19090 → svc/kube-prometheus-stack-prometheus:9090，`/api/v1/targets?state=active`）**：

| job | health | scrape_samples_scraped |
|---|---|---|
| argocd-metrics（controller） | **up** | 310 |
| argocd-server-metrics | **up** | 1,955 |
| argocd-applicationset-controller | **up** | 153 |
| argocd-notifications-controller-metrics | **up** | 44 |
| argocd-repo-server | **up** | 105 |

**5/5 up、0 lastError**。指標實際入庫：僅 controller job 即有 79 個 metric name（`argocd_app_info`、`argocd_app_reconcile_bucket/count/sum`、`argocd_app_sync_total`、`argocd_cluster_*` 等）；`argocd_application_cr_count`＝32（當前 platform Apps）；`histogram_quantile(0.99, rate(argocd_app_reconcile_bucket[5m]))`≈13.4s（含本次 sync 触發的 reconcile，量級合理）。

**持續性觀察窗口**（11:53–11:57，3 樣本、間隔 90s）：五个 job 的 `scrape_samples_scraped` 稳定在 2,567–2,568（310/153/44/105/1955 逐次微動屬 controller 指標集正常波動）→ 30s 抓取循環持续成功、无中断。

## 五、長期抓取：現況與缺口（白紙黑字）

**已具备的长期机制**：
- Prometheus `retention: 5d`＋`retentionSize: 10GB`（20Gi gp3 PVC）→ `argocd_*` 指標自接入時刻起持续落盘，**最多可回溯 5 天**；TSDB compaction/WAL checkpoint 正常（pod log 見 write block completed）。
- 抓取为集群内常态循环（30s interval），不依赖任何人工操作；pod 重启后 operator/SM 均在 git 中声明式存在，自动恢复。

**本包无法覆盖的缺口（诚实记录）**：
1. **多日观察窗口**：本包只能验证「接入＋短期持续（~3 分钟窗口）」；5 天 retention 意味着数据会累积，但**跨日的长期趋势（如 2,000 App 下 reconcile p99 随时间漂移）需等待日历时间**，无法在单一工作包内完成。建议后续以 Grafana/`argocd_app_reconcile_*` 做周度检视。
2. **2,000 App 与长期抓取的「同时」存在**：UA14 的压测 ApplicationSet（`ua14-stress-2000`）已删除（当前仅 `platform` ApplicationSet、32 Apps）。DoD 字面要求的「2,000 App＋ServiceMonitor 长期抓取」需**重跑 UA14 压测并保持 ApplicationSet 存活数日**才能让 Prometheus 端积累 2,000 App 规模的长期数据。ServiceMonitor 基础设施本包已就位，重跑压测即自动被采集（无需再改监控配置）。
3. **Grafana dashboard**：未新建 Argo CD 专属 dashboard（stack 默认 dashboard 不含 argocd panel）；如需可视化需另加 sidecar dashboard——属选作、未做。

## 六、重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
bash lab/ssm-k8s-tunnel.sh start
kubectl get servicemonitor -n monitoring -l release=kube-prometheus-stack   # 應見 5 個 argocd-*
kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 19090:9090 &
curl -sG 'http://127.0.0.1:19090/api/v1/targets' --data-urlencode 'state=active' | grep -o '"job":"argocd[^"]*"'
curl -sG 'http://127.0.0.1:19090/api/v1/query' --data-urlencode 'query=count(argocd_app_info)'
```

## 七、結論

- 2.11 殘留之「ServiceMonitor 接入」：**完成並驗證**（5/5 target up、指標入庫、抓取持续）。
- 「2,000 App＋長期抓取」：**基礎設施已就位**；真正的多日、2,000 App 規模观察窗口需重跑压测＋等待日历时间（缺口已於 §5 白紙黑字記錄）。
- STATUS-MATRIX.md 未動（依任務指示）。
