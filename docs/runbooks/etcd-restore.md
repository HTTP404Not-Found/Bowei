# Runbook：etcd 還原（etcd-restore）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 版本：v1.4（2026-12-16，工作包 MH 回填——每小時自動快照首觸發 18:00:06 CST 已實測上傳成功、新桶 `hwyuan-etcd-snapshot` 現況註記；前版 v1.3 工作包 JJ 驗證修正——etcd-s3 已由 WORKPKG-IO 落地、快照現況、NLB 未在 Lab，v1.2 工作包 CC 修正 WORKPKG-BQ 發現之 4 處文件錯誤，v1.1 工作包 AG 補完）
> 摘要：etcd 資料卷遺失／損毀／AZ 故障時，以 S3 快照（每小時、保留 24 份）＋每日 EBS 快照執行 `--cluster-reset-restore-path` 還原的完整流程，含 server token 前置、還原點選擇、驗證、回滾與失敗處理。
> 適用：任務 3.11（etcd 還原）｜依據：architecture.md 資料流 H（備份與災難復原）、架構圖 8、tasks.md 0.24、3.9
> 標記約定：【未在 Lab 實測】＝該步驟未在 Lab 叢集驗證過，合理推測以【推定】標示；【待確認】＝需營運者或設計文件定案。
> **Lab 可實測性：完整 cluster-reset 還原目前不可實測**（破壞性操作，需可丟棄環境＋營運者確認；Lab 已啟用 `etcd-s3` 快照管線（WORKPKG-IO 2026-12-16 17:00 CST 經 SSM 落地並重啟 rke2-server 驗證；WORKPKG-JJ 複驗：config.yaml 含 6 個欄位——`etcd-s3: true`、bucket `hwyuan-lab-artifacts-175827184138`、region `us-west-2`、folder `etcd/ip-172-31-8-178`、retention 24、`etcd-snapshot-schedule-cron: "0 * * * *"`；S3 前綴驗證時僅 1 檔——該檔為 WORKPKG-BA 手動上傳（14:03 CST，WORKPKG-JS 已驗證完整性），自動每小時上傳已驗證：首份自動快照 `etcd-snapshot-ip-172-31-8-178-1797415205`（61,141,024 bytes）於 18:00:06 CST 上傳成功（WORKPKG-MH 2026-12-16 18:06 CST `aws s3 ls` 複驗；注意：WORKPKG-JH 另建之新桶 `hwyuan-etcd-snapshot` 目前為空，rke2 `etcd-s3` 設定仍指向 artifacts 桶，改指屬控制節點變更、尚未執行，見 WORKPKG-JH 未解決事項））、無跨 Region token 複寫、Secrets Manager 尚無 server-token Secret（WORKPKG-JJ 2026-12-16 複驗 list-secrets 仍無；WORKPKG-BQ 實查，見 `lab/DR-TEST.md`）。已實測部分：0.24 S3 快照下載完整、`etcdutl snapshot status`／`snapshot restore` dry-run 通過（WORKPKG-BQ）。可先測的部分：SSM 取 token、`aws s3 ls` 列快照、etcd static pod exec etcdctl 健康檢查（指令格式見下文「驗證」段）。

## 情境

etcd 資料卷遺失、損毀，或可用區 a 整區故障，控制節點無法以本機資料 `--cluster-reset` 恢復。
需從 S3 快照（`etcd-s3`，每小時上傳、保留 24 份）＋每日 EBS 快照還原。

## 影響

- 控制節點停機；租戶服務在停機期間照常運作，但**停機期間的新部署、計費寫入無法進行**。
- RPO ≤ 24h（快照每小時＋EBS 每日快照）【待確認：目標值出自 project-brief 第 329 行，尚無實測依據】；RTO ≤ 4h【待確認：同上】。
- 還原需要**原本的 server token**（Secrets Manager 跨 Region 複寫），token 遺失＝無法還原。

## 前置條件

- 可讀 Secrets Manager（含跨 Region 複寫副本）與 S3 快照 bucket。bucket 位址依環境：
  - 正式環境：`s3://hwyuan-rke2-etcd-snapshots/`（**Lab 帳號中此 bucket 不存在**——WORKPKG-JJ 2026-12-16 複驗仍 NoSuchBucket，正式環境上線前需先建立；WORKPKG-BQ 實查）。
  - Lab 實際：快照存於 `s3://hwyuan-lab-artifacts-175827184138/`，前綴 `etcd/<host>/`（例如 `etcd/ip-172-31-8-178/`）。
