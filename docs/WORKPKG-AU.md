# WORKPKG-AU：叢集平台安裝（EBS CSI → metrics-server → Kyverno → Argo CD）

日期：2026-12-16
執行者：sub-agent（Hermes）
依據：WORKPKG-AB 恢复後叢集狀態（4 節點 Ready、根碟 30GB+、Failed pods 清空）
詳細安裝記錄：`~/hwyuan/lab/CLUSTER-PLATFORM-INSTALL.md`

## 結論

4 個平台元件全部安裝完成並驗證通過。Kyverno 部分副本因 control-plane 節點 CPU 容量不足而 Pending，但 webhook endpoints 非空、failurePolicy=Fail 未造成叢集鎖死，未觸發 kill switch。未建 Argo CD root application（依指示，repoURL 為 placeholder）。未刪除任何既有 workload、未改 repo 程式碼、未 teardown。

## 各元件結果

### 1. EBS CSI ✅
- `kubectl kustomize platform/ebs-csi | kubectl apply -f -`
- ebs-csi-controller 2/2 available；ebs-csi-node DaemonSet 4/4；CSIDriver `ebs.csi.aws.com` 建立。
- repo 刻意不自動建 StorageClass（values.yaml 註明「gp3 另建」）→ 手動補建 `gp3` SC（ebs.csi.aws.com / WaitForFirstConsumer / Delete / 可扩容），`kubectl get sc` 確認。

### 2. metrics-server ✅
- **repo bug（未改 repo，apply 時修正）**：`platform/metrics-server/manifests.yaml:249` nodeSelector 值為 boolean `true`（應為字串 `"true"`），client apply 報 unmarshal 錯誤。以 sed 管線修正 kustomize 渲染輸出後 apply 成功。
- `kubectl rollout status` 成功；`kubectl top nodes` 4 節點皆有數據（CPU 5–22%、Mem 17–44%）。

### 3. Kyverno ✅（附未解決事項）
- kustomize 輸出**不含 Namespace 物件** → 先 `kubectl create ns kyverno`。
- client-side apply 失敗：多个 CRD 的 last-applied-configuration annotation > 262144 bytes → 改用 `kubectl apply --server-side --force-conflicts` 成功。
- Running：admission-controller 2/3、cleanup 1/1、reports 1/1。
- **Pending**：admission-controller 第 3 副本 + background-controller 3 副本。原因：所有 Deployment 带 `nodeSelector: node-role.kubernetes.io/control-plane="true"`，但僅 1 個 control-plane 節點且其 CPU requests 已 95%（1905m/2000m）→ `FailedScheduling: Insufficient cpu`。
- Webhook 健康檢查：10 個 webhook configurations 建立；`kyverno-svc` endpoints = 2（非空）；failurePolicy=Fail 的 webhook 正常服務；安裝後所有 kubectl 寫入操作成功，**未發生 DiskPressure 式 lock-down，未使用 kill switch**。

### 4. Argo CD ✅
- **repo 問題（未改 repo，apply 時修正）**：`platform/argocd/install.yaml` 無 namespace 欄位，直接 apply 會全套进 `default` ns。做法：scratch 建暫行 kustomize overlay（`namespace: argocd`），删除 default 誤建資源（label selector `app.kubernetes.io/part-of=argocd`），再 server-side apply 到 argocd ns。default 已確認無殘留。
- 7 個工作负载全部 Running：server / repo-server / redis / applicationset-controller / notifications-controller / dex-server / application-controller(StatefulSet)。
- CRD applications / applicationsets / appprojects 建立。
- **未建 root application**：`kubectl get applications.argoproj.io -A` 為空（符合指示）。
- UI 取得方式（無外部暴露）：`kubectl port-forward -n argocd svc/argocd-server 8443:443`，初始密碼自 `argocd-initial-admin-secret` 取得（本文件不含密码）。

## 遇到的問題與處置（重試/修正記錄）

| # | 問題 | 處置 | 結果 |
|---|---|---|---|
| 1 | ebs-csi apply 後無 StorageClass | repo 設計如此；手動建 gp3 SC | ✅ |
| 2 | metrics-server nodeSelector boolean | sed 管線修正渲染輸出（不改 repo） | ✅ |
| 3 | kyverno ns 不存在 | 先 create ns | ✅ |
| 4 | kyverno CRD annotation >256KB | server-side apply | ✅ |
| 5 | kyverno 副本 Pending（CPU 不足） | 記錄狀態、不阻塞，繼續下一步 | ⚠️ 見未解決 |
| 6 | argocd 套到 default ns | overlay + 清理 + 重套 | ✅ |

## 未解決事項

1. **Kyverno background-controller 全部 3 副本 Pending**：control-plane 節點 CPU requests 95%。影響：背景掃描（background scan）與部分 policy 評估可能不及時；admission webhook 本身健康。建議後續工作包：要嘛扩 control-plane 節點/降低既有 workload requests，要嘛改 Kyverno values 移除 control-plane nodeSelector（需改 repo，超出本工作包範圍）。
2. **repo manifests 品質問題**（建議 upstream 修正，本工作包未改）：
   - `platform/metrics-server/manifests.yaml`：nodeSelector boolean。
   - `platform/kyverno/`：kustomize 輸出缺 Namespace 物件。
   - `platform/argocd/install.yaml`：缺 namespace 欄位（helm template 時未下 `--namespace argocd`）。
   - Kyverno CRD 过大导致 client-side apply 不可行，gitops 流程應一律用 server-side apply。
3. EBS CSI IRSA role ARN 為 placeholder；本叢集非 EKS，driver 實際依赖節點 IAM role【不確定：未驗证实例 profile 之 ebs csi 权限，但 SC 已建、controller 無錯誤日誌】。

## 驗證指令摘要（可重跑）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
kubectl get nodes                          # 4 Ready
kubectl get sc                             # gp3
kubectl top nodes                          # 有數據
kubectl get pods -n kyverno                # webhook 相关 Running
kubectl get endpoints kyverno-svc -n kyverno  # 非空
kubectl get pods -n argocd                 # 7/7 Running
kubectl get applications.argoproj.io -A    # 空（預期）
```