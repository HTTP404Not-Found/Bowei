# Phase 3 逐項覆蓋率（phase3-coverage）

> 範圍：`tasks.md` Phase 3 全部 id——3.1、3.1a、3.2、3.3、3.4、3.5、3.6、3.7、3.8、3.9、3.10、3.11、3.12（共 **13 項**）。
> 撰寫日期：2026-12-16。来源：`docs/EXPOSURE-SCAN.md`、`docs/ISOLATION-TEST.md`、`docs/phase3/*`、`docs/cost-model.md`、`docs/runbooks/`、`docs/abuse-baseline.md`、`docs/STATUS.md`、`lab/IMG-COMPAT.md`、`hwyuan-operators/tests/`、`STATUS-MATRIX.md`、`docs/known-issues.md`。
> 狀態定義：**已實測**＝有實際執行輸出；**部分**＝有交付物但 DoD 未完全達成；**僅規劃／腳本，未執行**＝文件與腳本已就緒、無執行記錄；**未開始**＝無對應產出。
> 全域限制：本檔與所有引用產出皆不得含金鑰、憑據、token 內容。

## 總覽表

| id | 標題 | 狀態 | 主要證據 | 缺口摘要 |
|---|---|---|---|---|
| 3.1 | 租戶隔離自動化測試 | 部分（已執行但 BLOCKED） | `docs/ISOLATION-TEST.md`、`tests/isolation-test.sh` | DiskPressure 阻塞致 T1–T3 未探測；無 NetworkPolicy 時 DoD「全部被擋」不可達；未上 CI |
| 3.1a | 外部暴露掃描 | 已實測（含限制） | `docs/EXPOSURE-SCAN.md`、`tests/exposure-scan.sh` | 6443/9345 須由 SG 清單外 IP 複掃；console/NLB/S3 項不適用（1.5/1.6/1.65 未做） |
| 3.2 | 外部滲透測試 | 部分（範圍定案＋部分執行） | `docs/phase3/pentest-scope.md` | S1 SSRF、S2 IAM 未測；S3–S5 動態項待服務上線；§8 回填表空白 |
| 3.3 | 映像相容性測試（Linux） | 部分（4/5 實測成功） | `docs/phase3/image-compat-plan.md`、`lab/IMG-COMPAT.md` | 前 100 清單與全量 crane 拉取未做；抽樣 4/≥15；R2–R5 registry 未測 |
| 3.4 | 特殊映像測試 | 僅規劃，未執行 | `docs/phase3/image-compat-plan.md` §2 | P/D/H/G/A 十案全未執行；准入政策與 GPU 節點前置未就緒 |
| 3.5 | 混沌測試：控制節點 | 僅規劃＋腳本，未執行 | `docs/phase3/chaos-tests.md` §3.5、`tests/chaos-control-node.sh` | 未演練；Lab 無 ASG；計費補齊（DoD）未驗證 |
| 3.6 | 混沌測試：AZ 故障 | 僅規劃＋腳本，未執行 | `docs/phase3/chaos-tests.md` §3.6、`tests/phase3-chaos-az.sh` | Lab 拓撲無法真實停 AZ；RTO 記錄表空白 |
| 3.7 | 壓力測試 | 僅規劃＋腳本，未執行 | `docs/phase3/stress-test-plan.md`、`tests/phase3-stress-test.js` | 前置（metrics-server/HPA/CA/attestor/磁碟）未就緒；實測記錄空白 |
| 3.8 | 災難復原演練 1：叢集重建 | 僅規劃＋腳本，未執行 | `docs/phase3/dr-drills.md` §3.8、`tests/phase3-dr-cluster-rebuild.sh` | 未演練；Lab Argo bootstrap 路徑【待確認】；RTO 記錄空白 |
| 3.9 | 災難復原演練 2：資料還原 | 僅規劃＋腳本，未執行 | `docs/phase3/dr-drills.md` §3.9、`tests/phase3-dr-etcd-restore.sh` | Lab 無獨立 etcd 資料卷；Velero 未部署【待確認】；RTO/RPO 未量測 |
| 3.10 | 成本模型與定價 | 部分（模型草案完成） | `docs/cost-model.md` | 價格全為【推定】未查證；定價未拍板；帳單未取得；Windows/PTC/egress 未估 |
| 3.11 | Runbooks | 部分（8 份草稿完成） | `docs/runbooks/`（8 份）、`docs/STATUS.md` | 15 處 `[待實測]` 標記未回填（known-issues #29） |
| 3.12 | 上線檢查與公開 | 僅規劃（檢查表就緒，0 項勾選） | `docs/phase3/launch-checklist.md` | 七大類檢查項全未執行；對外開放需使用者確認 |

