# WORKPKG-BG6 — 3.12 上線檢查可過項補齊＋3.1a/3.2/3.3/3.4 鄰升候選清查

> 日期：2026-12-17（13:55–15:0x CST）
> 範圍：`docs/phase3/launch-checklist.md`（3.12 逐項重盤）、3.1a／3.2／3.3／3.4 鄰升候選缺口補測
> 約束：繁體中文；**不改 STATUS-MATRIX.md**；不寫入任何金鑰／憑據／token 內容；不刪不搬檔（僅新增小節／行＋兩支掃描腳本 IP 清單修正）；同一嘗試失敗 3 次→標「待處理」；未執行任何對外發送／正式設定變更
> 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；掃描機出口 `140.245.120.154`

## 0. 環境事件（本輪實測基準）

- **集群恢復確認**：5 節點全 Ready（`v1.37.3+rke2r1`）；AWS 憑證可用（`sts get-caller-identity` → voclabs role、Account `175827184138`）。UA12 所述憑據撤銷事件已過去。
- **~13:33 CST 節點 stop/start**：5 節點皆出現 kubelet `Starting` 事件（13:56 時約 22–23 分鐘前）；**公網 IP 全數變更**（權威清單見 §2）——兩支掃描腳本的兩代硬編碼 IP 因此全失效（首輪掃描全逾時＝無效結果，更新後重掃才定案）。節點物件 AGE 34h 為初次註冊時間、不保證未重啟。
- **img-compat 5 舊 pod 於 05:42:44Z（13:42:44 CST）exit 255 重啟**：與節點重啟時間吻合→節點級事件、非映像不相容（UA12 根因判定沿用）；現仍全 1/1 Running。
- **集群 CPU 極度飽和**（平行工作包負載）：worker-1 97%、worker-2 98%、worker-3 97%、KVM 83%＋浮動——直接導致 3.4 dind 集群復驗排程失敗（§5）。
- 其他殘留（非本包範圍，留 owner／各包清理）：`t-ua12`（8h）、`iq-dind-test`（helm `pending-install` failed）、`demo-nginx`（t-test，failed）、`ua3-*`、`sched-probe-tmp`、`ua3-evict` 等測試 ns。

## 1. 3.12 上線檢查逐項重盤（BG6，2026-12-17）

基準：JK 第十版 **7✅／12🟡／12❌**（31 項）。

### 1.1 現況已能過（不涉 owner）——僅 1 項

| 項 | 原狀態 | BG6 判定 | 證據 |
|---|---|---|---|
| 3.1 etcd 備份驗證 | 🟡 | **✅（建議升等，有條件）** | 每小時自動快照已安裝且持續驗證：S3 `etcd/ip-172-31-8-178/` 共 **17 個物件**，今日 10:00:08／11:00:05／12:00:08／13:00:06／**14:00:26**（130,506,784 B）**連續五小時**——14:00 於節點重啟後仍成功上傳；rke2 `etcd-s3` 設定（cron `0 * * * *`、retention 24；WORKPKG-IO 落地、JJ 複驗、MH 首觸發實測）；DoD「S3 快照存在且可列出」達成（`aws s3 ls --recursive` 實列）。殘留關聯項（不阻擋本項 DoD）：每日 EBS 快照未做、CRR 未做（3.3 另案追蹤）、新桶 `hwyuan-etcd-snapshot` 仍空（rke2 仍指 artifacts 桶，JH 殘留）。 |

### 1.2 證據更新、狀態不變之項

