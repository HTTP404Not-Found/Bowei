# WORKPKG-IO — 0.24 etcd 快照自動上傳 S3：RKE2 原生 etcd-s3 設定落地（SSM 改 config.yaml＋重啟）

> 日期：2026-12-16（UTC 08:54–10:02，CST 16:54–18:02）
> 控制節點：`i-089739bd5c907ece9`（hwyuan-control，172.31.8.178，us-west-2c）
> KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`｜AWS_PROFILE：`hwyuan`
> 範圍：SSM 改 `/etc/rancher/rke2/config.yaml`（etcd-s3 系列）、重啟 `rke2-server`、驗證自動快照上 S3、本檔（新檔）
> 限制遵守：先 SSM 備份 config.yaml 才修改；未刪除或搬移任何檔案（僅新增備份檔與本檔）；未寫入任何金鑰／token（S3 憑證走執行個體角色 IMDS，config 內無任何 access key）；SSM 指令全部一次成功（零重試）

## 一、結論

**已完成並通過端到端驗證。** 透過 SSM 在控制節點 `/etc/rancher/rke2/config.yaml` 備份後追加 etcd-s3 系列設定，重啟 `rke2-server` 後，**第一份自動快照已於 10:00:00 UTC cron 準時產生並上傳 S3 成功**（§2.6）：

- 追加設定：

```yaml
etcd-s3: true
etcd-s3-bucket: hwyuan-lab-artifacts-175827184138
etcd-s3-region: us-west-2
etcd-s3-folder: etcd/ip-172-31-8-178
etcd-s3-retention: 24
etcd-snapshot-schedule-cron: "0 * * * *"
```

- 流程沿用 WORKPKG-GI 已驗證前例：SSM 備份 → guard 檢查無既有同名 key → 追加 → 節點端 `yaml.safe_load` 驗證 → `systemctl restart rke2-server` → 健康檢查。
- 設計決策：
  - **不設 `etcd-s3-endpoint`／`etcd-s3-skip-ssl-verify`**：目標為 AWS 原生 S3（預設 endpoint `https://s3.amazonaws.com`，憑證有效），無需 skip-ssl-verify；重啟後日誌實證 rke2 以此 endpoint 建立 S3 client 並通過 bucket 檢查（§2.4）。
  - **不寫任何 access key／secret key**：rke2 走執行個體角色（`LabInstanceProfile`，IMDS）取得 S3 憑證；「S3 bucket exists」檢查通過即證明憑證鏈有效。符合「不寫入金鑰」限制。
  - **folder 沿用 `etcd/ip-172-31-8-178`**：與 WORKPKG-BA 手動快照同 prefix，S3 retention 修剪範圍一致，自動與手動快照統一管理。
  - **cron `0 * * * *`（每小時整點）**：符合 0.24 DoD「每小時快照」；RKE2 原生排程，取代 `lab/ETCD-SNAPSHOT-TEST.md` 建議的自建 crontab 方案。
  - `etcd-s3-retention: 24`：S3 保留 24 份（DoD）；本地快照保留仍為預設 5 份（`etcd-snapshot-retention` 未設，日誌實證 retention=5 已套用本地）。
- 重啟後集群健康：5/5 節點 Ready、控制面 static pods（etcd／apiserver／controller-manager／scheduler）全 Running、`journalctl -u rke2-server -p err` 無項目、NRestarts=0。
- 重啟前風險評估（見 §2.5）：備份 sha256 一致、YAML 驗證通過、原狀態 active、磁碟剩餘 15G → 判定低風險，才執行重啟（符合「若有風險就不重啟」門檻）。

## 二、證據

### 2.1 改造前現況（SSM `a158fda7-efd4-42fa-9282-ad707f150de4`，IO-recon，Status=Success，RC=0）

```
rke2 version v1.37.3+rke2r1
config.yaml 423 bytes，sha256 469e3dcb…c2045，無任何 etcd-s3／etcd-snapshot key
既有備份（保留未動）：
  config.yaml.bak-cf-20261216-065507（86 bytes）
  config.yaml.bak-gi-20261216-080328（293 bytes，WORKPKG-GI 前例）
本地快照目錄：僅 BA 手動快照 etcd-verify-ip-172-31-8-178-1797400995（179,626,016 bytes）
rke2-server：active，NRestarts=0，ActiveEnterTimestamp 08:18:21 UTC
磁碟 /：29G 總、14G 用、15G 剩（48%）
rke2 etcd-snapshot save --help 確認 (db) 旗標全集（--etcd-s3、--etcd-s3-bucket、--etcd-s3-region、
  --etcd-s3-folder、--etcd-s3-retention、--etcd-s3-skip-ssl-verify 等）→ config.yaml 可用同名 key
S3 baseline（本機 hwyuan profile）：etcd/ip-172-31-8-178/ 僅 1 個物件（BA 手動快照，179,626,016 bytes）
```