- 控制節點（或新建節點）可執行 `rke2 server`，且節點上 `/etc/rancher/rke2/config.yaml` 已設 etcd-s3: true、bucket、region（注意：路徑是 `/etc/rancher/rke2/`，非 `/etc/rke2/`；**WORKPKG-JJ 複驗 2026-12-16**：Lab config.yaml **已啟用 etcd-s3**——SSM 實測 `etcd-s3: true`、`etcd-s3-bucket: hwyuan-lab-artifacts-175827184138`、`etcd-s3-region: us-west-2`、`etcd-s3-folder: etcd/ip-172-31-8-178`、`etcd-s3-retention: 24`；WORKPKG-BQ 舊敘述「尚無任何 etcd-s3 欄位」已過時）。
- 還原前**一律先對現有資料卷做 EBS 快照**保留現場：
  ```bash
  aws ec2 create-snapshot --volume-id <資料卷 ID> \
    --description "pre-restore $(date -u +%FT%TZ)"
  ```
  預期輸出：回傳 `SnapshotId`（`snap-...`），記錄下來。
- 操作者不得把 server token 內容貼到任何日誌、聊天或 issue。

## 處理步驟

1. **確認 server token 可用**（跨 Region 複寫副本）：
   ```bash
   aws secretsmanager get-secret-value --secret-id <server-token-secret> --region <備份 Region> \
     --query 'SecretString' --output text > /tmp/token && chmod 600 /tmp/token
   ```
   預期輸出：指令成功、檔案非空；用後立即 `shred -u /tmp/token` 或確認無殘留。**只確認存在性，不印內容。**
2. **決定還原點**：列出 S3 快照（選最近一份；必要時用 EBS 快照建立新資料卷）。bucket 依環境替換（正式 `hwyuan-rke2-etcd-snapshots`；Lab `hwyuan-lab-artifacts-175827184138`，快照在 `etcd/<host>/` 前綴下）：
   ```bash
   aws s3 ls s3://<bucket>/<前綴，如有>/ --recursive | sort | tail -10
   ```
   預期輸出：最新快照時間在 1 小時內（正常每小時上傳）；記錄選定檔名。**注意：rke2 原生快照檔名無 `.snap` 副檔名**（Lab 實際範例：`etcd-verify-ip-172-31-8-178-1797400995`；WORKPKG-BQ 實查）。**【已實測】**WORKPKG-MH 2026-12-16 18:06 CST 複驗（`aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive --profile hwyuan`）：首份自動快照 `etcd-snapshot-ip-172-31-8-178-1797415205`（61,141,024 bytes）已於 **18:00:06 CST** 準時上傳（WORKPKG-IO cron `0 * * * *` 首觸發，17:00 CST 生效）；前綴內另有 WORKPKG-BA 手動快照 `etcd-verify-…`（14:03 CST，WORKPKG-JS 已驗完整性）保留。**注意**：WORKPKG-JH 另建之新桶 `hwyuan-etcd-snapshot`（17:18:50 CST 建立，versioning＋AES256＋PAB 全鎖＋lifecycle 30 天）目前為**空**——rke2 `etcd-s3` 設定仍指向 `hwyuan-lab-artifacts-175827184138`，改指新桶屬控制節點變更（WORKPKG-JH 未解決事項），尚未執行；過渡期快照仍續傳 artifacts 桶（S3 retention 24）。第二份自動快照預估 19:00:00 CST，連續性觀察留後續包。
3. **執行 cluster-reset restore**（在控制節點上）。S3 快照還原時，`--cluster-reset-restore-path` **只給快照檔名**（非完整 s3:// URL），並另加 `--etcd-s3`、`--etcd-s3-bucket`、`--etcd-s3-region` 旗標（RKE2 官方文件用法）；token 路徑為 `/var/lib/rancher/rke2/server/token`：
   ```bash
   rke2 server --cluster-reset \
     --cluster-reset-restore-path=<快照檔名> \
     --etcd-s3 --etcd-s3-bucket=<bucket> --etcd-s3-region=<region> \
     --token-file=/var/lib/rancher/rke2/server/token
   ```
   - 若快照在 bucket 子前綴下（Lab：`etcd/<host>/`），檔名需含前綴路徑【推定，待實測確認】。
   - token 亦可改用 config.yaml 內的 `token:` 欄位（BQ 實查：`/var/lib/rancher/rke2/server/token` 存在且 agent-token/node-token 符號連結指向它；舊路徑 `/etc/rancher/rke2/server-token` **不存在**）。
   - S3 認證：節點 IAM role 需 `s3:GetObject`／`s3:ListBucket`，或改用 `--etcd-s3-*` 靜態憑據旗標【未在 Lab 實測】【推定：以 0.3／0.24 實測結果為準】。
   - 【不確定】rke2 是否接受 `--cluster-reset-restore-path=s3://…` 完整 URL——官方文件未載，WORKPKG-BQ 亦無法實測（破壞性操作禁止）；**演練時實測確認，若可行再更新本 runbook**。
   - 相關旗標存在性已實測確認（SSM `rke2 server --help`：`--cluster-reset`、`--cluster-reset-restore-path`、`--token-file`、16 個 `--etcd-s3-*` 旗標全部存在；WORKPKG-BQ）。
   預期輸出：日誌出現還原進度（download snapshot、restore）與 `etcd cluster is initialized`；**還原期間不要重啟節點**。
