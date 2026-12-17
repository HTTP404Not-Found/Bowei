# WORKPKG-JS：etcd 快照上 S3 完整性驗證＋還原演練指令（0.24）

日期：2026-12-16（UTC 09:10–09:17 執行驗證）
執行者：WORKPKG-JS
範圍：唯讀驗證（S3 讀取＋本機 scratch 下載＋docker 內 etcdutl 檢查／restore 至容器內暫存目錄）。**未停任何節點、未在生產 cluster 還原 etcd、未刪除或搬移任何檔案、未寫入任何金鑰。**
前情：WORKPKG-BA 完成手動快照上傳（179,626,016 bytes）；WORKPKG-BQ 完成首次可讀性驗證（`lab/DR-TEST.md`）；0.24 自動快照（每小時 cron）為 WORKPKG-IO 範圍。

> 編號註記：任務單寫「1.24」，但 `plan/docs/tasks.md` 與 `STATUS-MATRIX.md` 中 etcd 快照項目為 **0.24**（1.24 是 generic-app chart）。本包以 0.24 對照 DoD。

## 結論

| 項目 | 狀態 |
|---|---|
| S3 物件可讀（list／head／完整下載） | ✅ 通過（2026-12-16 重驗） |
| 快照檔完整性（大小／MD5／etcdutl status） | ✅ 通過，與 BA 本地快照、BQ 首次驗證**三方一致** |
| 快照可還原（restore 至暫存 data-dir，非破壞性） | ✅ 通過（RC=0，容器內完成後即丢弃） |
| 還原演練指令（文件層） | ✅ 本檔 §3 已寫：非破壞性驗證指令＋正式 cluster-reset 還原程序（含 BQ 發現的 4 處文件錯誤修正） |
| 0.24 DoD「還原成功一次」 | ⚠️ 僅 dry-run／非破壞性層；實際 cluster-reset 為破壞性，未執行（見 §4） |

## 1. 完整性驗證證據（本包實測）

### 1.1 S3 物件（可讀性＋後設資料）

物件：`s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995`

```
aws s3api head-object --bucket hwyuan-lab-artifacts-175827184138 \
  --key etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995 --region us-west-2
```

| 欄位 | 值 | 對照 |
|---|---|---|
| ContentLength | **179,626,016 bytes** | 與 BA 本地快照、BQ 下載一致 ✓ |
| LastModified | 2026-12-16 06:03:19 GMT | 與 BA 記錄一致 ✓ |
| ETag | `"dad98b965c84cba6b42c3834c7bcf926-11"`（multipart，11 段） | 與 BA 記錄一致 ✓ |
| ServerSideEncryption | AES256（SSE-S3） | ✓ |
| VersionId | `06P43VpQo5h4JZWyQVdEQTeTaX2g0xXv` | bucket 版本控制 **Enabled**（額外保護） |
| Metadata | `rke2-cluster-id: d632caf8-290b-4b9c-ad34-e047a7c2b59b`、`rke2-node-name: ip-172-31-8-178`、`rke2-token-hash: 3dc3ac3c12d2` | rke2 上傳時自帶；`rke2-token-hash` 可用來確認快照屬於本 cluster（比對 `/var/lib/rancher/rke2/server/token` 的 sha256 前 12 字元，**不需讀出 token 明文**） |

Bucket 安全（本包重驗）：get-bucket-versioning → Enabled；預設加密 AES256；PublicAccessBlock 四項全 True。

### 1.2 完整下載＋雜湊（S3 → 本機 scratch，唯讀來源）

```
aws s3 cp s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995 ./snapshot.db --region us-west-2
ls -l snapshot.db   → 179,626,016 bytes（171.3 MiB），約 4.3 s 完成
md5sum    snapshot.db → 30c3822fbc0a8480ee0b7400226ef903
sha256sum snapshot.db → 8a2916795bf91b04fe5111fd75ae74a0fae790ec85d0c2ceebb42cc74396b648
```

- MD5 與 BQ 首次驗證（`lab/DR-TEST.md` §1）**完全一致** → S3 物件由 2026-12-16 06:03 上傳至今未變異。
- SHA256 為本包新增基線，供后续工作包（含 WORKPKG-IO 自動快照管線）比對。
- 下載副本僅存於 agent scratch（24h 自動清理），未放入 repo、未寫入任何受版控位置。

### 1.3 `etcdutl snapshot status`（docker，quay.io/coreos/etcd:v3.5.21）

作業端原生 Go 二進位會 SIGSEGV（BQ 已記錄的 host 層問題），故沿用 docker 路徑：

```
docker run --rm --entrypoint etcdutl -v $PWD:/snap quay.io/coreos/etcd:v3.5.21 \
  snapshot status /snap/snapshot.db --write-out=table
```