統計：**已實測（含限制）1**（3.1a）、**部分 5**（3.1、3.2、3.3、3.10、3.11）、**僅規劃／腳本未執行 6**（3.4–3.9）、**未開始 0**、**上線檢查表就緒但未執行 1**（3.12）。

---

## 3.1 租戶隔離自動化測試

**狀態：部分**（腳本完備並已執行，但結果 BLOCKED，DoD 未達成）

**證據**
- `docs/ISOLATION-TEST.md`：2026-12-16 實際執行（`hwyuan-operators/tests/isolation-test.sh`，第 4 次含 6 輪重試），输出 `SCRIPT_EXIT=2`、總結 `BLOCKED`。
- `hwyuan-operators/tests/isolation-test.sh`（9,789 bytes）：T1 跨 namespace 連線、T2 IMDS、T3 K8s API 匿名探測；只建／刪 `test-isolation-a/b` 兩個 namespace。
- 環境背景（同檔記載）：CNI 為 `rke2-canal`、`kubectl get networkpolicy -A` 為空（無任何 NetworkPolicy/GNP）。

**缺口**
1. 全節點 DiskPressure=True（imagefs 86–93%、`ImageGCFailed`、kubelet 立即逐出），T1/T2/T3 探測未能執行——屬環境阻塞，非腳本缺陷。
2. 即便執行成功，無 GNP 時預期「跨 ns 可通、IMDS 可達、API 匿名 401」，與 DoD「全部被擋」不符；需先部署 Calico GNP deny-all（任務 1.19a）＋ IMDSv2 hop limit（1.11）。
3. DoD 其余項目（hostPath/device、私有映像跨租戶拉取、偽造節點註冊、標籤竄改、Kyverno 停擺時 VAP、VXLAN 偽造）全部未測。
4. CI 每日執行未做（無 pipeline）。
5. 重跑前置：磁碟紓緩或擴容後直接執行 `./isolation-test.sh`。

---

## 3.1a 外部暴露掃描

**狀態：已實測**（一次性快照；DoD 部分達成、部分不適用）
**DW 回填（2026-12-16）**：WORKPKG-AX 已以新節點 IP 重跑（掃描源出口 `140.245.120.154`）——安全關鍵埠 **FAIL=0、WARN=0、INFO=8 → PASS**（首輪 WARN=8 為 DiskPressure 事故時點舊值，traefik pod 已恢復、30080/30090 全 OPEN）。重跑輸出檔：`~/.hermes/profiles/mian/cache/scratch/exposure-rerun.txt`（見 `docs/WORKPKG-AX.md` §2）。下方證據與缺口保留首輪時點記錄。

**證據**
- `docs/EXPOSURE-SCAN.md`：2026-12-16 以 `nc -z -w`＋`aws ec2 describe-security-groups` 實查 `sg-0a0ded879f15b2787`；4 節點 × 9 埠完整矩陣；安全關鍵埠 20 項判定 **FAIL=0、WARN=8、INFO=8 → PASS（以本次掃描觀點）**。
- `hwyuan-operators/tests/exposure-scan.sh`（6,396 bytes）：可重跑；報告附重跑指令。
- 具體結論：22／8443 全節點 FILTERED_OR_TIMEOUT（外部不可達，符合 DoD）；30081 OPEN（NodePort 預期）；30080/30090 CLOSED_REFUSED（對應 pod 被 DiskPressure 逐出，非 SG 問題）。

