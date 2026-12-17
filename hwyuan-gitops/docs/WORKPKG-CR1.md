# WORKPKG-CR1：部署速度量測與加速（2026-12-18）

## 問題

使用者回報「部署速度好像太慢了，怎樣增加速度？」猜測瓶頸在 image mirror 或 ArgoCD 預設 3 分鐘 poll。

## 量測方法

後端 DB（`/data/app.db`：apps、audit_logs）＋ ArgoCD Application 時間戳（creationTimestamp、status.history、operationState）＋ pod events 交叉取證（後端 log 被 access log 淹沒，無法直接用）。樣本：app `nginx`（`7eab933c…`，2026-12-17 17:51 UTC 建立）與 `cf1-n8n-e2e`（`09e8b57e…`）。

## 實測時間線（app `nginx`，UTC）

| 時刻 | 事件 | 距上一步 |
|---|---|---|
| 17:51:39.445 | `POST /v1/apps` → **201**（同步回傳，非 202）；DB 寫入＋audit `app.create` | — |
| 17:51:39Z | ArgoCD Application `c8818350d02170d02680--nginx` created（`sync_app("create")` 同步 hook，秒級） | +0.6s |
| **17:52:14.096** | audit `app.image_mirrored`：`docker.io/library/nginx:latest` → `…/docker-hub/library-nginx@sha256:8b04849d…` | **+34.6s（最慢階段）** |
| 17:52:54Z | ArgoCD 首次自動 sync 完成（history[0] `deployedAt`；automated prune+selfHeal 已啟用） | +40s |
| ~17:52+ | Deployment/Pod 建立 → **Pending**（`FailedScheduling: 0/6 nodes… 2 Insufficient cpu, 3 node affinity/selector`） | — |
| （無法量測） | pod Running → status RUNNING 回寫 | 被排程阻塞 |

對照樣本 `cf1-n8n-e2e`：create 15:24:43 → mirrored 15:25:30（**+46.8s**）→ 11 分後標 ERROR（Degraded）。两次鏡像樣本一致落在 **35–47s**。

## 瓶頸排序（結論）

1. **集群排程（非管線問題）**：pod 卡在 Pending（KVM 節點容量＋BZ7 已記錄的 scheduler 記帳異常），端到端「Running」目前根本達不成——這是最大延遲来源，屬集群管理範疇（BZ7 §4 已記錄），CR1 無法修。
2. **image mirror ~35–47s/映像**：管線內最慢階段（buildkit build＋push ECR；含 Docker Hub inspect）。`ensure_ecr_image_for` 對「來源 digest 已鏡像過」没有跳過機制——同一映像重部署仍重跑 buildkit。
3. **`app_deploy_sync` 輪詢 45s**：app 建立後最壞等 45s 才進入鏡像/回寫輪（env 未設定→`DEFAULT_INTERVAL_SECONDS=45`）。
4. **ArgoCD 不是瓶頸**：Application 已帶 `automated: {prune, selfHeal}`，spec 變更後秒級 sync（operationState 17:56:10→17:56:12 僅 2s）；`argocd-cm`/`argocd-cmd-params-cm` 無自訂 data（全預設），但「3 分鐘 poll」只影響 git drift 偵測，不影響本次路徑。首次 sync 74s 主要是 repo-server 冷啟動/helm template。
5. **前端**：`app/apps/page.tsx` 無輪詢（useEffect 單次 fetch）——建立後不自動刷新，構成「體感慢」；`builds/page.tsx` 已有 5s 輪詢可参照。

## 已做（本次改動）

- **`platform/portal/backend.yaml`**：新增 `APP_DEPLOY_SYNC_INTERVAL_SECONDS: "15"`（45s→15s），gitops commit `23ee739` 推送，ArgoCD `platform-portal` sync 生效。狀態回寫延遲最壞 45s→15s。

## 建議（未做，需改程式碼＋重建映像）

1. **mirror 跳過已存在 digest**（image_mirror.py）：鏡像前查 ECR repo 是否已有对应映像（或维护 source digest→ECR digest 映射表/audit 查询），命中则跳过 buildkit，省 35–47s。注意 tag 型來源（`:latest`）快取需以 digest 為鍵，避免過期映射。
2. **前端 apps 頁輪詢**：有 CREATING/DEGRADED 的 app 時每 5s refresh（参照 builds 頁），改善體感。
3. **鏡像並行**：`run_once` Pass A 逐序鏡像多張映像；可小並行（buildkitd 目前單 pod、與租户 pod 同節點搶资源，需先扩容）。
4. **排程容量**（集群管理員）：KVM 節點 2 vCPU 已配置 1675m/free 325m，1m 探针仍判 Insufficient cpu——不解決這個，任何管線加速都看不到端到端收益。

## 驗證

- gitops commit `23ee739` 已推送；ArgoCD `platform-portal` Synced@`23ee739`，backend 新 pod env 含 `APP_DEPLOY_SYNC_INTERVAL_SECONDS=15`（见下方回填）。
- 量測数据来自集群真实物件（DB audit_logs、ArgoCD history、pod events），未造假。

## Traceability

- 樣本 app：`7eab933cb7b747babf615957a859918f`（nginx）、`09e8b57e6493481cbfd64f60099e8a78`（cf1-n8n-e2e）
- 相关代码：`backend/app/jobs/app_deploy_sync.py`（`_interval_seconds`）、`backend/app/services/image_mirror.py`、`frontend/app/apps/page.tsx`
- 前置工作包：WORKPKG-BO1（部署管線）、WORKPKG-BZ7（stacks 部署＋排程阻塞記錄）