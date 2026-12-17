# WORKPKG-GI — BL-070/008：SSM 修改 RKE2 控制面 metrics bind＋etcd-expose-metrics，Prometheus 3 個 down targets 轉 up

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（UTC 08:00–08:08，CST 16:00–16:08）
> 控制節點：`i-089739bd5c907ece9`（hwyuan-control，172.31.8.178，us-west-2c）
> KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`｜AWS_PROFILE：`hwyuan`
> 範圍：SSM 改 `/etc/rancher/rke2/config.yaml`、重啟 `rke2-server`、SG 暴露面確認、本檔（新檔）
> 限制遵守：未刪除或搬移任何檔案（僅新增備份檔與本檔）；未寫入任何金鑰／token；SSM 指令皆一次成功（零重試）

## 一、結論

**已修復並驗證完成。** 透過 SSM 在控制節點 `/etc/rancher/rke2/config.yaml` 備份後追加 `kube-controller-manager-arg: bind-address=0.0.0.0`、`kube-scheduler-arg: bind-address=0.0.0.0`、`etcd-expose-metrics: true`，執行 `systemctl restart rke2-server` 後：

- 10257、10259 改聽 `*`（0.0.0.0），2381 改聽 `172.31.8.178:2381`（節點私網 IP，非 0.0.0.0）；
- Prometheus active targets 由 **30 up / 3 down** 轉為 **33/33 全部 up**（kube-controller-manager、kube-scheduler、kube-etcd 三個皆 up、lastError 空白）；
- 安全前提已滿足：SG `sg-0a0ded879f15b2787` 本來就沒有對 `0.0.0.0/0` 開放 2381／10257／10259，僅有「同 SG 自我允許」規則（VPC 內 5 台節點全在此 SG），故 2381 僅節點自家可達；外部實測三埠皆 blocked/timeout。**SG 無需修改、本次也未修改**。
- 叢集健康：5 節點全 Ready、控制面 static pods（etcd／apiserver／controller-manager／scheduler）Running、`journalctl -u rke2-server -p err` 無錯誤。

## 二、證據

### 2.1 改造前現況（SSM `76aa4fbd-bd55-4210-b370-cbdde70b894e`，Status=Success）

```
ss -tlnp:
  127.0.0.1:10257  LISTEN  kube-controller
  127.0.0.1:10259  LISTEN  kube-scheduler
  127.0.0.1:2381   LISTEN  etcd
  172.31.8.178:2380 / 127.0.0.1:2380  etcd（peer，已存在）
  *:6443 kube-apiserver / *:9345 rke2

/etc/rancher/rke2/config.yaml（293 bytes，無三個新 key）
/etc/rancher/rke2/config.yaml.bak-cf-20261216-065507（舊備份，86 bytes，保留未動）
systemctl is-active rke2-server → active；NRestarts=0
ufw → inactive；iptables INPUT 無封鎖 10257/10259/2381 的自訂規則
```

修前 Prometheus targets（port-forward 後查 `/api/v1/targets?state=active`）：

```
health 統計：up=30, down=3（共 33）
kube-controller-manager  down  https://172.31.8.178:10257/metrics  connection refused
kube-scheduler           down  https://172.31.8.178:10259/metrics  connection refused
kube-etcd                down  http://172.31.8.178:2381/metrics    connection refused
```

### 2.2 備份與修改（SSM `835e3cef-f4e0-424f-a2d7-7db87900c78d`，Status=Success）

- 備份：`cp -a /etc/rancher/rke2/config.yaml /etc/rancher/rke2/config.yaml.bak-gi-20261216-080328`（293 bytes；修改前後 sha256 備份與原檔一致：`0d51f1f2…1677`）
- 追加內容（無既有同名 key，guard 檢查通過）：

```diff
--- config.yaml.bak-gi-20261216-080328
+++ config.yaml
@@ -7,3 +7,9 @@
   - "kube-reserved=cpu=200m,memory=500Mi"
   - "eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi"
   - "pod-max-pids=4096"
