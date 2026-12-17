# WORKPKG-EA — 叢集恢復後全 ns Pod 盤點與異常處理

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（15:20–15:35 CST）｜執行：工作包 EA
> KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 限制遵守：未刪除／搬移任何檔案；未刪除任何 namespace；僅刪除 2 個卡死 pod 物件（見處理清單）。

## 一、節點狀態（DQ 確認）

| 節點 | 角色 | 狀態 | 版本 |
|---|---|---|---|
| ip-172-31-8-178 | control-plane,etcd | Ready | v1.37.3+rke2r1 |
| ip-172-31-0-41 | worker | Ready | v1.37.3+rke2r1 |
| ip-172-31-30-184 | worker | Ready | v1.37.3+rke2r1 |
| ip-172-31-38-199 | worker | Ready | v1.37.3+rke2r1 |

**4/4 Ready**，與 DQ 結論一致。

## 二、Pod 狀態總表（盤點結果）

全域：**145 pods｜91 Running｜54 Completed｜0 異常**（非 Running/Completed 為 0）。
26 個 namespace，其中 10 個為空 ns（bs-restore-demo、bs-restore-src、cert-demo、default、efs-cb-test、gnp-bz-test、kube-node-lease、kube-public、nvidia-device-plugin、recovery-test，均 0 pods，屬正常）。

| Namespace | Pods | Running | Completed | 異常 | 備註 |
|---|---|---|---|---|---|
| argocd | 7 | 7 | 0 | 0 | |
| chart-pkg | 2 | 2 | 0 | 0 | |
| demo | 21 | 6 | 15 | 0 | Completed 為測試 job 殘留 |
| descheduler | 3 | 0 | 3 | 0 | CronJob 型，Completed 屬正常 |
| external-secrets | 3 | 3 | 0 | 0 | |
| hwyuan-portal | 12 | 2 | 10 | 0 | backend/frontend 各 1 Running；10 個 Completed 為舊 RS 殘留（見四-4） |
| img-compat | 13 | 5 | 8 | 0 | |
| kube-system | 50 | 38 | 12 | 0 | 含 rke2 系統组件；恢复後大量重啟（見四-3） |
| kyverno | 8 | 5 | 3 | 0 | |
| logging | 1 | 1 | 0 | 0 | loki-0 Running 2/2；loki-gateway svc 無 endpoints（見四-2） |
| monitoring | 9 | 9 | 0 | 0 | |
| opencost | 1 | 1 | 0 | 0 | |
| site-demo | 4 | 1 | 3 | 0 | |
| staging | 1 | 1 | 0 | 0 | |
| system-upgrade | 1 | 1 | 0 | 0 | |
| test-app | 2 | 2 | 0 | 0 | |
| traefik | 2 | 2 | 0 | 0 | |
| velero | 5 | 5 | 0 | 0 | |

## 三、異常處理清單（盤點時發現 3 個，全數處理完毕）

### 1. `default/ebs-csi-driver-test` — Pending（已處理 ✅）
- **現象**：Pending 137 分鐘，`FailedScheduling` x117+：`0/4 nodes are available: 4 Insufficient cpu, 4 Insufficient memory`。
- **根因**：EBS CSI chart 的 helm test hook pod，requests 2 CPU／8Gi；4 節點 allocatable 僅 2 CPU（worker）／1600m（control-plane），且已分配 52–98%，**永久排不進**。hook-delete-policy 本為 `hook-failed` 即刪，屬殘留。
- **處置**：`kubectl delete pod ebs-csi-driver-test -n default`（僅刪 pod 物件，非檔案）。
- **驗證**：删除後 default ns 0 pods，無殘留。

### 2. `kube-system/rke2-coredns-rke2-coredns-autoscaler-576df7b8d7-zz9zg` — Error/Failed（已處理 ✅）
- **現象**：phase=Failed、容器 exit 2、日誌無法取得；events 顯示 `NodeNotReady` → `Preempting`（為讓出 critical pod 配額被抢占）→ `DisruptionTarget=True`，發生於叢集恢复期間。
- **根因**：恢复時節點 NotReady 導致舊 pod 被抢占終止，但 pod 物件殘留 Failed 狀態；同 RS 新 pod `mf5fj` 已 Running 1/1，deployment 1/1 available，**服務未中斷**。
- **處置**：`kubectl delete pod rke2-coredns-rke2-coredns-autoscaler-576df7b8d7-zz9zg -n kube-system`（清除僵屍物件）。
- **驗證**：kube-system 僅剩 mf5fj Running 1/1。

### 3. `hwyuan-portal/frontend-666c7f8c7-2rqb9` — ImagePullBackOff（自行復原 ✅，持續观察）
- **現象**：ECR 拉取 403：`denied: assumed-role/voclabs/... is not authorized to perform: ecr:BatchGetImage ... explicit deny in identity-based policy: voc-cancel-cred`。
- **根因**：Learner Lab IAM 憑證策略（voc-cancel-cred）瞬時拒绝；非 imagePullSecret 問題（`ecr-pull` secret 存在且 15:26 刚被重建）。
- **現況**：同 RS 替代 pod `frontend-666c7f8c7-t8hbw` 已**成功拉取同一 digest**（sha256:3ce528...，17.6s）並 Running 1/1；frontend deployment 1/1，endpoints `10.42.1.6:3000` 健康。无需干预。
- **注意**：frontend rev 4 由 `kubectl-set` 於 07:22Z 更新（外部／平行工作所為）；若後續再出現 voc-cancel-cred 403，屬 Lab 憑證層問題，kubectl 无法修复，需等憑證恢复或重建 ecr-pull secret。

## 四、觀察項（記綠，无需動作）

1. **cert-demo**：deployment 0/0（刻意縮零）、svc endpoints 空 → 符合預期，記綠。
2. **loki-gateway svc 無 endpoints**：selector 要求 `component=gateway`，但 logging ns 僅有 `loki-0`（無 gateway 组件 pod）→ 既有 chart 配置不一致，Loki 本体 Running 2/2 不受影響；**建議后续单独处理**（超出 EA 範圍，不改 helm 配置）。
3. **kube-system 重啟集中在盘点前 ~8 分鐘**（5–9 次／pod，含 calico `connection refused` sandbox 錯誤）→ 與叢集恢复時間軸一致，現已全部 Running，屬恢复過程正常現象。
4. **54 個 Completed pods**：分佈於 demo(15)、hwyuan-portal(10，舊 RS backend-887c84957/frontend-66665967d6 殘留)、img-compat(8)、descheduler(3)、kyverno(3)、site-demo(3) 等 → 均為測試 job／舊 ReplicaSet 殘留，非異常；未清理（遵守不刪原則，如需清理請另立工作包）。
5. **kube-prometheus-stack-kube-proxy endpoints `<none>`**：headless service，正常。

## 五、最終驗證（15:33 CST）

```
kubectl get pods -A --no-headers | awk '$4!="Running" && $4!="Completed" && $4!="Succeeded"'
→ （空輸出：0 個異常 pod）
kubectl get nodes → 4/4 Ready
```

**結論：叢集恢复後全 ns pod 盤点完成，145 pods 全數 Running/Completed，3 個異常已處理（2 刪除卡死物件、1 確認自行復原），無遺留問題。**
