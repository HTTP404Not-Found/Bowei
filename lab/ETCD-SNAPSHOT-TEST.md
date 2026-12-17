# etcd 快照上傳 S3 測試記錄（任務 0.24 部分項目）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（UTC 06:03 執行快照）
執行者：WORKPKG-BA
結論：**成功**。RKE2 原生 `rke2 etcd-snapshot save --s3` 完成快照＋上傳，S3 物件已驗證（大小與本地快照一致）。repo 腳本 `hwyuan-infra/scripts/etcd-snapshot-s3.sh` 在此節點**無法直接執行**（見下方盤點）。

## 環境

| 項目 | 值 |
|---|---|
| 控制節點 | hwyuan-control（i-089739bd5c907ece9，172.31.8.178／公網 44.251.163.29） |
| RKE2 版本 | v1.37.3+rke2r1（etcd 單節點，資料卷 538M） |
| etcd 程序 | 原生进程 `etcd --config-file=/var/lib/rancher/rke2/server/db/etcd/config`（非容器） |
| Bucket | s3://hwyuan-lab-artifacts-175827184138（us-west-2） |
| Bucket 安全 | 預設加密 AES256（SSE-S3）✓；PublicAccessBlock 四項全 True ✓ |
| 執行通道 | AWS SSM SendCommand（AWS-RunShellScript）；憑證＝執行個體 LabInstanceProfile（IMDS），**全程無靜態金鑰** |

## 節點工具鏈盤點（SSM 實測）

| 工具 | 狀態 |
|---|---|
| `/var/lib/rancher/rke2/bin/etcdctl` | ❌ 不存在（bin 目錄只有 containerd、containerd-shim-runc-v2、crictl、ctr、kubectl、kubelet、runc） |
| etcd 二進位 | ✓ `/usr/local/bin/etcd` |
| `etcdctl`（PATH） | ❌ 無 |
| `aws` CLI | ❌ 未安裝 |
| curl / bash / python3 / tar / xz | ✓ 均有；unzip ❌ 無 |
| `rke2 etcd-snapshot save` | ✓ **存在**，且支援完整 S3 選項（`--s3`、`--s3-bucket`、`--s3-region`、`--s3-folder`、`--s3-retention`、`--s3-access-key` 等；金鑰環境變數可留空改用執行個體角色） |
| `rke2 etcd-snapshot` 子命令 | save／delete／ls／prune（**無 restore**） |

→ 腳本的两个前提（etcdctl 路徑、節點上有 aws CLI）都不成立；`rke2 etcd-snapshot save` 透過本地 supervisor endpoint（預設 `https://127.0.0.1:9345`）操作 etcd，**不需要 etcdctl**，為本節點唯一可直接走的路徑。

## 執行步驟（可重現）

1. SSM send-command 至 i-089739bd5c907ece9，執行：

```bash
rke2 etcd-snapshot save \
  --s3 --s3-bucket hwyuan-lab-artifacts-175827184138 \
  --s3-region us-west-2 \
  --s3-folder etcd/ip-172-31-8-178 \
  --s3-retention 24 \
  --name etcd-verify
```

2. 本機（作業端）驗證：

```bash
aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive --region us-west-2
aws s3api head-object --bucket hwyuan-lab-artifacts-175827184138 \
  --key etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995 \
  --region us-west-2
```

## 結果與證據

- SSM 指令 RC=0；節點日誌：`Snapshot etcd-verify-ip-172-31-8-178-1797400995 saved.`（出現兩次：本地保存＋S3 上傳）
- 本地快照：`/var/lib/rancher/rke2/server/db/snapshots/etcd-verify-ip-172-31-8-178-1797400995` — **179,626,016 bytes**（171.3 MiB）；本地保留機制預設 5 份（`--snapshot-retention` 未改）
- S3 物件：`etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995`
  - 大小 **179,626,016 bytes**（與本地快照完全一致）
  - LastModified：2026-12-16 06:03:19 GMT
  - ETag：`"dad98b965c84cba6b42c3834c7bcf926-11"`（multipart，11 段）
- S3 保留：`--s3-retention 24`（對應 0.24 DoD「保留 24 份」；snapshotter 會自动修剪超出保留數的舊 S3 快照）
- 耗時：整支指令（快照＋上傳）約 1 分鐘內完成

## 安全備註

- 全程未使用、未寫入任何靜態金鑰（SSM＋執行個體角色）。
- 快照內容為完整 etcd 資料（含 K8s Secrets 等敏感資料）：**無客戶端加密**；僅依賴 S3 端 SSE-S3（AES256）保護。`rke2 etcd-snapshot` 原生路徑沒有 age/gpg 客戶端加密選項（腳本的 `AGE_RECIPIENT` 邏輯僅存在於 etcdctl 方案）。
- Bucket 無公開讀取（PublicAccessBlock 全 True）。
- 本地快照留存在控制節點（171 MB，磁碟剩餘 17G，由 retention 5 自動管理），未手動刪除。

## 與 repo 腳本（etcd-snapshot-s3.sh）的差異

| 腳本前提 | 節點實際 | 影響 |
|---|---|---|
| `ETCDCTL=/var/lib/rancher/rke2/bin/etcdctl` | 不存在 | `snapshot save`／`snapshot status` 步驟無法執行 |
| `aws s3 cp` 上傳 | 無 aws CLI | 上傳步驟無法執行 |
| age 加密（可選，AGE_RECIPIENT） | 節點無 age | 可跳過；但 rke2 原生路徑無等價選項 |
| RETENTION=24 本地修剪（bash mapfile） | rke2 `--snapshot-retention`（本地，預設 5）／`--s3-retention`（S3） | 功能等價，參數名不同 |
| 快照健康檢查 `snapshot status` | rke2 原生路徑無等價前置檢查 | 【不確定】原生 save 是否內含完整性驗證；本次上傳後大小與本地一致，可作間接佐證 |

## 後續建議（0.24 DoD  remaining）

1. **每小時 cron**（本次未安裝，屬控制節點持續性變更，超出本測試範圍）：
   ```cron
   5 * * * * rke2 etcd-snapshot save --s3 --s3-bucket hwyuan-lab-artifacts-175827184138 --s3-region us-west-2 --s3-folder etcd/$(hostname -s) --s3-retention 24 --name hourly >> /var/log/etcd-snapshot-s3.log 2>&1
   ```
2. **腳本修正二選一**（見 docs/WORKPKG-BA.md）：改寫為 rke2 原生指令；或在節點安裝 etcdctl＋aws CLI v2 保留原腳本（可保留 age 加密與 `snapshot status` 檢查）。
3. **還原演練**：`rke2 etcd-snapshot` 無 restore 子命令 → 還原需 etcdctl（另行安裝）或手動流程；見 WORKPKG-AA.md 還原演練段落。
4. etcd 資料卷每日 EBS 快照（DLM）、bucket CRR 跨 Region 複寫：另行處理（0.24 DoD 其余項目）。
