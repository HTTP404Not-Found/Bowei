# 評估：Phase 2 剩餘設計（任務 2.3、2.6、2.7、2.11）

> 版本：v0.1（2026-12-16）｜依據：`plan/docs/tasks.md` 第 306–323 行。
> 狀態標記：【未實測】＝未在環境中驗證；【推定】＝建議值，與實際不符時以實際為準。
> 本文件為設計草案，四項任務維持「未開始」狀態；實作與實測後應另開各任務專屬 STATUS。

---

## 一、任務 2.3 濫用防護進階（DoD：tasks.md 第 306–307 行）

**DoD 原文**：手機驗證、高風險映像清單、出網流量異常告警、CPU 長時間滿載告警。

### 1.1 目的

在 1.48（GuardDuty 偵測）／1.49（信任分級與檢舉）基線之上，補四項「進階」防護：入口門檻（手機驗證）、映像風險擋線（高風險映像清單）、以及兩條資源／流量異常告警，降低共享池被濫用（挖礦、掃描、 Spam）的風險。

### 1.2 現況與依據

- 既有：`docs/abuse-baseline.md`（GuardDuty → EventBridge → SNS `hwyuan-platform-alerts`；DNS Firewall 因 Lab IAM 權限無法建【未實測】）；`TrustLevel`（new/standard/trusted）模型已實作於 `hwyuan-portal/backend/app/models.py`。
- 既有：`docs/runbooks/abuse-handling.md`、`docs/legal/acceptable-use-policy.md`（禁挖礦、掃描、垃圾郵件）。
- 缺口：無手機驗證流程；無映像風險清單機制；出網流量與 CPU 滿載無專門告警（僅 GuardDuty 網路層訊號【推定】）。

### 1.3 設計草案

| DoD 項目 | 設計 | 落點 |
|---|---|---|
| 手機驗證 | 註冊流程加手機OTP（簡訊／WhatsApp【推定：待金流與供應商確認】）；未驗證手機的租戶 TrustLevel 固定為 `new`，且限縮出站與方案；驗證狀態記錄於後端 `users` 表欄位【推定】 | `hwyuan-portal/backend`（auth router）＋前端註冊頁 |
| 高風險映像清單 | 維護一份 deny/allow 清單（例：已知挖礦工具映像、proxy 類映像），以 ConfigMap `high-risk-images` 存放；準入層（Kyverno 政策或既有 image-inspector）在部署時比對映像名稱／digest，命中即拒絕並寫 `audit_logs` | `hwyuan-gitops/policies`（Kyverno）＋`hwyuan-operators/image-inspector` |
| 出網流量異常告警 | 以 VPC Flow Logs（既有 90d 保留）聚合每租戶 namespace 節點／ENI 的出網 bytes；超過方案上限（對接 2.26 `ops/cost-protection.md` 門檻【推定】）觸發 CloudWatch Alarm → SNS | Terraform（`hwyuan-infra`）＋CloudWatch |
| CPU 長時間滿載告警 | kube-prometheus-stack 既有；新增 PrometheusRule：某 Pod CPU 使用率 ≥90% 持續 30 分鐘【推定】→ Alertmanager → SNS（經既有告警串接） | `hwyuan-gitops/platform/kube-prometheus-stack` 或獨立 rule ConfigMap |

### 1.4 前置條件

1. 手機驗證供應商與費率待定（與 1.47 金流同批確認）；OTP 簡訊 Gateway 在 us-west-2 的送達率【未實測】。
2. Flow Logs 已啟用（abuse-baseline 已列資料來源）；CloudWatch Alarm 的 IAM 權限在 Lab 帳號內可用性【未實測】。
3. 高風險映像清單的初始內容需法遵／營運共同定案（對接 acceptable-use-policy）。
4. TrustLevel 與驗證狀態的聯動規則需寫入 `decisions.md`。

### 1.5 未實測事項（全部【未實測】）

1. OTP 簡訊送達率與延遲（各電信業者）。
2. Kyverno 映像清單政策對 digest 引用（`image@sha256:...`）的比對行為——名稱比對可繞，digest 清單維護成本高，需取捨。
3. Flow Logs 聚合到「租戶」粒度的實際可行性（共享節點多租戶時，ENI/IP 歸屬映射）。
4. CPU 滿載告警的閾值與誤報率（合法 batch 工作負載也會滿載）。
5. abuse-worker 尚未完工（baseline §4），告警下遊自動處理仍缺。

