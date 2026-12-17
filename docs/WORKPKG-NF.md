# WORKPKG-NF — hwyuan-portal/backend 15 項唯讀稽核

日期：2026-12-16（18:26 版 STATUS-MATRIX 之後）
性質：**唯讀稽核**。未改任何 backend 程式、未改 STATUS-MATRIX.md；本檔為唯一產出。
範圍：1.31、1.33、1.36b、1.38、1.39、1.40、1.49、1.53、1.54、1.62、2.3、2.4、2.5、2.6、2.7（共 15 項）。

## 0. 結論摘要

| 判定 | 項目 |
|---|---|
| 矩陣已「完成」，稽核確認證據充分，無需動作 | 1.33、1.39 |
| **建議升等「完成」** | 1.53（DoD 四條全覆蓋）；1.54（有條件升等，見 §2.9） |
| 維持「部分」，但矩陣文字需回填新證據／修正 | 1.31、1.36b、1.38、1.40、1.49、1.62、2.3、2.4、2.6、2.7 |
| 維持「部分」，文字大致准确 | 2.5 |

稽核基線：`STATUS-MATRIX.md`（398 行，2026-12-16 18:26 版；15 列行號 109/111/116/119/120/121/134/138/139/147/158/159/160/161/162）＋最新 WORKPKG 交付檔（JL 17:25、CO 15:50、CQ 15:00、IN 17:35、JE 17:54、HU 16:56、L 07:03、Z、V、AF、IA、IM、JN、KV、MF 18:20、MM 18:16、LX 18:17、IF、HV、KC、JM、AK、GW/FU/GH、CZ、T、FX、FD 等）＋ backend 原始碼／CI／gitops 現況直接核對。

自跑驗證：`hwyuan-portal/backend` 全量 pytest **573 passed, 0 failed（38.26s）**——高于 MF 報表的 550，其後工作包又有增測，無回歸。

## 1. 方法

1. 逐列讀 18:26 版矩陣 15 列原文。
2. 對 `plan/docs/tasks.md` 該項 DoD 原文逐條比對。
3. 查最新 WORKPKG 交付檔的實測記錄（本機測試＋集群 E2E＋真 AWS/真 DNS）。
4. 對原始碼直接核對關鍵缺口宣稱（唯讀 grep）：`app/routers/`（24 模組）、`app_reconciler.py`、`trust.py`/`trust_k8s.py`、`cluster_executor.py`、`secrets_manager.py`、`tenants.py`、`admin.py`、`apps.py`、`abuse.py`、`usage.py`、`builds.py`、`.github/workflows/ci.yml`、`hwyuan-gitops/platform/argocd/`、`requirements.txt`。

## 2. 逐項稽核

### 2.1 1.31 portal-api 骨架 — 維持「部分」

**已覆蓋**
- FastAPI 骨架、健康檢查、per-tenant/per-IP 限流中介層（in-memory）：【WORKPKG-L】。
- Cognito JWT 真實驗證（RS256＋kid、exp、iss 全驗）：【WORKPKG-L】接線、【WORKPKG-GW】BL-072 SRP 取得測試用戶、【WORKPKG-KC/HV】Lab 池端到端真 JWT E2E（HV：`GET /v1/tenants/me` 200，租戶 `hde2e`、配額 quota_apps=5）。
- Alembic：初始 revision `bdc3ee42025f`【L】，其後鏈 `a1c0e5f9d2b4`【AK】→`d4e5f6a1540b`【CO】→`f5e6d7c8b9a0`【IN】。
- 已部署 Lab 叢集（hwyuan-portal ns，backend 1/1 Running，`/health` 實測 200；image `lab-amd64-v5`，`APP_ENV=production`＋COGNITO_* 已配置）。

**仍缺（DoD 第 2 句「CI 推 ECR 並由 Argo CD 部署」）**
- 直接核對 `hwyuan-portal/.github/workflows/ci.yml`：僅 backend pytest＋frontend npm build，**無 ECR push job**。
- 直接核對 `hwyuan-gitops/platform/argocd/`：僅 install/kustomization/namespace，**無 hwyuan-portal Application**；現況为 lab-override 手動 apply。
- 次要：Alembic 未在真實 PostgreSQL 上跑過（Lab 用 sqlite；CO/IN 未解事項已列）。

