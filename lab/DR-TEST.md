# DR 演練驗證記錄（任務 3.8／3.9 前置驗證）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（UTC 06:30–06:45 執行）
執行者：WORKPKG-BQ
範圍：唯讀驗證＋本機 tmp 目錄快照測試。**未停任何節點、未重建叢集、未在生產 cluster 上還原 etcd、未刪除或搬移任何檔案。**
完整工作包定義見 `docs/WORKPKG-BQ.md`。

## 結論

- **可安全實測的項目全部實測完成（10 項通過／2 項發現文件錯誤）**，詳細輸出見下方。
- **不可實測項目（11 項）**均因破壞性操作禁止或前置條件缺失（無 Velero 備份、無 server-token Secret、無 etcd-s3 管線），已逐項列出所需前置。
- 發現 `docs/runbooks/etcd-restore.md` 與两支 DR 腳本共 **4 處與 Lab 實際環境不符**（bucket 名稱、token 路徑、restore-path 語法、TF_DIR），見「發現的文件錯誤」。

## 環境基線（實測）

| 項目 | 值 | 來源 |
|---|---|---|
| 作業端 AWS 身分 | assumed-role（account 175827184138，voclabs user） | `aws sts get-caller-identity` |
| 控制節點 | i-089739bd5c907ece9（172.31.8.178），SSM 可達 | SSM SendCommand RC=0 |
| 節點 | 4 台全 Ready（1 control-plane/etcd ＋ 3 worker），v1.37.3+rke2r1 | `kubectl get nodes` |
| etcd | 單成員 static pod `etcd-ip-172-31-8-178`，etcd 3.7.1，IS LEADER=true，health OK（commit 11.9ms） | `kubectl exec ... etcdctl endpoint status/health` |
| Velero | ns＋node-agent＋CRDs（backups/restores/schedules…）已部署；**0 個備份**；作業端無 velero CLI | `kubectl api-resources`、`kubectl get backups.velero.io -A` |
| Argo CD | **未部署**（argocd ns 無 applications） | `kubectl -n argocd get applications` |
| 租戶測試網站 | 兩個 URL 皆不可達（HTTP 000） | `curl -m 8` |

## 實測項目與證據

### 1. 0.24 etcd 快照下載（S3 → 作業端 tmp）

```
aws s3 cp s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995 ./snapshot.db
→ 179,626,016 bytes（與 WORKPKG-BA 記錄、節點本地快照大小完全一致）
md5: 30c3822fbc0a8480ee0b7400226ef903
```

### 2. `snapshot status`（etcdutl v3.5.21，docker 內執行）

```
etcdutl snapshot status snapshot.db --write-out=table
|   HASH   | REVISION | TOTAL KEYS | TOTAL SIZE |
| 80294e66 |   417136 |       4252 |     180 MB |
```

→ 快照完整可用，4,252 個 key、revision 417,136。**通過。**
注意：作業端原生 Go 二進位（etcdctl/etcdutl v3.5.x、v3.6.x）在本機直接執行會 SIGSEGV／runtime fatal（host 层問題，非快照問題），故改以 `quay.io/coreos/etcd:v3.5.21` docker 容器執行。【不確定】是本機核心/glibc 相容性還是二進位損毀；未深究（超出本包範圍）。

### 3. `snapshot restore` dry-run（還原到容器內暫存 data-dir，未碰 cluster）

```
docker run --rm --entrypoint etcdutl quay.io/coreos/etcd:v3.5.21 \
  snapshot restore /snap/snapshot.db --data-dir /tmp/restore
→ "restored snapshot"（wal/snap/membership 全部重建，RC=0）
```

→ 證明快照**可還原**、etcd 3.7.1 产生的快照向下相容 etcdutl 3.5.21。**通過。**
（資料僅存於 docker 容器內，呼叫結束即丢弃；作業端 tmp 只留 snapshot.db 與二進位下載檔。）

### 4. etcd 健康檢查指令（runbook「驗證」段）

runbook 下達的 `/var/lib/rancher/rke2/bin/etcdctl` 在節點上**不存在**（同 WORKPKG-BA 盤點）。
實際可用路徑：exec 進 etcd static pod（pod 內建 etcdctl），憑證路徑同 runbook 所指：

