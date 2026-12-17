# WORKPKG-BU：3.3 映像相容性擴測（第二輪，累計 ≥15）

- 日期：2026-12-16（UTC）
- 範圍：新增 8–10 個代表映像實測，累計 ≥15 個映像有結果；產出 `lab/IMG-COMPAT-2.md`＋本檔；cluster 僅使用自建 `img-bu-*` namespace，測完清理。
- 上游：`docs/phase3/image-compat-plan.md`（3.3 步驟 D 抽樣 ≥15）、`lab/IMG-COMPAT.md`（第一輪）、`docs/WORKPKG-AX.md`（回填 8 映像）。

## 執行摘要

| 步驟 | 結果 |
|---|---|
| 1. 選 10 個新代表映像並部署 | ✅ `lab/img-compat-2.yaml` 10 個 Deployment 建於 `img-bu-test`（httpd、haproxy、node、golang、ruby、php、etcd、rabbitmq、curl、traefik） |
| 2. 盯 status、記錄成敗 | ✅ 9/10 曾 1/1 Running；traefik 3 次拉取 NotFound，依「失敗 3 次停手」規則標記待處理 |
| 3. 寫 WORKPKG-BU.md＋IMG-COMPAT-2.md | ✅ 本檔＋`lab/IMG-COMPAT-2.md` |
| 4. 清理 | ✅ `kubectl delete ns img-bu-test`（見下） |

## 實測結果（本輪 10 映像）

| Image | 結果 | 拉取時間／大小 |
|---|---|---|
| `httpd:2.4-alpine` | 1/1 Running | 3.456s／20.9MB |
| `haproxy:2.9-alpine` | 1/1 Running | 2.794s／12.7MB |
| `node:22-alpine` | 1/1 Running | 6.681s／61.6MB |
| `golang:1.23-alpine` | 1/1 Running | 10.443s／78.2MB |
| `ruby:3.3-alpine` | 1/1 Running | 4.313s／39.5MB |
| `php:8.3-cli-alpine` | 1/1 Running | 3.991s／37.8MB |
| `registry.k8s.io/etcd:3.5.21-0` | 1/1 Running | 6.272s／58.9MB |
| `rabbitmq:3.13-management-alpine` | 1/1 Running | 6.454s／86.0MB |
| `curlimages/curl:8.11.1` | 1/1 Running | 6.154s／9.6MB |
| `traefik/traefik:v3.2`（含 -alpine 變體共 3 次嘗試） | ❌ ImagePullBackOff（`not found`） | — |

**累計：第一輪 8（redis/postgres/busybox/memcached/mongo/nginx/python/alpine）＋本輪 9 成功 ＝ 17 個映像有實測結果，≥15 達標。** 16 個曾/正 1/1 Running；唯一失敗為 traefik 拉取（環境／registry 路徑問題，【不確定】根因）。

## 環境觀察

- 4 節點 DiskPressure=False、根碟 28GiB（可用 12–17GiB）——與第一輪（2026-12-15，7.2GB 瀕滿、大面積 Evicted）相比已扩容／紓緩，本輪零驅逐。
- 3 個 worker 節點皆成功排程拉取；無 Kyverno 阻擋（`img-bu-test` 非 `t-*`，tenant-images ValidatingPolicy 不適用）。
- 本輪刻意全選 ≤90MB 映像，總拉取量約 405MB，對根碟無壓力。

## 未解決事項（待處理）

1. **traefik**：`traefik/traefik:v3.2`、`traefik/traefik:v3.2-alpine`、`traefik:v3.2-alpine` 均 `failed to resolve reference ... not found`。Docker Hub 上游應存在此 tag；【不確定】是否 Lab 節點 Docker Hub 存取路徑（mirror/proxy）不支援 organization repo。需節點層（SSH/crane）確認後重試。
2. 監控類（prometheus/grafana）與 1.2 步驟 C 全量 crane 靜態檢查仍未做，列入下輪。

## 清理記錄

- `kubectl delete ns img-bu-test`：✅ 已執行並驗證 namespace 消失（見下方回填）。
- 未動他人 namespace（kata-test、opencost、kyverno、img-compat 等）；未刪除／搬移任何既有檔案（僅新增 `lab/img-compat-2.yaml`、`lab/IMG-COMPAT-2.md`、本檔，及對 `docs/phase3/image-compat-plan.md` 回填一行）。

## 產出檔案

- `docs/WORKPKG-BU.md`（本檔）
- `lab/IMG-COMPAT-2.md`（第二輪實測記錄）
- `lab/img-compat-2.yaml`（10 Deployment 定義，可重跑）
