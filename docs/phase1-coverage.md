# Phase 1（1.1–1.68）覆蓋率與證據表

> 產生：2026-12-16。來源：`plan/docs/tasks.md`（Phase 1 共 **90 項**；原任務索引 _task-index.json 為外部 scratch 檔、無 repo 副本）、`STATUS-MATRIX.md`、各 repo `STATUS*.md`／`VERIFY*.md`、`lab/*.md`、`docs/TEST-SUMMARY.md`、`docs/TEST-RUN-2026-12-16.md`。
> 原則：只列「有檔案／指令輸出可查」的證據；查無任何對應實作或驗證檔者，證據欄記「無」。`STATUS-MATRIX.md` 僅引用、未修改。
> 統計：**67 項有證據**（部分或完整）、**23 項證據為「無」**。测试總數引用 `docs/TEST-SUMMARY.md`（2026-12-16 實跑）：backend 148＋operators Python 147＋Go 29＋Kyverno CLI 20＝**444 passed / 0 failed**，另 helm lint 3/3、kustomize 15/15。
> **WORKPKG-DW 回填（2026-12-16）**：本表為盤點時點記錄；DW 依 `docs/WORKPKG-DJ.md` 矛盾表與實地量測回填下列各列（均以「DW 回填」標注，不改寫原始證據）：1.1（Argo CD 已安裝）、1.2（platform 目錄 15→26）、1.16（Kyverno 已安裝）、1.31（backend 測試基線演進至 291 passed）、1.34（PostgreSQL 持久快取已做）、1.40（kubectl 日誌串流與 attach 端點已部分接線）、1.43／1.43c／1.43d／1.63（前端日誌／終端／SSE／rebalance／compose 頁已接線）、1.55 與備註 3（集群 DiskPressure 已恢復，4 節點全 Ready）。`STATUS-MATRIX.md` 未修改（保留給整合包）。

## 證據表

