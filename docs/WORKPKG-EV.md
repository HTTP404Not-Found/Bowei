# WORKPKG-EV — Prometheus 3 個 down targets 排查：控制面 metrics 能否実修

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（16:0x CST）｜KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 範圍：唯讀診斷＋本檔（`docs/WORKPKG-EV.md`）；未刪除或搬移任何既有檔案（診斷用暫存 pod `monitoring/portprobe` 已刪除）
> 背景：WORKPKG-EH 抽樣發現 Prometheus 29 targets 中 3 個 down（controller-manager 10257、scheduler 10259、etcd 2381，均在控制節點 172.31.8.178）

## 一、結論

**根因已確認：RKE2 控制面元件的 metrics 埠只綁 `127.0.0.1`，Prometheus 走節點 IP 抓取，因此 connection refused。可修，但必須改控制節點上的 RKE2 設定檔（節點層），kube-prometheus-stack 的 Helm values 完全不需要動——chart 預建的 Service／ServiceMonitor／端點解析全部正確。**

| 問題 | 答案 |
|---|---|
| 是 Helm values 問題嗎？ | **否**。Service（headless）、EndpointSlice、ServiceMonitor（含 Bearer 授權、https+insecureSkipVerify）都已正確建立，端點也解析到節點 IP `172.31.8.178` |
| 根因 | RKE2 的 kube-controller-manager／kube-scheduler 預設 `--bind-address=127.0.0.1`；etcd metrics 預設只聽 `127.0.0.1:2381`（`ss -tlnp` 實測三埠全部只有 `127.0.0.1:*` LISTEN） |
| 能否実修？ | **能**，在控制節點 `/etc/rancher/rke2/config.yaml` 加三個設定（見§三），RKE2 會自動重啟對應元件 |
| 現在能不能直接修？ | **不能**——本機（Hermes host）到控制節點 SSH 不通（port 22 timeout；該節點公有 IP 每次重建會變，且 SG  Likely 只開 6443/9345）。修復動作需要有節點 shell 存取的人執行 |
| 不修的 Impact | 低。apiserver、kubelet（12 targets）、node-exporter、kube-state-metrics 均 up，涵蓋绝大多数告警規則；受影響的只有 controller-manager／scheduler／etcd 专属 dashboard 面板會空白 |

## 二、證據

### 1. Prometheus API：3 個 down targets 的最終錯誤

经 `monitoring/portprobe` pod（curlimages/curl）呼叫 `kube-prometheus-stack-prometheus.monitoring.svc:9090/api/v1/targets`（避免 port-forward）：

```
active targets: 29
kube-controller-manager https://172.31.8.178:10257/metrics
  lastError: dial tcp 172.31.8.178:10257: connect: connection refused
kube-scheduler          https://172.31.8.178:10259/metrics
  lastError: dial tcp 172.31.8.178:10259: connect: connection refused
kube-etcd               http://172.31.8.178:2381/metrics
  lastError: dial tcp 172.31.8.178:2381: connect: connection refused
```

### 2. 節點層實測（hostNetwork pod `portprobe`，排定於 `ip-172-31-8-178`）

```
ss -tlnp:
  127.0.0.1:10257  LISTEN     ← 只有 loopback
  127.0.0.1:10259  LISTEN     ← 只有 loopback
  127.0.0.1:2381   LISTEN     ← 只有 loopback

curl https://127.0.0.1:10257/metrics → 403（TLS 通、需認證——元件活著，只差 bind 位址）
curl https://127.0.0.1:10259/metrics → 403
curl http://127.0.0.1:2381/metrics   → 200（etcd metrics 本機可抓）
curl https://172.31.8.178:10257/metrics → connection refused（與 Prometheus 錯誤一致）
```

### 3. Chart 側一切正確（證明不需要改 values）

