# WORKPKG-BQ — 3.8／3.9 DR 演練驗證：dr-drills 命令逐條檢查、etcd snapshot status／restore 實測、還原步驟可行性盤點

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16｜依據：tasks.md 3.8／3.9 DoD；`docs/phase3/dr-drills.md`、`docs/runbooks/etcd-restore.md`、`lab/ETCD-SNAPSHOT-TEST.md`（WORKPKG-BA）、`hwyuan-infra/scripts/etcd-snapshot-s3.sh`、`hwyuan-operators/tests/phase3-dr-*.sh`。
> 限制遵守：**未停控制節點、未重建叢集、未在生產 cluster 上還原 etcd**；未刪除或搬移任何檔案；只寫 `docs/WORKPKG-BQ.md`（新）、`lab/DR-TEST.md`（新）、`docs/phase3/dr-drills.md`（補驗證狀態段）；未寫入任何金鑰；未讀取任何 Secret 內容。
> 詳細證據與輸出：`lab/DR-TEST.md`。

## 一、結論摘要

- **實測 11 項（9 項通過、2 項發現文件與環境不符）、未測 11 項（皆因破壞性禁止或前置缺失）**，逐項列於下節與 `lab/DR-TEST.md`。
- 核心驗證點達成：0.24 的 S3 快照**下載完整**（179,626,016 bytes，與本地一致）、**`snapshot status` 通過**（4,252 keys／revision 417,136／HASH 80294e66）、**`snapshot restore` dry-run 通過**（etcdutl 還原到容器內暫存 data-dir，未碰 cluster）。
- 發現 **4 處文件錯誤**（runbook／腳本與 Lab 實際不符），需後續修正；見「三、差距」。
- 3.9 完整演練（cluster-reset 還原）**目前不可執行**：缺 Velero 備份、缺 server-token Secret 跨 Region 副本、節點未啟用 etcd-s3 組態、每小時 cron 未安裝——且實際 cluster-reset 屬破壞性操作，需可丟棄環境＋營運者確認。

## 二、做了什麼（實測清單）

| # | 項目 | 結果 |
|---|---|---|
| 1 | 讀 dr-drills.md、etcd-restore.md、ETCD-SNAPSHOT-TEST.md、etcd-snapshot-s3.sh、两支 phase3-dr 腳本 | ✅ 完成，逐條檢查命令／路徑／假設 |
| 2 | 0.24 S3 快照下載至作業端 tmp（`aws s3 cp`） | ✅ 大小與 BA 記錄、節點本地一致；md5 `30c3822f…` |
| 3 | `etcdutl snapshot status`（docker `quay.io/coreos/etcd:v3.5.21`） | ✅ HASH 80294e66／REVISION 417136／4252 keys／180 MB |
| 4 | `etcdutl snapshot restore` dry-run（容器內 /tmp/restore，未碰 cluster） | ✅ "restored snapshot"，RC=0；證明快照可還原且 3.7.1 快照向下相容 etcdutl 3.5 |
| 5 | etcd 健康檢查（`kubectl exec etcd-static-pod -- etcdctl endpoint status/health`） | ✅ 單成員、IS LEADER、healthy（11.9ms）；runbook 的 `/var/lib/rancher/rke2/bin/etcdctl` 路徑不存在，需改走 static pod |
| 6 | `rke2 server --help`（SSM）：cluster-reset／token／etcd-s3 旗標 | ✅ 全部存在（含 `--cluster-reset-restore-path`、`--token-file`、16 個 etcd-s3 旗標） |
| 7 | server token 實際位置（SSM，只 ls 不讀內容） | ✅ `/var/lib/rancher/rke2/server/token`（config.yaml 亦有 `token:`）；runbook 路徑錯誤 |
| 8 | 两支 DR 腳本 `DRY_RUN=1` 全程執行 | ✅ RC=0，無語法錯誤，DRY_RUN 不觸發破壞性操作 |
| 9 | S3 bucket 盤點 | ⚠️ runbook 預設 `hwyuan-rke2-etcd-snapshots` **不存在**；實際 `hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/`（僅 1 份快照） |
| 10 | Secrets Manager 盤點（只列名稱） | ⚠️ 無 server-token Secret；runbook 步驟 1 目前必然失敗 |
| 11 | 節點快照排程盤點（crontab／cron.d／timers／config.yaml etcd-s3 欄位） | ⚠️ 每小時 cron 未安裝、etcd-s3 未啟用；`rke2 etcd-snapshot` 無 restore 子命令（同 BA） |

