# 映像相容性實測（IMG-COMPAT）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

- 日期：2026-12-15（UTC）／叢集時間基準
- 叢集：RKE2 4 節點（Kubernetes `v1.37.3+rke2r1`、containerd `2.3.7-k3s1`、Ubuntu 24.04.5 LTS）
- Namespace：`img-compat`（自建；測試 YAML：`img-compat.yaml`、`img-compat-probe.yaml`）
- 工具：`kubectl`（KUBECONFIG=`lab/kubeconfig.yaml`）、kubelet proxy stats/events API

## 結果總表

| Image | Pod 狀態 | 備註 |
|---|---|---|
| `redis:7-alpine` | **曾 1/1 Running**（`redis-5c74c84f7-7mkpv` @ ip-172-31-30-184） | 拉取成功 3.231s、16,432,706 bytes；無 PVC；後被 DiskPressure 驅逐 |
| `postgres:16-alpine` | **曾 1/1 Running**（`postgres-75c685567f-ptxjz` @ ip-172-31-38-199） | 拉取成功 11.392s、119,010,005 bytes；無 PVC（emptyDir 层级 PGDATA）；後被驅逐 |
| `busybox:1.36` | **曾 1/1 Running**（`busybox-sleep-7cfc6f74f8-lmqtl` @ ip-172-31-38-199，Running 6m22s） | 拉取成功 9.636s、2,217,006 bytes；無 PVC |
| `memcached:1.6-alpine` | **曾 1/1 Running**（`memcached-7dcddc95c4-rngrg` @ ip-172-31-38-199，Running 6m20s） | 拉取成功 6.284s、6,019,953 bytes；無 PVC |
| `mongo:7` | **失敗：拉取不成功** | `failed to extract layer ... write /var/lib/rancher/rke2/agent/containerd/.../snapshots/396/fs/usr/lib/mongosh_crypt_v1.so: no space left on device`——映像解壓需額外磁盘，節點根碟（約 7.2GB）已瀕滿；非映像本身不相容 |

結論：**4/5 鏡像可正常拉取並進入 Running**，映像與 RKE2（containerd + overlayfs）相容；唯一失敗的 `mongo:7` 是節點磁盘容量問題（no space left on device），不是映像相容性問題。jenkins 依指示跳過（太大）。

## 環境限制（重要背景）

1. **節點根碟僅約 7.2GB**（`capacityBytes 7203201024`），且四節點長期 DiskPressure（kubelet `evictionHard: nodefs/imagefs.available 5%`）。實測期間磁盘可用量在 130MB–1.7GB 間劇烈波動（其他平行 workload 同時寫入），導致所有新 pod 被 `The node had condition: [DiskPressure].` 驅逐、 Deployment 反复重建，`img-compat` 內累積 800+ 個 Evicted pod 殘骸。
2. mongo:7 解壓約需 >1GB 額外空間，在 DiskPressure 節點上反複失敗，故無法取得 Running 證據。
3. **後期叢集被 Kyverno webhook 故障封鎖**（見未解決事項），無法再修改 deployment 或清理殘骸。

## 實測過程摘要

- `kubectl apply -f img-compat.yaml`：5 個 Deployment（redis/postgres/mongo/memcached/busybox-sleep，各 replicas=1，含 requests/limits，無 PVC）。
- Pod 事件證明映像拉取與容器啟動成功（上表 pull 時間/size 取自 `kubectl get events -n img-compat`）。
- 4 個 pod 曾同時 1/1 Running（`kubectl get pods -n img-compat -o wide` 實際輸出，2026-12-15 ~21:52 UTC）：

```
busybox-sleep-7cfc6f74f8-lmqtl   1/1     Running   0          6m22s   10.42.4.41   ip-172-31-38-199
memcached-7dcddc95c4-rngrg       1/1     Running   0          6m20s   10.42.4.48   ip-172-31-38-199
postgres-75c685567f-ptxjz        1/1     Running   0          6m20s   10.42.4.46   ip-172-31-38-199
redis-5c74c84f7-7mkpv            1/1     Running   0          54s     10.42.3.55   ip-172-31-30-184
```

- 其後因 DiskPressure 全部被驅逐；重新 scale up 時新 pod 亦立即 Evicted（磁碟可用量已跌破 threshold）。
- 尝试用 hostPath probe pod 檢查節點磁盘佔用亦被驅逐（toleration 只解決排程，kubelet 仍因 DiskPressure 拒收/驅逐）。
- SSH 到節點不可達（22 port timeout），只能靠 kubelet proxy API（`/proxy/stats/summary`、`/proxy/configz`、events）觀測。

## 最終 `kubectl get pods -n img-compat` 輸出（2026-12-15 ~22:30 UTC，最后一次查詢）

```
（692 個 pod：653 Evicted、38 ContainerStatusUnknown、1 Completed；0 Running）
redis-848c9f8b44-hf26b           0/1   Completed   0   16m   10.42.3.84   ip-172-31-30-184
busybox-sleep-7fc4cb78b7-24w8x   0/1   Evicted     0   ...   <none>
...（同類 Evicted 殘骸，完整清單因 Kyverno webhook 故障無法清理，見下）
```

Deployments 最終狀態：`redis/postgres/mongo/memcached/busybox-sleep` 全部 `0/1`（DESIRED=0，已缩減；scale-up patch 被 Kyverno webhook 擋住，見未解決事項 1）。

## 未解決事項

1. **Kyverno 故障封鎖叢集寫入**（非本子任務造成、超出 scope）：`kyverno` namespace 所有 controller pod 处于 Completed/ContainerStatusUnknown/Pending，其 `mutate.kyverno.svc-fail` / `validate.kyverno.svc-fail` webhook 为 fail 模式且無 endpoints，導致**整個叢集所有 create/patch/delete 操作回傳 InternalError**。因此無法：清理 653 個 Evicted pod 殘骸、刪除 namespace（scale-down 在 webhook 故障前已完成）。需負責 Kyverno 的 agent／使用者修復後再清理（`kubectl delete ns img-compat` 即可移除全部殘骸）。
2. `img-compat` 內 5 個 Deployment 已缩至 replicas=0（不再产生新 pod）；653+ 個 Evicted pod 殘骸與 namespace 本身因 webhook 故障無法刪除，修復後 `kubectl delete ns img-compat` 一次清除。
3. mongo:7 若要 Running 證據，需節點根碟扩容（≥ 額外 2GB 空闲）或 DiskPressure 解除後重試。
4. 節點磁盘實際佔用內容無法確認（SSH 不可達）；stats/summary 可見的 pod ephemeral 最大僅 ~135MB（rke2-canal），其余 3–4GB 去向不明。

## 產出檔案

- `/home/ubuntu/hwyuan/lab/IMG-COMPAT.md`（本檔）
- `/home/ubuntu/hwyuan/lab/img-compat.yaml`（5 Deployment 定義，含 disk-pressure toleration 與 hostname nodeSelector 修訂）
- `/home/ubuntu/hwyuan/lab/img-compat-probe.yaml`（磁盘探測 pod，作轉，可留可刪）