```
kubectl -n kube-system exec etcd-ip-172-31-8-178 -- etcdctl \
  --endpoints=https://127.0.0.1:2379 \
  --cacert=/var/lib/rancher/rke2/server/tls/etcd/server-ca.crt \
  --cert=/var/lib/rancher/rke2/server/tls/etcd/server-client.crt \
  --key=/var/lib/rancher/rke2/server/tls/etcd/server-client.key \
  endpoint status --write-out=table
→ 單 endpoint、IS LEADER=true、DB SIZE 180 MB、ERRORS 空
endpoint health → "is healthy: successfully committed proposal: took = 11.858792ms"
```

注意：static pod 內無 `sh`，`kubectl exec ... -- sh -c '...'` 會失敗，需直接下 etcdctl。**通過（指令格式修正後）。**

### 5. `rke2 server --cluster-reset` 旗標存在性（SSM，只跑 --help）

```
rke2 server --help | grep ...
→ --cluster-reset                        (default: false)
→ --cluster-reset-restore-path value     Path to snapshot file to be restored
→ --token value / --token-file value     [$RKE2_TOKEN / $RKE2_TOKEN_FILE]
→ --etcd-s3 / --etcd-s3-bucket / --etcd-s3-region / --etcd-s3-* 共 16 個相關旗標
```

→ runbook 步驟 3 的旗標**存在且可用**。**通過（旗標層）。**

### 6. server token 實際位置（SSM，只列檔案不讀內容）

```
ls /etc/rancher/rke2/            → config.yaml, rke2-pss.yaml, rke2.yaml（無 token 檔）
ls /etc/rancher/rke2/token /etc/rancher/rke2/server-token → 皆不存在
ls /var/lib/rancher/rke2/server/ → token（實際位置；agent-token/node-token 符號連結指向它）
config.yaml keys                 → token、write-kubeconfig-mode、tls-san（token 在 config 內）
```

→ **runbook 的 `--token-file=/etc/rancher/rke2/server-token` 路徑錯誤**，正確為 `/var/lib/rancher/rke2/server/token`（或 config.yaml 的 `token:` 欄位）。未讀取、未印出任何 token 內容。

### 7. 两支 DR 腳本 DRY_RUN 全程可跑

```
DRY_RUN=1 bash phase3-dr-cluster-rebuild.sh  → RC=0，步驟 0–5 全部印出
DRY_RUN=1 bash phase3-dr-etcd-restore.sh     → RC=0，步驟 0–7 全部印出
```

→ 腳本骨架可執行、無語法錯誤、DRY_RUN 模式不觸發任何破壞性操作。**通過。**

### 8. S3 快照 bucket 實際狀態

```
aws s3 ls s3://hwyuan-rke2-etcd-snapshots/ → NoSuchBucket（bucket 不存在）
aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive
→ 2026-12-16 14:03:19  179626016  etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995（僅 1 份）
```

→ runbook 與腳本預設的 `ETCD_BUCKET=hwyuan-rke2-etcd-snapshots` **與實際不符**。

### 9. Secrets Manager 內容（只列名稱，未讀任何 Secret 值）

```
aws secretsmanager list-secrets --region us-west-2
→ rds!db-28770060-0b68-45a6-9d84-86460a04dbf8
→ hwyuan/cloudflare-dns-token
```

→ **無 server-token Secret、無跨 Region 複寫副本**；runbook 步驟 1 目前必然失敗。

### 10. Terraform 目錄

```
TF_DIR 預設 /home/ubuntu/hwyuan/infra → 不存在
實際：/home/ubuntu/hwyuan/hwyuan-infra/terraform/{dns, lab, lab-cluster, modules}
```

→ rebuild 腳本的 `TF_DIR` 預設錯誤，需以環境變數覆蓋（腳本已有此機制）。

### 11. 節點上快照排程

```
crontab -l → no crontab for root
/etc/cron.d/ → 只有 e2scrub_all、sysstat
systemctl list-timers | grep snap → 無
rke2 etcd-snapshot 子命令 → save/delete/ls/prune（無 restore，同 WORKPKG-BA）
config.yaml 無任何 etcd-s3 欄位
```

→ **每小時快照 cron 未安裝、etcd-s3 未在節點 config 啟用**；目前 S3 上只有 BA 那次手动快照。

## 發現的文件錯誤（需後續修正，本包未改 runbook）

