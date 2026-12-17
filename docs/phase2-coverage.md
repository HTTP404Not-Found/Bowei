# Phase 2（2.1–2.29）覆蓋率與證據表

> 產生：2026-12-16；**WORKPKG-AR 更新（第二版）**：納入 WORKPKG-V（2.4–2.7）、WORKPKG-Z（2.3）、WORKPKG-W（2.1a／2.1b／2.9／2.11／2.13–2.16／2.20／2.21）、WORKPKG-Y（2.1／2.2 manifests）、WORKPKG-H＋AD（2.19）、WORKPKG-Q（2.22–2.26）之最新交付。
> 來源：`plan/docs/tasks.md`（Phase 2 共 **31 項**，含 2.1a、2.1b；原任務索引 _task-index.json 為外部 scratch 檔、無 repo 副本）、`STATUS-MATRIX.md`（第五版，2026-12-16 11:58）、`hwyuan-gitops/STATUS-PHASE2.md`、`hwyuan-gitops/docs/WORKPKG-Y.md`、`docs/WORKPKG-V.md`、`docs/WORKPKG-Z.md`、`docs/WORKPKG-W.md`、`docs/WORKPKG-Q.md`、`docs/STATUS-PHASE2-DOCS.md`、`docs/evaluations/`（18 份）、`docs/phase2/`（4 份）、`docs/ops/`（6 份）、`docs/windows/README.md`。
> 狀態定義：**完成**＝DoD 全部達成且有驗證輸出；**部分**＝有實作／骨架但 DoD 未全（含未 apply、未實測、placeholder）；**設計文件**＝僅有設計／評估草案，無實作；**未開始**＝查無任何對應檔案。
> 統計：**完成 0、部分 14（2.1、2.2、2.3、2.4、2.5、2.6、2.7、2.17、2.18、2.19、2.22、2.24、2.25、2.26）、設計文件 17（2.1a、2.1b、2.8、2.9、2.10、2.11、2.12、2.13、2.14、2.15、2.16、2.20、2.21、2.23、2.27、2.28、2.29）、未開始 0**，合計 31 項。
> 本檔僅引用、未修改任何既有 STATUS 檔；未寫入任何金鑰。

## 證據表

