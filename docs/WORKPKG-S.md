# 工作包 S：Phase 3 驗收、測試與上線（WORKPKG-S）

> 產生日期：2026-12-16。依據：`docs/WORK-BREAKDOWN-REMAIN.md` S 節（12 項、42h）、`docs/phase3-coverage.md`、`docs/EXPOSURE-SCAN.md`、`docs/ISOLATION-TEST.md`、`docs/cost-model.md`、`docs/phase3/*`、`docs/runbooks/`、`lab/IMG-COMPAT.md`。
> 範圍聲明：本包盤點不需 cluster 即可完成的部分；集群實測項（3.4–3.9 等）受 Lab 環境阻塞，僅列狀態與缺口。
> 全域限制：本檔不得含金鑰、憑據、token 內容。

## 總覽

| # | 任務 | 狀態 | 不需 cluster 可完成度 | 主要缺口 |
|---|---|---|---|---|
| 3.1 | 租戶隔離自動化測試 | 部分（已執行但 BLOCKED） | 腳本已備；重跑需磁碟紓緩 | DiskPressure 阻塞 T1–T3；無 NetworkPolicy 時 DoD 不可達；未上 CI |
| 3.1a | 外部暴露掃描 | **已實測（含限制）** | ✅ 已完成一次性掃描 | 6443/9345 須由 SG 清單外 IP 複掃；console/NLB/S3 項不適用 |
| 3.2 | 外部滲透測試 | 部分（範圍定案＋部分執行） | ✅ pentest-scope 已有 | S1 SSRF、S2 IAM 未測；§8 回填表空白；需使用者授權對外動作 |
| 3.3 | Linux 映像相容 | 部分（4/5 實測成功） | ✅ 計畫＋實測結果已整理（見下節） | 前 100 清單與全量 crane 未做；抽樣 4/≥15；R2–R5 registry 未測 |
| 3.4 | 特殊映像測試 | 僅規劃，未執行 | 計畫已定義（十案） | P/D/H/G/A 全未執行；需准入政策與 GPU 節點前置 |
| 3.5 | 混沌：控制節點 | 僅規劃＋腳本，未執行 | 計畫＋腳本已備 | 未演練；Lab 無 ASG；計費補齊未驗證 |
| 3.6 | 混沌：AZ 故障 | 僅規劃＋腳本，未執行 | 計畫＋腳本已備 | Lab 拓撲無法真實停 AZ；RTO 記錄空白 |
| 3.7 | 壓力測試 | 僅規劃＋腳本，未執行 | 計畫＋k6 腳本已備 | 前置（metrics-server/HPA/CA/attestor）未就緒；實測記錄空白 |
| 3.8 | 叢集重建演練 | 僅規劃＋腳本，未執行 | 計畫＋腳本已備 | 會摧毀現有 Lab 叢集，排最後；Argo bootstrap 路徑【待確認】 |
| 3.9 | 資料還原演練 | 僅規劃＋腳本，未執行 | 計畫＋腳本已備 | Lab 無獨立 etcd 資料卷；Velero 未部署【待確認】；RTO/RPO 未量測 |
| 3.10 | 成本模型定價 | 部分（模型草案完成） | ✅ cost-model 已有 | 價格全【推定】未查證；定價未拍板；plans.yaml 全 null |
| 3.12 | 上線檢查與公開 | 僅規劃（檢查表就緒，0 項勾選） | ✅ launch-checklist 已有 | 七大類全未勾選；對外開放需使用者確認 |

統計：已實測 1（3.1a）、部分 5（3.1、3.2、3.3、3.10、3.12 之文件面）、僅規劃／腳本未執行 6（3.4–3.9）。
另：3.11 Runbooks（8 份草稿，15 處 `[待實測]` 未回填）屬工作包 O，不在本包 12 項內；其回填依賴 C/S 包集群實測。

---

## 3.3／3.4 image-compat 實驗結果整理（IMG-COMPAT → STATUS）