**升等建議**：不升等。矩陣文字前半段「未對接真實 Cognito；Alembic 初始 revision 未生成」已被 L/KC/HV 推翻，建議清理舊 prefix、統一引用，殘留缺口改寫為：「CI→ECR push 未做（ci.yml 僅測試）；Argo CD Application 未建（gitops 無 portal 条目，現為手動 apply）；Alembic 未對 PostgreSQL 實跑」。

### 2.2 1.33 租戶建立流程 — 矩陣已「完成」，確認

**已覆蓋**
- 用戶名驗證（`[a-z0-9]{3,20}` 不得含 `-`）→建租戶→namespace 欄位與配額就緒（Plan 配額取值＋shared-mini fallback）：【L】＋【CO】補齊；本機 23/23【KC】。
- 真實 Cognito 首次登入串接：【GW】BL-072、【KC】集群端真 JWT E2E 20/20、【HV】8/8（me/apps/SSE/usage/負向 401×2；WS Bearer 缺陷已在 image `sha256:d71682ff…` 修復）。

**仍缺（備註級，不影響升等）**
- `create_tenant` 只寫 DB（`namespace=f"t-{username}"` 为欄位值），真實 k8s namespace 建立屬部署鏈（reconciler 側）。
- namespace 命名不一致：`tenants.py` `t-{username}` vs `k8s_exec.py::pod_selector_for` `tenant-{app.tenant_id}`（IM §8 既有問題，接真 client 前需釐清權威命名）。

**升等建議**：無需動作（已完成）。建議備註補一句「namespace 實際建立屬部署鏈；命名不一致待釐清」。

### 2.3 1.36b 租戶 registry 憑證 — 維持「部分」（建議升等文字见下）

**已覆蓋**
- `secrets_manager.py`（Protocol＋InMemory／AwsSecretsManager，boto3 延遲 import）＋`registry_credentials` router（PUT/GET/DELETE）：【L】。明文只進 SM、DB 只存 `secret_ref`；`resolve_credential()` 为 enforcement point（刪除後抛 `CredentialUnavailable`，有測試）；revoke 路徑寫 audit log（本次直接 grep 核實）。
- `boto3>=1.35` 已入 `requirements.txt`（JL 補上，L 当时未解事项#2 已解除）。

**仍缺**
- **無真實 AWS Secrets Manager live 寫入驗證**：grep 全 WORKPKG 無任何包宣稱真 SM 實測；交付為 InMemory＋Aws client 程式路徑＋單元測試。
- production `SECRETS_MANAGER_BACKEND` 未切 aws（預設 memory）。
- DoD 路徑 `tenants/<租戶>/registry/<id>` vs 實作 `hwyuan/tenants/{tid}/registries/{rid}`：語義等價但命名不同，需對齊或註記。
- 1.36b 無專屬 STATUS（矩陣證據欄为「—」）。

**升等建議**：建議「部分→完成（有條件）」：DoD 四條（寫 SM、API 不回傳明文、刪除後無法再匯入、稽核記錄）均有實作＋測試覆蓋；備註「真 AWS SM live 寫入驗證未做、production backend 切換屬部署層、SM 路徑命名與 DoD 不同（語義等價）」。若堅持真測標準，则維持部分、缺口同上。

### 2.4 1.38 應用 CRUD 與 app-reconciler — 維持「部分」

**已覆蓋**
- 應用 CRUD＋稽核＋配額骨架：【L】；三鉤子接 `sync_app`＋`reconcile_all` 全量漂移修正（24 測試）：【AK】。
- 元件側 Argo CD client：`hwyuan-operators/app-reconciler/` `KubectlArgoCDClient` 完成（IU/JB，33 passed，集群端 8/8）。

**仍缺**
- 直接核對 `app/services/app_reconciler.py:221-223`：factory 註明「目前僅 memory；真實 client 待接線」，`ARGOCD_BACKEND` 預設 memory。
- 集群 deployment 未設 `ARGOCD_BACKEND=kubectl`（IU 明示 portal backend 正式接線「範圍外」）；部署鏈未接。

