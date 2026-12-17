# hwyuan

多租戶 GPU 共享平台的程式碼與文件工作區。依據 `hwyuan-cloud-plan v0.11`（166 項任務）產出：
Terraform 基礎設施、Argo CD GitOps 骨架、Helm charts、Go operators、portal（FastAPI + Next.js）、
靜態介紹網站，以及法遵／營運／runbook 文件；並已在 AWS Academy Learner Lab 上建立 RKE2 四節點叢集做部署驗收。

> ⚠️ 本工作區所有 repo 目前**尚未 push 到 GitHub**（任務 0.7 未開始），也**尚未接上 Argo CD 實際 apply**
> （GitOps repo 為骨架）。以 `STATUS-MATRIX.md` 為準。

## 目錄結構

| 路徑 | 內容 | 狀態摘要 |
|---|---|---|
| `hwyuan-infra/` | Terraform 模組（VPC、SG、ECR、S3、RDS、Cognito 等） | 程式碼已寫、`fmt/validate` 通過；未 apply（Lab 實際資源另見 `lab/AWS_RESOURCES.md`） |
| `hwyuan-gitops/` | Argo CD 骨架：`bootstrap/`（root-app）、`platform/`（14 個平台元件）、`policies/`（Kyverno/VAP） | 骨架完成；未 push、未 apply；Kyverno CLI 政策已實跑（`KYVERNO-CLI-TESTS.md`） |
| `hwyuan-charts/` | Helm charts：`tenant`、`stack`、`generic-app` | 模板與快照測試完成；OCI 推播至 ECR 的部分见各 STATUS |
| `hwyuan-operators/` | 9 個 Go 元件（node-attestor、node-broker、image-importer、dispatch-engine 等）＋ `tests/` 腳本 | 各元件 STATUS 見 `hwyuan-operators/STATUS.md`；測試腳本含隔離、暴露掃描、chaos/DR |
| `hwyuan-portal/` | portal：`backend/`（FastAPI + alembic）、`frontend/`（Next.js）、`deploy/` | 已建 ECR repo 並 build/push lab 映像；後端與前端在 Lab 叢集 1/1 Running |
| `hwyuan-site/` | 靜態介紹網站（cloud.hwyuan.uk 規劃）：`site/`、`terraform/`（S3+CloudFront+OAC）、`diagrams/` | Terraform 程式碼完成、未 apply（CloudFront apply 曾遭 Lab 拒絕）；另一份靜態內容已部署到 Lab 叢集 NodePort 30082 |
| `docs/` | 決策表、法遵、營運、runbook、評估、結案報告 | 多為草稿，部分待律師審閱／待使用者拍板；詳見 `docs/INDEX.md` |
| `lab/` | Learner Lab 部署記錄：EC2/RKE2 狀態、共享資源、Apply 記錄、kubeconfig | 四節點 Ready、site/portal 已部署驗收；**kubeconfig 含憑證，勿外流** |
| `STATUS-MATRIX.md` | 166 項任務總覽（最新統計：完成 22／部分 134／未開始 7／本機無法 3；2026-12-16 WORKPKG-JZ 逐列重算，含 WORKPKG-IC 1.46 升等） | 產生於 2026-12-16 第二輪（當時完成 3／部分 64／未開始 97／本機無法 2），其後經多輪 WORKPKG 回收重算，詳見矩陣「統計」節 |

## 如何看目前狀態

1. **總覽**：`STATUS-MATRIX.md` — 166 項任務逐條對照（id、標題、主要 repo、狀態、依據檔、備註）。
2. **各 repo 明細**：每個 repo 內的 `STATUS.md`（必要時 `VERIFY.md`）有逐條 DoD 對照。
3. **部署事實**：`lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`、`lab/SITE-STATE.md`。
4. **結案摘要**：`docs/結案報告-2026-12-16.md`。

原則是「STATUS 寫部分即記部分；未 push／未 apply 的骨架不算完成」，所以整體現況以部分完成為主。

## Lab 部署現況摘要（2026-12-16）

- **帳號／區域**：AWS Academy Learner Lab，`175827184138` / `us-west-2`（profile `hwyuan`）。
- **叢集**：RKE2 四節點（1 control + 3 worker，Ubuntu 24.04），`v1.37.3+rke2r1`，`kubectl get nodes` 4 台全部 Ready。
  - control 公網 IP `44.247.27.229`（kubeconfig 走 `https://44.247.27.229:6443`，僅對本機 IP 開放）。
