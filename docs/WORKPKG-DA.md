# WORKPKG-DA：1.55 副本分散 — demo ns pods 重排至多 worker

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（Asia/Taipei）
範圍：僅 demo namespace 的 pods；未刪除或搬移任何檔案；同一步驟失敗未超過 3 次。
KUBECONFIG：/home/ubuntu/hwyuan/lab/kubeconfig.yaml

## 結論摘要

| 項目 | 結果 |
|---|---|
| 現況記錄（重排前） | nginx 3＋whoami 2＋loadgen 1 **全部集中於 ip-172-31-0-41**（worker-3），與 WORKPKG-BA 1.55 觀察一致 |
| 重排方式 | `kubectl rollout restart deployment/nginx deployment/whoami -n demo`（未手動 delete pod） |
| 重排後分佈 | nginx 3 pods 分佈 **3 個 worker**（0-41／30-184／38-199 各 1）；whoami 2 pods 分佈 **2 個 worker** |
| 驗收：pods 分佈 ≥ 2 個 worker | ✅ 達成（nginx 覆蓋全部 3 個 worker） |
| NodePort 30080／30081 | ✅ 於 3 個 worker 節點內測均回 HTTP 200 |

---

## 1. 重排前現狀（kubectl get pods -n demo -o wide）

- Running pods（6 個）全部在 `ip-172-31-0-41`（worker-3）：
  - `nginx-585c5579f6-cdfd5 / -csgzq / -zlprh`（3/3 Running）
  - `whoami-846c4d7b86-5jjp2 / -bxz8k`（2/2 Running）
  - `whoami-loadgen-c6c97fbbd-skczk`（1/1 Running）
- 另有約 15 個 8 小時前的 `nginx-585c5579f6-*` **Completed** pods（分佈在 3 個 worker 上），疑與先前 chaos 測試有關；未刪除（遵守「不刪除檔案／資源」限制，僅記錄）。
- 節點 taint 檢查：4 個節點皆無 taint，排布集中非排他限制所致，屬 scheduler 預設行為。

## 2. 重排（rollout restart）

```
kubectl rollout restart deployment/nginx deployment/whoami -n demo
kubectl rollout status deployment/nginx deployment/whoami -n demo --timeout=120s
```

- 兩個 deployment 均 `successfully rolled out`，無失败、無重試。
- `whoami-loadgen` 為單副本负载產生器，非本次分散目標，未重啟（避免中斷既有負載測試）。

## 3. 重排後分佈（驗收證據）

| Pod | Node |
|---|---|
| nginx-6cb9694578-s6t6b | ip-172-31-0-41（worker-3） |
| nginx-6cb9694578-h8gwk | ip-172-31-30-184（worker-1） |
| nginx-6cb9694578-tkv4h | ip-172-31-38-199（worker-2） |
| whoami-59898bc6c8-zx2td | ip-172-31-0-41（worker-3） |
| whoami-59898bc6c8-l8q96 | ip-172-31-38-199（worker-2） |
| whoami-loadgen-...-skczk | ip-172-31-0-41（未重啟，原樣） |

- nginx：3 個 worker 各 1 副本 → 完全分散。
- whoami：2 副本落在 2 個不同 worker → 符合「至少 2 個 worker」驗收。
- 【不確定】worker 編號（worker-1/2/3）與節點 IP 的對應依 BA 回報推定（worker-3 = ip-172-31-0-41），本包未獨立查證節點命名。

## 4. NodePort 驗證（30080 nginx／30081 whoami）

外部節點 IP 自本機不可達（安全組限制），改於叢集內以 `whoami-loadgen`（busybox）pod `wget` 各 worker 節點 IP 測試：

| 節點 | :30080 | :30081 |
|---|---|---|
| 172.31.0.41 | 200（Welcome to nginx!） | 200 OK |
| 172.31.30.184 | 200 | 200 OK |
| 172.31.38.199 | 200 | 200 OK |

- 6/6 全部 HTTP 200。NodePort 经 kube-proxy 可路由至任一 worker 上的副本，重排未破壞服務。

## 未解決事項／建議

- demo ns 內殘留的 Completed nginx pods 未清理（遵守限制）；如需清理可另行下達。
- 1.55 完整 DoD 其他項（HPA 扩缩、第 4 台 worker 自動加入與缩回、重新平衡、停控制節點驗證）不在本包範圍。
- 若要求 whoami 也覆蓋 3 個 worker，需扩副本（replicas 3）或再次 restart 重排，本包未做（超出「重排現有副本」範圍）。