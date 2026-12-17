# WORKPKG-GZ — Velero FSB（帶 volume）備份→還原端到端實測

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行：2026-12-16｜範圍：Lab 叢集（KUBECONFIG=`hwyuan/lab/kubeconfig.yaml`）、自建測試 ns `gz-fsb-test`、本檔。
> 前情：WORKPKG-DM §三.2 標注「FSB 路徑仍未實測，待環境恢復」；WORKPKG-FY 已完成 cred refresh（BSL `default` 現為 Available，bucket `hwyuan-velero-175827184138`）。
> 未寫入任何金鑰；未刪除或搬移任何 repo 檔案；測試資源（ns/PVC/Pod/backup/restore）已全數清除。

## 一、結論

| 項目 | 狀態 | 證據 |
|---|---|---|
| FSB backup 實測 | 🟢 完成 | `gz-fsb-backup` phase=**Completed**（16:10:10→16:10:20，10 秒），17/17 items，0 errors |
| FSB 走 node-agent 確認 | 🟢 完成 | `Pod Volume Backups - kopia: Completed 1`、`CSI Snapshots: <none>`、`Velero-Native Snapshots: <none>`；node-agent 日誌見 `Accepting PVB`＋`Hosting pod is created`（exposer pod 於 node `ip-172-31-6-23`）；server 日誌 `Backing up all volumes using pod volume backup: true` |
| 刪 ns → restore 實測 | 🟢 完成 | `gz-fsb-restore` phase=**Completed**（16:12:08→16:12:21），8/8 items；`kopia Restores: Completed 1` |
| 還原資料驗証 | 🟢 完成 | 新 PVC（`pvc-70dd5918-...`，gp3 2Gi Bound）；`marker.txt` 內容 `GZ-FSB-MARKER-20261216`、`data.txt` 三行；**md5 與備份前完全一致**（data.txt `aa1c6193f0c094f49225e96fb777a85d`、marker.txt `4c7711aa6d7dd51e06339a60812a5718`）；Pod `gz-writer` Running 1/1 |
| 測試資源清理 | 🟢 完成 | ns `gz-fsb-test` 已刪（NotFound）；`velero backup delete gz-fsb-backup --confirm` 已送（restore 隨 backup 刪除一併移除） |

**DM §三.2 的未解事項（FSB 未實測）至此結案：FSB 路徑在 EBS CSI（gp3）上實測可行，資料零遺失。**

## 二、執行步驟與結果

1. **前置確認**：`velero backup-location get` → `default` Available（FY 的 cred refresh 生效）；node-agent DaemonSet 4/4 Running；StorageClass 有 `gp3`（ebs.csi.aws.com）與 `efs-cb-sc`。選 gp3（RWO，貼近一般情境）。
2. **建測試 ns**：`gz-fsb-test`（label `hwyuan.uk/backup: "true"`，順帶驗證 schedule 的 labelSelector 可涵蓋）＋ PVC `gz-data-pvc`（gp3, 2Gi, RWO）＋ Pod `gz-writer`（busybox, sleep 3600, mount `/data`）。PVC 经 WaitForFirstConsumer 於 Pod 排程後 Bound。
3. **寫入測試資料**：`/data/marker.txt`（標記字串）＋ `/data/data.txt`（3 行），記錄 md5 作為驗收基準。
4. **觸發 FSB backup**：
   ```bash
   velero backup create gz-fsb-backup \
     --include-namespaces gz-fsb-test \
     --default-volumes-to-fs-backup --wait
   ```
   → Completed（10 秒）。`backup describe` 關鍵欄位：`File System Backup (Default): true`、`Snapshot Move Data: true`、`Velero-Native Snapshot PVs: auto`、`Pod Volume Backups - kopia: Completed 1`、CSI/Native snapshots 均 `<none included>`——證明 volume 走 FSB 而非 CSI snapshot。