- **已部署內容**：
  - demo：`post-bootstrap.sh` 的 nginx/whoami，NodePort 30080/30081，4 節點外部 curl 全 OK。
  - 靜態網站：namespace `site-demo`、nginx:1.27-alpine、NodePort **30082**（replicas 降為 1，因節點 DiskPressure 抖動）。
  - portal：namespace `hwyuan-portal`，backend（ECR tag `lab-amd64`）與 frontend（`lab-slim`）各 1/1 Running。
- **共享資源**：S3 `hwyuan-lab-artifacts-*`、ECR ×2（portal backend/frontend）、SNS `hwyuan-platform-alerts`、
  Cognito `hwyuan-tenants` 池＋無 secret app client。清單與驗證輸出見 `lab/AWS_RESOURCES.md`。
- **撤銷**：`lab/teardown-shared.sh`、`lab/teardown.sh`（尚未執行）。
- ⚠️ 節點有 DiskPressure 抖動史；`lab/kubeconfig.yaml` 含 client token，權限 600，勿提交或外流。

## 快速入口（什麼在哪）

| 想找… | 位置 |
|---|---|
| 166 項任務總狀態 | `STATUS-MATRIX.md`（第六版，經 AS 包整合） |
| 文件總索引 | `docs/INDEX.md` |
| 最終結案報告 | `docs/結案報告-v4-2026-12-16.md` |
| 各工作包報告（A–CM） | `docs/WORKPKG-*.md`（71 份）＋`hwyuan-gitops/docs/WORKPKG-*.md`（F／Y／BL／BT 4 份） |
| 待拍板決策 | `docs/decisions.md`、`docs/ops/pending-decisions.md`（43 項集中決策表） |
| 法遵條款（草稿） | `docs/legal/`（ToS、隱私、AUP、濫用檢舉） |
| 營運文件 | `docs/ops/`（配額、留存、退戶、SLA、成本防護） |
| Runbook | `docs/runbooks/`（8 份，`[待實測]` 標記未回填） |
| 技術評估 | `docs/evaluations/`（18 份，含 Windows 系列 6 份） |
| Phase 2 後端設計 | `docs/phase2/`（2.4–2.7，工作包 V） |
| Windows 交付文件 | `docs/windows/`（README＋2.13–2.21 共 7 份，工作包 BO） |
| 滲透自查腳本 | `docs/pentest/`（SSRF、node-broker IAM，工作包 BP） |
| Phase 3 測試計畫 | `docs/phase3/`（chaos、DR、壓測、上線清單等 7 份） |
| 實測報告 | `docs/EXPOSURE-SCAN.md`、`docs/ISOLATION-TEST.md`、`docs/TEST-SUMMARY.md`、`docs/cost-model.md`、`docs/CI.md`；Lab 實測紀錄在 `lab/*.md` |
| 部署事實 | `lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`、`lab/SITE-STATE.md` |

## 文件索引

完整索引見 **`docs/INDEX.md`**。重點入口：

- 開工參數決策：`docs/decisions.md`（26 項，多項待使用者拍板）
- 法遵條款：`docs/legal/`（ToS、隱私、AUP、濫用檢舉流程；待律師審閱）
- 營運：`docs/ops/`（退戶、成本防護、配額、留存、SLA）
- Runbook：`docs/runbooks/`（8 份，`[待實測]` 標記未回填）
- 技術評估：`docs/evaluations/`（sysbox、in-place resize、排程、Windows 系列等 18 份）
- 實測報告：`docs/EXPOSURE-SCAN.md`、`docs/ISOLATION-TEST.md`、`docs/cost-model.md`、`docs/CI.md`

## 下一步（依 STATUS-MATRIX）

1. 使用者拍板 `docs/decisions.md` 中「待使用者確認」項目（金流、規模、價格、前端框架等）。
2. 建 GitHub repos 並 push（任務 0.7；所有 repo 目前僅本機）。
3. GitOps 落地：把 `hwyuan-gitops/` 的 placeholder repoURL 换成實際 repo，於 Lab 叢集實際安裝 Argo CD 與平台元件。
4. 回填文件：runbook `[待實測]` 步驟、decisions 的 Region 機型實測結果。
5. 法遵文件送律師審閱；PSL 申請、Cloudflare/DNS 委派屬對外動作，需使用者確認後執行。
6. Lab 資源若不再使用，執行 `lab/teardown*.sh` 避免持續計費。