---

## 二、任務 2.6 docker-compose 進階＋CLI（DoD：tasks.md 第 312–313 行）

**DoD 原文**：命令列工具 `hwyuan compose up -f docker-compose.yml`（經 `/api/`）；含 `build:` 的服務改用 2.7 從 Git 建置後部署；評估支援 Compose OCI 套件（只允許平臺審核過的來源）。

### 2.1 目的

把既有 compose 部署鏈（1.56 compose-normalizer → 1.57 compose-converter → 1.58 stack chart）包裝成一般使用者可用的 CLI，並打通「compose 內含 build」與「OCI 套件來源」兩條進階路徑。

### 2.2 現況與依據

- 1.56 compose-normalizer：**完成**（大小上限、安全解壓、`docker compose config --format json` 實跑、遠端 include/extends 拒絕、變量清單；26 測試）。
- 1.57 compose-converter：**部分完成**（轉換器＋四類報告＋埠推測＋`x-hwyuan` 註解；〈介面定義 17〉部分欄位如 links、os:windows、ulimits 未涵蓋）。
- 1.58 stack chart：**部分完成**（headless Service／sync wave／循環依賴拒／initContainer／Job）。
- 缺口：無 CLI；`build:` 服務無部署路徑（converter 報告類別之一，但未接實際建置）；OCI 套件（compose 檔以 `oci://` 分發）未評估。

### 2.3 設計草案

**CLI（`hwyuan compose up -f docker-compose.yml`）**

1. 形態：Python 包（與 backend 同棧【推定】），入口 `hwyuan`；子命令 `compose up|status|down|logs`。
2. 流程：讀 `-f` 指定檔案（可含 `.env`）→ 直接呼叫既有 `POST /api/v1/apps/...`（或新增 `/api/v1/compose/deploy`【推定】）→ 後端走 normalizer→converter→stack chart→Argo CD 鏈 → CLI 輪詢 Application 狀態至 sync 完成或失敗，輸出轉換報告摘要。
3. 認證：沿用 portal 的 API token（不另建機制）。
4. `build:` 處理：CLI 與後端在 normalize 階段偵測 `build:` → 回應「需先綁定 Git repo」錯誤並引導至 2.7 流程（見第三節），不在 CLI 內本地建置（本地建置違反平臺隔離與鏡像管制【推定】）。

**Compose OCI 套件（評估項）**

- Compose 規範已支持將 compose 檔案以 OCI artifact 分發（`docker buildx bake` / compose 的 `oci://` include【推定：需查當前 compose 版本支持度，未實測】）。
- 設計：只允許平臺審核過的 registry（對接 image-inspector／mirror 白名單）作為 OCI 來源；租戶提交 `oci://registry/...` 時後端先解析、拉取、過同一套 normalizer 安全檢查（遠端 include 拒絕規則仍適用），再進轉換鏈。
- 建議結論【推定】：初期不開放任意 OCI 來源，僅開放「平臺審核清單＋租戶 ECR `tenants/<租戶>/`」兩類。

### 2.4 前置條件

1. 2.7（Git 建置）先完成或至少 API 契約先定，否則 `build:` 路徑只能報錯引導。
2. converter 補齊〈介面定義 17〉未涵蓋欄位（links、ulimits 等），否則 CLI 用戶會遇到靜默丟棄。
3. 後端需有穩定的 compose 部署 API（若 1.63 前端路徑未定，CLI 與前端共用同一 API）。
4. Compose OCI 支持的版本調研（compose v2.x 當前行為【未實測】）。

### 2.5 未實測事項（全部【未實測】）

1. CLI 端到端：本地 compose → API → Argo CD sync → 應用可訪問，完整鏈路一次未跑。
2. `build:` 服務經 2.7 建置後，stack chart 如何注入 digest（契約未定）。
3. OCI include 在 compose-normalizer 的「遠端引用拒絕」規則下會被擋——需設計白名單例外路徑並測試。
4. CLI 對超大 compose（接近 256 KiB 上限）與多服務（maxServices:10）的實際行為。
5. `hwyuan compose down` 的清理語義（刪 namespace 還是僅刪 Application，對接 1.28 退租回收【推定】）。

---

## 三、任務 2.7 從 Git repo 建置（DoD：tasks.md 第 314–315 行）