**實測記錄**：`lab/IMG-COMPAT.md`（2026-12-15，RKE2 4 節點、K8s `v1.37.3+rke2r1`、containerd 2.3.7-k3s1、Ubuntu 24.04）。
**實驗計畫**：`docs/phase3/image-compat-plan.md`（§1 前 100 分類方法 A–E、§1.4 五 registry 來源表 R1–R5、§2 特殊映像十案 P/D/H/G/A、§3 執行順序）。

### 3.3 實測結果摘要

| Image | 結果 | 證據 |
|---|---|---|
| `redis:7-alpine` | 曾 1/1 Running | 拉取 3.231s、16,432,706 bytes |
| `postgres:16-alpine` | 曾 1/1 Running | 拉取 11.392s、119,010,005 bytes |
| `busybox:1.36` | 曾 1/1 Running（6m22s） | 拉取 9.636s、2,217,006 bytes |
| `memcached:1.6-alpine` | 曾 1/1 Running（6m20s） | 拉取 6.284s、6,019,953 bytes |
| `mongo:7` | 拉取失敗 | `no space left on device`（根碟約 7.2GB），**環境問題非映像不相容** |

**結論：4/5 相容**——映像與 RKE2（containerd＋overlayfs）驗證通過。已整理至本檔；`docs/STATUS.md` 之回填不在本包範圍（僅可寫 WORKPKG-S.md 與 docs/phase3/ 小改），留待主 agent 處理。

### 剩餘缺口（需 cluster 或前置解除）

1. 前 100 清單未建立；步驟 C（全量 `crane pull`）與步驟 D（抽樣 ≥15，現僅 4）未執行。
2. §1.4 registry 表：R1 僅部分（containerd 路徑已證；crane 路徑 `[待實測]`）；R2 GHCR／R3 Quay／R4 私有＋自簽 CA／R5 平台 ECR 全 `[待實測]`。
3. `mongo:7` 需根碟擴容（≥ 額外 2GB）或 DiskPressure 解除後重試。
4. **殘骸清理阻塞**：Kyverno webhook 故障封鎖寫入，653+ Evicted pod 無法清；修復後 `kubectl delete ns img-compat` 一次清除。
5. 3.4 十案（P1/P2、D1/D2、H1/H2、G1/G2、A1/A2）全未執行；G2 device plugin 路徑需 GPU 節點（Lab 無）。

---

## 逐項狀態與缺口

### 3.1 租戶隔離自動化測試（4h）
- **狀態**：部分。`docs/ISOLATION-TEST.md`（2026-12-16 實際執行，`hwyuan-operators/tests/isolation-test.sh`，4 次含 6 輪重試，`SCRIPT_EXIT=2`、總結 BLOCKED）。
- **阻塞**：全節點 DiskPressure=True（imagefs 86–93%、`ImageGCFailed`），T1/T2/T3 探測未能執行——環境阻塞非腳本缺陷。
- **缺口**：無 GNP 時預期「跨 ns 可通、IMDS 可達、API 匿名 401」與 DoD「全部被擋」不符——需先 1.19a Calico GNP deny-all＋1.11 IMDSv2 hop limit；其餘 DoD 項（hostPath/device、私有映像、偽造註冊、標籤竄改、VAP、VXLAN）全未測；CI 每日執行未做。
- **不需 cluster 可做**：無（重跑需磁碟紓緩後直接 `./isolation-test.sh`）。

### 3.1a 外部暴露掃描（2h）
- **狀態**：**已實測（含限制）**——本包 12 項中唯一完成主要掃描者。`docs/EXPOSURE-SCAN.md`：4 節點 × 9 埠矩陣、安全關鍵埠 20 項判定 FAIL=0、WARN=8、INFO=8 → PASS（以本次掃描觀點）。
- **缺口**：① 6443/9345「真正外部不可達」未完全證明（掃描源 140.245.120.154 在 SG /32 清單內），需清單外 IP（手機熱點／外部雲端）複掃；② console/admin/NLB/S3 項不適用（1.5/1.6/1.65 未做）；③ SNS 告警接通未做；④ 一次性快照，集群狀態改變須重跑（`tests/exposure-scan.sh`）。