| id | 標題 | 對應實作位置 | 驗證證據（測試名／指令／檔） | 缺口 |
|---|---|---|---|---|
| 1.1 | Argo CD 與 root app | `hwyuan-gitops/bootstrap/root-app.yaml`、`lab/argocd-bootstrap.sh`、`lab/ARGOCD-BOOTSTRAP.md` | `lab/ARGOCD-BOOTSTRAP.md`：script 完成但**尚未執行**；root-app repoURL 為 placeholder | ~~Argo CD 未安裝到控制節點~~ → **DW 回填：Argo CD 已安裝**（WORKPKG-AU 交付；2026-12-16 集群實測 `argocd` ns 7 pod 全 1/1 Running）。仍缺口：root-app 未 hand over（repoURL placeholder `REPLACE_OWNER`）、「跑在控制節點」placement 未補強 |
| 1.2 | platform ApplicationSet | `hwyuan-gitops/bootstrap/applicationset-platform.yaml` | `docs/TEST-RUN-2026-12-16.md` #18：`kubectl kustomize` 15/15 目錄 rc=0（34 resources）；`hwyuan-gitops/VERIFY.md` yq 全檔解析 OK | 元件 manifest 多為 placeholder；未 apply。**DW 回填：`platform/` 現為 26 個子目錄**（2026-12-16 實測；原 15/15 為盤點時點值） |
| 1.2a | 自架 IRSA | — | 無（外部暫存檔 _aws-preflight.md：Learner Lab `iam:CreateRole`＝implicitDeny，本機無法） | 全部；需正式帳號 |
| 1.3 | EBS CSI 與 StorageClass | `hwyuan-gitops/platform/`（無對應目錄，僅 placeholder 元件） | 無 | 全部；`ebs-gp3` StorageClass、PVC 綁定測試未做 |
| 1.4 | Cluster Autoscaler | `hwyuan-gitops/platform/cluster-autoscaler/`（placeholder） | 無 | 全部 |
| 1.5 | Traefik 與公網 NLB | `hwyuan-gitops/platform/traefik/`（placeholder）；RKE2 自帶 Traefik | `lab/CHART-TEST.md`：rke2-traefik 在跑、`ingressroute` CRD 建立成功（間接證據） | platform 版未安裝；公網 NLB 未做 |
| 1.6 | console ALB＋WAF | — | 無 | 全部 |
| 1.6a | 營運後台 HTTPS 登入與 Traefik-admin | — | 無（`lab/COGNITO-TEST.md` 驗證的是租戶池 Cognito 流程，歸 1.33） | 全部 |
| 1.6b | 反向代理安全設定 | — | 無 | 全部 |
| 1.7 | 萬用 DNS 與測試應用 | — | 無 | 全部（demo 用 NodePort，非 DNS） |
| 1.8 | External Secrets Operator | `hwyuan-gitops/platform/external-secrets/`（placeholder） | 無 | 全部 |
| 1.9 | 基礎監控 | `hwyuan-gitops/platform/kube-prometheus-stack/`（placeholder）；RKE2 自帶 metrics-server | `lab/CHART-TEST.md`：`kubectl top`／metrics-server 有供指標（間接） | Prometheus stack 未安裝 |
| 1.10 | Loki 日誌 | `hwyuan-gitops/platform/loki/`（placeholder） | 無 | 全部 |
| 1.11 | 三台工作節點（真實 EC2） | `lab/DEPLOY_STATE.md`、`lab/AWS_RESOURCES.md` | `lab/CLUSTER-STATUS.md`（2026-12-16 06:38）：4 節點全 Ready，v1.37.3+rke2r1 | Terraform ASG／Launch Template、`/dev/kvm`、IMDSv2 hop limit、attestor `pool=shared` 標記未做 |
| 1.11a | 儲存與映像大小上限 | — | 無 | 全部 |
| 1.12 | 安裝 kata-deploy | `hwyuan-gitops/platform/runtimeclasses/kata.yaml`（仅 RuntimeClass 物件） | 無 | kata-deploy 未安裝、未實測 |
| 1.13 | Kata privileged 行為驗證 | — | 無 | 全部 |
| 1.13a | Kata 卷語意 | — | 無 | 全部 |
| 1.13b | Kata 客體核心能力 | — | 無 | 全部 |
| 1.13c | Kata annotation 鎖定 | `hwyuan-gitops/policies/vap/tenant-kata-annotations-and-svc` | `hwyuan-gitops/VAP-FIX.md`＋`lab/VAP-TEST.md`：修正 CEL 後真叢集 apply，Kata annotation Pod 實機被拒（ns t-vapfix 6 項拒絕測試） | Kata 本身未安裝；「縮 0 副本仍被拒」情境未測 |
| 1.13d | Kata overhead 校準 | — | 無 | 全部 |
| 1.14 | Kata 效能基準 | — | 無 | 全部 |
| 1.15 | Kata＋EBS＋Calico 相容性 | — | 無 | 全部（且 Lab 叢集實際用 rke2-canal 非 Calico） |
| 1.16 | Kyverno 安裝 | `hwyuan-gitops/platform/kyverno/`（placeholder）；政策檔在 `policies/kyverno/` | 無（`lab/IMG-COMPAT.md` 曾提「後期叢集被 Kyverno webhook 故障封鎖」，安裝狀態待確認） | ~~Kyverno 未安裝到叢集~~ → **DW 回填：Kyverno 已安裝**（WORKPKG-AU 交付；2026-12-16 集群實測 `kyverno` ns：admission-controller×2、background／cleanup／reports-controller 全 1/1 Running）。CLI 層驗證見 1.17/1.18；真叢集 webhook 政策生效與曾記事故（no endpoints／502）之後續狀態待獨立複驗 |
| 1.17 | Kyverno 政策：共享池 | `hwyuan-gitops/policies/kyverno/`（shared-pool-validate／mutate） | `hwyuan-gitops/KYVERNO-CLI-TESTS.md`：`kyverno test tests/shared-pool-validate/` 8/8、`shared-pool-mutate/` 3/3（CLI v1.19.2） | tcp-gateway SA 的 NodePort/LB 例外機制未定；真叢集 webhook 未驗 |
| 1.17a | ValidatingAdmissionPolicy | `hwyuan-gitops/policies/vap/`（4 組 VAP＋Binding） | `lab/VAP-TEST.md`：真 RKE2 apply，tenant-runtimeclass-and-nodes 實機拒絕 2 條違規；`VAP-FIX.md` 3 條 CEL 修正後實機拒絕測試 | 「system:nodes 防伪造 node-role」一條未實作；kustomize apply 方式需修正 |
| 1.18 | Kyverno 政策：映像與專屬池 | `policies/kyverno/`（dedicated-mutate／validate、tenant-images CEL ValidatingPolicy） | `KYVERNO-CLI-TESTS.md`（修正後）：dedicated-mutate 2/2、dedicated-validate 3/3、tenant-images 4/4；五目錄合計 20/20 | 真叢集 webhook 未驗證（僅 CLI） |
| 1.19 | tenant chart | `hwyuan-charts/charts/tenant/` | `helm lint` 通過（TEST-SUMMARY）；`charts/VERIFY-UNITTEST-STACK.md`：`helm unittest charts/tenant` **18 passed** | 連通性與 Calico GNP 語法需集群實測 |
| 1.19a | Calico GlobalNetworkPolicy | `charts/tenant/templates/globalnetworkpolicy.yaml`（IMDS／CIDR deny） | 無集群證據（Lab 用 rke2-canal，無法測 GNP） | 需實際 Calico 版本 kubectl 實測 |
| 1.20 | Argo CD AppProject `tenants` | `hwyuan-gitops/bootstrap/appproject-tenants.yaml` | kustomize build 通過（TEST-RUN #18 含 bootstrap？以 gitops VERIFY.md yq 解析為準） | ECR 佔位符未回填；未 apply（依赖 1.1） |
| 1.21 | generic-app：基本資源 | `hwyuan-charts/charts/generic-app/templates/`（deployment/service/ingressroute/pdb） | `lab/CHART-TEST.md`：真叢集部署 cert-demo，Deployment 2/2 Available、pod 跨 2 worker、`curl http://cert-demo/` 200；`helm template` rc=0 | helm-unittest 快照檔未建（generic-app）；OCI push ECR 未做；實測發現 hostname 含點 bug（CHART-TEST Bug 1） |
| 1.21a | values 擴充與健康檢查 | 同上（`_helpers.tpl`、HEALTHCHECK→probe） | `lab/CHART-TEST.md`：readiness/startup probe 轉換正確（CMD-SHELL→/bin/sh -c）實機通過 | stopSignal 僅記錄未渲染；startup probe 範例用 wget 的映像問題（Bug 2） |
| 1.21b | generic-app：HPA | `templates/hpa.yaml` | `lab/CHART-TEST.md`：HPA 建立成功、metrics-server 供 cpu 30%/70% 指標 | ~~scale-up 完整驗證未完成（DiskPressure 止血删 HPA）~~ → **DW 回填：已驗證**（WORKPKG-AW 2026-12-16：hpa-demo CPU 燒載、target 60%，1→3 `SuccessfulRescale: New size: 3`；`kubectl top pod` 正常出數）。Argo CD ignoreDifferences／selfHeal 屬 platform 側未做 |
| 1.22 | 持久化與 Job | `templates/statefulset.yaml`、`pvc.yaml`、`job.yaml`、seed initContainer | `helm template` persistent/job example 實測（charts STATUS）；`lab/IMG-COMPAT.md`：postgres:16-alpine 曾 1/1 Running（emptyDir，非 PVC） | PVC 實際綁定未測（無 EBS CSI）；5 映像首啟／重啟資料需集群實測 |
| 1.22a | cronjob 與 interactive | `templates/cronjob.yaml`、interactive 模式 | `helm template --set mode=cronjob/interactive` 實測（charts STATUS） | attach 互動需實際集群 |
| 1.23 | dind | `templates/_helpers.tpl` dindContainer、`examples/dind.yaml` | helm template grep 無 2375/2376（charts STATUS-FOLLOWUP） | privileged 集群政策例外與真叢集實測未做 |
| 1.24 | TCP/UDP、後端協定、schema、os | `values.schema.json`、`templates/networkpolicy.yaml`、`serverstransport.yaml` | `helm lint`＋全 examples template（VERIFY-FOLLOWUP）；schema 驗證通過 | CI helm-unittest 未做；`os: windows` 模板渲染屬 2.19（FOLLOWUP 已加，集群未測） |
| 1.25 | 專屬節點 Launch Templates（Linux） | `hwyuan-infra/modules/dedicated-node/`（x86/GPU/Graviton 三份 LT） | `hwyuan-infra/STATUS-1.25.md`：`terraform fmt`＋`init -backend=false`＋`validate` 退出碼 0（2026-12-16） | AMI/SG 變數 apply 前需填入；未 apply |
| 1.26 | node-broker：建立節點 | `hwyuan-operators/node-broker/`（iam/ec2 mock＋boundary 檢查） | `pytest tests/` **22 passed**（TEST-RUN #7） | 真實 boto3、部署未做；Lab 禁建 IAM role |
| 1.27 | node-broker：token 交付與健康 | `node_broker/ssm.py`（TTL 900s、Run Command 交付、撤銷、替換） | 同上 22 passed（含 token/健康邏輯） | 真實 SSM／RKE2 整合未做 |
| 1.27a | node-attestor：專屬節點 | `hwyuan-operators/node-attestor/`（Go）＋`hwyuan-operators/node-broker/node_broker/registry.py` | `go test ./node-attestor/...`：operators/VERIFY.md 記 12、TEST-RUN 記 18（計數口径不同，全 PASS） | static pod 部署、IAM 綁定未做（manifest 為佔位範例） |
| 1.27b | 憑證盤點與攻擊面測試 | — | 無 | 全部 |
| 1.28 | node-broker：回收與 EIP 例外 | `node_broker/`（drain→終止→刪登錄/SG/角色；EIP 需營運核准） | 22 passed（含回收/EIP 邏輯） | 真實 AWS 與 external-dns 未做 |
| 1.29 | NVIDIA device plugin | — | 無 | 全部（Lab 亦拒 GPU xlarge 機型） |
| 1.30 | tcp-gateway | `hwyuan-operators/tcp-gateway/`（MockNLB、容量公式、NodePort 分配、DNS） | `pytest tests/` **15 passed**（TEST-RUN #8） | 真實 NLB client、external-dns、`nc` 連通實測未做 |
| 1.31 | portal-api 骨架 | `hwyuan-portal/backend/`（FastAPI、`/health`、限流中介層、Alembic） | `pytest -q` **148 passed**（TEST-RUN #1）；`lab/APPLY_STATE.md`：部署至 Lab 叢集 hwyuan-portal ns，`/health` 回 200 | 未對接真實 Cognito（X-Test-Sub 模擬）；CI 推 ECR／Argo CD 部署未做。**DW 回填（2026-12-16 實跑）**：backend 測試基線已演進至 **291 passed**（148→215→267→291，見 `backend/STATUS.md`）；集群 deployment `backend` 1/1 AVAILABLE |
| 1.32 | 資料模型 | `app/models.py`（10+ 張表：tenants/apps/subdomains/registries/wallet/audit_logs/abuse_reports 等） | backend STATUS：56 測試通過；Alembic 初始 revision `bdc3ee42025f`（13 張表）`alembic upgrade head` 實跑通過 | — |
| 1.33 | 租戶建立流程 | `app/routers/tenants.py`（用戶名校驗、POST /v1/tenants、namespace/配額/wallet） | backend 測試（validate_username 12 參數化等）；`lab/COGNITO-TEST.md`：真實 Cognito 池 `hwyuan-tenants` admin-create-user→SRP 認證流程實測 | 後端與真實 Cognito 首次登入串接未做 |
| 1.34 | catalog：Docker Hub 搜尋與快取 | `app/services/dockerhub.py`＋`app/routers/catalog.py` | `tests/test_catalog_templates.py`、`test_catalog_router.py`（mock client：快取/TTL/429 退避/502/422；148 passed 內） | 未真連 Docker Hub；~~PostgreSQL 持久快取未做~~ → **DW 回填：已做**（WORKPKG-AK：`PostgresTTLCache`，`CATALOG_CACHE_BACKEND` 預設 postgres、可退 memory，見 `backend/STATUS.md` 1.34）；Docker 條款待確認 |
| 1.35 | catalog：精選範本 | `hwyuan-portal/backend/data/templates.yaml`（36 筆）＋`services/templates_data.py` | 測試：schema 驗證、列表/過濾/單筆 404（backend STATUS） | 前端商店頁範本卡片為 mock 資料 |
| 1.36 | image-inspector | `hwyuan-operators/image-inspector/` | `pytest test_inspector.py` **45 passed**（TEST-SUMMARY；manifest 解析、SSRF 守衛、Schema 1 拒絕、平台選擇） | 真實 registry 抓取與 tag→digest（Kata Job 執行層）未做 |
| 1.36a | image-importer | `hwyuan-operators/image-importer/`（路徑規則、digest 去重、crane 命令產生） | `pytest tests/` **29 passed**（TEST-RUN #4） | 實際執行 crane、自簽 CA、五種 registry 驗證【待實測】 |
| 1.36b | 租戶 registry 憑證 | `app/models.py` registries（只存 `secret_ref`）＋`routers/registries.py` | backend 測試（registry 路由，148 passed 內） | Secrets Manager 實際寫入、金鑰生命週期未做 |
| 1.37 | 派送決策引擎 | `hwyuan-operators/dispatch-engine/` | `pytest test_engine.py` **30 passed**（TEST-RUN #9；共享/dedicated-gpu/x86/arm64/windows-2022/拒絕規則） | 未部署；與 portal 串接未做 |
| 1.37a | `docker run` 參數對應 | `hwyuan-operators/docker-run-parser/` | `pytest test_parser.py` **30 passed**（TEST-RUN #10；含與 dispatch-engine 整合測試） | 〈介面定義 4〉完整對應表未逐項核對（STATUS-MATRIX 註） |
| 1.38 | 應用 CRUD 與 app-reconciler | `app/routers/apps.py`（POST/PATCH/DELETE/GET）＋`hwyuan-operators/app-reconciler/` | backend app CRUD 測試；`pytest tests/`（app-reconciler）**14 passed**（TEST-RUN #3） | Argo CD Application 同步未做（需叢集存取） |
| 1.39 | 子網域分配 | `app/routers/subdomains.py`＋models（unique、保留字、30 天回收期） | backend 測試（IntegrityError、後綴 -2/-3、回收期）；`tests/test_subdomains.py` | Route 53/external-dns 實際寫入未做（萬用 DNS 策略下可能不需要） |
| 1.40 | 日誌、網頁終端、attach | `app/routers/streams.py`（WS /logs、/terminal 骨架）＋`services/k8s_exec.py`（MockLogStreamer） | `tests/test_streams.py`（401/403/4404、mock 串流協定、echo/resize、audit log）；`docs/design-logs-terminal.md` | ~~不真接 k8s~~ → **DW 回填（部分接線）**：`KubectlLogStreamer`＋`K8S_LOG_BACKEND=kubectl` factory 已存在（工作包 L）；AK 補 REST 日誌快照端點（kubectl 後端失敗→502）；attach 端點有授權＋audit 但真實 k8s exec／SPDY 未接線（→501）。日誌串流已可走 kubectl；exec/attach 真實實作仍缺 |
| 1.41 | 前端：版面與商店頁 | `hwyuan-portal/frontend/`（AppShell/AdminShell、商店頁 `/`） | `lab/APPLY_STATE.md`：部署至 Lab 叢集，NodePort 30090 外部 curl 200（zh-Hant HTML，2026-12-16 重驗） | Cognito 登入未做（僅文字呈現）；商店資料為 mock |
| 1.42 | 前端：部署精靈 | `app/deploy/DeployWizard.tsx`（五步驟 1-A/1-B/1-C） | frontend STATUS 逐項核對；:30090 部署回 200 | 步驟 4「解析」按鈕無功能；~~1-D compose 部署未做~~ → **DW 回填：已做**（`app/compose/page.tsx`，見 1.63） |
| 1.43 | 前端：我的應用 | `app/apps/`（列表、8 種狀態徽章、詳情分頁） | frontend STATUS；部署 200（APPLY_STATE） | ~~日誌、終端、attach、事件僅文字佔位~~ → **DW 回填：已接線**（`app/apps/[id]/page.tsx`：WS logs／terminal＋SSE events，`lib/sse.ts`）。仍缺口：CPU 曲線、重啟、執行 job、刪除（後端無端點，UI 明示「尚未支援」） |
| 1.43a | 前端：擴縮與資源分頁 | `/apps/[id]` 擴縮與資源區塊＋CostPreview | frontend STATUS | 送出前費用變化（前→後）與配額檢查結果未接（backend `:preview` API 已存在，見 1.53） |
| 1.43b | 前端：帳單與用量 | `app/billing/`（KPI 卡、30 天圖、交易紀錄、低餘額提醒） | frontend STATUS | 全部 mock；CSV 匯出按鈕未實作下載 |
| 1.43c | 前端：營運總覽 | `app/admin/`（AdminShell、節點卡、ASG 表、事件時間軸） | frontend STATUS | ~~重新平衡面板僅佔位~~ → **DW 回填：已接** `POST /v1/admin/rebalance`（`app/admin/page.tsx`，advisory＋稽核）；數字未接 kubectl 直查（經 backend admin API，見 1.54） |
| 1.43d | 事件串流與營運權限 | `app/routers/events.py`＋`services/events.py`（租戶/營運 SSE、sanitize、20s 心跳） | `tests/test_events.py`（sanitize、heartbeat、fanout、401/403、租戶隔離） | ~~前端串接未做~~ → **DW 回填：已接**（`lib/sse.ts` fetch 串流＋`/apps/[id]`、`/admin` 使用；EventSource 無法帶 Authorization header 故自實作）。生產多 replica fan-out（共享 store）未做 |
| 1.44 | OpenCost | `hwyuan-gitops/platform/opencost/`（namespace/values 已寫）；billing 用 `MockOpenCostClient` | 無部署證據（manifest 未 apply） | OpenCost 未安裝；真實對帳未做 |
| 1.45 | billing-worker：預估與對帳 | `hwyuan-operators/billing-worker/`（費率、多退少補、狀態機、tick）＋backend `routers/billing.py` | `pytest tests/` **13 passed**（TEST-RUN #5） | 真實 OpenCost client、持久化、通知、排程未做；費率為示例值 |
| 1.46 | 欠費停機與恢復 | backend `services/suspension.py`（ACTIVE→LOW_BALANCE→GRACE_PERIOD→SUSPENDED→恢復）＋billing-worker 狀態機 | `tests/test_suspension.py`（狀態機流轉測試，148 passed 內） | 實際停機執行（縮 0、撤路由）未接叢集 |
| 1.47 | 金流串接 | backend `services/payments.py`（PaymentProvider protocol＋MockProvider）＋`routers/billing.py` topup | `tests/test_payments.py`（結帳、驗章、回呼入帳、冪等） | 服務商待確認；真實串接未做 |
| 1.48 | 偵測與自動處理 | `hwyuan-operators/abuse-worker/`（GuardDuty finding 剝皮、classify、BLOCK/DISABLE 處置） | `pytest tests/` **28 passed**（TEST-RUN #2；含壓測/電話 fixture IGNORE、累犯停用 tenant） | GuardDuty 真實整合未做；【待實測】 |
| 1.49 | 信任分級與檢舉 | backend models（TrustLevel new/standard/trusted、abuse_reports）＋`routers/abuse.py`＋abuse-worker 信任狀態機 | backend abuse 測試（148 passed 內）＋abuse-worker 28 passed（信任狀態機、檢舉分流） | 偵測→自動處置端到端流程未做 |
| 1.50 | metrics-server 與 HPA 驗證 | RKE2 內建 rke2-metrics-server；generic-app HPA | `lab/CHART-TEST.md`：`kubectl top` 正常、HPA TARGETS cpu 30%/70%（實際指標） | ~~HPA scale-up/scale-down 完整驗證未完成~~ → **DW 回填：已驗證**（WORKPKG-AW 2026-12-16 集群實測：scale-up 1→3 SuccessfulRescale 通過，見 1.21b）。scale-down 完整收斂觀察仍待補（AW 未記縮回） |
| 1.51 | descheduler | `hwyuan-gitops/platform/descheduler/`（placeholder） | 無 | 全部 |
| 1.52 | generic-app：分佈與搬移預設 | `charts/generic-app/`（topologySpread、PDB 可調、rebalance label、rolling update 預設） | `lab/CHART-TEST.md`：topologySpread 實測 2 pod 落不同節點；helm lint/template 通過 | rebalance 標籤名【推定】，需與 descheduler policy 核對（1.51 未做） |
| 1.53 | 手動調整資源 API | backend `routers/apps.py::preview_app`（`PATCH /v1/apps/{id}:preview`：CostDelta＋三項配額檢查；HPA 時拒收 replicas） | `tests/test_preview.py`（零变化、delta、不寫 DB、403、400、404） | 費用單價【推定】（env 可覆寫）；HPA 旗標藏 run_options JSON【推定】 |
| 1.54 | 營運 API：節點、ASG、重新平衡 | backend `routers/admin.py`（GET /v1/admin/nodes、GET/PATCH ASG、POST rebalance） | `tests/test_admin_ops.py`（權限 403、audit_logs） | 節點/ASG 資料未自 cluster 同步；rebalance 只產計劃不實際遷移【推定】 |
| 1.55 | 四台 EC2 端到端驗收 | `lab/`（DEPLOY_STATE、APPLY_STATE、lab-DEMO、k8s/、post-bootstrap.sh） | `lab/DEPLOY_STATE.md`＋`CLUSTER-STATUS.md`：4 台 Ready；`APPLY_STATE.md`：demo nginx 3/3＋whoami 2/2、portal backend/frontend Running、4 節點×30080/30081/30090 **12/12 curl 200**；`lab/SITE-STATE.md`：:30082 全站 200 | whoami HPA、redis、postgres 持久卷、project-brief 五項指標、停控制節點演練、截圖存檔未完成；3/4 節點 DiskPressure=True |
| 1.56 | compose-normalizer | `hwyuan-operators/compose-normalizer/`（大小上限、安全解壓、compose config 實跑、遠端引用拒、變數清單） | `pytest tests/` **26 passed**（TEST-RUN #6）；本機 docker compose v2.40.3 smoke test（VERIFY.md） | 部分上限值【推定】；Kata Job 部署面不在範圍 |
| 1.57 | compose-converter 與轉換報告 | `hwyuan-operators/compose-converter/`（Go；四類報告、埠推測、x-hwyuan） | `go test ./compose-converter/...`：operators/VERIFY.md 記 17、TEST-RUN 記 11（計數口径不同，全 PASS）；`testdata/demo-stack.json` 端到端 fixture | 〈介面定義 17〉部分欄位（links、os:windows、ulimits 等）未涵蓋 |
| 1.58 | stack chart 與部署順序 | `hwyuan-charts/charts/stack/`（headless Service、sync wave、循環依賴拒、initContainer、Job） | `helm lint` 通過；`helm unittest charts/stack` **14 passed**（VERIFY-UNITTEST-STACK）；`examples/cycle.yaml` 負例 rc=1 正確拒絕 | 「generic-app 拆可重用範本」偏離為等價實作【待與主代理確認】；Argo wave 行為需集群實測 |
| 1.59 | 堆疊的卷與檔案 | `charts/stack/templates/pvc.yaml`、secrets→/run/secrets 挂載 | helm unittest 14 passed（含 PVC）；VERIFY-tenant-stack | 共用卷同節點讀寫需實測；單檔 ConfigMap＋seed、docker.sock→dind 未做（屬 1.57/1.23） |
| 1.60 | 堆疊的網路 | `charts/stack/templates/networkpolicy-networks.yaml`、extraServiceNames、堆疊隔離開關 | helm unittest／helm template 範例實測（`redis-primary`） | `network_mode: service:` 併 Pod 未做【待實測】 |
| 1.61 | 堆疊 namespace 與配額 | `charts/stack/templates/namespace.yaml`（`t-<租戶>--<堆疊>`）、resourcequota、maxServices:10 | helm unittest 18/14 passed 範圍內 | 准入政策實際生效需集群實測；ResourceQuota 數值【推定】佔位 |
| 1.62 | 堆疊 API | backend `routers/stacks.py`（convert、CRUD、:update、:diff、compose.yaml 匯出、持久卷確認删除） | `tests/test_stacks.py`（148 passed 內） | 部署到叢集未做（屬 reconciler/1.57 下游） |
| 1.63 | 前端：compose 部署與轉換報告 | `hwyuan-portal/frontend/app/compose/page.tsx`（任務 1.63，畫面 1-D／1-E）＋`lib/dotenv.ts` | **DW 回填（2026-12-16）**：compose 頁已存在——上傳／貼上 compose＋.env（前端解析 `${VAR}`／`${VAR:-預設}`）→「轉換並檢查」流程 | 專案壓縮檔路徑待 1.56 compose-normalizer 接入（後端無上傳正規化端點）；轉換報告呈現細節未逐項核對 |
| 1.64 | compose 相容性測試 | — | 無（`lab/IMG-COMPAT.md` 為映像相容性，非 compose） | 全部 |
| 1.65 | S3＋CloudFront＋ACM | `hwyuan-site/terraform/main.tf`（私有 bucket＋OAC＋CloudFront＋ACM us-east-1） | `terraform fmt -check`＋`validate` 通過（site STATUS）；`lab/SITE-STATE.md`：改以 RKE2 NodePort 30082 部署替代驗證 | 未 apply 到 AWS；CloudFront 在 Lab 被拒（AccessDenied）；Cloudflare CNAME 未做 |
| 1.66 | 網頁內容 | `hwyuan-site/site/`（HTML、無 JS／外部資源） | `npx html-validate@11 site/*.html` exit 0；grep 無 script／外部資源；`lab/SITE-STATE.md`：集群 4 節點 :30082 `/`、`/architecture.html`、css/svg/woff2、robots.txt 全 200、不存在路徑 404 | 截圖與手機實測未做 |
| 1.67 | 自動部署 | `.github/workflows/deploy.yml`（s3 sync --delete＋invalidation；check job 含 html-validate） | 無（未 push、未執行；OIDC 角色未建，Lab 亦禁止） | 全部 |
| 1.68 | 架構圖頁 | `hwyuan-site/site/architecture.html`＋`diagrams/`（15 張 SVG） | `lab/SITE-STATE.md`：集群 `/architecture.html` 200（23,014 bytes）、SVG/字型 asset 200；grep 無 style/foreignObject | mmd 與規劃文件一致性未驗證；手機捲動未測 |