**DoD 原文**：BuildKit 在 Kata 內建置，推到 `tenants/<租戶>/` 並以 digest 部署；compose 中 `build:` 指向的 context 也能建置。

### 3.1 目的

讓租戶的 Dockerfile／compose `build:` context 在平臺受控環境（Kata）內建置成鏡像，存入租戶專屬 ECR 路徑，並以 digest（非 tag）部署，滿足多租戶隔離與不可變部署。

### 3.2 現況與依據

- image-importer（1.36a）：已有 `tenants/<租戶>/mirror/<digest>` 路徑規劃與 crane 命令產生（29 測試通過）；租戶名驗證 `[a-z0-9]{3,20}`。
- compose-normalizer：遠端引用（含 `git::`）目前一律拒絕——Git 來源需經本任務的安全通道，而非 normalizer 直接放行。
- 全庫無任何 BuildKit 相關實作或評估【查無】。
- Kata 內跑 BuildKit：需 daemon 或 buildkitd；與 2.8 Sysbox 評估的 docker.sock 議題相關（BuildKit rootless 模式可避開 docker.sock【推定】）。

### 3.3 設計草案

1. **組件**：新增 `image-builder` operator（Go 或 Python，與既有 operators 同棧【推定】）：
   - 輸入：Git repo URL＋commit SHA（或 tar context）、Dockerfile 路徑、build args、租戶 ID。
   - 執行：在租戶 namespace 內建 Kubernetes Job，跑 `buildkitd`（rootless，非 privileged【推定】），以 `buildctl build` 組 context 並 `--output type=registry,push=true` 直接推至 `tenants/<租戶>/build:<tag>`，回傳 digest。
2. **安全**：
   - Git 來源：只允許 HTTPS clone、拒絕 `file://` 與本地路徑；repo 大小與 clone 深度上限（`--depth 1`）【推定】；build 容器無出站白名單外的網路（對接 TrustLevel 出站政策）。
   - 資源：Job 設 requests/limits 與 timeout（例 15 分鐘【推定】），防挖礦型 build。
   - 映像管制：build 內 `FROM` 基礎映像須過 image-inspector／mirror 白名單（Kyverno 或 builder 內 pre-step【推定】）。
3. **部署銜接**：build Job 成功 → 回傳 digest → 寫入 Application 的鏡像欄位（generic-app／stack chart 均以 digest 引用）→ Argo CD sync。tag 僅作人類可讀索引，部署一律 digest（與 image-importer 去重邏輯一致）。
4. **compose `build:` 銜接**：converter 遇到 `build:` 時不再報錯，而是產出「build 需求清單」（context 路徑、Dockerfile、args、tags）；2.6 的 CLI/API 將其轉交給 image-builder，逐服務建置後把 digest 回填 stack chart 的鏡像值。
5. **憑證**：推 ECR 用 IRSA 或 per-tenant push 憑證，由 Secrets Manager 派發；不在 Job spec 內嵌明文【全域規則】。

### 3.4 前置條件

1. Kata 節點池可排程 build Job（資源餘量；大量並發 build 需排隊機制【推定】）。
2. ECR `tenants/<租戶>/build/` 路徑與生命周期政策（舊 digest 清退，對接 2.23 保留政策）。
3. Git 來源的授權模式：公開 repo 直接 clone；私有 repo 需 deploy key/token 託管設計（對接 Secrets Manager）。
4. 與 2.8 Sysbox 評估的結論互不阻塞：BuildKit rootless 走 Kata 即可，不依賴 docker.sock。

### 3.5 未實測事項（全部【未實測】）

1. BuildKit（rootless）在 Kata guest 內的實際可行性與性能（overlayfs on virtiofs 是已知難點【推定：需實測】）。
2. build Job 的並發與排隊規模（10 租戶同時 build 的節點壓力）。
3. 私有 Git repo 憑證派發流程端到端。
4. `FROM` 白名單攔截對 multi-stage build 中間鏡像的行為。
5. digest 部署後 Argo CD 的 image updater 策略（是否自動追 tag 最新，或純手動 digest pin【推定：預設 pin】）。

---

## 四、任務 2.11 Argo CD 效能調校（DoD：tasks.md 第 322–323 行，`[待實測]`）

**DoD 原文**：2,000 個測試 Application 壓測；必要時開 controller sharding。

### 4.1 目的

