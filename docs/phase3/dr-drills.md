# Phase 3 災難復原演練設計（任務 3.8–3.9）

> 依據：tasks.md 3.8／3.9 DoD、`docs/runbooks/etcd-restore.md`、`docs/runbooks/control-node-replacement.md`。
> 相關腳本（均未執行）：
> - 3.8：`hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh`
> - 3.9：`hwyuan-operators/tests/phase3-dr-etcd-restore.sh`
>
> 標記：`[待實測]` 需實際演練後回填；`【推定】` 為建議值，與實際情況不符時以實際為準。

---

## 共同原則

1. **演練環境**：3.8 的 destroy／重建不得對正式租戶環境執行；應在可丟棄環境或離峰、有完整備份時進行，並取得營運者＋使用者雙重確認。
2. **資料與運算分離**：租戶期望狀態在 RDS（不在 etcd），平台元件定義在 Git（Argo CD GitOps）。因此「重裝運算層」與「保留資料層」是兩件事——演練的核心驗證點就是：運算層可從無狀態重建，資料层連續。
3. **金鑰安全**：server token 只經 Secrets Manager 引用，全程不印出、不入日誌。
4. **還原前保留現場**：任何還原／重建前，先對現有資料卷做快照。

---

## 3.8 災難復原演練 1：叢集重建

### 情境

destroy 叢集層（EC2／ASG／LB 等運算資源）→ 重建 → Argo CD bootstrap → 平台元件全部 Healthy。保留：RDS、S3（etcd 快照、映像）、Secrets Manager（server token）、IAM。

### 步驟（對應脚本 phase3-dr-cluster-rebuild.sh）

1. **基線記錄**：Argo CD Applications 狀態、節點與 kube-system pod 清單、Terraform state 資源清單、計費／事件基線。
2. **destroy 叢集層**：`terraform destroy`（僅運算層範圍；正式執行前以 `-target` 或 workspace 確認範圍，避免誤刪資料層）。
3. **重建**：`terraform apply` → 節點 Ready → 控制節點恢復。
4. **Argo CD bootstrap**：部署 Argo CD → 以 App-of-Apps／ApplicationSet 指向 Git repo 還原平台元件定義。
5. **驗證**：全部平台元件 Healthy＋Synced、租戶期望狀態經 app-reconciler 重新對齊、租戶網站可存取、計費與事件自 RDS 連續無缺口。

### 判準（Pass/Fail）

1. destroy 後：運算層資源全部終止，RDS／S3／Secrets Manager 完好 → 通過。
2. 重建後：`kubectl get nodes` 全部 Ready → 通過。
3. Argo CD 全部 Applications = Healthy 且 Synced → 通過（DoD：「平台元件全部 Healthy」）。
4. 無 CrashLoopBackOff／Pending 殘留 → 通過。
5. 租戶服務可存取；RDS 計費與事件無缺口 → 通過。
6. **RTO 記錄**：destroy 完成 → 平台元件全部 Healthy 的總時間。目標【推定】≤ 1 小時（Terraform apply＋rke2 啟動＋Argo sync）。

### 已知限制（Lab）