+
+kube-controller-manager-arg:
+  - "bind-address=0.0.0.0"
+kube-scheduler-arg:
+  - "bind-address=0.0.0.0"
+etcd-expose-metrics: true
```

- 節點端 `yaml.safe_load` 驗證通過：三個 key 值正確（`cm-arg`／`sched-arg`＝`['bind-address=0.0.0.0']`、`etcd-expose-metrics`＝True）；原 `token`／`tls-san`／`kubelet-arg` 等均保留（本檔不轉錄 token）。

### 2.3 重啟（SSM `cfe61dfd-1747-4148-a703-6912a6d9972b`，Status=Success）

```
systemctl restart rke2-server → exit 0
ActiveEnterTimestamp: Wed 2026-12-16 08:04:28 UTC（重啟前 07:21:38 UTC）
systemctl is-active rke2-server → active；NRestarts=0
```

### 2.4 改造後埠狀態與認證探測（SSM `4caa4e06-b602-4a1b-a1ab-8dc768d851a9`，Status=Success）

```
ss -tlnp:
  *:10257              kube-controller
  *:10259              kube-scheduler
  172.31.8.178:2381    etcd（另有 127.0.0.1:2381；注意綁私網 IP 而非 0.0.0.0）

無 token 探測（節點私網 IP）：
  https://172.31.8.178:10257/metrics → HTTP 403（仍須 Bearer token）
  https://172.31.8.178:10259/metrics → HTTP 403（仍須 Bearer token）
  http://172.31.8.178:2381/metrics   → HTTP 200（etcd metrics，無認證）
    sample: etcd_server_has_leader 1 / etcd_server_leader_changes_seen_total 1

journalctl -u rke2-server --since '-10min' -p err → No entries
```

### 2.5 叢集與 Prometheus 驗證

```
kubectl get nodes → 5/5 Ready（control-plane,etcd: ip-172-31-8-178）
kubectl -n kube-system get pods → etcd／kube-apiserver／kube-controller-manager／kube-scheduler 全 Running
Endpoints 不變：controller-manager 172.31.8.178:10257、scheduler :10259、etcd :2381
```

Prometheus `/api/v1/targets?state=active`（port-forward 19090→9090）：

```
health 統計：up=33, down=0（修前 up=30/down=3）
kube-controller-manager  up  https://172.31.8.178:10257/metrics  lastScrape 2026-12-16T08:06:44Z  lastError ""
kube-scheduler           up  https://172.31.8.178:10259/metrics  lastScrape 2026-12-16T08:06:44Z  lastError ""
kube-etcd                up  http://172.31.8.178:2381/metrics    lastScrape 2026-12-16T08:06:49Z  lastError ""
```

### 2.6 SG 暴露面（未修改，確認已符合安全要求）

`aws ec2 describe-security-groups --group-ids sg-0a0ded879f15b2787`：

- 無任何 `0.0.0.0/0` 規則涵蓋 2381／10257／10259；
- 僅有 `IpProtocol=-1` + `UserIdGroupPairs=[sg-0a0ded879f15b2787]`（同 SG 自我允許）；VPC `vpc-054b65e2735f9464e` 內 5 台 running 節點（control + 4 worker）全屬此 SG → 2381 僅節點自家可達；
- 外部探測（由 Hermes host 對公網 16.147.49.51）：`10257 blocked/timeout`、`10259 blocked/timeout`、`2381 blocked/timeout`、`6443 OPEN`（僅 6443 依 CIDR 白名單可通）。

## 三、未解決事項

1. **10257/10259 綁 0.0.0.0**：無 token 回 403（仍須 Bearer 認證），且 SG 僅允許同 SG 節點；目前風險可控。若未來新增非叢集主機進同 SG，需留意此兩埠與 2381 可達。
2. **2381 無認證**：現靠「SG 同組自我規則 ＋ etcd 只綁節點私網 IP」雙重限制；若日後 VPC／SG 設計變更（例如新增對 2381 的開放或移出 SG），須重新檢視此暴露面。
3. **備份檔留存**：節點上保留 `/etc/rancher/rke2/config.yaml.bak-gi-20261216-080328`（與更早的 `.bak-cf-20261216-065507`）；依限制未刪除。回滾方式：還原 `.bak-gi-…` 後 `systemctl restart rke2-server`。
4. **BACKLOG 狀態更新**：本包僅動節點設定與本檔，未改 `docs/BACKLOG.md`／其他文件；建議主流程將 BL-070／BL-073 對應項目標記完成（Prometheus 33/33 up）。
5. 無其他阻塞。
