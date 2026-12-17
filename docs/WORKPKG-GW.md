# WORKPKG-GW — STATUS-MATRIX 第九版升級審核（部分→完成 候選）

- **日期**：2026-12-16（CST）
- **範圍**：只寫 `STATUS-MATRIX.md`、`docs/WORKPKG-GW.md`（本檔）。未刪除或搬移任何檔案；未寫入任何金鑰。
- **證據來源**：15:51–16:12 產出／更新之 32 份 WORKPKG（ER、DY、FM、FN、FP、FQ、FO、FV、FY、FX、FS、FK、FU、GC、GD、GJ、GH、FZ、GG、GF、GB、FT、FW、GE、GA、GM、GI、GR、GK、GL、GO、GT）。WORKPKG-ET 為第八版報告本體、WORKPKG-FJ 已由平行包先併入矩陣，均不重複補註；DV／EF／BS 為 GT 更新檔，不視為新證據包。
- **裁決基準**：`plan/_task-index.json` 之 `dod` 欄位（166 個任務的 DoD 原文），不以 WORKPKG 自述「完成」為準。

## 一、結論

1. **升等 0 項**：135 條「部分」列逐一對照最新證據後，緊鄰候選 9 項（1.19、1.19a、2.22、3.1、1.10、0.17、1.16、1.33、1.37）經 DoD 逐項比對，各有具體未達項目，全部維持「部分」（理由見下節與各列補註）。
2. **補註 31 列**：於矩陣 31 列備註欄末新增「【WORKPKG-GW】」證據註記（含 6 列狀態維持完成之證據補強：0.26、1.5、1.7、1.9、1.34、1.44、1.50、2.1 等），舊敘述一律保留、不抹除。
3. **統計重算**：完成 21／部分 135／未開始 7／本機無法 3，合計 **166**（以正規式重掃 166 列表格驗證，與第八版一致）。
4. **矩陣新增**：檔頭「第九版更新」註記、`## 統計` 區「統計（第九版，【WORKPKG-GW】重算）」行、`## 第九輪彙整` 一節（位於 WORKPKG-FJ 註記節之前）。

## 二、證據（候選審核與補註摘要）

### 2.1 緊鄰候選為何不升「完成」（DoD 逐項比對）

| 候選 | 最新證據 | 未達 DoD 項目 |
|---|---|---|
| 1.19 租戶 chart | GB：tenant-images ECR 真值、ecrConfigured=true（缺陷 C 結案）；GC：portal-api GNP 注入（341 通過）；GA：deny-all GNP t-ga-iso 實測 | 修復後「同 namespace 互通、DNS 解析、Traefik 入站」集群重測未做 |
| 1.19a Calico GNP | GA：六探測（跨 ns／IMDS／K8s API）全 timeout | 「租戶政策無法覆蓋」、真 Calico 叢集、Ingress 方向未測 |
| 2.22 方案與配額 | FN：缺陷 A/B 已修（38 通過）、集群實測 dedicated-gpu→shared-mini 降級通過 | GL（BL-029）：配額值為剩餘容量 4.2–5.8 倍、需修訂；控制器未部署自動執行（「方案變更自動套用」未成常態） |
| 3.1 租戶隔离自動化測試 | GA：連接層隔离成立（BL-054 缺口補上，等價測試偏差已註明） | CI 每日排程（BR workflow）仍未推；主機裝置、節點偽造、標籤篡改、VXLAN 偽造等項目未見完整實測 |
| 1.10 Loki 日誌 | FS：loki-gateway CrashLoop 已恢復、gitops drift 收斂（kubectl diff 空） | 「依 namespace 查日誌」未驗證；irsa-loki 與 S3 後端未確認 |
| 0.17 RDS | GO：密碼可自 Secrets Manager 取得、PG 18.3 實測、alembic 16 表建成 | DoD 明列 **Multi-AZ** 未啟用（附錄 RDS 表亦記「未啟用」） |
| 1.16 Kyverno 安裝 | — | GF（BL-062）：4 條 legacy ClusterPolicy 全 READY=False（需遷 CEL）、mutation gap 未解；ET 已裁決副本分佈偏差維持部分 |
| 1.33 租戶建立流程 | GH：Cognito SRP 取得有效 JWT（無 MFA 阻斷） | 集群端帶 token E2E 受阻（運行中映像過舊）；「首次登入→建租戶→namespace 與配額就緒」全流程未驗證 |
| 1.37 派工決策引擎 | ER／DY／GM：README 14 元件、STATUS 測試數回填、run-all-tests 12/12 PASS（581 測試） | DoD 要求單元測試涵蓋 Windows 2022、386、arm64-only、arm/v7、ppc64le、GPU、hostNetwork、privileged、超大映像等平台矩陣；未見逐項涵蓋證據；Argo 真集群派工未接 |

### 2.2 主要補註證據（一手實測，摘錄）