- Lab 的 Argo CD bootstrap 路徑（manifest 来源、App-of-Apps 定義）以 plan 0.2x 實測結果為準 `[待確認]`；腳本中該步驟以占位指令呈現。
- Lab Terraform 目錄位置以 repo 實際為準：腳本預設 `TF_DIR=/home/ubuntu/hwyuan/infra` **不存在**（WORKPKG-BQ 實查）；實際為 `/home/ubuntu/hwyuan/hwyuan-infra/terraform/`，其中 **`lab-cluster/` 是 RKE2 叢集層**（控制節點 ASG＋內部 NLB＋etcd 資料卷），`lab/` 是 Learner Lab 根模組（0.11–0.19a 基線）。3.8 destroy／重建演練應指向 `lab-cluster`；**腳本預設值已修正**（WORKPKG-LI，2026-12-16：`TF_DIR` 預設改為 `hwyuan-infra/terraform/lab-cluster`，環境變數覆蓋機制仍保留）。
- **Lab 重大限制（WORKPKG-LI 實查，2026-12-16）**：Lab 現況 5 節點為手動 launch（`lab/DEPLOY_STATE.md`），**不在 terraform 管理內**；`lab-cluster/` 的 terraform state 目前僅 2 個 NLB target group 資源（`aws_lb_target_group.rke2_api`／`rke2_supervisor`）。因此在 Lab 執行 `terraform destroy`／`apply` **不等價於**「destroy 運算層→重建」的 3.8 演練；第 5 節點 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`，手動 launch）重建後也不會由 terraform 帶回。完整 3.8 演練仍需可丟棄環境＋營運者＋使用者雙重確認（腳本步驟 0 已印出此警告）。
- 腳本既有寫死之舊租戶 IP（`44.247.27.229:30080`／`184.35.35.55:30081`）已失效（WORKPKG-LI 實測 curl 回 000）；已改為 DNS 端點（whoami／console／admin.apps）＋WORKPKG-GG §2.1 權威 IP 快照（`16.147.49.51:30080`／`54.184.57.55:30081`，實測 200），並依 BL-057 註明重建後公網 IP 會變動、以 `aws ec2 describe-instances` 為準。

### 演練記錄（回填）

| 項目 | 起始 | 完成 | 耗時 | 結果 |
|---|---|---|---|---|
| destroy 叢集層 | | | | |
| Terraform 重建＋節點 Ready | | | | |
| Argo CD bootstrap | | | | |
| 平台元件全部 Healthy | | | | |
| **總 RTO** | | | | |

---

## 3.9 災難復原演練 2：資料還原（etcd）

### 情境

模擬 etcd 資料卷遺失／損毀。以跨 Region 複寫的 **server token**＋**S3 快照**（`etcd-s3`，每小時上傳、保留 24 份）執行 `rke2 server --cluster-reset` 還原；再以 **Velero** 還原租戶資料；量測實際 RTO／RPO。

### 步驟（對應脚本 phase3-dr-etcd-restore.sh；操作細節依 runbook）

1. **基線**：S3 快照清單、Kubernetes 物件基線（供還原後比對「物件仍在」）、Velero 備份存在性。
2. **確認 server token**：從跨 Region 複寫副本驗證 Secret 存在（`aws secretsmanager describe-secret`，**不讀取內容**）。副本不存在＝演練失敗項，需先修復複寫。
3. **決定還原點**：選最新 S3 快照（保留 24 份＝最多回溯約 24 小時）；S3 快照不可用時改用每日 EBS 快照建立資料卷。
4. **保留現場**：還原前一律先對現有資料卷做 EBS 快照。
5. **cluster-reset 還原**（控制節點上）。S3 快照還原時 restore-path **只給檔名**＋`--etcd-s3*` 旗標（RKE2 官方文件用法）；token 實際路徑 `/var/lib/rancher/rke2/server/token`（WORKPKG-BQ 實查）：
   ```bash
   rke2 server --cluster-reset \
     --cluster-reset-restore-path=<快照檔名，無 .snap 副檔名> \
     --etcd-s3 --etcd-s3-bucket=<bucket> --etcd-s3-region=<region> \
     --token-file=/var/lib/rancher/rke2/server/token
   ```
   （旗標存在性已 SSM `--help` 實查確認；完整語法與 S3 認證方式仍 `[待實測]`，細節與【不確定】註記見 `docs/runbooks/etcd-restore.md` 步驟 3。）
   若為 AZ a 整區故障、需在他 AZ 重建：先以 Terraform 在新 AZ 建控制節點，**確認舊 AZ 執行個體已終止或不會再啟動**（避免兩台控制節點並存），再執行 restore。
6. **Velero 還原租戶資料**：`velero restore create --from-backup <最新備份>`，確認 restore 完成無錯誤。
7. **驗證**：etcd 單一成員且健康（`etcdctl endpoint status`）；Kubernetes 物件與基線一致（「物件仍在」）；Argo CD 與租戶對齊；租戶網站可存取；工作節點經內部 NLB 自動重連（無需改設定）。
8. **量測 RTO／RPO**：
   - RTO：資料卷遺失起始 → 控制面恢復＋租戶服务可用。
   - RPO：還原點快照時間 → 故障起始時間的差距（最多遺失的資料量）。
   - 目标值：RTO ≤ 4h、RPO ≤ 24h（runbook 標 `[待確認]`，以 project-brief 為準）。

### 判準（Pass/Fail）

1. server token 跨 Region 副本可取得（存在性）→ 通過。
2. cluster-reset 後控制節點 Ready、etcd 健康 → 通過。
3. Kubernetes 物件與基線一致（DoD「物件仍在」）→ 通過。
4. Velero restore 完成、租戶資料可存取 → 通過。
5. RTO／RPO 實測值 ≤ 目标值 → 通過；超過目标值则記錄差距與改進项。

### 回滾（還原失敗時）

1. 改 try 更早一份 S3 快照（最多回溯約 24 小時）。
2. S3 快照不可用：用每日 EBS 快照建立資料卷再掛回，重試 cluster-reset。
3. 全部失敗：接受 RPO 損失，以最近快照重啟新叢集，並通知受影響租戶（**對外通知需營運者確認**）。

### 已知限制（Lab）

- Lab 無獨立 etcd 資料卷（控制節點資料在執行個體本地），無法真實「遺失資料卷」；本演練在 Lab 只能做 dry-run 設計，實際執行需正式環境或可丟棄環境。
- Velero 部署狀態已實查（WORKPKG-BQ）：ns＋node-agent＋CRDs 已部署，但 **0 個備份**、作業端無 velero CLI；正式環境為 Phase 2 交付項。演練前需先建 BSL＋排程備份產生至少 1 份備份。

### 演練記錄（回填）

| 項目 | 起始 | 完成 | 耗時 | 結果 |
|---|---|---|---|---|
| token 確認＋快照選點 | | | | |
| cluster-reset 還原 | | | | |
| Velero 還原租戶資料 | | | | |
| 驗證（物件仍在＋租戶可用） | | | | |
| **實測 RTO** | | | | |
| **實測 RPO** | | | | |

---

## 驗證狀態（WORKPKG-BQ，2026-12-16）

> 詳細證據與指令輸出見 `lab/DR-TEST.md`；工作包定義見 `docs/WORKPKG-BQ.md`。

**已實測（安全範圍內）：**

- 0.24 S3 快照下載完整（179,626,016 bytes，與控制節點本地一致）、`etcdutl snapshot status` 通過（4,252 keys／revision 417,136）、`snapshot restore` dry-run 通過（docker 容器內暫存 data-dir，未碰 cluster）→ 快照本身可用、可還原。
- `rke2 server --cluster-reset`／`--cluster-reset-restore-path`／`--token-file`／`--etcd-s3-*` 旗標在控制節點上全部存在（SSM `--help` 實查）。
- etcd 健康檢查指令（static pod exec etcdctl endpoint status/health）通過：單成員、LEADER、healthy。
- 兩支腳本 `DRY_RUN=1` 全程可跑（RC=0）。

**發現的文件錯誤（演練前需修正）：**

1. runbook／腳本的快照 bucket `hwyuan-rke2-etcd-snapshots` 不存在；Lab 實際為 `hwyuan-lab-artifacts-175827184138/etcd/<host>/`。
2. token 路徑 `/etc/rancher/rke2/server-token` 不存在；實際為 `/var/lib/rancher/rke2/server/token`（config.yaml 亦含 `token:`）。
3. `--cluster-reset-restore-path=s3://…` 與 RKE2 官方文件不符：S3 快照還原時 restore-path 只給檔名＋`--etcd-s3 --etcd-s3-bucket …` 旗標；原生快照檔名無 `.snap` 副檔名。【不確定】是否接受完整 s3:// URL，演練時實測。
4. rebuild 腳本 `TF_DIR` 預設 `/home/ubuntu/hwyuan/infra` 不存在；實際為 `hwyuan-infra/terraform/`。

