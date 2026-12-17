# WORKPKG-JK：3.12 launch-checklist 逐項 verify 對現況（2026-12-16）

> 範圍：`docs/phase3/launch-checklist.md`（31 項）逐項對照**集群／AWS／文件現況**複核，回填 JK 狀態行；本檔為證據與結論。
> 方法：LIVE 唯讀驗證（AWS CLI／kubectl／openssl／curl／檔案盤點）＋ CL 之後交付之 WORKPKG（EE、HN、ID、IH 等）新證據納入；**未修改集群、未改其他文件**（STATUS-MATRIX.md 與 abuse-baseline.md 之更新留主 agent，沿用惯例）。
> 環境：account 175827184138（Learner Lab voclabs assumed-role，STS 驗證 OK）、us-west-2、KUBECONFIG=lab/kubeconfig.yaml。

## 一、結論

| | CL 重盤（16:18） | JK 複核（本輪） |
|---|---|---|
| ✅ | 6 | **7** |
| 🟡 | 10 | **12** |
| ❌ | 15 | **12** |

狀態變更 4 項（皆升級，因 CL 之後有新證據或本輪 LIVE 查證）：

| 項 | 變更 | 依據 |
|---|---|---|
| 2.2 告警規則已部署且測試觸達 | 🟡→✅ | WORKPKG-ID：SQS 訂閱×2 已確認＋端到端投递實測；本輪 LIVE 複查訂閱仍在 |
| 4.4 租戶停權與濫用處理流程可用 | ❌→🟡 | WORKPKG-ID：abuse-worker 實作（50 tests passed）＋真實 envelope 跑通處置階梯；缺口＝未部署常駐 consumer、runbook 草稿 |
| 5.2 計費管線連續（停機補齊） | ❌→🟡 | chaos-tests.md §3.5 已回填實測（兩輪 rke2-server 重啟、租戶 NodePort 零失敗）；缺口＝計費 DB 比對未做、真停機未執行 |
| 5.4 用量配額與超限處理 | ❌→🟡 | kubectl 實查：`t-fb-test`／`t-hn-test` 有 `tenant-quota`（HN chart REVISION 3）；缺口＝正式租戶 ns 未部署、超限處理未驗證 |

另修正 CL 一處過期判斷：CL 稱 `chaos-tests.md`（3.5／3.6）實測記錄空白，實際 §3.5 已回填（見項 5.2 行）。

**簽署結論：仍不得簽署正式對外開放**——§1 法律 4 項全 ❌、§5 金流 5.1 ❌、§6.2 全數勾選項 ❌；多項需使用者確認（SLA 拍板、定價、金流供应商、公開路徑追溯確認、email 訂閱人工點擊）。

## 二、逐項複核結果（31 項）

### 1. 法律與條款（0✅／0🟡／4❌，無變化）
- 1.1 ❌：`docs/legal/` 4 檔 mtime 12:41 後未更新，仍 v0.1-draft；無公開網址部署。
- 1.2 ❌：生效日期仍待定。
- 1.3 ❌：PSL 提交屬對外操作，仍待使用者確認。
- 1.4 ❌：註冊同意紀錄機制無上線證據。

### 2. 監控與告警（1✅／1🟡／2❌；2.2 升級）
- 2.1 🟡：monitoring ns 10 pods Running（LIVE）；cloudCost 停用無 IRSA、帳單比對未做。
- **2.2 ✅（升級）**：LIVE `aws sns list-subscriptions-by-topic`：`hwyuan-platform-alerts`、`hwyuan-abuse-alerts` 各一筆**已確認 SQS 訂閱**（SubscriptionArn 非 Pending；queue policy 僅允許對應 topic `aws:SourceArn`）；ID 已實測 publish→topic→SQS 收完整 payload ×3；GuardDuty→EventBridge 規則 ENABLED。殘留：email 訂閱 PendingConfirmation（需人工）、Alertmanager→SNS 未串接。
- 2.3 ❌：`docs/ops/sla-and-status.md` 首行仍【草稿】v0.1-draft（LIVE head）。
- 2.4 ❌：無正式狀態頁上線證據。

