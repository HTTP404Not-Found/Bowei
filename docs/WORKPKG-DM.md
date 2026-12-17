# WORKPKG-DM — Velero values bucket 回填＋schedule 檢查＋volume backup 嘗試

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行：2026-12-16｜範圍：`hwyuan-gitops/platform/velero/`（values.yaml、manifests.yaml、schedule.yaml）＋本檔。
> 前情：WORKPKG-BS 實測發現 values.yaml 指向舊桶 `hwyuan-lab-artifacts-175827184138`（頂層有 etcd 目錄遭 Velero 拒收），cluster 實際以 `kubectl patch bsl default` 改用專用桶 `hwyuan-velero-175827184138`，BS 建議回填 gitops（BS §三 drift 表）。
> 未寫入任何金鑰；未刪除或搬移任何檔案；同一步驟失敗 3 次即停手。

## 一、結論

| 項目 | 狀態 | 證據 |
|---|---|---|
| values.yaml bucket 回填 | 🟢 完成 | `configuration.backupStorageLocation[0].bucket` → `hwyuan-velero-175827184138`，並更新註解說明改桶原因 |
| manifests.yaml 對齊 | 🟢 完成 | 第 3881 行 BSL `objectStorage.bucket` 同步改為新桶（此檔是 kustomization 實際 apply 的產物，只改 values 會造成 GitOps drift） |
| values ↔ manifests 一致性驗證 | 🟢 完成 | `helm template velero vmware-tanzu/velero --version 12.2.6 -f platform/velero/values.yaml --include-crds` 重新渲染，與 manifests.yaml 逐行 diff **無差異**（僅忽略註解／空行） |
| schedule.yaml 檢查 | 🟡 靜態通過、叢集 unverifiable | YAML parse 正常：`daily-backup`、cron `0 3 * * *`（UTC 每日 03:00）、ttl 168h、`snapshotVolumes: true`＋`defaultVolumesToFsBackup: true`、租戶 labelSelector `hwyuan.uk/backup: "true"`。BS 已回報此 Schedule apply 至 cluster 且 Enabled（BS §一）；本包無法重驗（見下） |
| 有 volume 的 backup（FSB）實測 | ⚪ 未能執行 | Lab 叢集 API 連不上＋voclabs 憑証已被撤銷（見 §三）；kubectl 探索失敗 3 次依規則停手 |

## 二、執行步驟與結果

1. **讀 WORKPKG-BS.md／values.yaml／schedule.yaml／kustomization.yaml**：確認 drift 內涵——BS 僅手工 patch 了 cluster 上的 BSL，gitops 檔案未改；kustomization resources 為 namespace.yaml＋manifests.yaml＋schedule.yaml（restore-example.yaml 註解未啟用）。
2. **改 values.yaml（第 22 行）**：bucket → `hwyuan-velero-175827184138`；註解改為記載改桶原因（原桶頂層 `etcd/` 目錄遭 Velero `invalid top-level directories` 拒收，BS §二.4），保留「無後綴名不存在」的歷史驗證資訊。
3. **改 manifests.yaml（第 3881 行）**：BSL CR 的 `bucket` 同步。理由：GitOps apply 的是 manifests.yaml，若只改 values.yaml，下次 reconcile 會把 cluster BSL 打回舊桶。
4. **一致性驗證**：以 helm 4.3.3 重新渲染（chart repo 可達），輸出與 manifests.yaml diff 為 0——證明回填後 values 就是 manifests 的精確來源，未来重渲染不會產生新 drift。
5. **schedule.yaml 檢查**：YAML 靜態解析通過、欄位與 values.yaml 註解宣示一致（`defaultSnapshotMoveData: true` ↔ `defaultVolumesToFsBackup: true`）。**叢集端驗證失敗**：
   - `kubectl get nodes`／`kubectl get bsl,schedule -n velero`：3 次嘗試（含 `--request-timeout=15s`）全部 timeout／連線失敗，API server `https://44.251.163.29:6443` 不可達。
   - AWS 端：`aws sts get-caller-identity` 仍成功（voclabs role），但 `s3:ListBucket`（hwyuan-velero-175827184138）與 `ec2:DescribeInstances` 均被 **explicit deny**（`arn:...:policy/voc-cancel-cred`）——voclabs 環境已下架／撤銷該 session 的資源權限。
   - 依「同一步驟失敗 3 次即停手」規則，停止叢集操作。
6. **有 volume 的 backup 測試**：因上項，無法建立带 PVC 的測試 ns 或觸發 FSB backup。BS §四.3 已標注此路徑未實測（FSB 不依賴 CSI snapshot，理論可行）；本包同樣無法補測。

## 三、未解決事項／已知限制

1. **Lab 資源已失效**：voclabs session 遭 `voc-cancel-cred` explicit deny（S3、EC2 等），且 Lab API server 不可達。後果：
   - cluster 上 `velero` server 若仍在跑，`cloud-credentials` secret 的臨時憑証亦已失效 → 每日排程備份會失敗、BSL 轉 Unavailable（BS §四.1 預警的情境已发生，只是原因從「逾期」變成「撤銷」）。
   - 任何 gitops 變更無法 apply／verify；bucket 回填只能以「渲染一致性＋BS 實測記錄」佐證，無法 `kubectl get bsl -o yaml` 直接比對。
2. **FSB（有 volume）路徑仍未實測**：待 Lab 環境恢復（新 session 或正式環境）後，建議：建带 PVC 的測試 ns → Backup CR `defaultVolumesToFsBackup: true` → 驗 phase=Completed 且 S3 产物含 volume tar。schedule.yaml 本身無需改動。
3. **WORKPKG-Y.md 第 48 行仍載舊桶名**：屬歷史決策記錄（渲染當時的驗證值），未修改；以本檔與 WORKPKG-BS §三為准（旧桶名已作废）。
4. **IRSA／credentials.useSecret**：BS §三另兩項 drift（SA IRSA placeholder、useSecret）不在本包範圍，維持原狀。

## 四、重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
# values ↔ manifests 一致性驗證（本包实际做過，diff 應為 0）
helm template velero vmware-tanzu/velero --version 12.2.6 -n velero \
  -f hwyuan-gitops/platform/velero/values.yaml --include-crds \
  | diff - <(grep -vE '^\s*(#|$)' hwyuan-gitops/platform/velero/manifests.yaml) # 简化比对：忽略注释/空行
# 環境恢復後：cluster 對齊驗證
kubectl -n velero get bsl default -o jsonpath='{.spec.objectStorage.bucket}'   # 應為 hwyuan-velero-175827184138
kubectl -n velero get schedule daily-backup -o yaml
```