# WORKPKG-PI1：舊 Pod 清理盤點（唯讀）

- **時間**：2026-12-18（Asia/Taipei）
- **叢集**：RKE2 v1.37.3，6 節點（全部 Ready），共 166 個 pod
- **原則**：本包只做盤點，**未刪除任何資源**。所有指令僅為「建議」，需另一工作包執行。
- **背景事件**：幾乎所有 Running pod 都在 ~137–138 分钟前重啟過（含 kube-system 全套），且新節點 `ip-172-31-10-44` 只有 4h11m——这是一次叢集級事件（升級/重啟）的痕跡，**不是 pod 垃圾**，重啟計數本身不构成清理理由。

---

## 一、可清理的垃圾（ Failed／Succeeded／殭屍／卡死）

| # | namespace | pod | phase | AGE | owner | 為什麼是垃圾 | 建議 |
|---|-----------|-----|-------|-----|-------|--------------|------|
| 1 | t-test | `jobrun-cd4a3746f5354583b81c841af956949e-ndkfz` | Failed (ContainerStatusUnknown) | 6h57m | Job `jobrun-cd4a...`（**Job 已不存在**） | 孤兒殭屍 pod：owner Job 已被刪，pod 懸空 | 直接刪 pod |
| 2 | t-test | `jobrun-e3e9bfcbf1e7417090154394edb881aa-w772h` | Failed (ContainerStatusUnknown) | 4h25m | Job `jobrun-e3e9...`（存在，FailureTarget） | 失敗的測試 job 殘留 | 刪 Job（pod 隨之刪除） |
| 3 | t-kb-test | `kb-legal` | Succeeded | 35h | 無（裸 pod） | 已完成的舊測試 pod，無 owner，ns 內無任何 workload | 刪 pod |
| 4 | t-kb-test | `kb-legal2` | Succeeded | 35h | 無（裸 pod） | 同上 | 刪 pod |
| 5 | velero | `velero-cred-refresh-29957400-7slsj`、`...-m85sl` | Error | 26h | Job `velero-cred-refresh-29957400`（Failed，3 次失敗） | 舊的失敗 cred-refresh job；CronJob 現已正常（近 3 次均 Completed），此為歷史失敗殘留 | 刪 Job `velero-cred-refresh-29957400` |
| 6 | velero | `gz-fsb-test-default-kopia-maintain-job-1797530627052-6gbfh`、`-1797534353636-zprw5`、`-1797538253551-72tc5` | Completed | 158m／96m／31m | 無 owner（裸 Job，各 succeeded=1） | 一次性 kopia maintenance job 已完成；無 TTL 機制，會一直留著 | 刪 3 個 Job（pod 隨之刪除）；若 maintenance 會再產生则只刪前兩個較舊的 |
| 7 | t-c8818350d02170d02680 | `c8818350d02170d02680--nginx-6f8876d754-sxgtn` | **Terminating（卡死）** | 166m | ReplicaSet（deployment replicas=0） | deletionTimestamp 已存在數小時，卡在 `foregroundDeletion` finalizer；deployment 已縮到 0，屬殘留 | 強制刪除（见下方指令） |
| 8 | hwyuan-portal | `ecr-refresh-cb1-manual-xfw6v` | Completed | 6h59m | Job `ecr-refresh-cb1-manual`（CronJob 名下的人工 job） | 手動觸發的一次性 refresh，已完成 | 可刪 Job（低優先，無害） |

### 建議刪除指令（僅建議，未執行）

```bash
KC="--kubeconfig /home/ubuntu/hwyuan/lab/kubeconfig.yaml"

# 1. 孤兒殭屍 pod（owner Job 已不存在）
kubectl $KC -n t-test delete pod jobrun-cd4a3746f5354583b81c841af956949e-ndkfz

# 2. 失敗的 jobrun job（連 pod 一併清）
kubectl $KC -n t-test delete job jobrun-e3e9bfcbf1e7417090154394edb881aa

# 3. t-kb-test 孤兒 Succeeded pod
kubectl $KC -n t-kb-test delete pod kb-legal kb-legal2

# 4. velero 失敗的舊 cred-refresh job
kubectl $KC -n velero delete job velero-cred-refresh-29957400

# 5. velero 已完成的一次性 kopia maintenance job（3 個）
kubectl $KC -n velero delete job \
  gz-fsb-test-default-kopia-maintain-job-1797530627052 \
  gz-fsb-test-default-kopia-maintain-job-1797534353636 \
  gz-fsb-test-default-kopia-maintain-job-1797538253551

# 6. 卡死在 Terminating 的 nginx pod（finalizer 卡住，需強制）
kubectl $KC -n t-c8818350d02170d02680 delete pod \
  c8818350d02170d02680--nginx-6f8876d754-sxgtn --force --grace-period=0

# 7.（可選）hwyuan-portal 手動 ecr-refresh job
kubectl $KC -n hwyuan-portal delete job ecr-refresh-cb1-manual
```

---

## 二、Pending／ImagePullBackOff —— **不是垃圾，刪 pod 無效**

這些 pod 背後的 **deployment 都還存在**，直接刪 pod 會被 ReplicaSet 立即重建。根因是**叢集 CPU 不足＋節點亲和性**（`0/6 nodes available: 2 Insufficient cpu, 3 node(s) didn't match node affinity, 1 untolerated taint`）或映像拉取失敗。正確處置是**縮減 deployment（scale 0）或補容量**，屬另一個工作包的決策。