**3.9 完整演練尚缺前置（目前不可執行）：** Velero 至少 1 份備份（CRDs 已部署但 0 備份）、server-token Secret 跨 Region 副本（Secrets Manager 現無）、節點 etcd-s3 組態＋每小時 cron（未安裝）、cluster-reset 實測需可丟棄環境＋營運者確認。3.8 演練另需先部署 Argo CD（Lab 現況未部署）。逐项清單見 `lab/DR-TEST.md`「未實測項目與所需前置」。

### 修正狀態（WORKPKG-CC，2026-12-16）

上述 4 處文件錯誤之**文件端已修正**（本包範圍僅 `docs/phase3/dr-drills.md`、`docs/runbooks/etcd-restore.md`）：

| # | BQ 發現 | 文件端修正 | 位置 |
|---|---|---|---|
| 1 | bucket `hwyuan-rke2-etcd-snapshots` 不存在 | runbook 前置條件／步驟 2 改為「正式環境 bucket（需先建）＋Lab 實際 `hwyuan-lab-artifacts-175827184138` 前綴 `etcd/<host>/`」 | `etcd-restore.md` 前置條件、步驟 2 |
| 2 | token 路徑 `/etc/rancher/rke2/server-token` 不存在 | 步驟 3 改為 `/var/lib/rancher/rke2/server/token`（或 config.yaml `token:`） | `etcd-restore.md` 步驟 3、本檔 3.9 步驟 5 |
| 3 | `--cluster-reset-restore-path=s3://….snap` 語法不符官方文件 | 步驟 3／5 改為「檔名＋`--etcd-s3 --etcd-s3-bucket --etcd-s3-region`」；註明原生快照檔名無 `.snap`；保留【不確定】s3:// URL 是否可行，演練時實測 | `etcd-restore.md` 步驟 2–3、本檔 3.9 步驟 5 |
| 4 | rebuild 腳本 `TF_DIR` 預設不存在 | 3.8 已知限制補實際路徑與 `lab-cluster/` 歸屬判定；以環境變數覆蓋過渡 | 本檔 3.8「已知限制（Lab）」 |

