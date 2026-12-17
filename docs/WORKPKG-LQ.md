# WORKPKG-LQ：3.9 etcd 還原演練 dry-run 驗証

> 執行：2026-12-16（CST 17:50–18:00）｜範圍：唯讀驗証＋`DRY_RUN=1` 腳本演練＋本檔。
> 前情：`docs/runbooks/etcd-restore.md` v1.3（JJ 複驗版）、WORKPKG-BA（快照上傳）、WORKPKG-HL（Velero restore 實測）、WORKPKG-BQ／CC（文件端修正）、WORKPKG-LI（rebuild 腳本修正）。
> 安全邊界：**未執行任何真還原**（無 cluster-reset、無 EBS 快照建立、無 SSM 寫入指令——SSM 只跑 grep 唯讀）、**未刪除或搬移任何檔案**、**未寫入任何金鑰**（Secrets Manager 只 list 名稱、未讀任何 Secret 值）、本包唯一寫入檔案＝`docs/WORKPKG-LQ.md`（腳本與 runbook 均未修改）。同一步驟失敗 3 次即停手：全程無步驟失敗。

## 一、結論摘要

| 項目 | 狀態 |
|---|---|
| `phase3-dr-etcd-restore.sh` 語法＋`DRY_RUN=1` 全程 | ✅ `bash -n` 通過；DRY_RUN RC=0，步驟 0–7 全部印出（16 個 STEP），無破壞性操作觸發 |
| `etcd-snapshot-s3.sh` 語法 | ✅ `bash -n` 通過（但兩前提在 Lab 節點不成立，見 §五） |
| 腳本還原步驟 vs 現況比對 | ⚠️ **8 處不符**（CC 未解事項仍在：bucket 預設、cluster-reset 語法、token 路徑；另發現 5 處新問題，見 §四） |
| runbook v1.3 步骤 vs 現況 | ✅ 大致同步（IO/JJ 已落地 etcd-s3）；每小時自動上傳首份仍【待實測】 |
| 3.9 完整演練可執行性 | 🔴 仍不可（無獨立 etcd 資料卷、無 server-token Secret、cluster-reset 屬破壞性）；本包僅完成 dry-run 驗証 |
| 作業端 AWS 憑證 | ✅ 已恢复（HL 回報的 voclabs token 失效問題解除：`sts get-caller-identity` 成功，account 175827184138） |

## 二、dry-run 執行結果

```
bash -n phase3-dr-etcd-restore.sh          → RC=0
DRY_RUN=1 bash phase3-dr-etcd-restore.sh   → RC=0，69 行輸出、16 個 STEP（步驟 0–7 全印出）
bash -n /home/ubuntu/hwyuan/hwyuan-infra/scripts/etcd-snapshot-s3.sh → RC=0
```

DRY_RUN 模式下 `run()` 只印指令不執行、`confirm()` 直接跳過——與 BQ 結論一致：腳本骨架可執行、無語法錯誤。DRY_RUN 輸出中可清楚看到 §四 各項與現況不符的指令（bucket、`.snap`、token 路徑、舊租戶 IP）被原樣印出。

## 三、現況基線（本包唯讀實測，2026-12-16 CST 17:56–17:58）

