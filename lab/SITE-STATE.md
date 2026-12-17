# SITE-STATE — hwyuan-site 靜態網站部署狀態

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

更新時間：2026-12-16 06:05 (Asia/Taipei)

## 結果摘要

- ✅ 已部署到 RKE2 叢集：namespace `site-demo`、ConfigMap `hwyuan-site`（25 檔，含 2 個 binary woff2 走 `binaryData`）、Deployment `hwyuan-site`（nginx:1.27-alpine）、Service `hwyuan-site`（NodePort 30082）。
- ✅ 外部 curl 驗証通過：4 個節點 public IP 的 `http://<ip>:30082/` 與 `/architecture.html` 全部回 200；`/assets/...`（css、svg、woff2 字型）與 `/robots.txt` 均 200；不存在的路徑回 404。
- ⚠️ replicas 降為 **1**（原 plan 2）：4 個節點DiskPressure 抖動，pod 一度被連續 evict（產生上千個 Evicted pod 殘留，已全部清掉）；單副本在 DiskPressure=False 的窗口成功排程並稳定 Running。

## Manifest（/home/ubuntu/hwyuan/lab/site/）

| 檔案 | 內容 |
|---|---|
| `namespace.yaml` | Namespace `site-demo` |
| `configmap.yaml` | `hwyuan-site`：23 個文字檔 + 2 個 `binaryData`（fonts woff2）。ConfigMap key 不可含 `/`，故 key 用 `assets__diagrams__xxx.svg` 扁平化，由 Deployment 的 volume `items` 映射回巢狀路徑（`assets/diagrams/xxx.svg`）。全部檔案 base64 後約 754KB，單一 ConfigMap 即低於 1MB 上限，**未拆分**。 |
| `deployment.yaml` | nginx:1.27-alpine，replicas=1，mount ConfigMap 到 `/usr/share/nginx/html`（readOnly），含 `node.kubernetes.io/disk-pressure` NoSchedule toleration（節點 tainted 需要）。 |
| `service.yaml` | NodePort，`port 80 → targetPort 80 → nodePort 30082`，selector `app=hwyuan-site`。 |

套用方式：因 ConfigMap 太大（758KB）會超過 `kubectl apply` 的 last-applied-configuration annotation 256KB 上限，全部改用 `kubectl apply --server-side`。

## AWS SG 變更

- `aws ec2 authorize-security-group-ingress --group-id sg-0a0ded879f15b2787 --protocol tcp --port 30082 --cidr 0.0.0.0/0`（profile hwyuan / us-west-2）
- 規則 ID：`sgr-0060604d81963d1b5`，回傳 `"Return": true`。

## 外部驗証輸出（實際）

```
$ for ip in 44.247.27.229 184.35.35.55 44.243.34.0 34.221.146.47; do curl -sS -o /dev/null -m 15 -w "GET / -> %{http_code}\n" http://$ip:30082/; done
GET / -> 200
GET / -> 200
GET / -> 200
GET / -> 200

$ curl -sS -o /dev/null -w "..." http://44.247.27.229:30082<path>   # 44.247.27.229
/architecture.html              -> 200 (23014 bytes, text/html)
/assets/site.css                -> 200 (13806 bytes, text/css)
/assets/favicon.svg             -> 200 (8094 bytes, image/svg+xml)
/assets/diagrams/aws-overview.svg -> 200 (67632 bytes, image/svg+xml)
/assets/fonts/martian-mono-400.woff2 -> 200 (10352 bytes, font/woff2)
/robots.txt                     -> 200 (23 bytes, text/plain)
/nonexistent                    -> 404 (153 bytes, text/html)
```

內容抽查：`/` 回 `<title>hwyuan Cloud｜把 Docker 映像變成網址</title>`；`/architecture.html` 回 `<title>平台架構圖｜hwyuan Cloud</title>`。

## 站內資源狀態

- Pod：`hwyuan-site-75c54ccf85-vkpmz` 1/1 Running（node ip-172-31-30-184 / 10.42.3.63）。
- Service：NodePort 80:30082/TCP，ClusterIP 10.43.185.130。
- site-demo 內失敗/Evicted pod 已清零；其他 namespace 的 Evicted 殘留依指示未動。

## 已知問題／注意事项

1. **節點 DiskPressure**：4 節點 ephemeral-storage 僅 ~7.2GB，目前 used ~6.0–6.4GB（available 1.1–1.2GB ≈ 16%，在 eviction 閾值附近抖動）。DiskPressure=True 時 kubelet 會 reject/evict pod；本 deployment 靠 toleration + 單副本撐過。若叢集Disk問題惡化，此 pod 可能被 evict 且無法排程。
2. **replicas=1**：DiskPressure 穩定解除後可改回 2（`kubectl -n site-demo scale deploy hwyuan-site --replicas=2`，記得同步改 `deployment.yaml`）。
3. 節點 taint `node.kubernetes.io/disk-pressure:NoSchedule` 仍在（屬 cluster 層狀態，未更動）。