| # | 位置 | 錯誤 | 實際 |
|---|---|---|---|
| 1 | runbook 前置條件／腳本 `ETCD_BUCKET` 預設 | `s3://hwyuan-rke2-etcd-snapshots/` | bucket 不存在；Lab 實際為 `hwyuan-lab-artifacts-175827184138`（前綴 `etcd/<host>/`） |
| 2 | runbook 步驟 3／脚本步驟 4 | `--token-file=/etc/rancher/rke2/server-token` | 該路徑不存在；正確為 `/var/lib/rancher/rke2/server/token` 或 config.yaml `token:` |
| 3 | runbook 步驟 3 | `--cluster-reset-restore-path=s3://<bucket>/<檔名>.snap` | RKE2 官方文件：S3 快照还原時 restore-path **只給檔名**，另加 `--etcd-s3 --etcd-s3-bucket ...` 旗標；且 rke2 原生快照檔名**無 `.snap` 副檔名**（如 `etcd-verify-ip-172-31-8-178-1797400995`）。【不確定】rke2 是否接受完整 s3:// URL——官方文件未提及，演練時需實測 |
| 4 | rebuild 腳本 `TF_DIR` 預設 | `/home/ubuntu/hwyuan/infra` | 不存在；實際為 `hwyuan-infra/terraform/`（子目錄 lab／lab-cluster 需確認哪個是叢集層） |

另：rebuild 腳本步驟 4 的租戶網站 URL 與 Argo CD 驗證在 Lab 目前會全部失敗（Argo CD 未部署、URL 不可達）——這是 Lab 狀態問題非腳本錯誤，但 3.8 演練前需先補 Argo CD bootstrap（见 `lab/ARGOCD-BOOTSTRAP.md`）。

## 未實測項目與所需前置（11 項）

| # | 項目 | 原因 | 所需前置 |
|---|---|---|---|
| 1 | `rke2 server --cluster-reset` 實際執行 | 破壞性（會重置整個 etcd），任務明令禁止 | 可丟棄環境或正式環境＋營運者雙重確認；先做 EBS 快照保留現場 |
| 2 | S3 restore-path 完整語法（s3:// vs 檔名+旗標） | 同上，需實際 cluster-reset 才能驗證 | 同上；並先在節點 config.yaml 啟用 etcd-s3 |
| 3 | Velero restore | 0 個 Velero 備份；作業端無 velero CLI | 先建 BackupStorageLocation＋排程備份，產生至少 1 個備份；安裝 velero CLI |
| 4 | server token 跨 Region 副本驗證 | Secrets Manager 無任何 server-token Secret | 將 `/var/lib/rancher/rke2/server/token` 值存入 Secrets Manager（经 SSM 交付，不落 repo），設 CRR/跨 Region 複寫 |
| 5 | Terraform destroy／apply | 明令禁止 | 可丟棄環境＋雙重確認 |
| 6 | Argo CD bootstrap→Healthy 驗證 | Lab 未部署 Argo CD | 先完成 Argo CD 部署（lab/ARGOCD-BOOTSTRAP.md 路徑） |
| 7 | 租戶網站可達性驗證 | URL 不可達、無租戶部署 | 先部署租戶測試站 |
| 8 | 每小時快照 cron＋24 份保留 | 節點無 cron/timer | 安裝 cron（BA 已給指令）；属控制節點持續性變更，需另行核准 |
| 9 | etcd-s3 節點組態 | config.yaml 無 etcd-s3 欄位 | 写入 etcd-s3: true、bucket、region（IAM role 或 secret）；需重啟 rke2-server，屬持續性變更 |
| 10 | 還原後「物件仍在」比對 | 需先有 1（cluster-reset 實際執行） | 同 1 |
| 11 | RTO／RPO 實測數值 | 需完整走過 3.8／3.9 演練 | 同 1＋5＋6＋7 |

## 安全備註

- 全程未讀取、未印出任何 server token／Secret 內容（Secrets Manager 只 list 名稱）。
- restore dry-run 在 docker 容器內完成，容器刪除後無殘留；作業端 tmp（`~/.hermes/profiles/mian/cache/scratch/bq-dr/`）僅含快照副本與公開二進位，24h 後由 scratch 機制自動清理。
- 未對 Lab 叢集做任何寫入操作（kubectl 只有 get/exec 唯讀指令）。