### 3.2 外部滲透測試（4h）
- **狀態**：部分。`docs/phase3/pentest-scope.md` 已定案 S1 SSRF／S2 IAM／S3 Console／S4 Portal／S5 K8s API 五範疇（含禁止事項：不做破坏性測試、不寫入凭据）。
- **已覆蓋**：S3/S4/S5 連通性由 EXPOSURE-SCAN 覆蓋；S5 匿名探測設計沿用 isolation-test.sh T3。
- **缺口**：S1 SSRF（importer 來源限制、重定向／DNS rebinding、`ca_bundle` 濫用面）`[待實測]`；S2 IAM（Lab 無自建 role，審計對象有限）；S4 待 30080 服務上線；§8 結果回填表全空白。**對外動作需使用者授權**（WORK-BREAKDOWN 明確標註）。

### 3.3 Linux 映像相容（4h）
- 見上方「image-compat 實驗結果整理」節。狀態：部分（4/5 實測成功）。

### 3.4 特殊映像測試（4h）
- **狀態**：僅規劃。`docs/phase3/image-compat-plan.md` §2 十案已定義（含步驟與判準、限定受控 Lab namespace、測完清理）。
- **缺口**：十案全未執行；前置未就緒——P/D 案依赖 Kyverno／VAP 准入實際生效（1.16 未安裝、1.17a 未 apply）；G 案需 GPU 節點（G1 可測 Pending 行為、G2 不可測）；DiskPressure 阻塞所有部署類測試。

### 3.5 混沌測試：控制節點（3h）
- **狀態**：僅規劃＋腳本。`docs/phase3/chaos-tests.md` §3.5（情境、預期行為、四項判準）＋`tests/chaos-control-node.sh`（header 明示未執行）。
- **缺口**：未演練；Lab 無 ASG／獨立 etcd 卷，只能模擬「停機→手工重啟＋cluster-reset」；入口網站維護頁需 1.5/1.6；計費「停機期間累積、恢復後補齊」（DoD 核心）未驗證（1.45 billing-worker 未接持久化）。

### 3.6 混沌測試：AZ 故障（4h）
- **狀態**：僅規劃＋腳本。`docs/phase3/chaos-tests.md` §3.6＋`tests/phase3-chaos-az.sh`（`TARGET_AZ` 參數化）；依赖 `docs/runbooks/etcd-restore.md`。
- **缺口**：未演練，RTO 記錄表空白；Lab 單一 Region 有限 AZ 分佈、控制節點單一執行個體，無法真實「停掉 AZ 全部節點」，只能近似；NLB 入口判準依赖 1.5。

### 3.7 壓力測試（4h）
- **狀態**：僅規劃＋腳本。`docs/phase3/stress-test-plan.md`（k6→HPA→CA→node-attestor 擴容鏈路、四步監控驗證、五項判準）＋`tests/phase3-stress-test.js`（k6 ramping VU）。
- **缺口**：未執行，判準表五項全 `[待實測]`；前置未就緒（metrics-server 未部署【待確認】、HPA/CA/attestor 未部署、DiskPressure）；錯誤率 <1%／p95 <500ms 門檻為【推定】待 SLA 定案。

### 3.8 災難復原演練 1：叢集重建（4h）
- **狀態**：僅規劃＋腳本。`docs/phase3/dr-drills.md` §3.8＋`tests/phase3-dr-cluster-rebuild.sh`（`TF_DIR` 可覆蓋）。
- **缺口**：未演練，記錄表空白；**會摧毀現有 Lab 叢集，排全部任務完成後最後做**；Argo bootstrap 路徑【待確認】（`lab/ARGOCD-BOOTSTRAP.md` 為現況參考）；需可丟棄環境＋完整備份＋雙重確認；destroy 範圍控制（`-target`／workspace）未實測。