### 3. 備份與災難復原（3✅／1🟡／2❌，無變化）
- 3.1 🟡：LIVE `aws s3 ls s3://hwyuan-rke2-etcd-snapshots/` → **NoSuchBucket**（與 runbook 設計值不同，符合既有記載）；快照實際在 `s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-verify-…-1797400995`（179,626,016 bytes）；每小時 cron 未安裝。
- 3.2 ✅：BQ dry-run 證據仍在。
- 3.3 ❌：kubectl 實查 kube-system 無 token 类 Secret；CRR 未做。
- 3.4 ✅：LIVE `kubectl -n velero get schedule,backup`：`daily-backup` **Enabled**（`0 3 * * *`）；`bs-demo-backup`、`bs-src-backup` 均 **Completed**。注意 LASTBACKUP=0——既有備份皆手動，排程首次自動觸發為次日 03:00 UTC。
- 3.5 ❌：LIVE RDS：BackupRetentionPeriod 仍 **1 天**（window 12:02–12:32）≠ 政策 7 天【推定】；Multi-AZ 已開啟（IH，Primary 2d／Secondary 2c）屬可用性進展、不改變結論。
- 3.6 ✅：etcd-restore.md 保留現場條文仍在，且已納入 BQ 修正。

### 4. 安全與濫用防護（2✅／2🟡／2❌；4.4 升級）
- 4.1 🟡：EE 第二輪重跑（15:30／15:35）exposure PASS／isolation NOTE；HN 於 `t-hn-test` GNP **5/5 DoD PASS** 证明机制可行；但正式租戶 ns 仍無 NP/GNP（LIVE：NP 僅 argocd／default／t-fb-test／t-hn-test）。
- 4.2 ❌：pentest S1 SSRF／S2 IAM 仍 `[待實測]`。
- 4.3 ❌：attestor 驗證路徑無實測記錄；3.7 未執行。
- **4.4 🟡（升級）**：ID abuse-worker 實作＋SQS 訂閱＋端到端投递＋真實 envelope 處置跑通（NOTIFY／DISABLE_APP／DISABLE_TENANT）；缺口＝未部署常駐 consumer、runbook 草稿、abuse-baseline §1.2 敘述過期待主 agent 修正。
- 4.5 ✅：LIVE 秘密殘扫（AKIA／PRIVATE KEY／aws_secret_access_key 於 docs／lab／scripts／portal data）：無真實金鑰命中（僅文件欄位描述與 `.venv` 第三方原始碼佔位）。
- 4.6 ✅：LIVE openssl：CN=console.hwyuan.uk、notAfter **2027-07-02 06:38:47 GMT**；`curl -I` **200**。

### 5. 金流與計費（0✅／3🟡／1❌；5.2、5.4 升級）
- 5.1 ❌：金流供应商仍待使用者確認。
- **5.2 🟡（升級）**：chaos §3.5 已回填：兩輪 SSM restart rke2-server ~24–26s 恢復、30080／30081／30090 全程零失敗；缺口＝計費 DB 比對未做、真停機（停 EC2）依限制未執行、「API 中斷 0s」為重啟方式產物。§3.6 記「不做」5 理由。
- 5.3 🟡：`plans.yaml` LIVE 實查 5 處 `price_cents` 全 null。
- **5.4 🟡（升級）**：LIVE `kubectl get resourcequota -A`：`t-fb-test`、`t-hn-test` 各有 `tenant-quota`；正式租戶 ns 未部署、超限處理未驗證。