## 備註

1. **測試數字口径**：`hwyuan-operators/STATUS.md` 與 `docs/TEST-RUN-2026-12-16.md` 對 Go 元件計數不同（node-attestor 12 vs 18、compose-converter 17 vs 11；前者可能計測試函式、後者計案例），两者均全數 PASS，引用時以各自來源為準。
2. **STATUS-MATRIX.md 落後處**：矩陣（06:43）將 1.37／1.37a／1.40／1.43d／1.46／1.47／1.48／1.50／1.53／1.54／1.62 記為「未開始」，但對應實作與測試檔已存在（backend STATUS 06:40 更新、TEST-RUN 06:35–06:45 重跑、CHART-TEST/VAP-TEST/COGNITO-TEST）。本表以較新的 STATUS／TEST-RUN／lab 證據為準。
3. **集群環境限制**：~~RKE2 4 節點中 3 節點 DiskPressure=True~~ → **DW 回填（2026-12-16 重測）**：4 節點全 Ready（v1.37.3+rke2r1，節點 AGE 約 11h，DiskPressure 事故已恢復）；`lab/CLUSTER-STATUS.md`（06:38）為事故時點舊快照。多項「需集群實測」項目可重測；且叢集使用 rke2-canal（非 Calico），1.19a GNP 仍無法實測。
4. 重現指令總表見 `docs/TEST-SUMMARY.md` 與 `docs/TEST-RUN-2026-12-16.md`。
