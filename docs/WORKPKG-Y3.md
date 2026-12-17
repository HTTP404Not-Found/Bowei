# WORKPKG-Y3 — STATUS-MATRIX 第十四版：併入 AA 包（AA1–AA7）升等證據

> 日期：2026-12-17。任務：包 Y3——讀 AA 系列 WORKPKG，更新 `STATUS-MATRIX.md`（升等列以內文判定為準、【WORKPKG-Y3 第十四版】註記、重算統計表、檔首＋檔尾註記）。本檔為該輪工作包報告。僅改 STATUS-MATRIX.md 並新增本檔；未改其他檔；未寫入任何金鑰。

## 一、來源盤點（6 份＋1 份舊包＋1 份缺失）

| 檔 | 位置 | 任務 | 判定 |
|---|---|---|---|
| WORKPKG-AA1.md | docs/ | 1.31／1.38／1.49 | 集群內 RBAC＋env 補齊、live 201/200/204 PASS、TRUST_SYNC 成功 → **升等** |
| WORKPKG-AA2.md | docs/ | 1.61 | 准入政策＋NP 集群實測 PASS → **升等** |
| WORKPKG-AA3.md | docs/ | 2.3 | egress/CPU 告警運行期觸發 PASS → **升等** |
| WORKPKG-AA4.md | **hwyuan-portal/docs/**（不在 docs/） | 2.5 | 前端 /usage 頁上線 → **升等** |
| WORKPKG-AA6.md | docs/ | 2.11 | ServiceMonitor 5/5 up、長期抓取缺口已記錄 → **升等**（口徑見下） |
| WORKPKG-AA7.md | docs/ | 3.1 | CI workflow 已建、未 push 未生效 → **只加註記，維持部分** |
| WORKPKG-AA5 | **全 repo 查無檔案** | 2.7 BuildKit | 失敗 → 依指示 2.7 列**不改** |
| WORKPKG-AA.md（舊） | docs/ | 1.25／1.7／0.24 | 2026-12-16 舊包，結論已於當時併入（三列已有【WORKPKG-AA】註記），本輪不再重併 |

1.14／1.16 等列依指示未碰。

## 二、升等明細（7 列，部分→完成）

### 1.31 portal-api 骨架（AA1）
- ClusterRole hwyuan-portal-backend 補齊：argoproj.io/applications CRUD＋namespaces patch＋secrets get/list（最小唯讀，can-i 實測 secrets create=no）。
- env 補齊：ARGOCD_BACKEND=direct→kubectl、ARGOCD_REPO_URL（git-daemon）、TRUST_SYNC_BACKEND=kubernetes。
- 集群：Argo CD platform-portal Synced/Healthy @ baa64bd、新 pod Ready 0 重啟。
- live 實測：GET /v1/apps 200、POST 201、PATCH 200、DELETE 204、audit 落帳。
- 殘留（如實記錄）：DoD「CI 推 ECR」屬 Lab 約束替代——影像人工推 ECR＋Argo CD 部署；GitHub repo 未 push（依 0.7）。

### 1.38 應用 CRUD 與 app-reconciler（AA1）
- KubectlArgoCDClient 為生產路徑（一行 env 可回退直連）。
- 真 token API live：POST /v1/apps 201→Application CR（label managed-by=app-reconciler＋app-spec annotation、dest t-test）→PATCH 200（CR 同步）→DELETE 204（CR NotFound）。
- 漂移修正 reconcile_all 33 tests 通過（承 KJ）。
- 註：kubectl 路徑為手動同步語義（Application 建立≠自動部署）；既存直連部署之測試應用未代清理。

### 1.49 信任分級與檢舉（AA1）
- TRUST_SYNC_BACKEND=kubernetes 集群內真路徑；ClusterRole 補 namespaces patch。
- live：手機驗證（start/verify，trust new→standard）→sync_tenant_trust→t-test ns label `hwyuan.trust-level=standard` 實測（read_namespace assert）。
- audit：abuse.phone_verified{trust_upgraded:true}＋trust.label_synced 落帳；舉報 API live 測試通過（承 KJ／IM）。

### 1.61 堆疊 namespace 與配額（AA2）
- helm template stack 0.3.1 渲染 4 物件落地；集群實測全 PASS：
  - ResourceQuota 超額 Forbidden 原文；LimitRange 預設注入（cpu 1/1Gi、100m/128Mi）。
  - VAP tenant-image-source 拒非 ECR digest 影像（denied 原文）。
  - stack-baseline NP：同 ns 可達／跨 ns ingress BLOCKED。
- 誠實記錄：跨 ns egress 可達＝chart `egressInternetCIDRs` 含 0.0.0.0/0 的出站設計行為（隔離語義由 ingress 側達成），非 enforcement 失效。

### 2.3 防濫用進階（AA3）
- 運行期觸發實測（POST /v1/abuse/alerts/check）：
  - 負向：egress 50 GiB/h 不告警、cpu 95%/10min 不告警（AND 邏輯正確）、duration 缺→422。
  - 正向：cpu-stress pod top 實測 92.5–96.7%≥90% 持續 40min→alerted:true；12 串流實測 585.8 GiB/h>100→alerted:true。
- AuditLog abuse.alert_raised 2 筆落帳＋LoggingAlertNotifier 輸出；門檻運算子（>/≥ AND）與輸入契約與代碼一致。
- 限制（已記錄）：無自動監控 ingest（告警值由呼叫端量測餵入）；egress 量測為集群內 pod→pod 非公网。手機驗證 live（AA1）、deny list 已接（UA7）。

### 2.5 租戶用量儀表板（AA4）
- 前端 /usage 頁上線：期間窗口選擇（本月／上月／7d／30d／自訂，起＞訖前端守衛）、KPI 卡（窗口費用／月底估算／方案／實際統計窗口）、資源總量（CPU core-hours／記憶體 GB-hours／儲存 GB-hours／流量 GB）、每應用用量表＋總計列；誠實五態無 mock。
- 驗證：tsc --noEmit 與 npm run build exit 0（route ƒ /usage）；映像 aa4-20261217-r1 推 ECR（digest sha256:561b6470…）＋rollout 完成；GET /usage 200 實測。
- 殘留：即時曲線／每日費用圖無後端端點（頁面誠實呈現）；CSV 匯出在 /billing 側。

### 2.11 Argo CD 效能調校（AA6）——升等口徑
- DoD（tasks.md：2,000 個測試 Application 壓測；必要時開 controller sharding）：壓測已達成（UA14 2,000/2,000 @~110s、working set 1312Mi、reconcile 0.381s）；sharding 不需要。
- ServiceMonitor 接入完成並驗證：argocd-servicemonitors.yaml 新增 5 SM（controller/server/applicationset/notifications/repo-server；release label＋namespaceSelector matchNames [argocd] 修正，commits c6a3280→9ee4e11，集群 Synced @ baa64bd）；Prometheus targets 5/5 up、0 lastError、metrics 已入庫（79 metric names、argocd_application_cr_count=32、reconcile p99≈13.4s）；30s 抓取 3 分鐘窗口連續成功；retention 5d＋10GB 上限。
- 殘留（AA6 §5 已記錄）：多日長期趨勢與 2,000 App 同時觀測需重跑 UA14 壓測並待日曆時間（SM 基礎設施就位、重跑自動收集）。

## 三、只加註記、狀態不變（1 列）

### 3.1 隔離回歸自動化（AA7）→ 維持部分
- 已建：isolation-daily.yml（cron 30 18 * * * UTC＋workflow_dispatch、KUBECONFIG_B64 secret 注入、graceful skip）＋run-isolation-probe.sh（CI 精簡子集 5 項：T1 IMDS deny／T4 kube-dns allow／T5 同租戶 allow／T6 跨 ns ingress deny／T9 外部 DNS allow；trap 清理、僅真實失敗 exit 1）＋probe YAML repo 副本×3。
- 已驗證：YAML safe_load／bash -n 通過；graceful 路徑（kubeconfig 缺失／W5_SKIP）實測 exit 0＋::notice::。
- 未生效：GitHub repo 未 push（依 0.7）、secret KUBECONFIG_B64 未設定、真實集群探針路徑待首次 workflow_dispatch 執行 → 依「未 push 的骨架不算完成」慣例維持部分。
- 待辦：首跑前確認 t-ua12 GNP 存在（否則 T1／T6 FAIL＝漂移告警，屬正確行為）。

## 四、統計（第十四版，awk 按狀態欄重算）

| 狀態 | 數量 |
|---|---|
| 完成 | 92 |
| 完成（Lab 降級／替代） | 14 |
| 部分 | 47 |
| 未開始 | 2 |
| 本機無法 | 0 |
| 依決策不做／延後 | 11 |
| **合計** | **166** |

依決策結案 24 列；未完成口徑（部分＋未開始）＝49。本版變動：升等 7 列（部分 54→47、完成 85→92），只加註記 1 列（3.1）。

## 五、矩陣改動清單

- 檔首：新增【WORKPKG-Y3 第十四版更新（2026-12-17）】註記（於 Y2 註記後）。
- 統計表：完成 85→92、部分 54→47。
- 任務列 8 列加【WORKPKG-Y3 第十四版】註記：1.31／1.38／1.49／1.61／2.3／2.5／2.11（部分→完成）、3.1（狀態不變）。
- 檔尾：新增「第十四輪彙整」段落。
- 未碰：2.7（AA5 失敗）、1.14／1.16 及其他所有列。