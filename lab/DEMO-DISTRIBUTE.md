# DEMO-DISTRIBUTE：demo ns 副本分散重排紀錄（1.55）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（Asia/Taipei）
目的：BA 回報 demo ns 副本集中在 worker-3（ip-172-31-0-41），本文件記錄重排流程與結果。

## 重排前

全部 6 個 Running pods（nginx×3、whoami×2、loadgen×1）都在 ip-172-31-0-41。
4 個節點無 taint；集中屬 scheduler 預設排布，非限制所致。

## 下達指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl rollout restart deployment/nginx deployment/whoami -n demo
kubectl rollout status deployment/nginx deployment/whoami -n demo --timeout=120s
```

## 重排後分佈

| Deployment | 副本 | 分佈 |
|---|---|---|
| nginx | 3 | ip-172-31-0-41、ip-172-31-30-184、ip-172-31-38-199（3 個 worker 各 1） |
| whoami | 2 | ip-172-31-0-41、ip-172-31-38-199（2 個 worker） |
| whoami-loadgen | 1 | ip-172-31-0-41（未重啟） |

✅ 驗收（分佈 ≥ 2 個 worker）達成；nginx 已覆蓋全部 3 個 worker。

## NodePort 驗證

於叢集內（whoami-loadgen pod 以 wget 測各 worker 內網 IP）：

- http://172.31.0.41:30080 → 200
- http://172.31.30.184:30080 → 200
- http://172.31.38.199:30080 → 200
- http://172.31.0.41:30081 → 200
- http://172.31.30.184:30081 → 200
- http://172.31.38.199:30081 → 200

6/6 全 200，服務未中斷。

## 備註

- 未刪除任何檔案或 pod；僅 rollout restart（ReplicaSet 自然換代）。
- demo ns 內約 15 個先前 chaos 測試留下的 Completed nginx pods 未清理，僅記錄。