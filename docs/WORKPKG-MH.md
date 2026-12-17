# 工作包 MH：雜項文件修正——TF_DIR 複驗＋KUBECONFIG profile 修正＋etcd 自動快照複驗回填

> 日期：2026-12-16（Asia/Taipei，驗證時窗 18:05–18:11 CST）
> 任務來源：整合雜項包（接 WORKPKG-JK／JJ／IO；參考 LI／JH／BA／BQ／CC 前包）
> 範圍：`docs/KUBECONFIG-AND-ACCESS.md`（修正）、`docs/runbooks/etcd-restore.md`＋`docs/runbooks/rke2-upgrade.md`（回填升版）、`docs/phase3/launch-checklist.md`（補狀態行）、`hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh`（**僅複驗、未修改**）、本檔（新）。
> 限制遵守：**未刪除或搬移任何檔案**（僅就地 patch＋新增本檔）；**未寫入任何金鑰**；同一步驟失敗未達 3 次；繁體中文台灣用字；`phase3-dr-cluster-rebuild.sh` 未真執行（僅 `bash -n`＋`DRY_RUN=1`）；AWS_PROFILE=`hwyuan`。

## 一、結論

1. **TF_DIR（任務項 a）：WORKPKG-LI 已修正，本包複驗通過，無需再修。**
   - 腳本現況 line 36：`export TF_DIR="${TF_DIR:-/home/ubuntu/hwyuan/hwyuan-infra/terraform/lab-cluster}"`。JK 所指「line 25」為 LI 修正前之行號；LI 修正後 line 25 已是 Lab 限制之註解、TF_DIR export 移至 line 36。
   - 路徑實查：`/home/ubuntu/hwyuan/hwyuan-infra/terraform/lab-cluster/` 存在（main.tf、templates、terraform.tfstate 等）；原預設 `/home/ubuntu/hwyuan/infra` 確實不存在。
   - 複驗：`bash -n` 通過；`DRY_RUN=1` 全程 **RC=0**（步驟 0–5 完整印出，未執行任何指令）。
   - 文件面：`docs/phase3/dr-drills.md` 已由 LI 回填（L47、L154）；本包於 `docs/phase3/launch-checklist.md` §7 Runbooks 項補「MH 複核」狀態行（JK「TF_DIR 修正未落」之敘述已過時，歷史行未動）。
   - `phase3-dr-etcd-restore.sh`（3.9）**無 TF_DIR 問題**（grep 0 命中）；其 bucket／token／cluster-reset 語法問題為 LI 未解事項 #2，不在本包範圍。

2. **KUBECONFIG-AND-ACCESS.md（任務項 b）：任務稱「5 處」，實為 10 處，已全數改為 `hwyuan`。**
   - `--profile learner-lab` 實際出現 **10 處**（行 70／76／84／96／129／134／146／178／185／199）；WORKPKG-JJ 未解事項 #4 僅列前 5 處（70／76／84／96／129）。本包 10 處全部替換為 `--profile hwyuan`。
   - 另修正 1 處散文引用（§2.2「Learner Lab profile 通常已含」→「`hwyuan` profile 通常已含（舊 `learner-lab` profile 已不存在）」，順手將該行簡體「权限」改「權限」），並檔首新增 WORKPKG-MH 修正註記（含依據）。
   - 依據：`learner-lab` 不存在於 `~/.aws/config`（本包 grep 實查僅 `[default]`、`[profile hwyuan]`；JJ 實測 SSM 報錯 `The config profile (learner-lab) could not be found`）。
   - 修正後實查：`grep -c -- '--profile learner-lab'` → **0**。