**缺口**
1. **6443/9345「真正外部不可達」未完全證明**：掃描源 `140.245.120.154` 在 SG /32 允許清單內（控制節點 OPEN 屬設計允許的維運通道）；需由清單外 IP（手機熱點／外部雲端）複掃。
2. console/admin 僅 443、NLB/ALB 掃描、S3 拒絕外部存取：不適用（任務 1.5／1.6／1.65 未做，無對應服務）。
3. 80/443「僅此兩埠對公網開放」：SG 規則符合，但 traefik 因 DiskPressure 被逐出、目前不可用（可用性問題，非暴露問題）。
4. SNS 告警接通掃描結果：未做（無 SNS 訂閱；見 `docs/abuse-baseline.md` §3.4）。
5. 報告為一次性快照，集群狀態改變後须重跑。

---

## 3.2 外部滲透測試

**狀態：部分**（範圍文件定案；S3/S4/S5 由 3.1／3.1a 部分覆蓋；S1/S2 未測）

**證據**
- `docs/phase3/pentest-scope.md`：S1 SSRF／S2 IAM／S3 Console／S4 Portal／S5 K8s API 五範疇的範圍、方法、判定、禁止事項（不做破坏性測試、不寫入凭据）已定案。
- 已執行部分：S3/S4/S5 連通性由 `docs/EXPOSURE-SCAN.md` 覆蓋；S5 匿名探測設計沿用 `isolation-test.sh` T3。
- `docs/EXPOSURE-SCAN.md` 邊界符合聲明：僅 TCP 埠連通性檢查。

**缺口**
1. S1 SSRF（image-inspector／image-importer 来源限制、重定向／DNS rebinding、`ca_bundle` 濫用面）：`[待實測]`；importer 目前為純本地命令產生層，实际 SSRF 面取決於執行層（Kata Job）。
2. S2 IAM（IRSA trust／permission 審計、跨租戶横向）：`[待實測]`；Lab 無自建 role（0.9／0.19／1.2a 受限），審計對象有限。
3. S4 Portal HTTP 邊界（未認證請求、跨租戶 token、异常 Header）：须待 30080 服務上線後重跑。
4. `pentest-scope.md` §8 結果回填表（S1–S5 執行日期／結果／高风险项／修复状态）全空白。
5. 環境阻塞：3.1 BLOCKED（DiskPressure）使 S1/S4/S5 動態項無法推进；與 `launch-checklist.md` §4「SSRF／IAM 高风险项目已修復」項連動。

---

## 3.3 映像相容性測試（Linux）

**狀態：部分**（實測 4/5 映像成功；前 100 計畫與 registry 表未完整）

**證據**
- `lab/IMG-COMPAT.md`（2026-12-15）：`redis:7-alpine`、`postgres:16-alpine`、`busybox:1.36`、`memcached:1.6-alpine` **曾 1/1 Running**（含 pull 時間／位元組數與 `kubectl get pods` 實際輸出）；`mongo:7` 拉取失敗（`no space left on device`，根碟約 7.2GB，屬環境問題非映像不相容）。結論：4/5 相容，RKE2（containerd＋overlayfs）驗證通過。
- `docs/phase3/image-compat-plan.md` §1：前 100 分類方法（A 清單／B 靜態分類／C 全量 crane 拉取／D 部署抽樣 ≥15／E 平台相容）已定義。
- 測試 YAML：`lab/img-compat.yaml`、`lab/img-compat-probe.yaml`。

**缺口**
1. Docker Hub 前 100 清單未建立；步驟 C（全 100 `crane pull`）與步驟 D（抽樣 ≥15，目前僅 4）未執行。
2. `image-compat-plan.md` §1.4 五種 registry 來源表：R1 僅部分（IMG-COMPAT 走 containerd，crane 路徑 `[待實測]`）；R2 GHCR／R3 Quay／R4 私有＋自簽 CA／R5 平台 ECR 全 `[待實測]`。
3. `mongo:7` 需根碟擴容（≥ 額外 2GB）或 DiskPressure 解除後重試。
4. 後期 Kyverno webhook 故障封鎖寫入，653+ Evicted 殘骸未清（`kubectl delete ns img-compat` 待執行）。
5. 與 3.2 S1 串接的內部位址来源安全測試 `[待實測]`。

---

## 3.4 特殊映像測試

**狀態：僅規劃，未執行**