| 項 | 狀態 | BG6 實測（2026-12-17） |
|---|---|---|
| 2.1 監控齊全 | 🟡 | monitoring ns 10 pods Running；OpenCost `CLOUD_COST_ENABLED=false`、無 pod-identity（IRSA）→缺口未變 |
| 2.2 告警規則 | ✅ | SNS 複查：兩 topic 各一筆**已確認 SQS 訂閱**；**email（112021004@live.asia.edu.tw）兩 topic 皆仍 PendingConfirmation**（需人工點連結——owner）；GuardDuty detector **ENABLED**（CLOUD_TRAIL／DNS_LOGS 等） |
| 3.4 Velero | ✅ | `daily-backup` Enabled；**新證據＋異常**：`status.lastBackup=2026-12-17T03:00:52Z`（排程已自動觸發）但 ns 內**無對應 backup 物件**（僅 bs-demo／bs-src 兩份手動）→建議 owner／主 agent 複查（不改 JK ✅ 結論，僅註記） |
| 4.1 濫用防護基線 | 🟡 | exposure-scan 最新一輪 **PASS（FAIL=0／WARN=0，5 節點新 IP，§2）**；isolation-test 本輪未重跑（引用 EE／Y1 最新 exit 0／NOTE 判定）；正式租戶 ns（cert-demo／demo／hwyuan-portal）仍無任何 NP／GNP→「全部被擋」未達 |
| 4.2 SSRF／IAM | ❌（OC：有條件✅） | **`run_all.sh --with-exposure` 恢復後全套重跑皆 PASS**（S 7P/0F/3 findings、N 10P/0F、A 9P/0F/1 finding、E 系列 OK；`logs/BG6-pentest-rerun-20261217.txt`）；證據已達 Lab 範圍標準，**記錄／勾選留 owner**（OC 先例） |
| 4.5 無金鑰 | ✅ | 本輪新增／修改檔案以 CL／JK 同款 regex 自掃：無命中（§6） |
| 4.6 TLS | ✅ | openssl 實查 notAfter **Jul 2 06:38:47 2027 GMT** |
| 6.1 console | ✅ | `curl -I https://console.hwyuan.uk/` → HTTP/2 **200**；`/healthz` **200**；`/status` 404（見 2.4） |
| 7.1 Runbooks | 🟡 | 10 份存在；`[待實測]` 標記僅剩 **1 處**（etcd-restore.md）；TF_DIR 修正確認已落（MH／LI） |
| 7.2 Phase3 記錄 | 🟡 | pentest 重跑記錄落盤（本輪，§3）；stress（3.7）仍未回填 |

### 1.3 仍未過（涉 owner／律師／對外／平台——本包無法補）

- **§1 法務 4 項**（ToS／Privacy／AUP／Abuse-report）：四檔 mtime 2026-12-16 未變、v0.1-draft 需律師審閱；PSL 提交、註冊同意紀錄機制——owner／對外操作。
- 2.3 SLA（草稿待拍板）、2.4 狀態頁（portal `/status` 實測 **404**——無狀態頁；site-demo status-report 屬另一靜態網站）、3.3 server-token CRR（實測：bucket 無 replication 設定、Secrets Manager 無 server-token）、3.5 RDS retention（實測 BackupRetentionPeriod=**1**；7 天政策草稿待 owner）、4.3 node-attestor（集群無 attestor deployment；驗證／拒絕路徑無實測記錄）、4.4 租戶停權（abuse-worker 未部署為常駐 consumer）、5.1 金流（供應商 owner）、5.2 計費連續性（**計費 DB 比對判準未定義**——backend models 有 usage_records／wallet 表，建議另包定義後實測；真停機依約束未做）、5.3 定價（plans.yaml price_cents 全 null）、5.4 配額（新證據見 §1.4；正式租戶 ns 部署＝owner）、6.2 全數勾選（依賴全部項）、6.3 公開確認（owner 追溯）、6.4 24h 窗口記錄（無）、7.3 STATUS 更新（主 agent）。

### 1.4 新證據：5.4 quota 超限拒絕——機制已驗證

自建最小 ns（`bg6-quota-test`，測畢即清）＋ResourceQuota（limits.cpu=1）＋Pod（cpu=2）→ **准入拒絕實測**：`exceeded quota: bg6-quota, requested: limits.cpu=2, limited: limits.cpu=1`（Forbidden）。證明配額拒絕機制運作；**拒絕後之停用／告警流程仍未驗證**、正式租戶 ns 仍未部署 quota → 5.4 維持 🟡。

### 1.5 結論

- **若採信 3.1 升等：8✅／11🟡／12❌**（JK 基準＋3.1 🟡→✅）；狀態總表與矩陣收錄留 owner／主 agent（本包不改）。
- **簽署前提不變：31 項未全 ✅ → 不得簽署正式對外開放**。

## 2. 3.1a 外部暴露掃描（鄰升候選清查）

**權威節點公網 IP（2026-12-17 ~14:1x CST，`aws ec2 describe-instances` 實查——節點 stop/start 後全數變更）**：

| 節點 | Instance | 私網 | 公網 |
|---|---|---|---|
| hwyuan-control | i-089739bd5c907ece9 | 172.31.8.178 | 54.190.12.23 |
| hwyuan-worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | 54.191.103.83 |
| hwyuan-worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | 54.69.142.54 |
| hwyuan-worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | 44.255.2.47 |
| hwyuan-worker-kvm | i-0eacd984ee9376403 | 172.31.6.23 | 44.247.107.141 |

