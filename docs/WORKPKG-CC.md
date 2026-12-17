# WORKPKG-CC：修正 WORKPKG-BQ 發現之 4 處 dr-drills／runbook 文件不一致＋回填修正狀態

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16｜依據：`docs/WORKPKG-BQ.md`「三、差距與後續」（4 處文件錯誤＋「其他發現」）、`lab/DR-TEST.md`（詳細證據）。
> 範圍遵守：**只寫** `docs/phase3/dr-drills.md`、`docs/runbooks/etcd-restore.md`、`docs/WORKPKG-CC.md`（本檔，新）；**未改任何腳本或其他檔案**（腳本端修正列為未解決事項，見下）；未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。

## 一、結論

- WORKPKG-BQ「三、差距」列出之 **4 處文件錯誤已全部修正完成**（文件端），逐處對照 BQ 證據如下節。
- 另依 BQ「其他發現」一併修正 2 處相關路徑：runbook「驗證」段 etcdctl 改走 static pod exec、config.yaml 路徑改 `/etc/rancher/rke2/`。
- **腳本端 3 處預設值錯誤未修正**（`phase3-dr-etcd-restore.sh`、`phase3-dr-cluster-rebuild.sh`）——超出本包可寫範圍，已列完整修正建議於「未解決事項」，供後續工作包領取。
- `docs/phase3/dr-drills.md`「驗證狀態（WORKPKG-BQ）」段已回填「修正狀態（WORKPKG-CC）」小节，文件端與腳本端狀態分離記錄。

## 二、4 處修正對照（BQ 證據 → 修正內容）

### 差距 1：快照 bucket 不存在

- **BQ 證據**：`lab/DR-TEST.md` 實測項目 8——`aws s3 ls s3://hwyuan-rke2-etcd-snapshots/` 回 NoSuchBucket；Lab 實際快照在 `s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/`（僅 1 份，179,626,016 bytes）。
- **修正**：`etcd-restore.md` 前置條件改為雙環境寫法——正式環境 `s3://hwyuan-rke2-etcd-snapshots/`（註明 2026-12-16 時不存在、上線前需先建立）＋Lab 實際 bucket 與 `etcd/<host>/` 前綴；步驟 2 的 `aws s3 ls` 指令改用 `<bucket>`／`<前綴>` 佔位並附環境對照。
- **腳本端（未修正）**：`phase3-dr-etcd-restore.sh:29` `ETCD_BUCKET` 預設 `hwyuan-rke2-etcd-snapshots` → 建議預設改 `hwyuan-lab-artifacts-175827184138` 或要求以環境變數帶入（見未解決事項）。

### 差距 2：server token 路徑錯誤

- **BQ 證據**：`lab/DR-TEST.md` 實測項目 6（SSM，只 ls 不讀內容）——`/etc/rancher/rke2/` 下無 token 檔；實際位置 `/var/lib/rancher/rke2/server/token`（agent-token/node-token 符號連結指向它；config.yaml 亦含 `token:` 欄位）。
- **修正**：`etcd-restore.md` 步驟 3 指令改 `--token-file=/var/lib/rancher/rke2/server/token`，並註明可改用 config.yaml `token:` 欄位；`dr-drills.md` 3.9 步驟 5 同步修正。
- **腳本端（未修正）**：`phase3-dr-etcd-restore.sh:95,97` 同路径錯誤（見未解決事項）。

### 差距 3：`--cluster-reset-restore-path=s3://…` 語法與 RKE2 官方文件不符

- **BQ 證據**：`lab/DR-TEST.md`「發現的文件錯誤」表第 3 項——官方文件：S3 快照還原時 restore-path **只給檔名**＋`--etcd-s3 --etcd-s3-bucket …` 旗標；且 rke2 原生快照檔名**無 `.snap` 副檔名**（Lab 實際範例 `etcd-verify-ip-172-31-8-178-1797400995`）。旗標存在性已由 BQ 以 SSM `rke2 server --help` 實查確認（含 16 個 `--etcd-s3-*`）。
- **修正**：`etcd-restore.md` 步驟 3 指令改為 `--cluster-reset-restore-path=<快照檔名>`＋`--etcd-s3 --etcd-s3-bucket=<bucket> --etcd-s3-region=<region>`；步驟 2 註明檔名無 `.snap`；`dr-drills.md` 3.9 步驟 5 同步修正。**保留【不確定】標記**：rke2 是否接受完整 s3:// URL 官方未載、BQ 無法實測（破壞性操作禁止），演練時實測確認後再更新 runbook。另補「快照在子前綴下時檔名是否需含前綴路徑」之【推定，待實測確認】註記。
- **腳本端（未修正）**：`phase3-dr-etcd-restore.sh:94,97` 仍印／下 `s3://$ETCD_BUCKET/<快照>.snap` 舊語法（見未解決事項）。

### 差距 4：rebuild 腳本 `TF_DIR` 預設路徑不存在