| 項目 | 實測值 | 指令 |
|---|---|---|
| 作業端 AWS 身分 | assumed-role voclabs，account 175827184138 | `aws sts get-caller-identity` |
| 叢集節點 | **5 台全 Ready**（1 control-plane/etcd＋4 worker，含新節點 ip-172-31-6-23），v1.37.3+rke2r1 | `kubectl get nodes` |
| etcd 健康 | 單成員 `etcd-ip-172-31-8-178`，3.7.1，IS LEADER=true，DB 61 MB，ERRORS 空（runbook「驗證」段指令格式） | static pod exec `etcdctl endpoint status` |
| 控制節點 etcd-s3 組態 | `etcd-s3: true`、bucket `hwyuan-lab-artifacts-175827184138`、region `us-west-2`、folder `etcd/ip-172-31-8-178`、retention 24（5 欄位都在） | SSM `grep etcd-s3 /etc/rancher/rke2/config.yaml`（唯讀） |
| S3 快照清單 | `etcd/` 前綴僅 **1 份**（14:03 CST 手動上传 `etcd-verify-…-1797400995`）；17:58:15 複驗 18:00 首份自動上傳**尚未出現** | `aws s3 ls --recursive` |
| 正式 bucket | `hwyuan-rke2-etcd-snapshots` 仍 **NoSuchBucket** | `aws s3 ls` |
| Secrets Manager | 5 個 Secret（rds!db-…、cloudflare-dns-token、cognito-ops-admin-client、traefik-admin-basic-auth、eso-iy-test）——**無 server-token Secret、無跨 Region 副本** | `aws secretsmanager list-secrets`（只列名稱） |
| 控制節點資料卷 | 僅根卷 `vol-0c296ee4c6f3224c4`（**無 tag**）＋1 個 monitoring PVC 卷；**無 `hwyuan-etcd` tag 之獨立 etcd 資料卷** | `aws ec2 describe-volumes`（filters：attachment.instance-id） |
| Velero | CLI 存在（`/usr/local/bin/velero`）；**2 份備份**：`bs-demo-backup`、`bs-src-backup`（各約 3h）——BQ「0 個備份」之記錄已過時 | `velero backup get` |
| Argo CD | `kubectl -n argocd get applications` → **無任何 Application 資源**（與 BA 觀察一致：無 App-of-Apps 管理 repo） | `kubectl get applications` |
| 租戶網站 URL | 腳本寫死舊 IP：`44.247.27.229:30080`／`184.35.35.55:30081` → **000 FAIL**；新權威 IP：`16.147.49.51:30080`／`54.184.57.55:30081` → **200 OK** | `curl -m 6` |
| 控制節點instance | `i-089739bd5c907ece9` 仍有效、SSM 可達（腳本 CONTROL_INSTANCE 預設值**無需改**） | SSM send-command（唯讀 grep） |

## 四、`phase3-dr-etcd-restore.sh` 與現況不符清單（8 處；本包未改腳本）

| # | 位置 | 現況不符 | 應為（依据） |
|---|---|---|---|
| 1 | L29 `ETCD_BUCKET` 預設 `hwyuan-rke2-etcd-snapshots` | 該 bucket 不存在（本包 17:57 複驗 NoSuchBucket） | Lab 實際 `hwyuan-lab-artifacts-175827184138`；且 L61／L78 的 `aws s3 ls s3://$ETCD_BUCKET/` **未含前綴**，Lab 快照在 `etcd/ip-172-31-8-178/` 子前綴下，需一併修正（runbook 前置條件／步驟 2；CC 未解事項） |
| 2 | L94–95 echo 之 cluster-reset 指令 | `--cluster-reset-restore-path=s3://<bucket>/<檔名>.snap` | 官方用法：restore-path **只給檔名**（無 `.snap` 副檔名）＋`--etcd-s3 --etcd-s3-bucket --etcd-s3-region` 旗標（runbook 步驟 3；CC 未解事項）。【不確定】s3:// 完整 URL 是否可行，演練時實測 |
| 3 | L97 SSM commands 同上述語法 | 同 #2 | 同 #2 |
| 4 | L95／L97 `--token-file=/etc/rancher/rke2/server-token` | 該路徑不存在（BQ 實查；本包未重測節點檔案） | `/var/lib/rancher/rke2/server/token` 或 config.yaml `token:` 欄位（CC 未解事項） |
| 5 | L30–31 `SERVER_TOKEN_SECRET` 占位符＋`REGION_BACKUP=us-west-2`【推定】 | Secrets Manager **無任何 server-token Secret**（本包 17:57 複驗）→ 步驟 1 必然失敗 | 前置缺口：先將 token 存入 Secrets Manager（經 SSM 交付、不落 repo）並設跨 Region 複寫；runbook 步驟 1 同受限 |
| 6 | L115 etcd 健康檢查 | (a) pod 內 `etcdctl` **未帶憑證旗標**（static pod 內需顯式 `--cacert/--cert/--key`，BQ 實測格式）；(b) pod 名以**作業端** `hostname -I` 推導（作業端非控制節點，必失敗）；(c) `2>/dev/null \|\| echo` 掩蓋錯誤 | 改用 runbook「驗證」段格式（本包即以其實測通過：單成員、LEADER、healthy） |
| 7 | L118 租戶網站寫死舊 IP | `44.247.27.229:30080`／`184.35.35.55:30081` 實測 000 FAIL；新權威 IP 實測 200 | 同 LI 在 rebuild 腳本的修法：改 DNS 端點或 GG §2.1 權威 IP（`16.147.49.51:30080`／`54.184.57.55:30081`），並註明重建後 IP 變動、以 `aws ec2 describe-instances` 為準 |
| 8 | 步驟 3 EBS 快照（tag `hwyuan-etcd`）＋步驟 5／6 Velero／Argo CD 假設 | Lab 控制節點**無獨立 etcd 資料卷、無任何 etcd tag 卷**（本包 describe-volumes 實測）→ 步驟 3 空操作（腳本註解已自承）；Velero 現有 2 份備份可用（比 BQ 時點改善）；Argo CD Applications 為 0 → 「與租戶對齊」驗證為空 | Lab 只能 dry-run；正式環境才有效。Velero 路徑之實測已由 HL 完成（backup 9s＋restore 6s） |

