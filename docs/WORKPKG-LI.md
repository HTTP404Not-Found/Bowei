# WORKPKG-LI：3.8 叢集重建演練腳本對現況更新＋dry-run

> 日期：2026-12-16（Asia/Taipei）｜依據：`docs/WORKPKG-CC.md` §4.1（腳本端修正交接）、`docs/WORKPKG-BQ.md`／`lab/DR-TEST.md`（4 處差距證據）、`docs/WORKPKG-GG.md` §2.1（節點位址權威值）、`docs/WORKPKG-HL.md`（Velero／Argo CD 現況）。
> 範圍：`hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh`（修改）、`docs/phase3/dr-drills.md`（3.8 已知限制＋修正狀態回填）、本檔（新）。
> 安全邊界：**未執行任何 destroy／重建／cluster-reset**（僅 `bash -n`＋`DRY_RUN=1`，另以唯讀指令驗證新基線命令可跑）；**未刪除或搬移任何檔案**（腳本修改採就地 patch）；**未寫入任何金鑰**；同一步驟失敗未達 3 次。

## 一、結論

- **`phase3-dr-cluster-rebuild.sh` 已對現況更新完成**，`bash -n` 通過、`DRY_RUN=1` 全程 RC=0（未執行真重建，符合任務限制）。
- WORKPKG-CC §4.1 交接之 rebuild 腳本 `TF_DIR` 預設值錯誤**已修正**：`/home/ubuntu/hwyuan/infra`（不存在）→ `/home/ubuntu/hwyuan/hwyuan-infra/terraform/lab-cluster`（實查存在，`terraform state list` 可跑）。
- 另修正／補強 5 處對現況不一致：租戶可達性寫死之舊 IP 已失效、Argo CD bootstrap 缺 Lab 實際路徑、基線缺 etcd 快照 bucket 與 AWS 權威執行個體記錄、變數未 export 導致 `bash -c` 內取不到值（既有潛在 bug）、`docs/phase3/dr-drills.md` 3.8 已知限制與修正狀態未回填。
- **重大發現（列為未解決事項）**：Lab 現況 5 節點為手動 launch、不在 terraform 管理內；`lab-cluster/` state 僅 2 個 NLB target group。在 Lab 跑此腳本的 destroy／apply **不等價於** 3.8 演練語義，真演練仍需可丟棄環境＋雙重確認。腳本步驟 0 已印出此警告。
- `phase3-dr-etcd-restore.sh`（3.9）之 bucket／token／cluster-reset 語法修正**不在本包**（CC 交接的另一半），仍待後續工作包。

## 二、腳本修改明細（5 處）

| # | 位置 | 現況問題（實查證據） | 修正 |
|---|---|---|---|
| 1 | 原第 25 行 `TF_DIR` | 預設 `/home/ubuntu/hwyuan/infra` 不存在（BQ 差距 4）；實際 `hwyuan-infra/terraform/lab-cluster/` 存在且 `terraform state list` 回 2 資源 | 預設改 `lab-cluster` 路徑；保留環境變數覆蓋機制；加註解引用 BQ／CC 證據 |
| 2 | 原第 92 行租戶可達性 | 寫死 `44.247.27.229:30080`／`184.35.35.55:30081`——本包實測 curl 均回 **000（FAIL）**；Lab 重置後公網 IP 已變（GG §2.1：control `16.147.49.51`、worker-1 `54.184.57.55`） | 拆成兩條：DNS 端點（`whoami.apps`／`console`／`admin.hwyuan.uk`，實測 200／200／302）＋權威 IP NodePort 快照（實測 200／200）；均以環境變數可覆蓋，並依 BL-057 註明「重建後 IP 會變動、以 `aws ec2 describe-instances` 為準」 |
| 3 | 步驟 0 基線 | 缺 destroy 前之保留資源基線（S3 快照、AWS 執行個體清單） | 新增 2 條唯讀記錄：`aws s3 ls s3://$ETCD_SNAPSHOT_BUCKET/etcd/`（Lab 實際 bucket `hwyuan-lab-artifacts-175827184138`，實查有 1 份快照 179,626,016 bytes）＋`aws ec2 describe-instances` 權威清單（實查 5 台 running）；並印出 Lab 限制警告（見未解事項 1） |
| 4 | 步驟 3 Argo CD bootstrap | 僅有正式環境占位指令；Lab 實際路徑 `lab/argocd-bootstrap.sh`（任務 1.1）已存在但未引用；平台元件 GitOps 定義在 `hwyuan-gitops/`（含 `bootstrap/root-app.yaml`）而非 `hwyuan-operators/manifests/` | 補 Lab 路徑步驟（引用 `lab/argocd-bootstrap.sh`）；套用平台元件改為 `hwyuan-gitops/bootstrap/` 優先、原路徑 fallback；加註 `root-app.yaml` repoURL 仍為 placeholder（`REPLACE_OWNER`）之警告（`lab/ARGOCD-BOOTSTRAP.md`） |
| 5 | 標頭變數區 | `TF_DIR`／`AWS_PROFILE` 等未 export，但腳本多處以 `bash -c '…$TF_DIR…'` 取用——真執行時子 shell 拿不到值（既有潛在 bug，dry-run 掩飾不了） | `TF_DIR`／`AWS_PROFILE`／`ETCD_SNAPSHOT_BUCKET`／`TENANT_DNS_URLS`／`NODE_IP_SNAPSHOT` 全部 export |

另：檔頭加「更新紀錄（WORKPKG-LI）」段；順手修正 2 處簡體字（租户→租戶、相关→相關），符合繁體中文台灣用字規則。

## 三、驗證證據