### 6. 對外公開（1✅／2🟡／1❌，無變化）
- 6.1 ✅：LIVE curl 200＋TLS 至 2027-07-02；5 節點全 Ready（含 `hwyuan-worker-kvm`）。
- 6.2 ❌：12❌／12🟡 未達全數勾選；順序矛盾需營運者裁決。
- 6.3 🟡：CLAUDE.md 第 13 條確認門仍在；公網暴露追溯確認待使用者。
- 6.4 🟡：告警链路已通（2.2）；24 小時加密監控視窗記錄因 Lab 重建無可查；Runtime Monitoring 未啟用。

### 7. 文件與交接（0✅／3🟡，無變化）
- 7.1 🟡：`docs/runbooks/` 現 **10 份**（checklist 所稱 8/8 指 3.11 DoD 要求）。BQ 4 處錯誤：etcd-restore.md 已納入 **3 處修正**（bucket 分際註記、token 路徑 `/var/lib/rancher/rke2/server/token`、`--cluster-reset-restore-path` 語法）；**TF_DIR 修正未落**——`hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh:25` 預設仍 `/home/ubuntu/hwyuan/infra`（LIVE 實查該路徑不存在，實際為 `hwyuan-infra/terraform/`）。
- 7.2 🟡：修正 CL 判斷——chaos §3.5 已回填；仍缺 pentest S1/S2、stress-test scale-up／attestor。
- 7.3 🟡：STATUS-MATRIX.md（16:49）已含 21 處 H／I 系列引用，但 3.12 列備註仍只到 CL；JK 結果待主 agent 收錄。

## 三、LIVE 證據清單（本輪實測指令）

| 指令 | 結果摘要 |
|---|---|
| `aws sts get-caller-identity` | 175827184138，voclabs assumed-role，OK |
| `aws sns list-subscriptions-by-topic` ×2 | 每 topic 1 筆已確認 SQS 訂閱＋1 筆 email PendingConfirmation |
| `kubectl get nodes` | 5 節點全 Ready（v1.37.3+rke2r1） |
| `kubectl -n velero get schedule,backup` | daily-backup Enabled `0 3 * * *`；bs-demo/bs-src Completed |
| `aws rds describe-db-instances` | available、MultiAZ true、retention 1、window 12:02–12:32 |
| `openssl s_client` + `curl -sI https://console.hwyuan.uk/` | CN 正確、notAfter 2027-07-02、HTTP 200 |
| `aws s3 ls`（etcd buckets） | 設計 bucket NoSuchBucket；Lab bucket 有 179,626,016 bytes 快照 |
| `kubectl get networkpolicy -A` / `resourcequota -A` | NP 僅 4 ns；quota 僅 2 測試 ns |
| `grep -rInE`（秘密殘扫） | 無真實金鑰 |
| `ls -d infra hwyuan-infra/terraform` | `infra` 不存在；TF_DIR 預設值錯誤仍在腳本 |

## 四、未解決事項（留主 agent／使用者）

1. **STATUS-MATRIX.md 3.12 列**：本輪 JK 結果（7✅／12🟡／12❌、4 項升級）待主 agent 收錄（本包未改，沿用惯例）。
2. **`docs/abuse-baseline.md` §1.2**：「abuse-worker 尚未實作／目前無訂閱者」與 ID 實測矛盾、已過期，待主 agent 修正。
3. **`phase3-dr-cluster-rebuild.sh:25` TF_DIR**：預設路徑錯誤未修（屬修改腳本，超出本包唯讀範圍）。
4. **email 訂閱確認**：`112021004@live.asia.edu.tw` 需人工點 SNS 確認連結。
5. **GNP 资源名**：`kubectl get genpolicy` 報 no such resource type；HN 以 Calico `crd.projectcalico.org/v1` GlobalNetworkPolicy 測試 5/5 PASS，實際 CRD 名待查明（不影響本輪結論：正式租戶 ns 尚無連線層隔離）。
6. **使用者確認門**：SLA 拍板、定價、金流供应商、公開路徑追溯確認、PSL 提交——全部未決，簽署前提未達成。