**腳本端修正狀態**：`phase3-dr-cluster-rebuild.sh` 第 25 行 `TF_DIR` 預設值已修正（WORKPKG-LI，2026-12-16：預設改為 `/home/ubuntu/hwyuan/hwyuan-infra/terraform/lab-cluster`，並通過 `bash -n`＋`DRY_RUN=1` 全程 RC=0；同包一併修正租戶可達性寫死舊 IP、補 Argo CD bootstrap Lab 路徑與基線記錄）。**仍待後續工作包**：`phase3-dr-etcd-restore.sh` 第 29、94–97 行（bucket 預設、cluster-reset 語法、token 路徑，見 `docs/WORKPKG-CC.md`「未解決事項」）。另依 BQ「其他發現」一併修正：runbook「驗證」段 etcdctl 改走 static pod exec（`/var/lib/rancher/rke2/bin/etcdctl` 不存在、pod 內無 `sh`）、config.yaml 路徑改 `/etc/rancher/rke2/`。

---

## 更新（2026-12-16 晚，WORKPKG-MY 對照回填：LI／MH／IO／JS／LQ／JJ／JK）

> 只增不刪；上方 BQ／CC／LI 各節為歷史記錄，本節為最新時點狀態。

### 3.8 叢集重建（最新狀態）