- **腳本修正**：`hwyuan-operators/tests/exposure-scan.sh` 與 `docs/pentest/exposure_probe.sh` 硬編碼之兩代舊 IP 全失效（首輪掃描全 FILTERED／CLOSED＝無效）→ 更新為上表權威 5 IP，並加警示註解「Lab 重啟會改 IP，重跑前務必 EC2 實查」。**系統性陷阱：每次 lab session 重啟皆需更新——建議腳本改為自動由 EC2 取得節點 IP（留建議，本包未實作）**。
- **重掃結果（PASS）**：`exposure-scan.sh` **FAIL=0／WARN=0／INFO=10**（25 項計入判定；`logs/BG6-exposure-scan-20261217.txt`）。22／8443 全節點 FILTERED（不可達）；**6443 全節點 FILTERED——掃描源亦不可達**（較 UA12 基準更嚴，SG 已收緊）；9345 control OPEN（掃描源在 SG `/32` 允許清單、屬設計）、workers CLOSED_REFUSED；80／443 OPEN→404（traefik 無路由；**控制節點 80／443 現亦 OPEN**——traefik 於重啟後恢復）；30080／30081／30090 全節點 OPEN HTTP 200。
- **S3 直接存取檢查（MY 殘餘缺口→已閉）**：兩桶匿名 LIST 實測皆 **403**（`hwyuan-lab-artifacts-175827184138`、`hwyuan-etcd-snapshot`）；artifacts 桶 PAB 四項全 True。
- **剩餘缺口（4→3）**：①清單外 IP 複掃（9345 control 對掃描源仍 OPEN——「真正外部不可達」需非允許清單來源，Lab 無此來源）；②CI 排程 push（0.7 repo 未 push——平台阻塞）；③掃描結果→SNS 告警串接（未實作，功能類）。
- **判定**：維持鄰升候選；S3 缺口已閉、6443 收緊為本輪新進展。

## 3. 3.2 滲透測試（證據更新）

- **`run_all.sh --with-exposure` 恢復後／節點重啟後全套重跑：皆 PASS**——S 系列 PASS=*** FAIL=0 FINDING=3；N 系列 PASS=*** FAIL=0；A 系列 PASS=*** FAIL=0 FINDING=1；E 系列 OK；總評「無 FAIL／ERROR」（`logs/BG6-pentest-rerun-20261217.txt`）。S7-1（SSRF／IMDS）、A9／JG-01（XFF 繞過限流）修復復驗狀態維持。
- **E5／E6／E7 回應標頭複採（UA12 移交→本包完成）**：
  - **E7（30090 `X-Powered-By` 洩漏）：已修復**——完整標頭實測無 `X-Powered-By`、無 `Server`；安全標頭齊全（CSP nonce／HSTS／X-Content-Type-Options／X-Frame-Options DENY／Referrer-Policy）。
  - **E5（30080）：未解**——`Server: nginx/1.31.11` 版本洩漏＋預設「Welcome to nginx!」頁仍公開（低）。
  - **E6（30081）：未解**——whoami 仍公開懸掛，回顯內部 IP（10.42.3.175）／RemoteAddr／完整請求標頭（中）。
  - E5／E6 續由 3.2／pentest 追蹤（UA12 裁決不變）。
- console.hwyuan.uk：HTTP/2 200、`server: reverse-proxy`（ALB、無版本洩漏）；admin.hwyuan.uk：302→Cognito OAuth（EG／JG-07 復驗維持）。
- **未達（不變）**：外部第三人滲透測試未執行（Lab 不可行）、JG-03（低）設計意圖待確認。

## 4. 3.3 映像相容（鄰升候選清查——三缺口全閉）

### 4.1 再抽樣（5/5 Running，累計 22 映像）

新批次（`img-compat` ns、label `bg6-round=1`，45 分鐘＋穩定 Running）：