另：環境基線（4 節點全 Ready、Velero ns＋CRDs 已部署但 0 備份、Argo CD 未部署、租戶測試 URL 不可達）見 `lab/DR-TEST.md`。

## 三、差距與後續（給後續工作包）

### 文件錯誤（4 處，本包未改 runbook，僅記錄）

1. `etcd-restore.md` 前置／`phase3-dr-etcd-restore.sh` `ETCD_BUCKET` 預設：bucket 不存在 → 改为實際 bucket（或正式環境建 `hwyuan-rke2-etcd-snapshots`）。
2. `etcd-restore.md` 步驟 3／腳本步驟 4：`--token-file=/etc/rancher/rke2/server-token` 不存在 → `/var/lib/rancher/rke2/server/token`。
3. `etcd-restore.md` 步驟 3：`--cluster-reset-restore-path=s3://…` 語法與 RKE2 官方文件不符——S3 快照還原時 restore-path **只給檔名**＋`--etcd-s3 --etcd-s3-bucket …` 旗標；且原生快照檔名無 `.snap` 副檔名。【不確定】rke2 是否接受完整 s3:// URL（官方未載），演練時實測。
4. `phase3-dr-cluster-rebuild.sh` `TF_DIR` 預設 `/home/ubuntu/hwyuan/infra` 不存在 → `hwyuan-infra/terraform/`（lab／lab-cluster 子目錄歸屬需確認）。

### 3.9 完整演練前置（依序）

| 前置 | 現況 | 需求 |
|---|---|---|
| Velero 備份 | CRDs 已部署、0 備份、無 velero CLI | 建 BSL＋排程備份≥1 份；作業端裝 velero CLI |
| server token 跨 Region 副本 | Secrets Manager 無此 Secret | token 存入 Secrets Manager（SSM 交付、不落 repo）＋跨 Region 複寫 |
| 節點 etcd-s3 組態＋每小時 cron | config.yaml 無 etcd-s3、無 cron | 啟用 etcd-s3＋安裝 cron（BA 已給指令）；屬控制節點持續性變更，需核准 |
| cluster-reset 實測 | 禁止在 Lab 執行 | 可丟棄環境或正式環境＋營運者＋使用者雙重確認；還原前先做 EBS 快照 |
| Argo CD bootstrap（3.8） | 未部署 | 依 `lab/ARGOCD-BOOTSTRAP.md` 路徑部署後才能驗證「平台元件全部 Healthy」 |

### 其他發現

- 作業端原生 Go 二進位（etcdctl/etcdutl 3.5.x／3.6.x）直接執行會 SIGSEGV（host 层問題）；本包以 docker 容器執行繞過。【不確定】根因，未深究。
- etcd static pod 內無 `sh`，`kubectl exec -- sh -c` 失敗；需直接下 etcdctl（runbook／腳本引用路徑時一併修正）。
- 快照無客戶端加密（BA 已記）；bucket SSE-S3＋PublicAccessBlock 全開為目前唯一保護。

## 四、驗收自檢

- [x] dr-drills.md、etcd-restore runbook 逐條檢查（命令／路徑／假設，含 `command -v`、`--help`、SSM 實查）✅
- [x] 0.24 etcd 快照 `snapshot status` 實測（tmp 目錄下載＋docker etcdutl）有輸出 ✅
- [x] etcd 還原步驟命令可行性檢查（旗標存在性、token 路徑、S3 語法对照官方文件）✅
- [x] restore dry-run 實測（容器內，未碰 cluster）✅
- [x] 「實測 11 項、未測 11 項與原因」列齊於 `lab/DR-TEST.md` ✅
- [x] `docs/phase3/dr-drills.md` 補「驗證狀態（WORKPKG-BQ）」段 ✅
- [x] 未停節點／未重建叢集／未在生產 cluster 還原；未刪檔；未寫金鑰；同一步驟失敗未達 3 次（原生二進位 SIGSEGV 即改 docker，未重試）✅