### 2.2 備份＋修改＋重啟（SSM `34fe77e8-4bd6-404c-8321-a76eda926157`，IO-config-restart，Status=Success，RC=0）

- 備份：`cp -a /etc/rancher/rke2/config.yaml /etc/rancher/rke2/config.yaml.bak-io-20261216-090022`
- sha256 前後一致：`469e3dcbb166e7245972482a78a530ac74fb7e65941bec60b1fa825c547c2045`（原檔＝備份檔）
- Guard：`grep -qE '^etcd-s3'` 無命中（無既有同名 key）→ 通過才追加
- 追加 diff：

```diff
--- config.yaml.bak-io-20261216-090022
+++ config.yaml
@@ -15,3 +15,9 @@
 kube-scheduler-arg:
   - "bind-address=0.0.0.0"
 etcd-expose-metrics: true
+
+etcd-s3: true
+etcd-s3-bucket: hwyuan-lab-artifacts-175827184138
+etcd-s3-region: us-west-2
+etcd-s3-folder: etcd/ip-172-31-8-178
+etcd-s3-retention: 24
+etcd-snapshot-schedule-cron: "0 * * * *"
```

- 節點端 `yaml.safe_load` 驗證通過，6 個 key 值正確：`etcd-s3=True`、`etcd-s3-bucket='hwyuan-lab-artifacts-175827184138'`、`etcd-s3-region='us-west-2'`、`etcd-s3-folder='etcd/ip-172-31-8-178'`、`etcd-s3-retention=24`、`etcd-snapshot-schedule-cron='0 * * * *'`；原 `token`／`write-kubeconfig-mode`／`tls-san`／`kubelet-arg`／GI 三 key 均保留（本檔不轉錄 token）。
- 重啟：09:00:22 UTC 執行 `systemctl restart rke2-server` → `is-active: active`、`NRestarts=0`、`ActiveEnterTimestamp=Wed 2026-12-16 09:00:46 UTC`。

### 2.3 重啟後集群健康（本機 kubectl，kubeconfig `/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）

```
kubectl get nodes → 5/5 Ready
  ip-172-31-0-41 / ip-172-31-30-184 / ip-172-31-38-199 / ip-172-31-6-23（worker）
  ip-172-31-8-178（control-plane,etcd）
kubectl -n kube-system get pods：
  etcd-ip-172-31-8-178                      1/1 Running 0
  kube-apiserver-ip-172-31-8-178            1/1 Running 0
  kube-controller-manager-ip-172-31-8-178   1/1 Running 0
  kube-scheduler-ip-172-31-8-178            1/1 Running 0
  rke2-snapshot-controller-…                1/1 Running
```

### 2.4 rke2 日誌：etcd-s3 設定生效證據（SSM `eb88c911-f23f-45dd-9251-61dfb980aa4f`，IO-health，Status=Success，RC=0）

`journalctl -u rke2-server --since "09:00:00 UTC"`：

```
09:00:47  Starting managed etcd snapshot ConfigMap controller
09:00:48  Attempting to create new S3 client for endpoint="https://s3.amazonaws.com"
          bucket="hwyuan-lab-artifacts-175827184138" folder="etcd/ip-172-31-8-178"
09:00:48  Checking if S3 bucket hwyuan-lab-artifacts-175827184138 exists
09:00:48  S3 bucket hwyuan-lab-artifacts-175827184138 exists
09:00:48  Adding S3 client to cache
```

- 「S3 bucket exists」＝以執行個體角色憑證通過 head-bucket → IMDS 憑證鏈有效，全程無靜態金鑰。
- `journalctl -u rke2-server -p err --since "09:00:00 UTC"` → **No entries**（零錯誤）。

### 2.5 重啟前風險評估（依「若有風險就不重啟」門檻）

| 檢查項 | 結果 | 判定 |
|---|---|---|
| config.yaml 備份 | `.bak-io-20261216-090022`，sha256 與原檔一致 | ✅ 可回滾 |
| YAML 語法 | 節點端 `yaml.safe_load` 通過 | ✅ |
| 既有同名 key | guard 無命中 | ✅ 無覆蓋風險 |
| rke2-server 原狀態 | active／NRestarts=0 | ✅ |
| 磁碟空間 | 15G 剩餘 | ✅ |
| 前例 | WORKPKG-GI 同流程重啟成功（08:04 UTC） | ✅ |

→ 低風險，才執行重啟。回滾方式：還原 `.bak-io-20261216-090022` 後 `systemctl restart rke2-server`。

### 2.6 自動快照上 S3 驗證（cron `0 * * * *`，首次觸發 10:00:00 UTC）

**端到端成功：第一份自動快照 10:00:04 UTC 開始產生、10:00:06 UTC 上傳 S3 完成。**