**證據**
- `docs/phase3/image-compat-plan.md` §2：十案計畫已定義——P1/P2（privileged）、D1/D2（docker.sock）、H1/H2（hostNetwork／hostPath）、G1/G2（GPU）、A1/A2（arm64-only／multi-arch），每案含步驟與判準，且限定受控 Lab namespace、測完清理。

**缺口**
1. 十案全未執行，無任何實測記錄。
2. 前置未就緒：P/D 案依赖 Kyverno／VAP 准入政策實際生效（1.16 未安裝、1.17a 未 apply）；G 案需 GPU 節點（Lab 無，G1 可測 Pending 行為、G2 device plugin 路徑不可測）。
3. DiskPressure 阻塞所有部署類測試（同 3.3 缺口 4）。

---

## 3.5 混沌測試：控制節點

**狀態：僅規劃＋腳本，未執行**

**證據**
- `docs/phase3/chaos-tests.md` §3.5：情境（終止控制節點）、預期行為表、四項 Pass/Fail 判準（租戶 NodePort 全 200、RTO ≤【推定】30 分鐘、計費／事件無缺口、Argo 重新對齊）已定案。
- `hwyuan-operators/tests/chaos-control-node.sh`（6,937 bytes）：腳本 header 明示「腳本 only，未執行」。

**缺口**
1. 未演練；無實測記錄回填。
2. Lab 控制節點無 ASG、無獨立 etcd 資料卷，只能模擬「停機→手工重啟＋cluster-reset」，ASG 自動補替無法驗證。
3. 入口網站維護頁需 1.5／1.6 部署後才能測，Lab 無 → 未驗證。
4. 計費與事件「停機期間累積、恢復後補齊」（DoD 核心）未驗證（billing-worker 未接真實持久化，見 1.45）。

---

## 3.6 混沌測試：AZ 故障

**狀態：僅規劃＋腳本，未執行**

**證據**
- `docs/phase3/chaos-tests.md` §3.6：情境（停 AZ b/c 全部節點；AZ a 故障自 S3 快照重建）、NLB 健康檢查剔除、副本 ≥2 承接流量等預期、RTO 記錄要求已定案。
- `hwyuan-operators/tests/phase3-chaos-az.sh`（7,946 bytes）：`TARGET_AZ` 參數設計；header 明示「腳本 only，未執行」。
- 依赖 runbook：`docs/runbooks/etcd-restore.md`（AZ a 重建路徑）。

**缺口**
1. 未演練；RTO 記錄表（EBS 應用、控制節點重建兩列）全空白。
2. Lab 為單一 Region 內有限 AZ 分佈、未做多 AZ 對稱拓撲，無法真實「停掉 AZ 全部節點」；控制節點為單一執行個體，AZ a 故障重建只能近似。
3. NLB 入口持續可用判準依赖 1.5（Traefik／NLB 未做）。

---

## 3.7 壓力測試

**狀態：僅規劃＋腳本，未執行**

**證據**
- `docs/phase3/stress-test-plan.md`：完整擴容鏈路設計（k6 → HPA → CA → node-attestor）、前置條件清單、四步監控驗證（基線／加壓／HPA／CA／attestor／k6 判讀）、五項判準、Pending→Ready 記錄要求（DoD 核心）。
- `hwyuan-operators/tests/phase3-stress-test.js`（4,180 bytes，k6）：ramping VU 情境（10 起、每 30s +10、上限 `VUS_MAX`、持續 `SUSTAIN`），支援 `PROTO=tcp`。
- `docs/phase3/chaos-tests.md` §3.7 為原始設計（與 stress-test-plan 一致）。

**缺口**
1. 未執行；§5 判準表五項全 `[待實測]`、§7 實測記錄表空白。
2. 前置未就緒：metrics-server 未部署【待確認】、HPA／CA／attestor 未部署、DiskPressure 未紓緩、30080 目標服務掃描時未上線。
3. k6 腳本不含叢集側監控，步骤 A–C 需人工 kubectl 或另接 Prometheus。
4. 錯誤率 <1%／p95 <500ms 門檻為【推定】，待 cost-model／SLA 文件定案。

---

## 3.8 災難復原演練 1：叢集重建

**狀態：僅規劃＋腳本，未執行**