**結論**：腳本「骨架」可用（DRY_RUN RC=0），但「內容」仍停在 BQ 發現錯誤之前的版本——CC 標註的腳本端未解事項（L29、L94–97）**全部仍在**，另新增 #5–#8 四處。演練前必須先修，否則 DRY_RUN=0 時步驟 1、2、4 都會失敗或執行錯誤指令。

## 五、`etcd-snapshot-s3.sh`（0.24 腳本）與現況

| 項目 | 現況 |
|---|---|
| 前提 1：`/var/lib/rancher/rke2/bin/etcdctl` | **節點上不存在**（BA／BQ 實查；bin 只有 containerd、crictl、ctr、kubectl、kubelet、runc） |
| 前提 2：節點有 aws CLI | **無**（BA 實查）→ L83 `aws s3 cp` 在節點上跑不動 |
| Lab 實際路徑 | 已改用 **rke2 原生 etcd-s3 管線**（config.yaml 5 欄位，本包 SSM 複驗在案）；BA 以 `rke2 etcd-snapshot save --s3` 完成单次上傳。本腳本在 Lab 已被原生管線**取代** |
| 金鑰布局差異 | 腳本 `etcd/<host>/<timestamp>/file.db` ≠ 原生 `etcd/ip-172-31-8-178/<原生檔名>`（無 `.db`／`.snap` 副檔名） |
| BA 修正建議（方案 A：改呼叫 `rke2 etcd-snapshot save --s3`；方案 B：節點裝 etcdctl＋aws CLI） | 仍待決策，腳本未修改（本包同樣未改——超出範圍） |

## 六、3.9 完整演練前置缺口（更新版，接替 DR-TEST 11 項清單中已變化者）