節點端日誌（SSM `53c0f2c1-b78c-4bb6-940b-2bda10f1c84d`，IO-snapshot-evidence，Status=Success，RC=0）：

```
10:00:04  created temporary db file …/etcd-snapshot-ip-172-31-8-178-1797415205.part
10:00:05  fetched snapshot endpoint=https://127.0.0.1:2379 size="61 MB"
          took=1.316s etcd-version=3.7.0
10:00:05  saved path=/var/lib/rancher/rke2/server/db/snapshots/etcd-snapshot-ip-172-31-8-178-1797415205
10:00:05  Applying snapshot retention=5 to local snapshots with prefix etcd-snapshot …
10:00:05  Saving etcd snapshot … to S3
10:00:05  Uploading snapshot to s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-snapshot-ip-172-31-8-178-1797415205
10:00:06  S3 upload complete for etcd-snapshot-ip-172-31-8-178-1797415205
10:00:06  Applying snapshot retention=24 to snapshots stored in
          s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-snapshot
10:00:06  ETCDSnapshotFile event: Snapshot … saved on ip-172-31-8-178（local＋s3 各一筆）
```

S3 端（本機 `aws s3 ls --recursive --profile hwyuan` ＋ `head-object`，10:01 UTC）：

```
2026-12-16 18:00:06   61141024 etcd/ip-172-31-8-178/etcd-snapshot-ip-172-31-8-178-1797415205  ← 新（自動）
2026-12-16 14:03:19  179626016 etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995     ← BA 手動快照（保留）

head-object（新物件）：
  ContentLength  61141024（＝本地快照檔大小，完全一致）
  LastModified   Wed, 16 Dec 2026 10:00:06 GMT
  ETag           "651e321ac9e2d9e421f62f3e015bed8c-4"（multipart 4 段）
  SSE            AES256
```

驗證後健康確認（10:01 UTC）：

```
kubectl get nodes → 5/5 Ready
rke2-server → active，NRestarts=0，ActiveEnterTimestamp 09:00:46 UTC
journalctl -u rke2-server --since "09:59:00 UTC" -p err → No entries
```

重現指令：

```bash
# S3 端（本機）
aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive --profile hwyuan --region us-west-2
aws s3api head-object --bucket hwyuan-lab-artifacts-175827184138 \
  --key etcd/ip-172-31-8-178/etcd-snapshot-ip-172-31-8-178-1797415205 \
  --profile hwyuan --region us-west-2
# 節點端（SSM）
journalctl -u rke2-server --since "10:00:00 UTC" --no-pager | grep -iE 'snapshot|s3'
```

備註：

- 自動快照 61,141,024 bytes vs BA 手動快照 179,626,016 bytes（06:03 UTC）：大小差異【不確定】，推測與兩次快照間 etcd DB compaction／舊物件（chaos 測試殘留 Completed pods 等）清理有關；兩者皆為有效快照，新物件大小與本地檔完全一致。
- S3 retention=24 修剪已生效（日誌實證）；超過 24 份時 rke2 會自動刪除最舊的 `etcd-snapshot` prefix 物件——這是設定 retention 的預期行為。本次驗證時未刪除任何既有快照：BA 手動快照（`etcd-verify` prefix）不在修剪範圍內，本地與 S3 均完整保留。
- 本地 retention=5 同樣只套用在 `etcd-snapshot` prefix，BA 的 `etcd-verify` 本地檔亦保留。

## 三、未解決事項

1. **還原演練仍未做**：`rke2 etcd-snapshot` 無 restore 子命令；用 S3 快照還原需 etcdctl 或手動流程（0.24 其他 DoD 項，不在本包範圍）。
2. **etcd 資料卷每日 EBS 快照（DLM）／server token 跨 Region 複寫（CRR）**：0.24 其餘未完成項，不在本包範圍。
3. **無客戶端加密**：rke2 原生 S3 路徑無 age/gpg 加密選項；快照含 K8s Secrets 等敏感資料，目前僅靠 S3 SSE-S3（AES256）＋bucket 不公開（PublicAccessBlock 全 True）保護。若需加密，須走 etcdctl＋age 方案（WORKPKG-BA §腳本修正建議方案 B）。
4. **備份檔留存**：節點上現有 3 份 config.yaml 備份（`.bak-cf-…`／`.bak-gi-…`／`.bak-io-…`），依限制未刪除。
5. **BACKLOG 狀態更新**：本包僅動節點設定與本檔，未改 `docs/BACKLOG.md`；0.24「每小時快照上 S3、保留 24 份」已驗證完成，建議主流程標記。
6. **下一份自動快照**：11:00:00 UTC 會自動產生第二份；若需確認持續性，可於其後重跑 §2.6 重現指令。