**證據**
- `docs/phase3/dr-drills.md` §3.8：情境（destroy 運算層→重建→Argo bootstrap→平台 Healthy；保留 RDS／S3／Secrets Manager／IAM）、共同原則（資料與運算分離、金鑰安全、還原前保留現場）、六項判準、RTO 目標【推定】≤1 小時已定案。
- `hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh`（5,794 bytes）：header 明示「腳本 only，未執行」；`TF_DIR` 可環境變數覆蓋。

**缺口**
1. 未演練；演練記錄表（destroy／重建／Argo bootstrap／Healthy／總 RTO）全空白。
2. Lab 的 Argo CD bootstrap 路徑以占位指令呈現【待確認】（`lab/ARGOCD-BOOTSTRAP.md` 為現況參考）。
3. 演練環境要求：不得對正式租戶環境執行，需可丟棄環境或離峰＋完整備份＋雙重確認——目前無此環境。
4. destroy 範圍控制（`-target`／workspace）未實測，誤刪資料層風險未驗證。

---

## 3.9 災難復原演練 2：資料還原

**狀態：僅規劃＋腳本，未執行**

**證據**
- `docs/phase3/dr-drills.md` §3.9：八步流程（基線→token 確認→快照選點→保留現場→`rke2 server --cluster-reset`→Velero restore→驗證→RTO/RPO 量測）、五項判準、三級回滾已定案。
- `hwyuan-operators/tests/phase3-dr-etcd-restore.sh`（7,881 bytes）：header 明示「腳本 only，未執行」。
- 依赖 runbook：`docs/runbooks/etcd-restore.md`（含「還原前保留現場」程序）。

**缺口**
1. 未演練；演練記錄表（含實測 RTO／RPO）全空白；目標 RTO ≤4h／RPO ≤24h 未驗證。
2. Lab 無獨立 etcd 資料卷（控制節點資料在執行個體本地），無法真實「遺失資料卷」——Lab 只能 dry-run 設計。
3. Velero 是否已部署於 Lab【待確認】（正式環境為 Phase 2 交付項，2.1 未開始）。
4. `--cluster-reset` 實際旗標組合與 S3 認證方式【待實測】（同 runbook 未回填項、known-issues #29）。
5. server token 跨 Region 複寫副本存在性未驗證（`launch-checklist.md` §3 連動項）。

---

## 3.10 成本模型與定價

**狀態：部分**（成本模型草案完成；定價未拍板）

**證據**
- `docs/cost-model.md`（2026-12-16）：§1 實際資源盤點為**實查**（`aws ec2 describe-*`：4×t3.large、4×8GiB gp3、無 NLB/ALB/NAT）；§2 固定成本（日 ≈$8.0／月 ≈$246【推定】）、§3 變動成本與擴 node 臨界點、§4 四方案定價草案（Free／$29／$79／$249+，損益兩平 ~9 個 Starter【推定】）、§5 不確定事項。
- 關聯：`docs/legal/terms-of-service.md`（「價格尚未定案（待任務 3.10）」）、`hwyuan-portal/backend/data/plans.yaml`（`price_cents` 全 null，待 3.10）。

**缺口**
1. 所有價格除實查外皆【推定】：t3.large $0.0832/hr 為任務指定值、未向 AWS API 查證；gp3/S3/ECR/Cognito 單價為記憶值；上線前須以 Pricing Calculator 複核。
2. **定價未拍板**：方案結構已定（decisions.md 第 12 項），價格待使用者確認；`plans.yaml` 仍全 null。
3. Lab 帳單實際金額未取得（無 `ce:GetCostAndUsage` 權限或延遲），估算與實際可能有落差。
4. DoD 提及的 Windows 授權、PTC 多架構儲存、egress／跨 AZ 流量：Lab 無對應資源，未列入估算（記為不確定）。
5. 注意：`STATUS-MATRIX.md` 仍記 3.10「未開始」——**已過期**，本檔為準（矩阵更新留待主 agent）。

---

## 3.11 Runbooks

**狀態：部分**（8 份草稿完成、超過 ≥6 份要求；`[待實測]` 未回填）