5. **node-agent 路徑確認**（DM 要求第 2 點）：
   - velero server log：`Backing up all volumes using pod volume backup: true`。
   - `node-agent-2zfhd`（gz-writer 所在節點 ip-172-31-6-23）：`Accepting PVB`→`Client pod is running`→取 host path（kubelet CSI mount 路径）→`Hosting pod is created`→`PVB is exposed`。
   - 其余 3 個 node-agent：`PVB is prepared and should be processed by ip-172-31-6-23`（分工正常）。
   - PVB 物件名：`velero/gz-fsb-backup-288r5`；data mover 為 **kopia**（Velero 1.18 默认）。
6. **刪 ns**：`kubectl delete ns gz-fsb-test --wait=true` → 確認 NotFound。
7. **還原**：`velero restore create gz-fsb-restore --from-backup gz-fsb-backup --wait` → Completed（13 秒，8/8 items，kopia Restores Completed 1）。還原時 Velero 自動注入 `restore-wait` init container（exec 輸出可见），等 volume 還原完成才啟動主容器。
8. **驗証**：新 PVC Bound（新 PV `pvc-70dd5918-...`，證明是「還原資料到新卷」而非原卷复活）；Pod Running；`cat`＋`md5sum` 與步骤 3 基準**逐字節一致**。
9. **清理**：刪 ns、`velero backup delete gz-fsb-backup --confirm`（restore 隨之移除）；`velero get backups/restores` 確認 gz 資源已不在列表；ns NotFound。bucket 內 gz-fsb 資料由 Velero GC 移除。
10. **還原 warnings（非錯誤，記錄）**：`ephemeralreports.reports.kyverno.io` CRD 已存在（版本不同）、`kube-root-ca.crt` ConfigMap 已存在——均為 cluster 自動產生資源的同名衝突，屬预期行為，不影響验收（items 8/8 restored、0 errors）。

## 三、未解決事項／已知限制

1. **FSB 效能未量化**：本次僅 2Gi、少量文字資料；大 volume（数十 Gi）的 FSB 耗時、quiesce（pause pod）對 working load 的影響、`--item-operation` timeout 設定，未測。schedule.yaml 的每日備份對 working stateful workload 會短暂 pause，上線前建議另行評估。
2. **efs-cb-sc 未測**：僅測 gp3（EBS）。EFS（RWX）FSB 理论可行但未实測。
3. **跨 ns mapping restore 未測**：本次為同名還原；`--restore-volumes` 改名／換 SC 情境不在本包範圍。
4. **Schedule 排程備份未重驗**：`daily-backup`（03:00 UTC）仍指向同一 bucket＋labelSelector；本包以手動 backup 证明 FSB 可行，但排程实际觸發需等下一个 03:00 UTC 或由 FY 類工作包驗。

## 四、重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
# 1. 建 ns+PVC+Pod、写资料（manifest 見本檔附錄或重建）
# 2. FSB backup
velero backup create gz-fsb-backup --include-namespaces gz-fsb-test \
  --default-volumes-to-fs-backup --wait
velero backup describe gz-fsb-backup   # 看 "Pod Volume Backups - kopia: Completed"
# 3. 删 ns、还原、验 md5
kubectl delete ns gz-fsb-test
velero restore create gz-fsb-restore --from-backup gz-fsb-backup --wait
kubectl -n gz-fsb-test exec gz-writer -- md5sum /data/data.txt /data/marker.txt
# 4. 清理
kubectl delete ns gz-fsb-test; velero backup delete gz-fsb-backup --confirm
```

## 附錄：測試 manifest（gz-fsb-test.yaml）

```yaml
apiVersion: v1
kind: Namespace
metadata:
  name: gz-fsb-test
  labels:
    hwyuan.uk/backup: "true"
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: gz-data-pvc
  namespace: gz-fsb-test
spec:
  accessModes: [ReadWriteOnce]
  storageClassName: gp3
  resources:
    requests:
      storage: 2Gi
---
apiVersion: v1
kind: Pod
metadata:
  name: gz-writer
  namespace: gz-fsb-test
spec:
  containers:
    - name: writer
      image: busybox:1.36
      command: ["sh", "-c", "sleep 3600"]
      volumeMounts:
        - name: data
          mountPath: /data
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: gz-data-pvc
  restartPolicy: Never
```