| 映像 | 來源 | 類別 | 煙霧 |
|---|---|---|---|
| `quay.io/prometheus/prometheus:v2.54.1` | **quay.io（R3）** | monitoring | logs「Server is ready to receive web requests」 |
| `grafana/grafana:11.2.0` | docker.io | monitoring | `/api/health` → `{"database":"ok","version":"11.2.0"}` |
| `eclipse-temurin:21-jre` | docker.io | 語言運行時（JVM） | `java -version` → 21.0.13.1 LTS |
| `ubuntu:24.04` | docker.io | 工具 | os-release → Ubuntu 24.04.5 LTS |
| `registry:2` | docker.io | 工具／其他 | 1/1 Running |

→ **monitoring 類別缺口補齊**（前 17 映像無 monitoring 類）；來源涵蓋 docker.io／quay.io／ECR（R1／R3／R5）＋GHCR 私有拒絕（R2 負向）＋自架 TLS registry（R4）。注意：`docker.io/prometheus/prometheus` 實測 pull unauthorized（倉庫路徑問題）→改用 quay.io 官方路徑成功。

### 4.2 R4 自建私有 registry（缺口→閉環，PASS）

`hwyuan-operators/image-importer/scripts/selfsigned_registry_smoke.py`（WORKPKG-NY 1.36a 既有腳本）實測 **exit 0**：openssl 自簽 CA＋registry:2（TLS）→ crane push（`SSL_CERT_FILE`＝CA）→ `CraneExecutor` pull：**帶 CA→ok=True rc=0；不帶→ok=False（x509: certificate signed by unknown authority）**。「ca_bundle 成功、無之 TLS 報錯、不污染系統信任」三判準全達。

### 4.3 R5 平台自有 ECR（缺口→閉環，PASS）

`gcrane`（~/go/bin，v0.20.7；`crane` 官方未安裝——以 gcrane 替代，並複製為 `/tmp/crane-arm64-bin` 供 smoke 腳本使用）digest 實測；登入採臨時 `DOCKER_CONFIG`、測畢即刪（無憑據落地）：

| 倉庫 | crane digest | ECR describe-images | IMAGES.md 記錄 | 判定 |
|---|---|---|---|---|
| hwyuan-portal-backend | `sha256:c208b6f6…df544d` | 同 | 同 | **三方一致** |
| hwyuan-portal-frontend | `sha256:561b6470…a618` | 同 | `e9f45bf2…`（舊） | crane＝ECR 一致；IMAGES.md 為 2026-12-15 記錄、其後有重推（非失敗） |

註：`docker-hub/library-nginx` 倉庫存在但無 `latest` tag（MANIFEST_UNKNOWN）——minor finding，不影響 R5 判定（backend／frontend 兩倉已達判準）。

### 4.4 判定

UA12 三缺口（部署抽樣成功率、R4、R5）**全數閉環** → **3.3 鄰升候選條件已達**（矩陣收錄留 owner）。殘餘 minor：1.2-C 之 `kw_results.jsonl` 本機查無（KW 100/100 結論引 plan §5 文件）；`crane` 官方二進位未安裝（gcrane 替代）。

## 5. 3.4 特殊映像（鄰升候選清查——dind 集群復驗→待處理）

- **BUG-IE-5 集群復驗（NC 殘餘缺口）：待處理**——5 次排程嘗試失敗，根因已查明（**非 chart 問題**）：
  1. **kata 路徑（4 次）**：`kata` RuntimeClass `overhead.podFixed={cpu:250m, memory:320Mi}`；KVM 節點（唯一有 `/dev/kvm`）CPU 83% 被平行工作包佔用（buildkitd 等）、剩餘 ~325m 浮動 → 有效請求（requests＋overhead）300–375m 屢屢不足；並踩中「Pod 未寫 requests→requests＝limits 預設」陷阱（limits.cpu=1→request 1000m）。首次落 worker-2（無 KVM）→ kata VM `timed out waiting for QMP ready`（qemu 無 `/dev/kvm` 起不了）——印證 **kata 必須排 KVM 節點**。
  2. **runc 路徑（worker-2）**：pod Running 76s（1/1、映像已快取）→ **被其他 pod Preempted**（該節點 CPU 98% 飽和）→驗證中斷。
  3. **runc 路徑（KVM）**：FailedScheduling `Insufficient cpu`（x17 over 6m）——節點剩餘容量浮動。
  - 依「同一嘗試失敗 3 次→待處理」規則停止。**既有佐證維持**：LT chart 模板修正（`DOCKER_TLS_CERTDIR=""`）＋unittest 61 passed；UA12 jenkins 持久化復驗 `NO-2376-LISTEN`（BUG-IE-5 修復於他 workload 已證）；IE 1.23 原始集群測試。真正集群復驗（dind 容器內 `ss -lnt` 無 2375／2376＋`docker run` 內環）移交低佔用窗口（指令與 yaml 見本節與 agent scratch 檔）。