**升等建議**：不升等。矩陣已引用 IU/JB，文字准确；建议補一句「portal backend 自身 factory 仍 memory（app_reconciler.py:223），集群 env 未切換」以区分元件側与 backend 側。

### 2.5 1.39 子網域分配 — 矩陣已「完成」，確認

**已覆蓋**：產生／唯一性／30 天回收期／衝突加後綴邏輯與測試【L】；boto3 真 client＋真 AWS create→verify→delete→清除寫入驗證（3 個 zona：`tcp.hwyuan.uk`=`Z023188618NBGYXDCXUFP` 等）【JL】。

**備註（不影響升等）**：正式部署未啟用 `ROUTE53_BACKEND=boto3`（需 task role 權限）；萬用憑證 DNS 為【推定】。與 1.39 升等時 JL 的真寫入驗證一致，證據充分。

**升等建議**：無需動作。

### 2.6 1.40 日誌、網頁終端、attach — 維持「部分」

**已覆蓋**
- WS logs/terminal 骨架（4401/4403/4404）＋REST 日誌快照＋租戶隔離＋attach 端點授權/audit/501 明示：【L】【AK】；前端已接：【AF】。
- 集群端 E2E 全過：【HD】WS Bearer 修正生效＋E2E_ALL_OK；【IA】完整協定實測——logs（hello→log×2→stream_end(eof)）、terminal（pty 80×24→echo→resize 100×30→close→closed(client)）、attach 400/501/401/404 如設計＋audit、跨租戶 WS 403／REST 404 隔離。

**仍缺（DoD 硬缺口）**
- ①真實 k8s exec/SPDY attach 未接線（interactive attach 維持 501）——DoD「可 attach」未達成。
- ②集群日誌後端为 mock：`K8S_LOG_BACKEND` 未設、後端映像無 kubectl 二進位（IA 未解）。
- ③terminal 为 mock echo，非真實 exec 進 pod。

**升等建議**：不升等。矩陣已引用 HD/IA，准确；残留缺口如上三條。

### 2.7 1.49 信任分級與檢舉 — 維持「部分」，文字需回填

**已覆蓋**
- 信任三級（new/standard/trusted、30 天升級）：【L】；補測 10 tests：【BJ】。
- 檢舉 API＋前端檢舉表單＋namespace 信任標籤連動（in-memory syncer）＋12 測試：【IM】。
- 全線實測：【JN】檢舉 API 201＋audit 無聯絡明文；狀態機兩側（phone→new→standard＋`trust.label_synced` audit；trusted 需 verify_payment＋advance_days_clean(30)＋approve_review）；SNS 真鏈路 publish→SQS→worker 全過。
- **真 k8s syncer 程式碼**：【MM】`trust_k8s.py` `KubernetesNamespaceLabelSyncer`（CoreV1Api.patch_namespace）＋factory `TRUST_SYNC_BACKEND=kubernetes`＋`kubernetes>=30`（實裝 37.0.3），509 passed。

**仍缺**
- ①report status 停 `open` 未閉環（worker 不回寫 portal DB）：JN 未解#2。
- ②worker hooks 為記錄型骨架（不實際執行處置）：JN 未解#3。
- ③`TRUST_SYNC_BACKEND=kubernetes` 仅程式碼層完成；集群部署切換＋信任標籤實際下發生效**無驗證記錄**（JN 未解#4 為 MM 前時點，MM 後無人補測）。
- ④namespace 命名不一致（同 1.33 備註，IM §8）。
- ⑤真實 SMS 供應商未接（OTP skeleton 不真送；Z：供應商與費率待定）。

**升等建議**：不升等。矩陣（134 列）僅引用 IM/JN，**建議回填 MM 證據**，缺口改寫为上述五條。

### 2.8 1.53 手動調整資源 API — **建議升等「完成」**

DoD（tasks.md）：PATCH 支援 replicas/resources/autoscaling/rebalance；:preview 回傳費用變化＋配額檢查；超方案配額拒絕；HPA 開啟時不接受手動副本數。