- **BQ 證據**：`lab/DR-TEST.md` 實測項目 10——`/home/ubuntu/hwyuan/infra` 不存在；實際為 `/home/ubuntu/hwyuan/hwyuan-infra/terraform/{dns,lab,lab-cluster,modules}`。本包加驗：`terraform/lab-cluster/main.tf` 首行註解「RKE2 正式化：控制節點 ASG＋內部 NLB＋etcd 資料卷（任務 0.20–0.23）」→ **`lab-cluster/` 即叢集層**（BQ 留的「lab／lab-cluster 歸屬需確認」已釐清）；`lab/` 為 Learner Lab 根模組（0.11–0.19a 基線，main.tf 註明不要求 apply）。
- **修正**：`dr-drills.md` 3.8「已知限制（Lab）」補實際路徑、`lab-cluster/` 歸屬判定、以及「以環境變數覆蓋 TF_DIR 過渡」之過渡方案。
- **腳本端（未修正）**：`phase3-dr-cluster-rebuild.sh:25` 預設值錯誤（見未解決事項）。

## 三、附加修正（BQ「其他發現」相關，同一範圍內一併處理）

1. **runbook「驗證」段 etcdctl**：原指令 `/var/lib/rancher/rke2/bin/etcdctl`（節點上不存在，BQ 實測項目 5／BA 盤點）→ 改為 `kubectl -n kube-system exec <etcd-static-pod> -- etcdctl …endpoint status --write-out=table`（BQ 已以此格式實測通過：單成員、LEADER、healthy）；註明 static pod 內無 `sh`，不可用 `sh -c` 包一層。
2. **config.yaml 路徑**：runbook 前置條件原寫 `/etc/rke2/config.yaml` → 改 `/etc/rancher/rke2/config.yaml`（BQ SSM ls 實查）；並註明 Lab 現況 config.yaml 尚無 etcd-s3 欄位、啟用屬持續性變更需核准。
3. **runbook 頁首「Lab 可實測性」段**：更新為反映 BQ 實測結果（快照下載／status／restore dry-run 已通過；完整 cluster-reset 仍不可實測＋缺少之前置）。

## 四、未解決事項（給後續工作包）

### 4.1 腳本端修正（本包範圍外，需可改腳本之工作包領取）

| 檔 | 行 | 現況 | 建議修正 |
|---|---|---|---|
| `hwyuan-operators/tests/phase3-dr-etcd-restore.sh` | 29 | `ETCD_BUCKET` 預設 `hwyuan-rke2-etcd-snapshots`（不存在） | 預設改 `hwyuan-lab-artifacts-175827184138`，或保留預設但註明正式環境用、Lab 需環境變數覆蓋；同时補「快照在 `etcd/<host>/` 前綴下」之前綴處理（第 61、78 行 ls 指令需含前綴） |
| 同上 | 94–97 | 印／下 `--cluster-reset-restore-path=s3://$ETCD_BUCKET/<快照>.snap`＋`--token-file=/etc/rancher/rke2/server-token` | 改為「檔名（無 `.snap`）＋`--etcd-s3 --etcd-s3-bucket … --etcd-s3-region …`」＋`--token-file=/var/lib/rancher/rke2/server/token`；【不確定】s3:// URL 可行性保留註記，待實際演練實測 |
| `hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh` | 25 | `TF_DIR` 預設 `/home/ubuntu/hwyuan/infra`（不存在） | 預設改 `/home/ubuntu/hwyuan/hwyuan-infra/terraform/lab-cluster`（3.8 屬叢集層 destroy／重建）；【不確定】若演練意圖包含 Lab 根模組則需另行確認，但 lab-cluster 頭註解明確指向 0.20–0.23 叢集層 |

### 4.2 演練前置（沿自 BQ，非本包範圍）

- 3.9 完整演練：Velero ≥1 份備份＋作業端 velero CLI、server-token Secret 存入 Secrets Manager＋跨 Region 複寫、節點 etcd-s3 組態＋每小時 cron（需核准）、cluster-reset 實測需可丟棄環境＋營運者＋使用者雙重確認。
- 3.8 演練：先依 `lab/ARGOCD-BOOTSTRAP.md` 部署 Argo CD。
- 【不確定】rke2 還原時 restore-path 是否接受完整 s3:// URL、子前綴快照檔名寫法——兩者的官方文件均未載，需實際 cluster-reset 演練時實測（runbook 已留標記）。

## 五、驗收自檢

- [x] 差距 1（bucket）：runbook 前置條件＋步驟 2 已改，對上 BQ 證據（DR-TEST 實測項目 8）✅
- [x] 差距 2（token 路徑）：runbook 步驟 3＋dr-drills 3.9 步驟 5 已改，對上 BQ 證據（實測項目 6）✅
- [x] 差距 3（restore-path 語法／.snap）：runbook 步驟 2–3＋dr-drills 3.9 步驟 5 已改，【不確定】項保留，對上 BQ 證據（文件錯誤表第 3 項）✅
- [x] 差距 4（TF_DIR）：dr-drills 3.8 已知限制已補實際路徑與 lab-cluster 歸屬（本包加驗 main.tf 頭註解），對上 BQ 證據（實測項目 10）✅
- [x] `docs/phase3/dr-drills.md` 回填「修正狀態（WORKPKG-CC）」段 ✅
- [x] 只寫三個指定檔案；未改腳本；未刪檔／搬檔；未寫金鑰；未讀 Secret 內容 ✅
- [x] 繁體中文台灣用字（修正過程中以正體字改寫所觸及段落之既有簡體字：步骤→步驟、实际→實際、启用→啟用、静态→靜態、见→見）✅