| HASH | REVISION | TOTAL KEYS | TOTAL SIZE |
|---|---|---|---|
| 80294e66 | 417136 | 4252 | 180 MB |

與 BQ 記錄（`lab/DR-TEST.md` §2）**逐欄一致** → 快照結構完整、可解析。

### 1.4 `snapshot restore` 非破壞性驗證（容器內暫存 data-dir）

```
docker run --rm --entrypoint etcdutl -v $PWD:/snap quay.io/coreos/etcd:v3.5.21 \
  snapshot restore /snap/snapshot.db --data-dir /tmp/restore-test
→ "restored snapshot"（wal／snap／membership 全部重建），RC=0
```

與 BQ §3 結果一致；etcd 3.7.1 产生的快照向下相容 etcdutl 3.5.21。資料僅在容器內，呼叫結束即丢弃，**未碰任何 cluster**。

## 2. 三方一致性總表（完整性結論的依據）

| 驗證點 | BA（2026-12-16 06:03，上傳端） | BQ（2026-12-16 06:3x，首次驗證） | JS（2026-12-16 09:1x，本包重驗） |
|---|---|---|---|
| 大小 | 179,626,016 | 179,626,016 | 179,626,016 ✓ |
| ETag | dad98b96…-11 | （未記錄） | dad98b96…-11 ✓ |
| MD5 | （未記錄） | 30c3822f… | 30c3822f… ✓ |
| HASH／REVISION／KEYS | — | 80294e66／417136／4252 | 80294e66／417136／4252 ✓ |
| restore | — | 通過（RC=0） | 通過（RC=0）✓ |

## 3. 還原演練指令（文件層，供后续執行）

前提提醒（BQ 已實測發現，`lab/DR-TEST.md`「發現的文件錯誤」）：
- `rke2 etcd-snapshot` **無 restore 子命令**（只有 save／delete／ls／prune）→ 還原要用 etcdutl 或 `rke2 server --cluster-reset`。
- 正式還原路徑的快照 bucket 是 `s3://hwyuan-rke2-etcd-snapshots/`（runbook 設計值，**目前不存在**，上線前須先建）；Lab 實際快照在 `s3://hwyuan-lab-artifacts-175827184138/etcd/<host>/`。
- server token 實際位置：`/var/lib/rancher/rke2/server/token`（runbook 寫的 `/etc/rancher/rke2/server-token` **不存在**）。
- rke2 原生快照檔名**無 `.snap` 副檔名**。
- 節點 config.yaml 目前**無任何 etcd-s3 欄位** → `--cluster-reset` 若要直接吃 S3 快照，須在指令上補 `--etcd-s3` 系列旗標，或先下載到本機再給本地路徑（較穩，見下）。

### 3.1 第一級：非破壞性驗證（任何節點／作業端皆可，已完成）

```bash
# 1) 列出快照
aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive --region us-west-2

# 2) 下載（Lab；正式環境換 bucket）
aws s3 cp s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995 ./snapshot.db --region us-west-2

# 3) 完整性（大小＋MD5；基線見 §1.2）
ls -l snapshot.db && md5sum snapshot.db

# 4) 結構驗證（作業端原生二進位會 SIGSEGV，用 docker）
docker run --rm --entrypoint etcdutl -v $PWD:/snap quay.io/coreos/etcd:v3.5.21 \
  snapshot status /snap/snapshot.db --write-out=table

# 5) 可還原性（容器內暫存，不碰 cluster）
docker run --rm --entrypoint etcdutl -v $PWD:/snap quay.io/coreos/etcd:v3.5.21 \
  snapshot restore /snap/snapshot.db --data-dir /tmp/restore-test
```

### 3.2 第二級：單機 etcd 資料還原到暫存 data-dir（仍非破壞性，需 etcdutl）

```bash
# 在控制節點（或任何有 etcdutl 的環境）：先確認快照屬於本 cluster
# 比對 S3 metadata 的 rke2-token-hash（§1.1）與本地 token：
sha256sum /var/lib/rancher/rke2/server/token   # 取前 12 字元，應為 3dc3ac3c12d2

etcdutl snapshot status snapshot.db --write-out=table
etcdutl snapshot restore snapshot.db --data-dir /var/lib/rancher/rke2/server/db/etcd-restore-check
```

### 3.3 第三級：正式還原演練（破壞性：會重置整個 etcd／cluster，**须雙重確認＋先做 EBS 快照保留現場**）

單控制節點 RKE2（本 Lab 架構）标准做法——`--cluster-reset`：

```bash
# 前置：
#  a. 先對 etcd 資料卷建 EBS 快照保留現場
#  b. 快照檔先下載到控制節點本地（節點無 aws CLI，見 WORKPKG-BA 盤點）
#  c. 確認 server token（下方只引用路徑，不印內容）

# 控制節點上：
sudo systemctl stop rke2-server
sudo rke2 server --cluster-reset \
  --cluster-reset-restore-path=/path/to/snapshot.db \
  --token-file=/var/lib/rancher/rke2/server/token
# 成功後（印出 "server cleanly exited" 之類訊號）：
sudo systemctl start rke2-server
```