**已覆蓋（逐條）**
- PATCH replicas/resources＋:preview 費用 delta：【L】（零變化／擴容 delta／不寫 DB／超配額 403／HPA 400 測試通過）。
- autoscaling/rebalance 欄位【推定】已由【CO】實作：欄位＋超配額 403＋HPA 開啟拒手動 replicas＋測試（310 passed）。
- 直接核對 `app/routers/apps.py:181-192`：`PATCH/POST /{app_id}:preview` 存在，docstring 明示 1.53 語義。

**仍缺（備註級）**
- 費用單價為【推定】（真實費率待 3.10）。
- 變更在集群端落地依賴 reconciler（1.38/1.22），非本項 API 範圍。

**升等建議文字**：「完成。PATCH replicas/resources/autoscaling/rebalance＋:preview 費用與配額檢查＋超配額 403＋HPA 拒手動副本數，後端實作與測試齊備（L／CO，310 passed）。備註：費用單價【推定】待 3.10；集群端落地屬 1.38/1.22。」

### 2.9 1.54 營運 API：節點、ASG、重新平衡 — **建議有條件升等「完成」**

DoD：/v1/admin/nodes（請求與實際用量、Pod 分佈）、cordon、drain；ASG min/max 修改後 CA 採用新值；rebalance 改門檻、立即執行、暫停與恢復；全部寫 audit_logs。

**已覆蓋**
- admin API 全套（nodes/cordon/uncordon/drain/ASG GET+PATCH/rebalance plan-execute-pause-resume＋RebalanceState 表＋audit）：【L】【CO】。
- API＋狀態機＋稽核 19/19：【JM】。
- **集群層實際搬移已達成**：【MF】`cluster_executor.py`（`KubectlClusterExecutor` 真集群／`RecordingClusterExecutor` mock／`PORTAL_CLUSTER_BACKEND=kubectl`）；execute 真搬 pod（cordon→drain，`--ignore-daemonsets --delete-emptydir-data --timeout=120s`）、集群失敗 502 且 DB 不變；**Live 實測 pod 自 `ip-172-31-38-199` 搬離**；23 測試、全 suite 550 passed。→ 矩陣「集群層實際搬移未達成」已被 MF 解除，但**未回填**。

**仍缺**
- ①「CA 採用新 min/max 值」未驗證——Lab 为靜態 EC2 節點、無真實 ASG（環境限制，属【推定】層）。
- ②節點「實際用量」（cpu_used_millicores 等）無自動同步機制：直接 grep 無 sync job，數據靠 seed（MF 仅提供 verification/sync 指令構造）。

**升等建議文字**：「完成（有條件）。admin nodes/cordon/drain/ASG/rebalance API＋狀態機＋稽核 19/19（JM）；集群層真搬移已 Live 實測（MF：pod 自 ip-172-31-38-199 搬離，550 passed）。備註：CA 採用新 min/max 因 Lab 無真實 ASG 未驗證【推定】；節點實際用量無自動同步（靠 seed）。」若堅持「CA 採用」為硬 DoD，则維持部分、缺口收窄为①②兩條。

### 2.10 1.62 堆疊 API — 維持「部分」，文字需修正

**已覆蓋**
- convert/CRUD/:diff/:update/匯出/刪除：【L】；:update 差異分類（added/removed/changed/unchanged）＋具名卷 `retained_volumes`：【CO】；API 文件 51 paths/64 ops：【DI】。
- 集群端契約 E2E 34 項全 PASS（:update retained_volumes、:diff 分類）：【IF】。
- **「更新只同步變動服務」集群端已實測**：【LX】helm upgrade 只改一服務時僅該服務 Deployment 更新、其餘零變化；新增/移除同模式；Kyverno＋VAP 全程生效零繞過。→ 矩陣「集群端行為未實測」已被 LX 解除，但**未回填**。

**仍缺（LX 發現的真實缺口）**
- ①具名卷資料保留**集群層無機制**：移除具名卷→helm prune PVC（gp3 reclaim=Delete，資料销毁）；API `retained_volumes` 只是記錄，reconciler（1.22/1.57）必須補保留逻辑。DoD「具名卷資料保留」未達成。
- ②部署到叢集本身屬 reconciler/1.57（L 未解）。

**升等建議**：不升等（①為 DoD 硬缺口）。文字修正：回填 LX，缺口改寫为「具名卷保留僅 API 記錄層，集群層 helm prune 會销毁 PVC（LX 實測），待 reconciler 1.22/1.57 補；部署鏈屬 1.57」。