驗證現有 Argo CD 部署（1.1 bootstrap，單實例 application-controller＋repo-server）在目標規模（2,000 租戶應用）下的同步延遲與資源消耗，必要時啟用 sharding，為正式帳號的容量規劃提供資料。

### 4.2 現況與依據

- `lab/ARGOCD-BOOTSTRAP.md`＋`argocd-bootstrap.sh`：官方 stable manifest 單實例安裝，**尚未執行**（等集群恢復）。
- `hwyuan-gitops/platform/argocd/`：目前僅 kustomization＋placeholder——平臺側尚無調校用的 values/patch。
- Argo CD 已知擴展機制【推定：依上遊文件，未在本環境驗證】：
  - `ARGOCD_CONTROLLER_SHARDING`（controller 分片，按 Application 分給多個 controller 副本）；
  - repo-server 副本數與 manifest cache；
  - application-controller 的 `--status-processors`／`--operation-processors`；
  - AppSet（ApplicationSet）批量產生 Application 的規模限制。

### 4.3 壓測設計草案

1. **產生 2,000 個測試 Application**：寫一個 generator（Python 腳本或 AppSet matrix），產生 2,000 個指向同一 dummy Git repo（或 2,000 個極小 repo）的 Application，分散到測試 namespace；每個 Application 含 2–3 個 dummy 資源【推定】。
2. **量測指標**：
   - 全量首次 sync 完成時間（wall clock）；
   - 單 Application 變更 → sync 完成的 P50/P95 延遲；
   - controller／repo-server 的 CPU、記憶體、GC 行為；
   - API server / etcd 側壓力（Application 數量放大 list-watch）。
3. **調校順序（先便宜後昂貴）**：
   - ① 調 `--status-processors`／`--operation-processors` 與 repo-server replicas；
   - ② 開 `ARGOCD_CONTROLLER_REPLICAS` 分片（shard 數＝2【推定】起步），驗證分片後 Application 分配均衡；
   - ③ 若仍不達標的瓶頸在 Git 拉取，加 repo-server 副本＋調整 timeout；瓶頸在 etcd 則考慮 app namespace 拆分或減少 per-app resource 數。
4. **判定門檻**【推定，需與 plan 負責人確認】：2,000 App 全量 sync ＜ 30 分鐘；穩態下變更延遲 P95 ＜ 60 秒；controller 記憶體 ＜ 4 GiB。
5. **產出**：量測報告回填本文件（新增「實測結果」節）＋ `platform/argocd/` 落地調校後的 values。

### 4.4 前置條件

1. 集群恢復且 `argocd-bootstrap.sh` 實際執行成功（目前未跑）。
2. Lab 集群規模（1 控制＋3 工作 EC2）能否承載 2,000 App 的 etcd/API 壓力——可能需先精簡 dummy 資源數，或正式帳號複測【未實測】。
3. 壓測用 Git repo 的來源（本地 Gitea dummy repo 即可，避免外部網路變量）。
4. Argo CD 版本鎖定（stable manifest 隨時間漂移，壓測與調校需同版本【推定】）。

### 4.5 未實測事項（全部【未實測】，本任務本身即 `[待實測]`）

1. 單實例 Argo CD 在 2,000 App 下的實際瓶頸點（未壓測前一切都是推定）。
2. controller sharding 開啟後既有 root-app／platform Application 的行為（分片是否影響 bootstrap 鏈）。
3. Lab 4 節點集群的 etcd 容量與 IOPS 上限。
4. AppSet 批量 2,000 個 Application 的產生時間與 API 壓力。
5. 調校參數的安全值（processors、replicas、cache TTL）需以實測回填，本文件所有數字均為【推定】。

---

## 五、共同未解決事項

1. 四項任務皆未實作、未實測；本文件僅為設計草案，完成實作後應各別開 STATUS 文件並更新 `STATUS-MATRIX.md`。
2. 2.6 與 2.7 有契約依賴（`build:` → Git 建置 → digest 回填），建議先凍結 API 契約再並行實作。
3. 2.3 的流量／CPU 告警門檻依賴 2.22（方案配額）與 2.26（成本保護）的數值定案。
4. 所有涉及 Learner Lab 權限的項目（CloudWatch Alarm、Route 53 Resolver、ECR 生命周期）在正式帳號部署前無法完整驗證。
5. 本文件未寫入任何金鑰、密碼或權杖。
