# WORKPKG-FA — Completed pods 清除＋節點 disk 現況盤點

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（15:36–15:38 CST）｜執行：工作包 FA（承接 WORKPKG-EA 四-4 觀察項）
> KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 限制遵守：未刪除／搬移任何**檔案**；僅刪除 pod 物件（與 EA 做法一致）；無步驟失敗重試。

## 一、Completed pods 清除結果

**54 → 0**（全數清除，驗收達成）。

### 1. 清除前分佈（54 個，與 EA 盤點一致）

| Namespace | Completed | 性質 |
|---|---|---|
| demo | 15 | 測試 job 殘留 |
| kube-system | 12 | 恢复後系統组件重啟殘留 |
| hwyuan-portal | 10 | 舊 ReplicaSet（backend-887c84957／frontend-66665967d6）殘留 |
| img-compat | 8 | 相容性測試 job 殘留 |
| site-demo | 3 | 測試 job 殘留 |
| kyverno | 3 | webhook 測試殘留 |
| descheduler | 3 | CronJob 型（下次排程會自然重建，無影響） |

### 2. 執行方式

```
kubectl delete pods -A --field-selector=status.phase=Succeeded --wait=false
→ 54 個全數 deleted，exit 0
```

僅使用 `status.phase=Succeeded` field selector，**只刪 Completed**；Running／Error／CrashLoopBackOff pod 一概未動。

### 3. 清除後驗證（15:38 CST）

```
kubectl get pods -A --field-selector=status.phase=Succeeded → 0
kubectl get pods -A → 93 pods：92 Running ＋ 1 CrashLoopBackOff（見三-1，非本次清除對象）
kubectl get nodes → 4/4 Ready
```

## 二、節點 disk 現況（kubelet stats/summary，15:37 CST）

| 節點 | 角色 | rootfs 已用 | rootfs 剩餘 | 使用率 | imageFs 已用 | inodes 已用/總量 |
|---|---|---|---|---|---|---|
| ip-172-31-8-178 | control-plane,etcd | 14.2 GB | **15.9 GB** | 47% | 6.0 GB | 134,568 / 3,801,088 |
| ip-172-31-0-41 | worker | 16.0 GB | **14.0 GB** | 53% | 7.9 GB | 186,638 / 3,801,088 |
| ip-172-31-30-184 | worker | 19.0 GB | **11.1 GB** | 63% | 10.1 GB | 216,168 / 3,801,088 |
| ip-172-31-38-199 | worker | 21.3 GB | **8.8 GB** | **71%** ⚠️ | 11.0 GB | 198,324 / 3,801,088 |

- 四節點 rootfs 容量均 30.1 GB（imageFs 與 rootfs 同一分割，imageFs 已用計入 rootfs 已用，未重複計算）。
- **ip-172-31-38-199 剩 8.8 GB（71%）**，為四節點中最滿；尚無緊急（kubelet eviction 默认 hard threshold 通常 10%，剩 ~3 GB 纔觸發），但建議後續觀察或清理未用 image。
- inodes 使用率全部 <6%，無 inode 耗盡風險。

## 三、觀察項（超出 FA 範圍，僅記錄）

1. **`logging/loki-gateway-85b69d946-zpchv` — CrashLoopBackOff（新出現）**：deployment `loki-gateway`（52 分鐘前建立，晚於 EA 盤點時 logging ns 僅 loki-0 的記錄，應為平行工作所部署）啟動失敗：nginx `[emerg] host not found in resolver "kube-dns.kube-system.svc.cluster.local."`（nginx.conf:33），exit 1，已重啟 4 次。屬 DNS resolver 配置／启动時序問題，**非 FA 清除對象**（非 Completed），未處理；建議另立工作包。
2. descheduler 的 Completed pods 為 CronJob 正常殘留，刪除後下次排程會重建，無副作用。

## 四、結論

**54 個 Completed pods 全數清除（0 殘留），四節點 disk 剩餘 8.8–15.9 GB 均可用，唯 ip-172-31-38-199 達 71% 建議持續觀察；另記錄 1 個新出現之 loki-gateway CrashLoopBackOff 供後續工作包處理。**