4. **可用區 a 故障、需在其它 AZ 重建時**（architecture.md 第 387 行）：
   - 先用 Terraform 在新 AZ 建控制節點（Launch Template 同款、掛新資料卷）；
   - **避免舊節點恢復後出現兩臺控制節點**：確認舊 AZ 的實例已終止或確定不會再啟動後，才在新節點執行 restore；
   - 是否在其他 AZ 重建由營運者決定（此為 runbook 預留的判斷點）。
5. **啟動後驗證 Argo CD 與租戶狀態**：租戶期望狀態在 RDS，app-reconciler 會重新對齊 Argo CD Application；必要時以 Velero（Phase 2）還原叢集資源。

## 驗證

- `kubectl get nodes`：控制節點 Ready，所有 Kubernetes 物件仍在（tasks.md 3.9：模擬 etcd 資料卷遺失→還原→物件仍在）。
- etcd 成員清單只有一臺且健康。**注意：節點上 `/var/lib/rancher/rke2/bin/etcdctl` 不存在**（WORKPKG-BQ／BA 實查；bin 目錄只有 containerd、crictl、ctr、kubectl、kubelet、runc），需 exec 進 etcd static pod 直接下 etcdctl（憑證路徑同 control-node-replacement.md 所指；static pod 內無 `sh`，**不可**用 `sh -c` 包一層）：
  ```bash
  kubectl -n kube-system exec <etcd-static-pod，如 etcd-ip-172-31-8-178> -- etcdctl \
    --endpoints=https://127.0.0.1:2379 \
    --cacert=/var/lib/rancher/rke2/server/tls/etcd/server-ca.crt \
    --cert=/var/lib/rancher/rke2/server/tls/etcd/server-client.crt \
    --key=/var/lib/rancher/rke2/server/tls/etcd/server-client.key \
    endpoint status --write-out=table
  ```
  預期輸出：`is LEADER, is healthy`，且只有一個 endpoint（WORKPKG-BQ 已以其實際格式實測通過）。
- 租戶測試網站可存取；`kubectl get applications -n argocd` 與 DB 記錄一致。
- 量測並記錄實際 RTO／RPO（tasks.md 3.9 DoD）。
- 工作節點自動重新連上（經內部 NLB，無需改設定）。**【未在 Lab 實測】**Lab 無內部 NLB `rke2-reg.internal.hwyuan.uk`（Route53 僅 tcp／node／apps.hwyuan.uk 三個 public zone，此域名不解析——WORKPKG-JJ 實測 2026-12-16）；NLB 架構屬 production 設計。

## 回滾

- 還原失敗（資料卷損壞、快照不可用）：
  1. 改試更早一份 S3 快照（保留 24 份＝一天，最多回溯約 24 小時）。
  2. S3 快照也不可用時：用每日 EBS 快照建立資料卷再掛回，重試步驟 3。
  3. 全部失敗：接受 RPO 損失，以最近快照重啟新叢集，並通知受影響租戶（**對外通知需營運者確認**）。
- 還原前**一律先對現有資料卷做 EBS 快照**（見前置條件），保留現場供事後分析。

## 失敗處理

- **快照下載失敗（403）**：檢查節點 IAM role 是否含 `s3:GetObject`／`s3:ListBucket`；跨 Region 時確認 bucket region 與 endpoint。【推定】
- **restore 後 apiserver 起不來**：不要反覆重啟；取 `journalctl -u rke2-server` 中 etcd 錯誤段落，比對快照時間點與 token 是否為「原本」的 token（token 不符會導致 member 驗證失敗）。
- **還原點太舊、遺失過多物件**：優先嚐試 EBS 快照路徑（步驟 2 回滾）；仍不足時列出遺失範圍通知營運者評估。
- **兩臺控制節點同時在線（AZ 恢復情境）**：立即terminate 未走完 restore 流程的舊實例，避免 split-brain；此為高風險操作，**需營運者確認**。