| id | 標題 | 本表狀態 | STATUS-MATRIX v5 記法 | 證據檔路徑 | 缺口 |
|---|---|---|---|---|---|
| 2.1 | Velero | 部分 | 未開始（**矛盾，見註 1**） | `hwyuan-gitops/platform/velero/`（kustomization、namespace、**manifests.yaml**、schedule、restore-example、values，WORKPKG-Y 2026-12-16 13:07 補 manifests）；`hwyuan-gitops/docs/WORKPKG-Y.md` | IRSA role ARN 為註解佔位符；未 apply（Lab 憑證已撤）；單租戶 namespace 還原演練未做；kustomize 靜態渲染通過、集群未驗證 |
| 2.1a | 租戶自助備份 | 設計文件 | 未開始 | `docs/evaluations/tenant-self-backup.md`（WORKPKG-W 產出）；`hwyuan-gitops/platform/velero/schedule.yaml` 已有 `hwyuan.uk/backup: "true"` labelSelector 租戶機制 | 自助入口、RBAC 隔離、presigned URL 下載、費用歸戶（依賴 1.44 OpenCost）未做；Y 包記「機制就緒、未驗證」 |
| 2.1b | AWS Backup 跨帳號跨 Region | 設計文件 | 未開始 | `docs/evaluations/aws-backup-cross-account.md`（WORKPKG-W 產出） | 本質上無法在單一 Lab 帳號完成（無備份帳號、僅 us-west-2、不能建 IAM role）；屬正式環境任務 |
| 2.2 | system-upgrade-controller | 部分 | 未開始（**矛盾，見註 1**） | `hwyuan-gitops/platform/system-upgrade-controller/`（plan-server、plan-agent、versions-configmap、values、**manifests.yaml**＝上游 v0.14.2，WORKPKG-Y 補）；`hwyuan-gitops/docs/WORKPKG-Y.md` | CI 逐 minor 升級檢查與 AMI 同步未實作；server→agent 順序控制未定；未 apply |
| 2.3 | 濫用防護進階 | 部分 | 未開始（**過時，見註 1**） | `hwyuan-portal/backend/app/services/abuse.py`、`data/abuse.yaml`、`tests/test_workpkg_z.py`（WORKPKG-Z：OTP skeleton 6 測試，全庫 240→267 passed）；`docs/evaluations/phase2-remaining.md` §一 | 不真送 SMS（`MockSmsSender`，供應商待定）；高風險映像僅子字串比對（需 digest 比對）；告警門檻【推定】；信任聯動僅 new→standard（完整屬 1.49） |
| 2.4 | 自訂網域綁定 | 部分 | 未開始（**過時，見註 1**） | `hwyuan-portal/backend/app/services/domains.py`、`app/routers/domains.py`、`tests/test_domains_wpv.py`（WORKPKG-V：TXT 驗證✅、CNAME✅，8 測試）；`docs/phase2/2.4-custom-domain.md`；`hwyuan-gitops/platform/external-dns/` | ACM＋NLB SNI 憑證未做（需 AWS 憑證）；真實 DNS resolver 接線未做；憑證配額未確認；依賴 0.14（Route 53 委派，Lab 不確定） |
| 2.5 | 租戶用量儀表板 | 部分 | 未開始（**過時，見註 1**） | `hwyuan-portal/backend/app/services/usage.py`、`app/routers/usage.py`、`tests/test_usage_wpv.py`（WORKPKG-V：`GET /v1/usage/summary` 自 usage_records 聚合，5 測試）；`docs/phase2/2.5-usage-dashboard.md`；`hwyuan-gitops/platform/usage-dashboard/` | **前端頁面未做**（API 合同已定）；即時 PromQL 端點未做；流量指標名【推定】；真實費率待 3.10 |
| 2.6 | docker-compose 進階 | 部分 | 未開始（**過時，見註 1**） | `hwyuan-portal/backend/app/routers/compose_advanced.py`、`tests/test_compose_advanced_wpv.py`（WORKPKG-V：`POST /v1/stacks:validate` 四分類＋`convert-advanced`；`build:` 拒線 400 指引 `POST /v1/builds`）；`docs/phase2/2.6-compose-advanced.md` | `hwyuan compose up` CLI 未做；compose OCI 套件未評估；規則對齐 compose-converter〈介面定義 17〉（唯讀引用） |
| 2.7 | 從 Git repo 建置 | 部分 | 未開始（**過時，見註 1**） | `hwyuan-portal/backend/app/routers/builds.py`＋測試（WORKPKG-V）；`docs/phase2/2.7-git-build.md` | image-builder operator（BuildKit in Kata）未做；`tenants/<租戶>/` digest 部署未做；BuildKit rootless 在 Kata 內可行性【未實測】 |
| 2.8 | Sysbox 節點池評估 | 設計文件 | 部分（記法差異，見註 2） | `docs/evaluations/sysbox.md` | 評估未執行：Sysbox vs Kata＋dind 相容性與成本比較、Lab 實測回填 |
| 2.9 | Spot 共享池 | 設計文件 | 未開始（**過時，見註 1；舊版本表「無評估檔」已解**） | `docs/evaluations/spot-shared-pool.md`（WORKPKG-W 新建，77 行） | priority expander 未改（現為 least-waste）；aws-node-termination-handler 未部署；Lab 不能建 IAM role（SQS 阻塞）、xlarge explicit deny |
| 2.10 | EFS 跨 AZ 共享卷評估 | 設計文件 | 部分（記法差異，見註 2） | `docs/evaluations/efs.md` | 評估未執行：EFS CSI 在 Kata 內可用性與效能實測、AZ 故障資料可用性驗證 |
| 2.11 | Argo CD 效能調校 | 設計文件 | 未開始（**過時，見註 1**） | `docs/evaluations/argocd-performance.md`（WORKPKG-W 產出，補充 `phase2-remaining.md` §四）；`lab/ARGOCD-BOOTSTRAP.md` | Argo CD 未安裝到 Lab 叢集；2,000 Application 壓測未做；調校參數均【推定】；判定門檻待 plan 負責人確認 |
| 2.12 | staging 環境 | 設計文件 | 部分（記法差異，見註 2） | `docs/evaluations/staging-env.md` | 同一套 Terraform 以變數產生 staging 未實作／未驗證（Terraform 尚未 apply，見 0.8、`docs/IAC-STATE.md`） |
| 2.13 | Windows 映像匯入 | 設計文件 | 未開始（**過時，見註 1**） | `docs/evaluations/windows-image-import.md`（WORKPKG-W 產出）；`docs/windows/README.md` §2＋§13 | MCR 路徑與 foreign layer 細節【不確定】需實查；Lab ECR push 凍結；foreign layer repackage 正確性未驗 |
| 2.14 | Windows 2022 Launch Template 與 AMI | 設計文件 | 未開始（**過時，見註 1**） | `docs/evaluations/windows-launch-template.md`（WORKPKG-W 產出）；`docs/windows/README.md` §3＋§13 | Terraform 變數設計已文件化、未改 `hwyuan-infra`；Lab 不能建 IAM role（per-node profile、SSM token 阻塞）；xlarge explicit deny；Image Builder／SSM 可用性【未實測】 |
| 2.15 | Calico on Windows 驗證 | 設計文件 | 未開始（**過時，見註 1**） | `docs/evaluations/windows-calico.md`（WORKPKG-W 產出）；`docs/windows/README.md` §4＋§13 | Lab 叢集現況為 rke2-canal 非 Calico（雙重阻塞）；Calico Windows 支援矩陣【不確定】 |
| 2.16 | Windows ECR 拉取 | 設計文件 | 未開始（**過時，見註 1**） | `docs/evaluations/windows-ecr-pull.md`（WORKPKG-W 產出）；`docs/windows/README.md` §5＋§13 | 上游 Windows 二進位存在性【不確定】；W 包建議以方案 B（輪替控制器）為主設計；Lab ECR／IAM 阻塞 |
| 2.17 | RuntimeClass 與准入政策（Windows） | 部分 | 部分 | `hwyuan-gitops/policies/kyverno/windows-validate.yaml`（已併入 `kustomization.yaml`，孤兒檔問題已解）；Kyverno CLI 測試通過（`STATUS-MATRIX.md` 2.17 列） | 仍缺 Kyverno mutate 租戶親和性注入、VAP Windows 分支、集群實測；`windows-2022` RuntimeClass 本體未 apply |
| 2.18 | node-broker 與 attestor：Windows 支援 | 部分 | 部分 | `hwyuan-operators/node-broker/`（SUPPORTED_OS 已含 windows，WORKPKG-I 盤點）；`docs/windows/README.md` §7 | Windows 分支實測（授權計費、EIP、OS 參數）未做；Lab 禁建 IAM role 阻塞 per-tenant 角色 |
| 2.19 | generic-app：Windows 模式 | 部分 | 部分 | `hwyuan-charts/charts/generic-app/STATUS-FOLLOWUP.md` §2.19（`os: windows`→`spec.os.name`＋`runtimeClassName`＋privileged 防呆＋`examples/windows.yaml`）；WORKPKG-H 模板實作；WORKPKG-AD：`hwyuan-charts/charts/generic-app/templates/_helpers.tpl` 已含 tolerations／nodeSelector（**舊版缺口「toleration 未寫入 chart」已解**） | 集群無 Windows 節點、實測未做；`spec.os.name` 需 K8s ≥1.26、集群版本無法確認 |
| 2.20 | Windows 監控與日誌 | 設計文件 | 未開始（**過時，見註 1**） | `docs/evaluations/windows-monitoring-logs.md`（WORKPKG-W 產出）；`docs/windows/README.md` §9＋§13 | containerd-on-Windows 日誌路徑【不確定】；windows_exporter K8s 部署形態【未實測】；無 Windows 節點可測 |
| 2.21 | Windows 映像相容性測試 | 設計文件 | 未開始（**過時，見註 1**） | `docs/evaluations/windows-image-compat.md`（WORKPKG-W 產出）；`docs/windows/README.md` §10＋§13；`docs/runbooks/windows-node-failure.md`（屬 3.11 範圍） | 5 個代表映像測試與「非 2022 一律拒絕」未做；依賴 2.13–2.20 全部；映像大小回填 2.22 方案表 |
| 2.22 | 方案與配額模板 | 部分 | 部分 | `docs/ops/plans-and-quotas.md`（131 行）＋`hwyuan-portal/backend/data/plans.yaml`＋`services/plans_data.py`（WORKPKG-Q）；`docs/STATUS-PHASE2-DOCS.md` | 6 方案數值全【推定】待 benchmark；價格待 3.10；ResourceQuota 自動套用未實作 |
| 2.23 | 日誌與稽核保留 | 設計文件 | 部分（文件草稿級，見註 2） | `docs/ops/retention-policy.md`（101 行草稿）；`docs/STATUS-PHASE2-DOCS.md` | Loki 30d／Flow Logs 90d／CloudTrail 90d/365d／audit_logs 365d 均【推定】且標【待確認 法規需求】；`platform/loki/` 僅 placeholder；保留 API 未實作 |
| 2.24 | 帳號刪除與資料匯出 | 部分 | 部分 | `docs/ops/account-deletion.md`（89 行草稿）＋`hwyuan-portal/backend/app/routers/account.py`（export＋deletion，不真刪，WORKPKG-Q 測試通過） | 實際刪除（namespace、ECR、Secrets Manager、專屬節點、DNS）未實作；冷靜期 30d【推定】 |
| 2.25 | SLA、支援與狀態頁 | 部分 | 部分 | `docs/ops/sla-and-status.md`（78 行草稿）＋status.html 靜態示範（`STATUS-MATRIX.md` 2.25 列） | 單控制節點期間不承諾 SLA；99.5%／99.9%【推定】待確認；status.hwyuan.uk 需 S3+CloudFront（Lab CloudFront 被拒，外部暫存檔 _aws-preflight.md 記錄，無 repo 副本） |
| 2.26 | 每租戶成本保護 | 部分 | 部分 | `docs/ops/cost-protection.md`（85 行草稿）＋`hwyuan-portal/backend/app/services/cost_guard.py`（ALLOW／PAUSE）＋`suspension.py` 狀態機（WORKPKG-Q 測試通過）；`docs/STATUS-PHASE2-DOCS.md` | 流量／埠數門檻【推定】；共享池 OpenCost 歸戶[待實測]（1.44 未開始）；AWS Budgets 未設定、tag 權限未驗；异常暫停未接叢集 |
| 2.27 | 原地調整資源評估 | 設計文件 | 部分（記法差異，見註 2） | `docs/evaluations/inplace-pod-resize.md` | 評估未執行：In-Place Pod Resize 在 Kata Pod 上是否生效、與 Argo CD 期望狀態同步策略未驗證 |
| 2.28 | 負載感知排程評估 | 設計文件 | 部分（記法差異，見註 2） | `docs/evaluations/load-aware-scheduling.md` | 評估未執行：scheduler-plugins 方案比較、搬移次數與節點用量差距量測；與 node-broker／Spot（2.9）交互未定 |
| 2.29 | 升級為 3 台控制節點（選做） | 設計文件 | 部分（記法差異，見註 2） | `docs/evaluations/three-control-nodes.md` | 僅設計與驗證計劃；觸發條件（有付費租戶或承諾 SLA）未達；需 AZ b、c 各加 1 台＋內部 NLB 9345（0.21 未開始）；Lab 配額不確定 |