### 2.11 2.3 濫用防護進階 — 維持「部分」，文字需回填

**已覆蓋**
- 後端實作＋測試（240→267 passed）：【Z】——手機驗證 OTP start/verify（`abuse.py`/`account.py`，直接核實路由存在）、高風險映像清單＋check-image、出網流量/CPU 告警門檻檢制（`alerts/check`）。
- 檢舉/濫用全線實測＋SNS 真鏈路：【JN】。

**仍缺**
- ①真實 SMS 供應商未接（skeleton 不真送；供應商與費率待定）。
- ②高風險映像清單为子字串比對 skeleton（正式需 Kyverno/image-inspector digest 比對；Z 未解）。
- ③告警門檻【推定】（出網 100 GiB/h、CPU 90%/30min、OTP 6 碼/300s/5 次）；正式告警鏈（CloudWatch/PrometheusRule→SNS）未部署：【FX】terraform flag 已翻 true 但未 apply；SNS email 訂閱 PendingConfirmation（OWNER-ACTIONS B1，需人工點確認）。
- ④前端未接。
- ⑤「付款驗證後升級」完整联动屬 1.49（Z 仅到 new→standard）。

**升等建議**：不升等。矩陣（158 列）僅引用 Z，建議回填 JN（SNS 真鏈、檢舉實測）＋MM（信任標籤真 client），缺口如上五條。

### 2.12 2.4 自訂網域綁定 — 維持「部分」，文字大致准确

**已覆蓋**
- TXT 驗證狀態機＋CNAME 檢查後端＋設計文件：【V】；映像 404 解除：【CG】發現→【CN】重建部署複測。
- **真 DNS 驗證鏈 18 項全 PASS**：【KV】Cloudflare 寫 TXT `_hwyuan-verify.<domain>`＋CNAME→`ingress.hwyuan.uk` 後 `:verify` 200 `verified`、`txt_verified_at`/`cname_verified_at` 落庫、傳播約 10 秒、清理三層零殘留。
- 集群契約：【IF】離線 verify→failed「不假裝成功」。
- ACME HTTP-01 被 redirect catch-all 攔截實測（301/308）：【FU】BL-016，建議 DNS-01 或 cert-manager solver。

**仍缺（DoD「憑證→路由生效」）**
- ①憑證 provisioner 未注入：域名停在 `verified`，不會變 `active`（KV/矩陣已記）。
- ②ACM＋NLB SNI 或核可 LE 未做；憑證配額未確認（V 未解）。
- ③ACME 路徑需改 DNS-01/cert-manager（FU 結論）。

**升等建議**：不升等。現有文字已引用 KV/IF，建议補 FU 的 DNS-01 結論与「憑證配額未確認」。

### 2.13 2.5 租戶用量儀表板 — 維持「部分」，文字大致准确

**已覆蓋**
- 用量彙總端點 `GET /v1/usage/summary`（直接核實）＋設計文件：【V】；前端已接：【AF】；契約欄位齊全（tenant_id/period/totals/apps/plan_code/estimated_total_cents）：【IF】；404 解除：【CN】。

**仍缺**
- ①DoD「顯示各應用 CPU、記憶體、流量與費用」：仅當月聚合，**無 per-app 時序**（無 time-series metrics API；AF 核實）。
- ②`usage_records` 計量管線排程 job（1.43b 側）未接→Lab `apps=[]`（零值為契約預期，非 bug）。
- ③真實費率待 3.10；④流量指標名【推定】（待實際 Traefik 欄位）。

**升等建議**：不升等。文字建議補「前端已接（AF）＋契约 E2E（IF）」与上述四條缺口。

### 2.14 2.6 docker-compose 進階 — 維持「部分」，一處文字需修正

**已覆蓋**
- compose build 拒絕（400 指引 POST /v1/builds）＋設計文件：【V】；`:validate`／`:convert-advanced` 分類正確（depends_on/ports→adjusted、healthcheck→noted）：【IF】；映像已部署：【CN】。