替代（若已在 config.yaml 啟用 etcd-s3，可让 rke2 直接從 S3 取快照；官方文件：restore-path **只給檔名**，另加旗標）：

```bash
sudo rke2 server --cluster-reset \
  --cluster-reset-restore-path=etcd-verify-ip-172-31-8-178-1797400995 \
  --etcd-s3 --etcd-s3-bucket hwyuan-lab-artifacts-175827184138 --etcd-s3-region us-west-2 \
  --etcd-s3-prefix ...（若快照在資料夾前綴下，前綴處理【不確定】rke2 是否支援，演練時需實測）
```

注意：`--cluster-reset-restore-path=s3://<完整 URL>` 的寫法**未實測**（BQ 發現的文件錯誤 #3）；演練時先試「本地路徑」版（3.3 第一段），S3 直取版列為實驗項。

### 3.4 還原後驗證（3.9 DoD）

```bash
kubectl get nodes -o wide                          # 全部 Ready
kubectl -n kube-system exec etcd-<host> -- etcdctl \
  --endpoints=https://127.0.0.1:2379 \
  --cacert=/var/lib/rancher/rke2/server/tls/etcd/server-ca.crt \
  --cert=/var/lib/rancher/rke2/server/tls/etcd/server-client.crt \
  --key=/var/lib/rancher/rke2/server/tls/etcd/server-client.key \
  endpoint status --write-out=table                # IS LEADER=true、DB SIZE 合理
kubectl get secrets -A | wc -l                     # 與快照 revision 時点的物件規模比對（快照內 4,252 keys）
# 租戶網站可達性（需先有租戶部署＋Argo CD，見 WORKPKG-BQ 未實測項 #6/#7）
```

## 4. DoD 對照（tasks.md 0.24，本包相關部分）

| DoD 項目 | 狀態 |
|---|---|
| 快照出現在 S3、保留 24 份 | ⚠️ 单次手动快照已驗證（本包三方一致）；每小時 cron＋24 份保留屬 WORKPKG-IO（0.24 自動快照） |
| 用 S3 快照還原成功一次 | ⚠️ 非破坏性層通過（§1.4、§3.1–3.2 指令就緒）；正式 cluster-reset 為破壞性，未執行 |
| etcd 資料卷每日 EBS 快照／CRR | ❌ 未做（其他工作包範圍） |

## 5. 未解決事項

1. **正式 cluster-reset 還原演練未執行**（破壞性，任務限制禁止停節點／重置 etcd）；執行前需：可丟棄環境或正式環境＋營運者雙重確認、先建 EBS 快照保留現場。指令已就緒（§3.3）。
2. **`--cluster-reset-restore-path` 的 S3 直取語法未實測**（檔名＋旗標 vs 完整 s3:// URL；且快照在 `etcd/<host>/` 前綴下，rke2 是否支持前綴【不確定】）。
3. **runbook／腳本 4 處錯誤仍未修**（BQ 發現，本包范围僅寫本檔，未改 `docs/runbooks/etcd-restore.md` 與 `hwyuan-operators/tests/phase3-dr-etcd-restore.sh`）：bucket 名稱、token 路徑、restore-path 語法、TF_DIR。
4. **WORKPKG-IO（0.24 自動快照）尚未產出文件**（本包執行時 `docs/` 尚無 WORKPKG-IO.md）；cron 安裝後，本包 §1.2 的 MD5/SHA256 基線方法可直接套用到新快照。
5. 快照**無客戶端加密**（僅 SSE-S3），含 K8s Secrets 敏感資料；若要求客戶端加密，需走 WORKPKG-BA 方案 B（etcdctl＋age）。
6. 作業端原生 etcdutl 二進位 SIGSEGV（host 層問題，BQ 已記錄）；本包沿用 docker 路徑規避，根因未深究。
7. 任務單編號「1.24」與矩陣實際的「0.24」不一致（1.24 為 generic-app chart）；本包以 0.24 對照，矩陣回收時請註明。

## 產出檔案

- `docs/WORKPKG-JS.md`（本檔，唯一寫入檔）

## 安全備註

- 全程未讀取、未印出任何 server token／Secret 內容；token 僅以路徑與 sha256 前 12 字元（rke2-token-hash 比對）引用。
- 未使用任何靜態金鑰（作業端為既有 assumed-role；S3 操作全唯讀）。
- restore 驗證全部在 docker 容器內暫存目錄完成，容器删除後無殘留；本機下載副本僅在 agent scratch（24h 自動清理）。
- 未刪除、未搬移任何檔案；未對 Lab 叢集做任何寫入。