## 與 STATUS-MATRIX v5 的矛盾裁決（WORKPKG-AR 記錄，僅記不改；v6 整合屬 AS 包）

1. **矩陣盤點類記載已過時**（矩陣盤點時間 11:58，多份 WORKPKG 交付於其後）：
   - 2.1／2.2 記「【盤點】platform/… 無 manifests」→ 實際 `hwyuan-gitops/platform/velero/manifests.yaml`、`platform/system-upgrade-controller/manifests.yaml` 已由 WORKPKG-Y 補上（13:06–13:07，`kubectl kustomize` 渲染通過）。
   - 2.3／2.4／2.5／2.6／2.7 記「未開始」→ WORKPKG-V（2.4–2.7 後端骨架，215→240 passed）與 WORKPKG-Z（2.3 OTP skeleton，240→267 passed）已交付 repo 層實作。
   - 2.9 記「【WORKPKG-R】確認完全無文件」→ `docs/evaluations/spot-shared-pool.md` 已由 WORKPKG-W 新建（12:01）。
   - 2.11、2.13–2.16、2.20、2.21 記「未開始」→ WORKPKG-W 已各別產出評估檔（12:01）。
2. **記法差異（非矛盾）**：矩陣盤點將「評估／文件完成」記為「部分」（2.8、2.10、2.12、2.23、2.27–2.29）；本表依上方狀態定義將純設計草案記為「設計文件」。2.23 僅有文件草稿、無實作，本表記「設計文件」、矩陣盤點與 WORKPKG-Q 記「部分（文件草稿級）」，兩处並存。
3. **已解決之舊缺口**：舊版本表註 5「2.9 無專屬評估檔」→ 已解（spot-shared-pool.md 存在）；2.19「toleration 未寫入 chart」→ 已解（WORKPKG-AD 落地 `generic-app/templates/_helpers.tpl`）；2.17「windows-validate.yaml 孤兒檔」→ 已解（已併入 kyverno kustomization，CLI 測試通過）。
4. **外部阻塞**：0.14（DNS 委派）、1.1（Argo CD 未安裝）、1.44（OpenCost）、3.10（成本模型）分別阻塞 2.4、2.11、2.26、2.22／2.25。
5. **Learner Lab 硬限制**（外部暫存檔 _aws-preflight.md 之盤點、轉引自 STATUS-MATRIX，無 repo 副本）：IAM role 不可建（阻塞 2.18 per-tenant 角色、IRSA 類 2.1／2.4）、CloudFront 不可用（阻塞 2.25 狀態頁）、xlarge 以上機型被拒（阻塞 2.14 Windows 大規格試作）。
6. **測試基線演進**（供後續包參照）：215 passed（V 包前）→ 240（V 包後）→ 267（Z 包後）；全數為 backend 本機 pytest，未含集群端。