1. **腳本已對現況更新＋dry-run 通過（LI，MH 複驗）**：`phase3-dr-cluster-rebuild.sh` `bash -n` 通過、`DRY_RUN=1` 全程 RC=0（步驟 0–5 完整印出、未執行任何指令）；TF_DIR 預設路徑已修正並實查存在（`hwyuan-infra/terraform/lab-cluster/`，`terraform state list` 可跑）。
2. **重大限制（LI 未解事項）**：Lab 現況 5 節點為**手動 launch、不在 terraform 管理內**；`lab-cluster/` state 僅 2 個 NLB target group → 在 Lab 跑此腳本的 destroy／apply **不等價於 3.8 演練語義**（腳本步驟 0 已印出警告）。真演練仍需可丟棄環境＋雙重確認。
3. **Argo CD 基線差距（LI §4）**：`argocd` ns 已存在且有 **500 個 Application、全部 Missing／OutOfSync**（多為 `kx-stress-*` 歷史殘留）→ 判準 3「平台元件全部 Healthy＋Synced」在 Lab 現況下不可能直接通過，真演練前需先清理或定義基線。
4. **判定**：3.8 維持「部分」——腳本層就緒（更新＋dry-run），真 destroy→重建演練未做。

### 3.9 資料還原（最新狀態；含多處旧叙述更正）

1. **【更正】「節點 etcd-s3 組態＋每小時 cron（未安裝）」已过時**：WORKPKG-IO（2026-12-16 17:00 CST）已透過 SSM 在控制節點 `/etc/rancher/rke2/config.yaml` 備份後追加 etcd-s3 系列 6 欄位＋重啟 `rke2-server`，**第一份自動快照已於 10:00:00 UTC cron 準時產生並上傳 S3 成功**（端到端驗證；S3 憑證走執行個體角色 IMDS、config 內無任何 access key）。上方「3.9 完整演練尚缺前置」清單中「etcd-s3 組態＋cron」一項由此解除。
2. **快照完整性已驗證（JS，0.24 範疇）**：S3 快照下載完整（179,626,016 bytes，與控制節點本地一致）、`etcdutl snapshot status` 通過（4,252 keys／revision 417,136）、`snapshot restore` dry-run 通過（docker 容器內暫存 data-dir、未碰 cluster）。
3. **還原腳本 dry-run 驗証（LQ，17:50–18:00）**：`phase3-dr-etcd-restore.sh` `bash -n` 通過、`DRY_RUN=1` 全程 RC=0（16 個 STEP、步驟 0–7 全印出、無破壞性操作觸發）；`etcd-snapshot-s3.sh` `bash -n` 通過。**但腳本還原步驟 vs 現況仍有 8 處不符**（CC 未解：bucket 預設、cluster-reset 語法、token 路徑；另 LQ 新發現 5 處）→ 腳本端修正仍待后续工作包。
4. **runbook 已升版（JJ，17:55）**：`docs/runbooks/etcd-restore.md` v1.3（對 2026-12-16 Lab 現況驗證、與 IO／JJ 落地之 etcd-s3 大致同步）；僅餘 1 處【推定，待實測確認】（快照在 bucket 子前綴下時檔名需含前綴路徑）。
5. **完整演練仍不可執行之理由（LQ 判定）**：無獨立 etcd 資料卷（控制節點資料在執行個體本地）、無 server-token Secret 跨 Region 副本、`--cluster-reset` 屬破壞性（需可丟棄環境＋營運者確認）→ 本輪僅完成 dry-run 驗証。
6. **判定**：3.9 維持「部分」——etcd-s3 管線已 live（重要進展）、快照可還原已驗證、dry-run 通過；真 cluster-reset 還原＋Velero 租戶還原＋RTO／RPO 量測未做。

### 相關（3.12／launch-checklist）

- JK（17:30）已對 `docs/phase3/launch-checklist.md` 31 項逐項 LIVE 複核（7✅／12🟡／12❌）；MH（18:11）補 §7 Runbooks「MH 複核」狀態行。簽署結論：仍不得簽署正式對外開放（法律 4 項全❌、金流❌）。