**證據**
- `docs/runbooks/` 8 份（每份 ≥30 行、含情境／影響／處理步驟（指令）／驗證／回滾）：`control-node-replacement.md`、`etcd-restore.md`、`rke2-upgrade.md`、`attestor-reject-node.md`、`image-import-failure.md`、`tenant-suspension.md`、`abuse-handling.md`、`windows-node-failure.md`。
- `docs/STATUS.md`：「8 份 ≥ 6 份要求……`[待實測]`／`[待確認]` 標記需在實際叢集驗證後回填」。
- `docs/known-issues.md` #29：runbook `[待實測]` 未回填列為 3.11 DoD 未完全達成項。

**缺口**
1. **15 處 `[待實測]` 標記未回填**（search_files 實測計數：attestor-reject-node 3、rke2-upgrade 3、abuse-handling 2、control-node-replacement 2、etcd-restore 2、image-import-failure 1、tenant-suspension 1、windows-node-failure 1）。
2. 典型未驗證項：`--cluster-reset` 實際旗標、attestor 日誌路徑、Windows 服務名、降版可行性。
3. 回填前置：實際叢集可用（目前 DiskPressure＋Kyverno webhook 故障阻塞）。

---

## 3.12 上線檢查與公開

**狀態：僅規劃**（檢查表就緒；0 項勾選，未執行任何公開動作）

**證據**
- `docs/phase3/launch-checklist.md`：七大類（法律與條款／監控告警／備份 DR／安全與濫用防護／金流計費／對外公開／文件交接）＋簽署表；每項要求勾選前附證據；「對外開放属需要使用者確認的操作」。
- 依賴证据源：`docs/EXPOSURE-SCAN.md`、`docs/ISOLATION-TEST.md`（§4 安全項）、`docs/abuse-baseline.md`（§4 濫用防護基線）、`docs/phase3/dr-drills.md`（§3 備份項）、`docs/cost-model.md`（§5 成本項）。

**缺口**
1. 全部檢查項未勾選。關鍵阻塞：
   - 條款／PSL 未上線、未提交（0.6a 對外動作待使用者確認）。
   - 監控告警：SNS topic 無訂閱者、無端到端投递驗證（`docs/abuse-baseline.md` §3.4／§4.6）；監控堆疊（1.9/1.10）未部署。
   - 備份：etcd S3 快照排程未建（0.24 未開始）、Velero 未部署（2.1）、server token 跨 Region 副本未驗證。
   - 安全：3.1 BLOCKED、3.2 S1/S2 未測 → 「SSRF／IAM 高风险項目已修復」無法勾選；`abuse-baseline.md` 尚有 6 項缺口（abuse-worker、DNS Firewall、前端表單、自動升降規則等）。
   - 金流：服務商待確認（1.47 未開始）、無真實測試交易。
   - `console.hwyuan.uk` DNS／憑證：0.14/0.14a 未做。
2. 3.10 定價未拍板 → 「成本模型與定價已決定且覆蓋成本」項無法勾選。
3. 3.8/3.9 演練未執行 → 「還原演練已執行或已排程（至少 dry-run）」項未達成。
4. 最終核准：簽署表空白；對外開放前必须取得使用者確認。

---

## 附註

1. **id 覆蓋確認**：本檔覆盖 tasks.md Phase 3 全部 13 個 id（3.1、3.1a、3.2–3.12），無遺漏。
2. **`docs/phase3/compose-compat-plan.md` 不属 Phase 3**：其依據為任務 **1.64**（compose 相容性測試），僅因歸檔位置在 `docs/phase3/` 而一併盤點；其实測狀態（normalizer smoke 10/10 通過、converter 分類比對待回填）見該檔 §6，不計入本覆盖率。
3. **`STATUS-MATRIX.md` 落後**：矩陣將 3.1／3.1a／3.2–3.10／3.12 記為「未開始、無依據檔」，產生於 phase3/ 文件與實測報告建立之前；本檔的證據路径即為矩陣應更新之依據（矩陣更新留待主 agent 決定）。
4. **共同環境阻塞**（影響 3.1、3.2、3.3、3.4、3.7、3.11 的實測推进）：全節點 DiskPressure=True、Kyverno webhook 故障封鎖寫入、`img-compat` 殘骸未清——紓緩後多项 `[待實測]` 可批量回填。