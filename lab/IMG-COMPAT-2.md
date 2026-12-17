# 映像相容性擴測第二輪（IMG-COMPAT-2／WORKPKG-BU）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

- 日期：2026-12-16（UTC）／叢集時間基準
- 叢集：RKE2 4 節點（Kubernetes `v1.37.3+rke2r1`、containerd `2.3.7-k3s1`、Ubuntu 24.04.5 LTS）；4 節點 DiskPressure=False、根碟 28GiB、可用 12–17GiB（與 2026-12-15 第一輪的 7.2GB 瀕滿環境不同）
- Namespace：`img-bu-test`（自建；測試 YAML：`img-compat-2.yaml`；測完已刪除）
- 工具：`kubectl`（KUBECONFIG=`lab/kubeconfig.yaml`）、kubelet events API
- 目的：3.3 抽樣（步驟 D）補足至累計 ≥15 個映像。第一輪（`IMG-COMPAT.md` + `WORKPKG-AX.md` 回填）已有 8 個：`redis:7-alpine`、`postgres:16-alpine`、`busybox:1.36`、`memcached:1.6-alpine`、`mongo:7`、`nginx:1.27-alpine`、`python:3.12-alpine`、`alpine:3.20`。

## 本輪結果總表（10 個新映像）

| Image | Pod 狀態 | 拉取時間／大小（events） | 節點 |
|---|---|---|---|
| `httpd:2.4-alpine` | **1/1 Running**（6m37s+） | 3.456s、20,924,138 bytes | ip-172-31-38-199 |
| `haproxy:2.9-alpine` | **1/1 Running**（6m36s+） | 2.794s、12,696,997 bytes | ip-172-31-38-199 |
| `node:22-alpine` | **1/1 Running**（6m36s+） | 6.681s、61,557,500 bytes | ip-172-31-38-199 |
| `golang:1.23-alpine` | **1/1 Running**（6m35s+） | 10.443s、78,165,804 bytes | ip-172-31-30-184 |
| `ruby:3.3-alpine` | **1/1 Running**（6m34s+） | 4.313s、39,487,797 bytes | ip-172-31-0-41 |
| `php:8.3-cli-alpine` | **1/1 Running**（6m34s+） | 3.991s、37,818,449 bytes | ip-172-31-0-41 |
| `registry.k8s.io/etcd:3.5.21-0` | **1/1 Running**（6m33s+） | 6.272s、58,938,593 bytes | ip-172-31-30-184 |
| `rabbitmq:3.13-management-alpine` | **1/1 Running**（6m33s+） | 6.454s、86,010,939 bytes | ip-172-31-38-199 |
| `curlimages/curl:8.11.1` | **1/1 Running**（6m32s+） | 6.154s、9,560,620 bytes | ip-172-31-30-184 |
| `traefik/traefik:v3.2`（原試 `traefik:v3.2-alpine`、`traefik/traefik:v3.2-alpine`） | **失敗：ImagePullBackOff** | `failed to resolve reference ... not found`（×3 次嘗試，停手標記待處理） | — |

- 結論：**9/10 新映像成功拉取並 1/1 Running**；連同第一輪 8 個，**累計 17 個不同映像有實測結果（≥15 達標）**，其中 16 個曾/正 1/1 Running。
- 三個 worker 節點（0-41、30-184、38-199）皆成功排程並拉取，無 DiskPressure 驅逐、無 Kyverno 阻擋（`img-bu-test` 非 `t-*` 前綴，tenant-images ValidatingPolicy 不適用）。

## 類別覆蓋（對應 image-compat-plan 1.2 分桶）

| 類別 | 本輪映像 |
|---|---|
| Web server | httpd:2.4-alpine、haproxy:2.9-alpine（traefik 待處理） |
| 語言執行時 | node:22-alpine、golang:1.23-alpine、ruby:3.3-alpine、php:8.3-cli-alpine |
| 資料庫／中介軟體 | rabbitmq:3.13-management-alpine、registry.k8s.io/etcd:3.5.21-0 |
| 工具型 | curlimages/curl:8.11.1 |

## 方法備註

- 全部 Deployment replicas=1、無 PVC、含 requests/limits（25–100m CPU、32–192Mi mem）。
- 不會常駐的映像（golang/ruby/php/curl/haproxy/node）以 `sleep 3600` 或 keeps-alive command 覆蓋，驗證目的為「拉取→解壓→容器啟動→Running」鏈路，非應用功能測試。
- etcd 使用 `registry.k8s.io/etcd:3.5.21-0`（quay.io/coreos/etcd 已棄用）。

## 未解決事項

1. **traefik 映像待處理**：`traefik/traefik:v3.2-alpine`、`traefik/traefik:v3.2`、`traefik:v3.2-alpine`（library 路徑）三次拉取均回 `not found`。Docker Hub 上 `traefik/traefik:v3.2` 應存在，【不確定】原因：疑似 Lab 節點的 Docker Hub 存取路徑（mirror/proxy）不支援 organization repo 或特定 tag 解析。需節點層確認（SSH 或 crane 於節點上執行）後重試；不影響 ≥15 達標。
2. 監控類映像（prometheus/grafana）本輪未測，列入下輪（grafana:11-alpine 約 100MB、prometheus/prometheus 約 100MB，皆可行）。
3. 1.2 步驟 C（crane 全量 100 manifest 靜態檢查）與步驟 A/B 清單建立仍未做（本輪無 crane 環境）。

## 清理

- `kubectl delete ns img-bu-test` 於記錄完成後執行（見 WORKPKG-BU.md）。

## 產出檔案

- `/home/ubuntu/hwyuan/lab/IMG-COMPAT-2.md`（本檔）
- `/home/ubuntu/hwyuan/lab/img-compat-2.yaml`（10 Deployment 定義；traefik 影像已於測試中改為 `traefik/traefik:v3.2`）
- `/home/ubuntu/hwyuan/docs/WORKPKG-BU.md`（工作包報告）