- **WORKPKG-GO（BL-005）**：RDS `ceq66laflodq…us-west-2`（available、PG 18.3、私有子網路、自動備份 1 日）；master 密碼由 AWS 託管於 Secrets Manager（值 [REDACTED]）；backend Pod→RDS TCP 5432 OK；`alembic upgrade head` 對真 PostgreSQL 成功（`bdc3ee42025f`→`a1c0e5f9d2b4`→`d4e5f6a1540b`，16 表）；運行中 deployment 未改（仍 sqlite）。→ 補註 0.17、1.34。
- **WORKPKG-FN（BL-025/026）**：plan-controller 缺陷 A/B 修復；`pytest -q` 38 passed；集群實測降級 rc 全 0。→ 補註 2.22。
- **WORKPKG-FS**：loki-gateway 1/1 Running、endpoints 10.42.2.13:8080 非空、gitops diff 空。→ 補註 1.10。
- **WORKPKG-GI／FM（BL-070/008/009）**：SSM config.yaml 三參數＋重啟；10257/10259 監听 0.0.0.0、2381 僅私有 IP；Prometheus targets 33/33 全 up（EV 三個 down target 結案）；FM 裁決 etcd 2381 暫不開放。→ 補註 1.9、0.26（FV 相關）。
- **WORKPKG-GB／GC／GA（BL-060/061）**：tenant-images 真值＋ enforcing 啟用；portal-api GNP probe/注入（341 通過）；deny-all GNP t-ga-iso 六探測全 timeout。→ 補註 1.19、1.19a、3.1。
- **WORKPKG-GF（BL-062）**：4 條 legacy ClusterPolicy READY=False（Unsupported）、mutation gap 未解、windows-validate 集群 NotFound。→ 補註 1.16、2.17。
- **WORKPKG-GH（BL-072）**：pycognito SRP 取得有效 JWT；集群端 E2E 受阻。→ 補註 1.33、1.40、2.1a、2.4。
- **WORKPKG-GD（BL-066/067）**：terraform/dns import.sh 實測失敗（引數順序缺陷＋Invalid index）、state 未生成。→ 補註 0.14、0.14a。
- **WORKPKG-FY（BL-040）**：velero-cred-refresh CronJob＋備份 fy-cred-verify Completed 122/122；Velero 主 Deployment 不消費 cloud-credentials。→ 補註 2.1（另 FZ/GT：CRD 13 口徑）。
- **WORKPKG-FK／FU／FT／FO／FP／FQ／FX／GE／GG／GJ／GK／GL／GM／ER／DY／FW**：HPA 縮減完整週期、ACME HTTP-01 攔截實測、ETP/TG 屬性持久化、traefik repo 不一致修復、userdata token 移除、console /api 404 repo 端修復（未部署）、abuse fan-out 設計定案、OpenCost 24h 窗口告警、cert-demo 殘留盤點、ecr-pull runbook、git init 策略定案、配額值超編、測試基礎設施（581 tests）、openapi 56 路徑重 dumped。→  respective 列補註（1.50、1.7、2.4、1.5、1.7、1.11、1.41、1.48、0.19a、1.44、1.21、0.15、0.7、3.10、2.22、1.37 等）。

### 2.3 驗證

- 狀態重算（正規式掃 166 列表格）：完成 21／部分 135／未開始 7／本機無法 3＝**166**。✅
- `grep -c "WORKPKG-GW" STATUS-MATRIX.md` → 34 處（31 列表註＋檔頭＋第九輪彙整＋第九版統計行）。✅
- 未刪除或搬移任何檔案；只寫 `STATUS-MATRIX.md` 與本檔。✅

## 三、未解決事項

1. **1.19／1.19a 集群重測**：修復後（ED/EK/GB/GC）之「同 namespace 互通、DNS 解析、Traefik 入站」與「租戶政策無法覆蓋」仍未實測 — 下一輪優先。
2. **2.22 配額值修訂**：GL（BL-029）判定 shared-std 等配額值超編（剩餘容量 4.2–5.8 倍），修訂並部署控制器自動執行後才可升等。
3. **3.1 CI 排程**：BR workflow 未推上、每日排程未啟用；主機裝置／節點偽造／標籤篡改／VXLAN 偽造項目未見完整實測。
4. **1.10 namespace 級日誌查詢**：FS 只修復 gateway，查询驗證與 irsa-loki／S3 後端確認仍缺。
5. **0.17 Multi-AZ**：DO 決策未拍板，RDS 仍單 AZ。
6. **GT 交辦**：`STATUS-MATRIX.md` 第 143／332 行仍記「51 paths／64 operations」（DI 歷史快照）；FW 已重 dumped 56 路徑／71 operations，是否更新屬主 agent 決策，本包未改。
7. **GG 新節點**：`hwyuan-worker-kvm`（量測時新加入第 5 台）未收錄於矩陣 4 節點表，是否長期保留待 owner 確認。
8. **FK 之 BL-007／BL-012**：未映射到矩陣列（backlog 項目），建議下一輪確認歸屬。
9. **FX TF 變更**：`enable_abuse_alerts` 仅 validate 通過、未 apply；abuse 訂閱投递未驗證。
10. **本包未執行集群端操作**：所有判定基於 WORKPKG 檔案之一手證據（時點 15:51–16:12）。