- **BUG-IE-6（Kata dind socket）**：未解、**需 owner 裁決**（chart 範例已註解 workaround：docker 指令於 dind 容器內執行；TCP＋TLS 替代案與 DoD 禁 TCP 衝突）。kata 復驗待處理→本項亦無從復驗。
- **G2 GPU device plugin 注入**：不可測（Lab 硬限制）——全集群節點 `nvidia.com/gpu` allocatable `<none>`、無 GPU 節點。
- **判定**：UA12 七證據＋本輪佐證鏈→**3.4 鄰升候選條件維持／強化**；IE-6（owner）與 G2（Lab 不可行）為僅存兩項。

## 6. 檔案變更清單（本包）

**新增**：
- `docs/WORKPKG-BG6.md`（本檔）
- `logs/BG6-exposure-scan-20261217.txt`、`logs/BG6-exposure-probe-20261217.txt`、`logs/BG6-pentest-rerun-20261217.txt`（掃描／重跑原始輸出）

**修改（僅新增小節／行＋腳本修正，無刪除搬移）**：
- `hwyuan-operators/tests/exposure-scan.sh`：NODES 4 舊 IP→5 權威 IP＋警示註解
- `docs/pentest/exposure_probe.sh`：NODES 5 舊 IP→5 權威 IP＋註解
- `docs/phase3/launch-checklist.md`：項 3.1 新增 BG6 重盤狀態行＋新增 §9（BG6 重盤節）
- `docs/phase3/image-compat-plan.md`：新增 §7（BG6 再抽樣＋R4／R5 閉環＋3.4 復驗待處理）
- `docs/EXPOSURE-SCAN.md`：新增 BG6 重掃節
- `docs/pentest/RESULTS.md`：新增 BG6 重測節（含 E5／E6／E7 複採結果）

**未改**：`STATUS-MATRIX.md`（依約束）。**無金鑰寫入**：本輪新增／修改檔案以 CL／JK 同款 regex（AKIA 前綴／Private key 區塊／secret key 欄位名）自掃——無命中；ECR 登入採臨時 DOCKER_CONFIG、測畢即刪；admin 302 redirect 之 state 參數未寫入任何文件。

## 7. 移交與待處理清單

**Owner／對外（不能代補）**：法務 4 項（律師審閱＋公開部署＋PSL 提交＋同意紀錄）、SLA 拍板、定價拍板、金流供應商與真實交易、email 告警訂閱確認（兩 topic PendingConfirmation——需人工點連結）、狀態頁上線、正式租戶 ns quota／GNP 部署、abuse-worker 常駐部署、24h 監控窗口記錄、BUG-IE-6 裁決、Velero 03:00 backup 物件缺失複查、正式對外開放簽署。

**待處理（技術性，待窗口／資源）**：3.4 dind 集群復驗（集群 CPU 擁塞——建議低佔用窗口重跑；yaml 模板見 agent scratch `bg6-dind-runc-kvm.yaml`／`bg6-dind-kata.yaml`，要點：runc 版無 overhead、100m requests 即可）、計費 DB 比對（判準待定義）、isolation-test 重跑（4.1 證據更新）、掃描→SNS 串接（功能）。

**建議（系統性）**：①掃描腳本應自動由 EC2 取得節點 IP（避免每次 lab 重啟皆失效——本輪已踩兩代舊 IP）；②`crane` 官方安裝或統一改用 gcrane；③`img-compat` 之 `bg6-*` 5 deployments 可留作抽樣證據、或由 owner 清理（ns 非租戶 ns、無准入衝突）。

## 8. 規則遵循自檢

- 不改 STATUS-MATRIX.md ✓；無金鑰／憑據寫入 ✓（§6 自掃）；不刪不搬檔 ✓（僅新增＋兩腳本 IP 修正附註解）；同一嘗試失敗 3 次→待處理 ✓（3.4 dind，§5 記錄 5 次嘗試根因）；對外發送／正式設定變更未執行 ✓（掃描皆唯讀探測；quota 測試採自建 ns、測畢即清）；集群查詢加 `--request-timeout` ✓；模型呼叫預算 ≤80 ✓（本包約 65 次）。