| namespace | pod | 狀態 | AGE | 根因 | 備註 |
|-----------|-----|------|-----|------|------|
| t-test | `rz-pvc-check-7cd96949f9-jp6x6` | Pending | 132m | CPU 不足＋affinity | deployment `rz-pvc-check` 存在（22h） |
| t-test | `test--pb1-nginx-78f6bcf974-zm4hp` | Pending | 新建 | 同上 | deployment 存在（刚建立 14s，可能是進行中的測試） |
| t-test | `test--pc1-webcache-cache-94fb6b59d-zdwvc` | Pending | 7m48s | 同上 | deployment 存在 |
| t-test | `test--pc1-webcache-web-6df5988f9d-q5s4g` | Pending | 7m53s | 同上 | deployment 存在 |
| t-test | `test--cf1-n8n-e2e-9bd49547-xmbrt` | ImagePullBackOff | 134m | n8n 映像拉不到 | deployment 存在；測試已结束的話應刪 **deployment** 而非 pod |
| t-ua9--wave | `db-7bf6b48b7d-sjbmp`、`web-6b97fc6959-dk9f6` | Pending | 118m | CPU 不足＋affinity | deployments 存在（23h）；`seeder` job 已 Complete（其 pod 已被清，無需動作） |
| t-ua9--argowave | `web-f7f4f8ff6-fpkb8` | Init:ImagePullBackOff | 118m | init 容器映像拉不到 | deployment 存在；`db` 已 scale 0 |
| t-c8818350d02170d02680 | `...--app-7d54d76bdc-x89qp`、`...--nextcloud-5b895f79f8-s7tkq`、`...--ubuntu2-d7d89f7bc-f5jrs` | Pending | 41–63s／41m | CPU 不足＋affinity | deployments 存在（租戶 ns，42–48m）；**可能是作用中的租戶部署，動前務必確認** |

> 註：`t-ua9--wave` 的 `seeder` job 狀態 Complete、`t-ua9--argowave` 的 `db` replicas=0 —— 皆屬正常歷史痕迹，無殘留 pod。

---

## 三、CronJob 正常产物 —— **不要動**

| namespace | pod 例 | 機制 | 結論 |
|-----------|--------|------|------|
| descheduler | `descheduler-299589xx-*`（Completed，4m/2m/27s） | CronJob `*/2 * * * *`，successfulJobsHistoryLimit=3，無 ttlSecondsAfterFinished | 正常，history limit 自動回收，**不要動** |
| site-demo | `hwyuan-status-check-29958995/29959000-*`（Completed） | CronJob `*/5 * * * *`，history limit 預設 3 | 正常，**不要動** |
| velero | `velero-cred-refresh-299587xx/84x/89x*`（Completed） | CronJob `0 */2 * * *`，history limit=3 | 正常，**不要動**（只有 29957400 那批 Error 是垃圾，見表一） |
| hwyuan-portal | `ecr-secret-refresh-29958840-5pc9w`（Completed） | CronJob `0 */6 * * *` | 正常，**不要動**；另有两个 Failed 舊 job（29957400、retention-purge-29957970）**已無殘留 pod**，只需刪 job 物件（可併入表一第 4 項同批處理） |

---

## 四、系統必需 —— **絕對不能動**

- **kube-system 全套**：apiserver／etcd／controller-manager／scheduler、rke2-canal、coredns、rke2-traefik、ebs/efs-csi-node、cloud-controller-manager、kata-deploy、node-attestor。
- **平台服務**：monitoring（Prometheus/Grafana/Alertmanager/node-exporter）、logging（loki/promtail）、kyverno、traefik、external-secrets、external-dns、system-upgrade-controller、build-system/buildkitd、velero node-agent（6 個）。
- **Running 的測試/租戶 workload**（無 owner 但作用中，重啟計數高不代表垃圾）：
  - `hn-peer/hn-peer-client、hn-peer-server`（Running，35h）
  - `t-hf-test/hf-legal、hf-legal2`（Running，31 restarts——反复重啟但仍在跑，屬探针型測試）
  - `mk-exec-probe/mk-probe`（Running，**167 restarts**——高频重啟但 Running；是 exec 探针实验，删前需與實驗擁有者確認）
  - `demo` ns 全部（nginx/postgres/redis/whoami/loadgen，deployment 齐全且健康）
  - `site-demo/hwyuan-site`、`img-compat` 全部、`t-ua9--wave` 的 deployment 本體
- 上述任何「刪 pod」動作都會中斷作用中的測試或平台功能。

---

## 五、汇总

- **確定可刪（表一）**：8 組，共約 11 個 pod（含 2 個 velero Error、3 個 kopia Completed、2 個 t-kb-test、1 個殭屍、1 個失敗 jobrun、1 個卡 Terminating、1 個手動 ecr-refresh）。
- **不可靠刪 pod 解決（表二）**：12 個 Pending/ImagePullBackOff —— 根因是 CPU 排不下／映像拉不到，deployment 都還活著；應走「scale 0 或補容量」決策。
- **CronJob 正常产物（表三）**：descheduler、site-demo status-check、velero cred-refresh 最新批次 —— 不要動。
- **系統必需（表四）**：kube-system／monitoring／logging 等全部平台元件與作用中測試 workload —— 絕對不能動。
- 另注意：`t-test` 有多個 0/0 replicas 的孤兒 deployment（`test--by1-porttest`、`test--cc1-*`、`test--rz-pvc-check`），無 pod 产生，屬 deployment 層清理議題，不在本 pod 清理範圍。
