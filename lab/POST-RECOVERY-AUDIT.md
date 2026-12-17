# POST-RECOVERY-AUDIT — 叢集恢復後稽核

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 起始：2026-12-16｜KUBECONFIG：`lab/kubeconfig.yaml`
> 本檔為恢復後稽核彙整；各工作包 contribution 以章節附加。

## EA — 全 ns Pod 盤點（2026-12-16 15:20–15:35 CST）

詳細報告：`docs/WORKPKG-EA.md`。摘要：

### 節點
4/4 Ready（ip-172-31-8-178 control-plane/etcd ＋ 3 worker），v1.37.3+rke2r1，與 DQ 確認一致。

### Pod 總覽
- **145 pods：91 Running／54 Completed／0 異常**（無 ImagePullBackOff、CrashLoopBackOff、Pending 殘留）。
- 26 ns，10 個空 ns 屬正常；所有 deployment 可用。

### 異常與處置（3 項，全數結案）
| # | 物件 | 狀態 | 根因 | 處置 | 結果 |
|---|---|---|---|---|---|
| 1 | default/ebs-csi-driver-test | Pending 137m | helm test hook 要 2CPU/8Gi，節點容量永久不足 | 刪除 pod 物件 | ✅ 清除 |
| 2 | kube-system/...coredns-autoscaler-zz9zg | Failed/Error | 恢复時 NodeNotReady 被抢占，物件殘留 | 刪除僵屍 pod | ✅ 新 pod Running 1/1 |
| 3 | hwyuan-portal/frontend-666c7f8c7-2rqb9 | ImagePullBackOff | ECR 403 `voc-cancel-cred`（Lab IAM 憑證瞬時拒绝） | 無需干预 | ✅ 替代 pod 成功拉取，svc endpoints 健康 |

### 待辦（移交）
- **loki-gateway svc 無 endpoints**：selector 要求 `component=gateway` 但集群無該組件 pod（Loki 本体 loki-0 正常）。建議另立工作包修正 chart 值或移除多余 svc；EA 未改動。
- hwyuan-portal 舊 RS 殘留 10 個 Completed pods（backend-887c84957、frontend-66665967d6）：如需清理請另行評估（EA 遵守不刪原則）。
- 若 ECR 再出現 `voc-cancel-cred` 403：屬 Learner Lab IAM 層，kubectl 无法修复；可試重建 `ecr-pull` secret 或等憑證恢复。

### 最終驗證
```
kubectl get pods -A --no-headers | awk '$4!="Running" && $4!="Completed" && $4!="Succeeded"'  → 空
kubectl get nodes  → 4/4 Ready
```