**仍缺**
- ①**CLI `hwyuan compose up -f docker-compose.yml` 未實作**（直接 grep backend 無任何命中）——矩陣写「未實測」，應修正为「未實作」。
- ②Compose OCI 套件評估未做。
- ③`build:` 服務部署依赖 2.7 build runner（未配置，見 2.15）。

**升等建議**：不升等。修正「CLI 工具 hwyuan compose up 未實測」→「CLI 未實作」。

### 2.15 2.7 從 Git repo 建置 — 維持「部分」，文字准确

**已覆蓋**
- builds API（POST 201 queued／GET list／GET detail／:cancel；`image_digest` 欄位）＋設計文件：【V】（直接核實 `builds.py` 路由齐備）；契約 201＋4 負例 400＋cancel 409：【IF】；映像已部署：【CN】。

**仍缺（DoD 主體全未做）**
- ①build runner 未配置（離線環境，job 維持 queued）。
- ②BuildKit 於 Kata 內實建未做。
- ③推送至 `tenants/<租戶>/` 並以 digest 部署未接。
- ④compose `build:` context 可建未做。

**升等建議**：不升等。现有文字准确。

## 3. 升等建議總表（供矩陣維護者取用）

| 項目 | 現況 | 建議 | 一句理由 |
|---|---|---|---|
| 1.31 | 部分 | 維持＋文字清理 | CI→ECR／Argo CD Application 未做（ci.yml 与 gitops 直接核實） |
| 1.33 | 完成 | 無需動作 | KC 20/20＋HV 8/8 真 JWT E2E |
| 1.36b | 部分 | 可升「完成（有條件）」或維持 | DoD 四條有實作＋測試；缺真 SM live 驗證 |
| 1.38 | 部分 | 維持 | backend factory 仍 memory（:223）；元件側完成属 operator |
| 1.39 | 完成 | 無需動作 | JL 真 AWS 寫入驗證 |
| 1.40 | 部分 | 維持 | 真 exec/SPDY attach 501；日誌後端 mock |
| 1.49 | 部分 | 維持＋回填 MM | report 未閉環、集群下發未驗證、SMS 未接 |
| 1.53 | 部分 | **升「完成」** | DoD 四條全覆蓋（L/CO，310 passed） |
| 1.54 | 部分 | **有條件升「完成」** | MF Live 真搬移已解除集群缺口；CA 採用屬環境限制、用量無自動同步 |
| 1.62 | 部分 | 維持＋回填 LX | LX 已實測「只同步變動服務」；但具名卷保留集群層會 prune PVC（硬缺口） |
| 2.3 | 部分 | 維持＋回填 JN/MM | SMS/映像 digest/告警鏈/前端未做 |
| 2.4 | 部分 | 維持 | 憑證 provisioner 未注入；ACM/LE 未做；配額未確認 |
| 2.5 | 部分 | 維持 | 仅月度聚合；計量管線未接；費率待 3.10 |
| 2.6 | 部分 | 維持＋修正文字 | CLI 未實作（非「未實測」） |
| 2.7 | 部分 | 維持 | build runner／BuildKit Kata／digest 部署全未做 |

## 4. 残留問題與交接（不改任何程式，僅記錄）

1. **矩陣未回填**：MF（1.54 集群搬移）、LX（1.62 helm 實測）、MM（1.49 真 k8s syncer）、JN（2.3/1.49 全線實測）均未出现在对应列——建议下一版矩阵维护时回填。
2. **namespace 命名不一致**（`t-{username}` vs `tenant-{tenant_id}`）：1.33/1.40/1.49 共同前置，接真 k8s client 前必须釐清權威命名（IM §8）。
3. **集群環境變數切換**：`SECRETS_MANAGER_BACKEND=*** `ROUTE53_BACKEND`、`TRUST_SYNC_BACKEND`、`K8S_LOG_BACKEND`、`ARGOCD_BACKEND`、`PORTAL_CLUSTER_BACKEND` 六個 factory 開關程式碼齐備，但 production deployment 均未切換——属部署层（gitops/lab-override）工作，非 backend 程式缺口。
4. **1.36b 无专属 STATUS**：证据栏「—」，建议补 `hwyuan-portal/backend` STATUS 条目或指向 WORKPKG-L。
5. 本稽核全程唯讀；唯一寫入为本檔。backend pytest 自跑 573 passed 作为基线证据。