- Service `kube-prometheus-stack-kube-controller-manager/-kube-scheduler/-kube-etcd`（kube-system，headless）存在，selector `component=kube-controller-manager` 等正確。
- Endpoints 已解析到 `172.31.8.178:10257/10259/2381`（ready: true）——RKE2 的 static pod mirror 使端點即節點 IP。
- ServiceMonitor（monitoring ns）已含完整抓取設定，以 controller-manager 為例：

```json
{"authorization":{"type":"Bearer","credentials":{"name":"kube-prometheus-stack-prometheus-token","key":"token"}},
 "port":"http-metrics","scheme":"https",
 "tlsConfig":{"ca":{"configMap":{"name":"kube-root-ca.crt","key":"ca.crt"}},"insecureSkipVerify":true}}
```

即：只要端點開始監聽節點 IP，Prometheus 會自帶 token 以 https 抓取，無需任何其他調整。

### 4. 修復路徑的存取限制

- `ssh -i ~/.ssh/labsuser.pem ubuntu@44.247.27.229`（kubectl 回報的 EXTERNAL-IP）→ **port 22 connection timeout**。
- `~/.ssh/config`／`known_hosts` 無任何 RKE2 節點條目；WORKPKG-EE／DK 顯示控制節點公有 IP 多次變動（16.147.49.51 → 44.251.163.29 → 44.247.27.229），實例重建後 IP 会再變。
- 結論：節點層修改無法由本 host 執行，需透過有節點存取權的環境（AWS console SSM／重建流程的 userdata 等）套用。

## 三、修復方案（給有節點存取者執行）

在控制節點 `/etc/rancher/rke2/config.yaml` 加入：

```yaml
kube-controller-manager-arg:
  - "bind-address=0.0.0.0"
kube-scheduler-arg:
  - "bind-address=0.0.0.0"
etcd-expose-metrics: true
```

套用方式：存檔後 RKE2 會偵測設定變更並自動重啟對應元件（controller-manager／scheduler 為 static pod，etcd 由 rke2-server 管理）；若未自動生效，`systemctl restart rke2-server`（单控制節點 lab 可接受，重啟期間 apiserver 短暂不可用）。

**安全注意事項**：
- `bind-address=0.0.0.0` 會使 10257/10259 对整個 VPC 開放；两埠仍需 Bearer token 認證（實測無 token 回 403），風險可控，但建議用 Security Group 限制來源。
- `etcd-expose-metrics: true` 的 2381 是**無認證 HTTP**——強烈建議以 SG／firewall 僅允許叢集內网段（或 Prometheus 所在路徑），勿對公网開放。
- 替代方案（不改節點）：部署 hostNetwork 的 socat/proxy pod 轉發 `節點IP:埠 → 127.0.0.1:埠`。**不建議**——多一個常駐元件、掩盖根因、且 etcd 無認證埠經 proxy 暴露的面更廣。

**驗證方式**（修復後）：

```bash
kubectl -n monitoring exec <任一pod> -- curl -s 'http://kube-prometheus-stack-prometheus.monitoring.svc:9090/api/v1/targets?state=active' \
  | jq '.data.activeTargets[] | select(.health!="up") | {job:.labels.job, err:.lastError}'
# 預期：無輸出（29/29 up）
```

## 四、未解決事項

1. **實際套用修復**：本 host 無控制節點 SSH 路徑（§二.4），上述§三設定未實際下發與驗證；需在有節點存取權限的環境執行。
2. **控制節點公有 IP 浮動**：每次 Lab 重建後 IP 變動，任何依賴固定 IP 的存取（含未来 SG 規則）需改用 private IP／SG 內部來源。
3. **etcd 2381 無認證暴露面**：若採§三修復，需同步補 SG 規則；本包未動任何 infra 設定。
4. 工作包背景引用的 `docs/WORKPKG-BL.md` 不存在（可能尚未建立或已被整併），本包以 WORKPKG-EH 的 observations 為基準，不影響結論。