3. **etcd 自動快照（任務項 c）：已上傳——但任務指令所指之桶是空的，實際快照在 artifacts 桶。**
   - `aws s3 ls hwyuan-etcd-snapshot --region us-west-2`（任務給定指令）→ **空輸出、無錯誤**：桶存在（`head-bucket` 回 `arn:aws:s3:::hwyuan-etcd-snapshot`、us-west-2；`aws s3 ls` 顯示建立時間 2026-12-16 17:18:50 CST），為 WORKPKG-JH 所建（versioning＋AES256＋PAB 全鎖＋lifecycle 30 天；JH 之 probe 物件已測畢刪除），**目前無任何快照物件**。
   - 原因：rke2 `etcd-s3` 設定（WORKPKG-IO 落地）仍指向 `hwyuan-lab-artifacts-175827184138`；cron 改指新桶屬控制節點變更（JH 未解事項），尚未執行。
   - **實際快照位置** `s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/` 實查（18:06 CST）：
     - `etcd-snapshot-ip-172-31-8-178-1797415205` — **2026-12-16 18:00:06 CST、61,141,024 bytes ← 首份自動快照，已準時上傳成功**（cron `0 * * * *` 首觸發；IO 已於 18:01 CST 驗節點端日誌，本包 18:06 CST 於 S3 端複驗）
     - `etcd-verify-ip-172-31-8-178-1797400995` — 14:03:19 CST、179,626,016 bytes（WORKPKG-BA 手動快照，保留）
   - 正式桶 `hwyuan-rke2-etcd-snapshots` 仍 **NoSuchBucket**（與既有記載一致）。
   - **回填完成（解 JJ 未解事項 #1）**：`etcd-restore.md`（檔首標頭＋L48，【待實測】→【已實測】，升版 v1.3→v1.4）；`rke2-upgrade.md`（升級後檢查項 L70，【待實測】→【已實測】，升版 v1.2→v1.3）。兩處均附新桶 `hwyuan-etcd-snapshot` 為空之現況註記。

## 二、證據

### 2.1 實測指令與結果（2026-12-16 18:05–18:11 CST，AWS_PROFILE=hwyuan、region us-west-2）

| 指令 | 結果 |
|---|---|
| `aws s3 ls hwyuan-etcd-snapshot --region us-west-2` | 空輸出（桶存在、無物件） |
| `aws s3api head-bucket --bucket hwyuan-etcd-snapshot --region us-west-2` | BucketArn `arn:aws:s3:::hwyuan-etcd-snapshot`、us-west-2，RC=0 |
| `aws s3 ls`（grep etcd） | `2026-12-16 17:18:50 hwyuan-etcd-snapshot`（桶建立時間） |
| `aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive` | 2 物件：18:00:06 自動快照 61,141,024 B；14:03:19 手動快照 179,626,016 B |
| `aws s3 ls s3://hwyuan-rke2-etcd-snapshots/` | NoSuchBucket（正式桶不存在，符合記載） |
| `ls -d /home/ubuntu/hwyuan/hwyuan-infra/terraform/lab-cluster` | 存在（main.tf／templates／terraform.tfstate…） |
| `bash -n hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh` | 通過 |
| `DRY_RUN=1 bash phase3-dr-cluster-rebuild.sh` | **RC=0**（步驟 0–5 完整印出，無指令執行） |
| `grep -n TF_DIR phase3-dr-cluster-rebuild.sh` | L36 `export TF_DIR=…/lab-cluster`（L20／L35 為 LI／BQ 引用註解） |
| `grep -n 'TF_DIR' phase3-dr-etcd-restore.sh` | 0 命中（該腳本無 TF_DIR 問題） |
| `grep -c 'learner-lab' docs/KUBECONFIG-AND-ACCESS.md`（修正前） | 10 |
| `grep -c -- '--profile learner-lab' docs/KUBECONFIG-AND-ACCESS.md`（修正後） | **0** |
| `grep -E '^\[' ~/.aws/config` | 僅 `[default]`、`[profile hwyuan]`（learner-lab 不存在，與 JJ 實測一致） |
| `date` | Wed Dec 16 18:05–18:11 CST 2026（18:00 CST 快照時點已過，可查驗） |

### 2.2 修改清單（9 處，跨 4 檔；腳本未動）

| # | 檔案 | 位置 | 修改 |
|---|---|---|---|
| 1 | docs/KUBECONFIG-AND-ACCESS.md | 10 處（L70／76／84／96／129／134／146／178／185／199） | `--profile learner-lab` → `--profile hwyuan` |
| 2 | 同上 | §2.2 註解行 | 「Learner Lab profile 通常已含」→「`hwyuan` profile 通常已含（舊 `learner-lab` 已不存在）」；簡體「权限」→「權限」 |
| 3 | 同上 | 檔首 | 新增 WORKPKG-MH 修正註記（10 處改 hwyuan＋依據＋指向本檔） |
| 4 | docs/runbooks/etcd-restore.md | 版本行 | v1.3 → v1.4（MH 回填註記） |
| 5 | 同上 | 檔首「Lab 可實測性」段 | 「首次觸發為 18:00 CST，待回填【待實測】」→ 已驗證上傳成功＋新桶現況註記 |
| 6 | 同上 | L48 快照選擇段 | 【待實測】→【已實測】（18:00:06 CST 首份自動快照數據＋新桶說明＋下一份 19:00 CST 預估） |
| 7 | docs/runbooks/rke2-upgrade.md | 版本行 | v1.2 → v1.3（MH 回填註記） |
| 8 | 同上 | 升級後檢查項 | 【待實測】→【已實測】（每小時管線有效＋新桶未改指註記） |
| 9 | docs/phase3/launch-checklist.md | §7 Runbooks 項 | 補「狀態（MH 複核 2026-12-16 18:11 CST）」行：TF_DIR 修正已落＋複驗證據、etcd 快照回填、KUBECONFIG profile 修正（JK／CL 歷史行未動） |
| — | hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh | — | **未修改**（LI 已修正，本包僅 `bash -n`＋`DRY_RUN=1` 複驗） |