1. **語法**：`bash -n phase3-dr-cluster-rebuild.sh` → 通過（SYNTAX-OK）。
2. **Dry-run**：`DRY_RUN=1 bash phase3-dr-cluster-rebuild.sh` → 全程 **RC=0**，步驟 0–5 完整印出，無指令執行（所有 `run` 僅印 `[DRY_RUN]`）。
3. **新基線命令唯讀實跑**（不經 run()、直接以相同字串執行，確認真演練時可用）：
   - `aws ec2 describe-instances`（含 Name tag query 之跳脫寫法）→ 5 台 running（`172.31.0.41`／`8.178`／`6.23`／`30.184`／`38.199`），RC=0。
   - `aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive` → 1 份快照 `etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995`（2026-12-16 14:03:19、179,626,016 bytes，與 BQ 記錄一致），RC=0。
   - DNS 端點：`whoami.apps.hwyuan.uk` → 200、`console.hwyuan.uk` → 200、`admin.hwyuan.uk` → 302（導向 Cognito，如設計；`docs/FINAL-URLS.md`）。
   - NodePort：`16.147.49.51:30080` → 200、`54.184.57.55:30081` → 200。
   - 對照組：腳本原寫死之舊 IP `44.247.27.229:30080`／`184.35.35.55:30081` → 均 000（FAIL），證實必須更新。
4. **AWS 憑證現況**：本包作業端 `aws` CLI 正常（與 WORKPKG-HL 時點之 token 失效不同；憑證其間已 refresh），describe-instances／s3 ls 均成功。
5. **Terraform**：`terraform v1.17.3` 可用；`lab-cluster/` 本地 state（`terraform.tfstate`，2026-12-16 17:42 更新）含 `aws_lb_target_group.rke2_api`、`aws_lb_target_group.rke2_supervisor` 2 資源；`lab/`、`lab-control-asg/`、`lab-cluster3/` 無本地 state。
6. **文件回填**：`docs/phase3/dr-drills.md` 3.8「已知限制（Lab）」更新（TF_DIR 已修正、Lab 重大限制、舊 IP 失效）；「修正狀態（WORKPKG-CC）」段之腳本端狀態改為「rebuild 已修正／etcd-restore 仍待」。

## 四、未解決事項（給後續工作包）

1. **3.8 完整演練在 Lab 不可執行**（本包確認，非本包可解）：Lab 節點為手動 launch、不在 terraform 管理內（`lab/DEPLOY_STATE.md`）；`lab-cluster/` state 僅 2 個 NLB target group，`main.tf` 頭註解亦明言「未在 Lab apply」（Learner Lab STS 憑證曾失效之既定限制）。destroy／apply 無法重現「運算層從無狀態重建」；`hwyuan-worker-kvm` 重建後不會回來。需可丟棄環境＋營運者＋使用者雙重確認，並先解決 terraform 變數（`vpc_id`／`subnet_id` 無預設值，apply 需帶入）。
2. **`phase3-dr-etcd-restore.sh`（3.9）腳本端修正未做**：CC §4.1 交接之第 29 行 `ETCD_BUCKET` 預設（不存在之 `hwyuan-rke2-etcd-snapshots`）、第 94–97 行 `--cluster-reset-restore-path=s3://….snap` 舊語法與 `/etc/rancher/rke2/server-token` 錯誤路徑——本包範圍僅 rebuild 腳本，未動。【不確定】s3:// URL 可行性仍待實際演練實測。
3. **`hwyuan-gitops/bootstrap/root-app.yaml` repoURL 為 placeholder**（`https://github.com/REPLACE_OWNER/hwyuan-gitops.git`）：3.8 演練步驟 3 之 App-of-Apps 展開前必須先指向實際 repo，否則 root Application source 失敗（`lab/ARGOCD-BOOTSTRAP.md` 已載）。
4. **Argo CD 現況與 3.8 判準 3 之差距**：`argocd` ns 已存在且有 **500 個 Application、全部 Missing／OutOfSync**（本包實查，多為 `kx-stress-*` 等歷史殘留）；「平台元件全部 Healthy＋Synced」判準在 Lab 現況下不可能直接通過，真演練前需先清理或定義基線。
5. **`lab/`（Learner Lab 根模組）與 `lab-cluster/` 之 apply 順序／依賴**未釐清（CC 留之【不確定】）：若未來演練環境以 terraform 全量重建，需確認根模組先決資源（VPC／SG）與 `lab-cluster` 之變數傳遞方式。

## 五、重現指令

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators/tests
bash -n phase3-dr-cluster-rebuild.sh          # 語法檢查
DRY_RUN=1 bash phase3-dr-cluster-rebuild.sh   # dry-run（預設即 DRY_RUN=1，不可省）
# 唯讀驗證（可選）：
aws ec2 describe-instances --region us-west-2 --profile hwyuan \
  --query "Reservations[].Instances[].[Tags[?Key=='Name'].Value[0],State.Name,PrivateIpAddress,PublicIpAddress]" --output text
aws s3 ls s3://hwyuan-lab-artifacts-175827184138/etcd/ --recursive --profile hwyuan
```

⚠️ `DRY_RUN=0` 為真執行（需輸入 YES 確認），本包與任務限制均禁止；任何環境執行前须先補齊未解事項 1、3、4。

## 六、驗收自檢

- [x] 腳本對現況更新（IP、bucket、state、Argo CD 路徑）✅（§二 5 處）
- [x] `bash -n` 通過 ✅
- [x] `DRY_RUN=1` 全程 RC=0 ✅；**未執行真重建** ✅
- [x] 新基線命令以唯讀方式實跑驗證 ✅（§三 3）
- [x] `docs/phase3/dr-drills.md` 回填 ✅
- [x] 未刪除／搬移任何檔案；未寫入任何金鑰；繁體中文台灣用字 ✅