| 缺口 | 狀態變化（本包） |
|---|---|
| server-token Secret＋跨 Region 複寫 | ❌ 仍無（Secrets Manager 複驗）——判準 1 無法通過 |
| 每小時自動快照首份出現 | ⏳ 【待實測】：cron `0 * * * *` 17:00 生效，17:58:15 複驗仍未出現（預估 18:00 CST 首次觸發）——需回填 runbook／本檔 |
| 節點 etcd-s3 組態 | ✅ 已落地（IO，JJ 複驗；本包再複驗 5 欄位） |
| Velero ≥1 份備份 | ✅ 已满足（`bs-demo-backup`、`bs-src-backup`）；排程備份 `daily-backup` 03:00 UTC 實際觸發仍未驗（GZ／HL 未解事項） |
| 作業端 AWS 憑證 | ✅ 已恢复（HL 未解事項 2 解除） |
| 可丟棄環境＋營運者確認（cluster-reset） | ❌ 不变——Lab 無獨立 etcd 資料卷，真還原不可行亦不允许 |
| Argo CD Application 對齊驗證 | ⚠️ Lab 無 Application 資源（判準「Argo CD 與租戶對齊」在 Lab 為空轉） |
| 租戶網站可達性 | ✅ 新权威 IP 200（但腳本寫死舊 IP，見 §四 #7） |
| RTO／RPO 實測 | ❌ 仍不可（需完整 cluster-reset 演練）；Velero 路徑已有 HL 之 9s／6s 局部數據 |

## 七、未解決事項

1. **腳本端修正未執行**（本包範圍僅本檔）：§四 8 處需後續工作包處理，建議優先度 #1–#4（CC 未解事項）＞#7（租戶 IP）＞#6（etcd 健康指令）＞#5（token Secret，屬前置建設非腳本）。
2. **每小時自動快照首份【待實測】**：18:00 CST 後需 `aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive` 回填（runbook 步驟 2 之【待實測】標記）。
3. **server-token Secret 跨 Region 複寫**：3.9 判準 1 硬前置，尚无任何環境存在。
4. **`etcd-snapshot-s3.sh` 方案 A／B 決策**：BA 建議仍未定案；Lab 原生管線已運行，若正式環境沿用原生 etcd-s3，本腳本可標記為 deprecated（需營運者確認，本包未動）。
5. **完整 3.9 演練**：需可丟棄環境＋營運者＋使用者雙重確認；本包僅完成 dry-run 驗証，3.9 DoD 不得標完成。
6. `docs/phase3/dr-drills.md`「已知限制（Lab）」聲稱 Velero 0 備份——已被本包實測推翻（2 份），該檔修正不在本包範圍。

## 八、重現指令（全部唯讀，無任何寫入／還原動作）

```bash
export PATH="$HOME/.local/bin:$PATH"
# 1. 腳本 dry-run
bash -n /home/ubuntu/hwyuan/hwyuan-operators/tests/phase3-dr-etcd-restore.sh
DRY_RUN=1 bash /home/ubuntu/hwyuan/hwyuan-operators/tests/phase3-dr-etcd-restore.sh
# 2. AWS 現況（只讀）
aws sts get-caller-identity --profile hwyuan
aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive --profile hwyuan
aws s3 ls s3://hwyuan-rke2-etcd-snapshots/ --profile hwyuan   # 預期 NoSuchBucket
aws secretsmanager list-secrets --region us-west-2 --profile hwyuan --query 'SecretList[].Name' --output text
aws ec2 describe-volumes --region us-west-2 --profile hwyuan \
  --filters "Name=attachment.instance-id,Values=i-089739bd5c907ece9" --query 'Volumes[].{Id:VolumeId,Tags:Tags}'
# 3. 節點 etcd-s3 組態（SSM 唯讀 grep，未印任何 token）
aws ssm send-command --instance-ids i-089739bd5c907ece9 --document-name AWS-RunShellScript --profile hwyuan \
  --parameters 'commands=["grep -E \"etcd-s3\" /etc/rancher/rke2/config.yaml"]'
# 4. 集群與 Velero（唯讀）
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl get nodes
velero backup get
kubectl -n argocd get applications
# 5. 租戶 URL 新舊比對
curl -s -o /dev/null -m 6 -w "%{http_code}\n" http://44.247.27.229:30080/   # 舊，000
curl -s -o /dev/null -m 6 -w "%{http_code}\n" http://16.147.49.51:30080/    # 新，200
```

## 產出檔案

- `docs/WORKPKG-LQ.md`（本檔，唯一寫入）