### 3.9 災難復原演練 2：資料還原（4h）
- **狀態**：僅規劃＋腳本。`docs/phase3/dr-drills.md` §3.9（八步流程、三級回滾）＋`tests/phase3-dr-etcd-restore.sh`；依赖 `docs/runbooks/etcd-restore.md`。
- **缺口**：未演練，RTO ≤4h／RPO ≤24h 未驗證；Lab 無獨立 etcd 資料卷，只能 dry-run 設計；Velero 是否部署【待確認】（2.1 未開始）；`--cluster-reset` 實際旗標與 S3 認證 `[待實測]`（known-issues #29）；server token 跨 Region 副本未驗證。

### 3.10 成本模型與定價（3h）
- **狀態**：部分。`docs/cost-model.md`：§1 實查資源盤點（4×t3.large、4×8GiB gp3、無 NLB/ALB/NAT）、§2 固定成本（日 ≈$8.0／月 ≈$246【推定】）、§3 變動成本與擴 node 臨界點、§4 四方案定價草案（Free／$29／$79／$249+，兩平 ~9 個 Starter）、§5 不確定事項。
- **缺口**：所有價格除實查外皆【推定】，上線前須 Pricing Calculator 複核；**定價未拍板**（decisions.md 第 12 項結構已定、價格待使用者確認）；`hwyuan-portal/backend/data/plans.yaml` 仍全 null；Lab 帳單實際金額未取得；Windows/PTC/egress 未估（Lab 無對應資源）。
- **不需 cluster 可做**：文件面已完成；剩餘為「使用者拍板」動作。

### 3.12 上線檢查與公開（2h）
- **狀態**：僅規劃。`docs/phase3/launch-checklist.md` 七大類（法律／監控告警／備份 DR／安全濫用／金流計費／對外公開／文件交接）＋簽署表就緒；**0 項勾選**。
- **關鍵阻塞**：條款／PSL 未提交（0.6a 對外動作待使用者確認）；SNS 無訂閱者、監控堆疊（1.9/1.10）未部署；etcd S3 快照排程未建（0.24）、Velero 未部署（2.1）；3.1 BLOCKED＋3.2 S1/S2 未測 →「SSRF／IAM 高风险已修復」無法勾選；金流服務商待確認（1.47）；`console.hwyuan.uk` DNS／憑證未做（0.14/0.14a）；3.10 定價未拍板；3.8/3.9 未演練。
- **不需 cluster 可做**：✅ 檢查表本體已有；勾選依赖上游任務與使用者確認。

---

## 執行建議（依 WORK-BREAKDOWN S 節下一步）

1. **較早可做（只讀／文件面，不需 cluster）**：3.1a 已由清單外 IP 複掃收尾；3.2 範圍文件已有（待授权）；3.3 計畫與結果已整理回填 STATUS；3.10/3.12 文件面已有（待拍板／確認）。
2. **集群排程項**：3.1（磁碟紓緩後重跑）→ 3.5/3.7（前置就緒後）→ 3.6（近似演練）。
3. **最後做**：3.8/3.9（全部上游任務完成後；3.8 摧毀性）。
4. **共同環境阻塞**（影響 3.1/3.2/3.3/3.4/3.7/3.11 推進）：全節點 DiskPressure、Kyverno webhook 故障、`img-compat` 殘骸未清——紓緩後多項 `[待實測]` 可批量回填。
5. **需使用者確認**：3.2 滲透測試授權、3.10 定價拍板、3.12 對外開放、0.6a PSL 提交。

## 與其他文件的關係

- `docs/phase3-coverage.md`：13 項（含 3.11）逐項覆蓋率，本檔為其 S 工作包視角的濃縮＋執行建議。
- `docs/STATUS.md`：現僅記 0.1 與 3.11；3.3 之回填不在本包寫入範圍，留待主 agent。
- `STATUS-MATRIX.md` 仍記 3.x「未開始」——已過期，以 `docs/phase3-coverage.md` 與本檔為準（矩陣更新留待主 agent）。
- `docs/phase3/compose-compat-plan.md` 屬任務 1.64（J 包），不計入本包 12 項。