### 2.3 金鑰檢查

本檔與所有修改處未寫入任何 access key、token、密碼內容；S3 指令僅引用桶名與物件元數據；kubeconfig／credentials 內容未轉錄。

## 三、未解決事項

1. **etcd cron 改指新桶 `hwyuan-etcd-snapshot`**（JH 未解事項）：新桶已就位但為空；rke2 config.yaml 仍指 artifacts 桶。改指需 SSM 改控制節點 `/etc/rancher/rke2/config.yaml`＋重啟 `rke2-server`（控制節點變更），建議專包處理；過渡期快照續傳 artifacts 桶（S3 retention 24），無中斷風險。
2. **連續性觀察**：第二份自動快照預估 19:00:00 CST；可重跑 `aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive --profile hwyuan` 連續驗證（重現指令見 WORKPKG-IO §2.6）。
3. **`phase3-dr-etcd-restore.sh`（3.9）腳本端修正仍未做**（LI 未解事項 #2）：L29 `ETCD_BUCKET` 預設（不存在之 `hwyuan-rke2-etcd-snapshots`）、L94–97 `--cluster-reset-restore-path=s3://….snap` 舊語法與 `/etc/rancher/rke2/server-token` 錯誤路徑。不在本包範圍。
4. **KUBECONFIG-AND-ACCESS.md 其他過時內容**（本包未動，屬任務範圍外，留後續包）：①「適用環境」行仍稱「4-node」（實為 5 節點，GG §2.1／JJ；JJ 已於 control-node-replacement.md、ecr-pull-rebuild.md 做同類修正）；② 內文範例仍用舊 IP `44.247.27.229`（BL-057 註記已宣告以 `describe-instances` 為準，範例未逐一替換）；③ 檔案尚存多處簡體字（镜像／过期／确认／检查／还是／绕过 等），未全面清理。
5. **WORKPKG-JK.md 未解事項 #3（TF_DIR 未修）已由 LI 修正＋本包複驗解除**：JK.md 為歷史記錄未改寫，主 agent 收錄時可結案；`launch-checklist.md` 已依慣例補 MH 狀態行（歷史行未刪）。
6. **`lab/DR-TEST.md` L133／L158 仍記 TF_DIR 未修**：該檔為 Lab 測試歷史記錄、且在 `lab/`（不在本包 docs/ 範圍），未動。

## 四、重現指令

```bash
cd /home/ubuntu/hwyuan
grep -n 'TF_DIR' hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh    # L36 應為 lab-cluster 預設
bash -n hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh
DRY_RUN=1 bash hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh; echo RC=$?   # 應 RC=0
grep -c -- '--profile learner-lab' docs/KUBECONFIG-AND-ACCESS.md         # 應為 0
aws s3 ls hwyuan-etcd-snapshot --profile hwyuan --region us-west-2                     # 新桶（現為空）
aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive --profile hwyuan    # 實際快照
```

## 五、驗收自檢

- [x] 任務項 a（TF_DIR）：LI 已修正；本包複驗（路徑存在、`bash -n`、`DRY_RUN=1` RC=0）＋launch-checklist 狀態行 ✅
- [x] 任務項 b（KUBECONFIG）：10 處 `--profile learner-lab` → `hwyuan`（多於任務所述 5 處，JJ 僅列前 5）；修正後 grep 0 命中；檔首加註記 ✅
- [x] 任務項 c（etcd 快照）：18:00:06 CST 自動快照已上傳之實測確認；`hwyuan-etcd-snapshot` 新桶為空之現況釐清；JJ 未解事項 #1 回填完成（etcd-restore v1.4／rke2-upgrade v1.3）✅
- [x] `docs/WORKPKG-MH.md`（本檔）✅
- [x] 未刪除／搬移任何檔案；未寫入任何金鑰；繁體中文台灣用字；同一步驟失敗未達 3 次 ✅