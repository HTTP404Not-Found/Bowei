# hwyuan

多租戶應用共享平台（Kubernetes-based app hosting）的程式碼與文件工作區。依據
`hwyuan-cloud-plan v0.11`（166 項任務）產出：
Terraform 基礎設施、Argo CD GitOps、Helm charts、Go operators、portal（FastAPI + Next.js）、
靜態介紹網站，以及法遵／營運／runbook 文件；並已在 AWS Academy Learner Lab 上建立 RKE2 叢集做部署驗收（現 6 節點）。

> ✅ **現況（2026-12-18）**：程式碼已上 GitHub —
> monorepo 快照在 [`HTTP404Not-Found/Bowei`](https://github.com/HTTP404Not-Found/Bowei)
> （WORKPKG-BX1 打包、secrets 已去除；重建說明見 repo 內 `REBUILD.md`），
> GitOps repo [`HTTP404Not-Found/hwyuan-gitops`](https://github.com/HTTP404Not-Found/hwyuan-gitops)
> 已由 Argo CD 接管（root app → `bootstrap/`、ApplicationSet 展開 `platform/*`，Lab 叢集 30 餘個 platform Application Synced）。
> 叢集目前 **6 節點**（1 control + 5 worker；其中 2 台 t3.large worker 已 drain／cordon，EC2 待停止，
> 見 `docs/INCIDENT-CY1-repetition-loop-2026-12-18.md`）。
> 任務級狀態以 `STATUS-MATRIX.md` 為準；**架構與流程圖見 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)**。

> 🔁 **換到另一個 AWS 帳號重建（2026-12-19）**：整套 IaC／GitOps／chart／portal 原始碼都在本 repo 與
> [`hwyuan-gitops`](https://github.com/http404not-found/hwyuan-gitops)。入口是 [`REBUILD.md`](REBUILD.md) 與
> [`docs/NEW-ACCOUNT-REBUILD-RUNBOOK.md`](docs/NEW-ACCOUNT-REBUILD-RUNBOOK.md)；新增
> `hwyuan-infra/terraform/account-extras/`（WAF／CloudTrail／Backup／Budgets）`hwyuan-infra/terraform/lab-replica/`（照線上現況重建 6 台 EC2）與 `scripts/new-account/retarget.sh`（替換帳號專屬值）。 另有 `hwyuan-infra/terraform/lab-misc/`（介紹站 S3、DynamoDB、SNS、Lambda）。
> 線上實際設定快照見 [`docs/LIVE-AWS-SNAPSHOT-2026-12-19.md`](docs/LIVE-AWS-SNAPSHOT-2026-12-19.md)；重建流程圖見 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)「跨帳號重建」。

> 📊 **期末報告資料（2026-12-20）**：成本重算、數據查核與簡報產出放在
> [`docs/final-report-2026-12-20/`](docs/final-report-2026-12-20/README.md)。
> 成本以 us-west-2 官方牌價 × 帳戶實際資源重算為 **US$549.10／月**（EC2 6 台 $414.00、ELB 3 個 $49.28、公有 IPv4 12 個 $43.80、
> EBS gp3 368 GB $29.44、WAF $11.00、Route 53 $1.50、ECR／S3 $0.09；Cost Explorer 帳面 $0、Budget $50／月）。
> 同份文件也記錄 756 tests／LOC／檔案數等數據的採信度，以及架構圖與實際帳戶的差異（私有子網路、RDS Multi-AZ、示範 API 查無，圖漏 2 個 NLB）。
> 28 頁簡報：[Canva 設計 `DAHeQiyDx9A`](https://www.canva.com/d/NeHyP74z7lRLf24)（原始檔 `docs/final-report-2026-12-20/hwyuan-cloud-final-report.pptx`）。

## 目錄結構

| 路徑 | 內容 | 狀態摘要 |
|---|---|---|
| `hwyuan-infra/` | Terraform 模組（VPC、SG、ECR、S3、RDS、Cognito 等；`account-extras` 含 WAF／CloudTrail／Backup／Budgets） | 程式碼已寫、`fmt/validate` 通過；未 apply（Lab 實際資源另見 `lab/AWS_RESOURCES.md`） |
| `hwyuan-gitops/` | Argo CD GitOps：`bootstrap/`（root-app）、`platform/`（平台元件）、`policies/`（Kyverno/VAP） | 已 push 至 GitHub（`hwyuan-gitops`）；Argo CD 已接管（root + ApplicationSet，30 餘個 Application）；Kyverno CLI 政策已實跑（`KYVERNO-CLI-TESTS.md`） |
| `hwyuan-charts/` | Helm charts：`tenant`、`stack`、`generic-app` | 模板與快照測試完成；OCI 推播至 ECR 的部分見各 STATUS |
| `hwyuan-operators/` | 9 個 Go 元件（node-attestor、node-broker、image-importer、dispatch-engine 等）＋ `tests/` 腳本 | 各元件 STATUS 見 `hwyuan-operators/STATUS.md`；測試腳本含隔離、暴露掃描、chaos/DR |
| `hwyuan-portal/` | portal：`backend/`（FastAPI + alembic）、`frontend/`（Next.js）、`deploy/` | 已建 ECR repo 並 build/push lab 映像；後端與前端在 Lab 叢集 1/1 Running |
| `hwyuan-site/` | 靜態介紹網站（cloud.hwyuan.uk 規劃）：`site/`、`terraform/`（S3+CloudFront+OAC）、`diagrams/`（15 張 Mermaid 流程圖，索引見 `docs/ARCHITECTURE.md`） | Terraform 程式碼完成、未 apply（CloudFront apply 曾遭 Lab 拒絕）；另一份靜態內容已部署到 Lab 叢集 NodePort 30082，狀態頁 `cloud.hwyuan.uk/status` 實測 🟢（WORKPKG-CM2） |
| `docs/` | 決策表、法遵、營運、runbook、評估、結案報告、架構與流程圖 | 多為草稿，部分待律師審閱／待使用者拍板；詳見 `docs/INDEX.md`；**架構圖索引在 `docs/ARCHITECTURE.md`** |
| `lab/` | Learner Lab 部署記錄：EC2/RKE2 狀態、共享資源、Apply 記錄、kubeconfig | 6 節點（1 control + 5 worker，其中 2 台 cordon 待停止）、site/portal 已部署驗收；**kubeconfig 含憑證，勿外流** |
| `STATUS-MATRIX.md` | 166 項任務總覽（最新統計：完成 22／部分 134／未開始 7／本機無法 3；2026-12-16 WORKPKG-JZ 逐列重算，含 WORKPKG-IC 1.46 升等） | 產生於 2026-12-16 第二輪（當時完成 3／部分 64／未開始 97／本機無法 2），其後經多輪 WORKPKG 回收重算，詳見矩陣「統計」節 |

## 如何看目前狀態

1. **架構與流程圖**：`docs/ARCHITECTURE.md` — 系統總覽＋15 張 Mermaid 流程圖（AWS 整體架構、部署流程、租戶隔離、自動擴縮、CI/CD 等）＋SVG 路徑。
2. **總覽**：`STATUS-MATRIX.md` — 166 項任務逐條對照（id、標題、主要 repo、狀態、依據檔、備註）。
3. **各 repo 明細**：每個 repo 內的 `STATUS.md`（必要時 `VERIFY.md`）有逐條 DoD 對照。
4. **部署事實**：`lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`、`lab/SITE-STATE.md`。
5. **結案摘要**：`docs/結案報告-2026-12-16.md`。

原則是「STATUS 寫部分即記部分；未 push／未 apply 的骨架不算完成」，所以整體現況以部分完成為主。

## 架構與流程圖

平台全部 15 張 Mermaid 流程圖的完整索引在 **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)**
（原始檔：`hwyuan-site/diagrams/*.mmd`；已算繪 SVG：`hwyuan-site/site/assets/diagrams/*.svg`，
介紹網站的架構圖頁即以此算繪）。以下為三張核心圖；完整 15 張見 ARCHITECTURE.md。

### AWS 整體架構（`aws-overview`）

```mermaid
%% 來源：architecture.md 第 1 張圖，改圖請兩邊一起改
graph TB
    Visitor["終端訪客 / 租戶瀏覽器"]
    R53["Route 53<br/>hwyuan.uk、apps、tcp、node"]
    Upstream["映像上游<br/>Docker Hub、GHCR、MCR、私有 registry"]
    GitHub["GitHub<br/>平台程式碼、GitOps repo、Actions"]

    Visitor -. 解析網域 .-> R53
    Visitor --> PubNLB
    Visitor --> ALB

    subgraph VPC["AWS VPC（3 AZ）"]
        subgraph PUB["公有子網路"]
            PubNLB["公網 NLB<br/>TCP 80、TLS 443 ACM 萬用憑證"]
            ALB["console ALB + WAF"]
            TcpNLB["TCP/UDP NLB 池"]
            NAT["NAT Gateway x3"]
        end
        subgraph PRIV["私有子網路"]
            IntNLB["內部 NLB<br/>9345 註冊 / 6443 API"]
            CP["控制節點 x1（可用區 a）<br/>RKE2 server、etcd（獨立 EBS）<br/>Argo CD、Kyverno、CA、descheduler<br/>portal、node-broker、attestor、監控"]
            KATA["工作節點 x3（每 AZ 1 台，可擴到 9）<br/>租戶容器 Kata microVM<br/>Traefik"]
            RDS["RDS PostgreSQL<br/>Multi-AZ"]
        end
        subgraph DEDNET["專屬節點子網路（獨立 NACL）"]
            DED["租戶專屬節點<br/>x86、GPU、Graviton"]
            WIN["租戶專屬 Windows 2022<br/>Phase 2"]
        end
    end

    subgraph AWSSVC["AWS 託管服務"]
        ECR["ECR<br/>PTC、mirror、tenants、charts"]
        S3B["S3<br/>etcd 快照、Flow Logs、OIDC"]
        SM["Secrets Manager / SSM"]
        GD["GuardDuty / SNS"]
        IB["EC2 Image Builder"]
    end

    PubNLB --> KATA
    ALB --> KATA
    TcpNLB -- 實例目標 NodePort --> KATA
    KATA -. console 與 portal 流量 .-> CP
    CP -- 管理 --> KATA
    CP -- 管理 --> DED
    CP -- 管理 --> WIN
    CP --> RDS
    CP --- IntNLB
    KATA -. 加入叢集 .-> IntNLB
    DED -. 加入叢集 .-> IntNLB
    WIN -. 加入叢集 .-> IntNLB
    KATA -. 以 digest 拉映像 .-> ECR
    DED -. 以 digest 拉映像 .-> ECR
    ECR -. pull-through .-> Upstream
    KATA -. image-importer .-> Upstream
    CP -. 每小時快照 .-> S3B
    CP -. IRSA 讀取機密 .-> SM
    IB -. 提供 AMI .-> KATA
    GD -. 事件 .-> CP
    CP -. GitOps 同步 .-> GitHub
```

### 從商店部署一個映像（`deploy-from-store`）

```mermaid
%% 來源：architecture.md 第 3 張圖，改圖請兩邊一起改
sequenceDiagram
    autonumber
    actor U as 租戶
    participant UI as console 前端
    participant API as portal-api
    participant IMG as image-inspector 與 importer
    participant ECR as Amazon ECR
    participant DB as RDS
    participant K8s as RKE2 API
    participant Argo as Argo CD
    participant TR as Traefik

    U->>UI: 搜尋 nginx 或貼上映像位址
    UI->>API: GET /v1/catalog/search?q=nginx
    API->>DB: 查搜尋快取與精選範本
    API-->>UI: 搜尋結果
    U->>UI: 選擇映像並開啟部署精靈
    UI->>API: POST /v1/images/resolve
    API->>IMG: 建立解析工作（Kata Pod，只能連外網）
    IMG->>IMG: 解析 tag 成 digest，必要時匯入 ECR
    IMG-->>API: digest、OS、架構、連接埠、卷、健康檢查、大小
    API-->>UI: 預填設定、建議方案、子網域
    U->>UI: 確認設定並部署
    UI->>API: POST /v1/apps
    API->>DB: 檢查配額、餘額、信任等級，寫入應用紀錄
    API->>K8s: app-reconciler 建立 Argo CD Application
    Argo->>ECR: 讀取 generic-app OCI chart
    Argo->>K8s: 建立 Deployment、Service、IngressRoute
    K8s->>ECR: kubelet 以 digest 拉映像
    K8s-->>Argo: Healthy
    Argo-->>API: 同步狀態
    API-->>UI: 回傳網址 nginx-alice.apps.hwyuan.uk
    U->>TR: 開啟網址（萬用 DNS 與 ACM 萬用憑證）
```

### 多租戶隔離（`tenant-isolation`）

```mermaid
%% 來源：architecture.md 第 4 張圖，改圖請兩邊一起改
graph LR
    subgraph NS["租戶 namespace t-alice"]
        Q["ResourceQuota / LimitRange"]
        NP["NetworkPolicy + Calico GlobalNetworkPolicy"]
        P1["Pod：一般 Linux 映像"]
        P2["Pod：privileged 映像"]
        P3["Pod：hostNetwork 映像"]
        P4["Pod：Windows 2022 映像"]
    end

    subgraph SHARED["共享節點池 pool=shared"]
        VM1["Kata microVM<br/>alice 的 Pod"]
        VM2["Kata microVM<br/>bob 的 Pod"]
    end

    subgraph DEDI["alice 專屬 Linux EC2 tenant=alice"]
        R1["runc 容器<br/>只有 alice 的 Pod"]
    end

    subgraph DEDW["alice 專屬 Windows EC2 tenant=alice"]
        W1["process 隔離容器"]
    end

    KY["Kyverno mutate 與 validate"]
    VAP["ValidatingAdmissionPolicy<br/>不依賴 webhook"]
    AT["node-attestor<br/>設定受限標籤"]

    KY -. 注入 runtimeClassName kata .-> P1
    KY -. 注入 runtimeClassName kata .-> P2
    KY -. 注入租戶節點親和性 .-> P3
    KY -. 注入 windows-2022 與租戶親和性 .-> P4
    VAP -. 驗證映像來源、runtime、節點選擇 .-> NS
    AT -. 標記 .-> SHARED
    AT -. 標記 .-> DEDI
    AT -. 標記 .-> DEDW
    P1 --> VM1
    P2 --> VM1
    P3 --> R1
    P4 --> W1
```

## Lab 部署現況摘要（2026-12-18）

- **帳號／區域**：AWS Academy Learner Lab（帳號 ID 與節點 IP 屬敏感環境資訊，
  不寫入本檔；權威值見 `lab/AWS_RESOURCES.md` 與 `aws ec2 describe-instances`）。
  Region `us-west-2`（profile `hwyuan`）。
- **叢集**：RKE2 **6 節點**（1 control + 3 台 t3.large worker + 2 台 m8i.large KVM worker，Ubuntu 24.04）。
  `hwyuan-worker-kvm`／`hwyuan-worker-kvm-2`（`m8i.large`、Nested Virtualization enabled）為手動
  launch、供 Kata/KVM 驗證；Terraform 化見 `hwyuan-infra/terraform/lab-cluster-kvm/`
  （WORKPKG-BZ8，未 apply、不變更 live）。截至 2026-12-18，2 台 t3.large worker 已 drain／cordon、
  EC2 待停止（縮減成本任務，見 `docs/INCIDENT-CY1-repetition-loop-2026-12-18.md`）。
  詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`、`docs/WORKPKG-CM2.md`。
  - kubeconfig 走 control plane 端點（位址見 `lab/kubeconfig.yaml`，僅對本機 IP 開放）。
- **已部署內容**：
  - demo：`post-bootstrap.sh` 的 nginx/whoami，NodePort 30080/30081，外部 curl 全 OK。
  - 靜態網站：namespace `site-demo`、nginx:1.27-alpine、NodePort **30082**（replicas 降為 1，因節點 DiskPressure 抖動）。
  - portal：namespace `hwyuan-portal`，backend（ECR tag `lab-amd64`）與 frontend（`lab-slim`）；frontend 1/1 Running，backend 因 worker 節點 drain 暫時 Pending（2026-12-18 實測；Argo CD `platform-portal` Progressing）。
- **共享資源**：S3 `hwyuan-lab-artifacts-*`、ECR ×2（portal backend/frontend）、SNS `hwyuan-platform-alerts`、
  Cognito `hwyuan-tenants` 池＋無 secret app client。清單與驗證輸出見 `lab/AWS_RESOURCES.md`。
- **撤銷**：`lab/teardown-shared.sh`、`lab/teardown.sh`（尚未執行）。
- ⚠️ 節點有 DiskPressure 抖動史；`lab/kubeconfig.yaml` 含 client token，權限 600，勿提交或外流。

## 快速入口（什麼在哪）

| 想找… | 位置 |
|---|---|
| 166 項任務總狀態 | `STATUS-MATRIX.md`（第六版，經 AS 包整合） |
| 架構與流程圖（15 張） | `docs/ARCHITECTURE.md`（原始檔 `hwyuan-site/diagrams/*.mmd`、SVG `hwyuan-site/site/assets/diagrams/`） |
| 文件總索引 | `docs/INDEX.md` |
| 最終結案報告 | `docs/結案報告-v4-2026-12-16.md` |
| 各工作包報告（A–CZ） | `docs/WORKPKG-*.md`（455 份，含 CZ1 報告）＋`hwyuan-gitops/docs/WORKPKG-*.md`（22 份） |
| 待拍板決策 | `docs/decisions.md`、`docs/ops/pending-decisions.md`（43 項集中決策表） |
| 法遵條款（草稿） | `docs/legal/`（ToS、隱私、AUP、濫用檢舉） |
| 營運文件 | `docs/ops/`（配額、留存、退戶、SLA、成本防護） |
| Runbook | `docs/runbooks/`（8 份，`[待實測]` 標記未回填） |
| 技術評估 | `docs/evaluations/`（18 份，含 Windows 系列 6 份） |
| Phase 2 後端設計 | `docs/phase2/`（2.4–2.7，工作包 V） |
| Windows 交付文件 | `docs/windows/`（README＋2.13–2.21 共 7 份，工作包 BO） |
| 滲透自查腳本 | `docs/pentest/`（SSRF、node-broker IAM，工作包 BP） |
| Phase 3 測試計畫 | `docs/phase3/`（chaos、DR、壓測、上線清單等 7 份） |
| 期末報告（成本計算／數據查核／簡報） | `docs/final-report-2026-12-20/README.md` |
| 實測報告 | `docs/EXPOSURE-SCAN.md`、`docs/ISOLATION-TEST.md`、`docs/TEST-SUMMARY.md`、`docs/cost-model.md`、`docs/CI.md`；Lab 實測紀錄在 `lab/*.md` |
| 部署事實 | `lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`、`lab/SITE-STATE.md` |

## 文件索引

完整索引見 **`docs/INDEX.md`**。重點入口：

- 架構與流程圖：`docs/ARCHITECTURE.md`（系統總覽＋15 張 Mermaid 圖＋SVG 索引）
- 開工參數決策：`docs/decisions.md`（26 項，多項待使用者拍板）
- 法遵條款：`docs/legal/`（ToS、隱私、AUP、濫用檢舉流程；待律師審閱）
- 營運：`docs/ops/`（退戶、成本防護、配額、留存、SLA）
- Runbook：`docs/runbooks/`（8 份，`[待實測]` 標記未回填）
- 技術評估：`docs/evaluations/`（sysbox、in-place resize、排程、Windows 系列等 18 份）
- 實測報告：`docs/EXPOSURE-SCAN.md`、`docs/ISOLATION-TEST.md`、`docs/cost-model.md`、`docs/CI.md`
- 期末報告產出：`docs/final-report-2026-12-20/`（成本計算 `research/06-cost-calculation-2026-12-20.md`、GitHub 數據查核 `research/01-github-verification.md`、架構圖比對 `research/05-svg-vs-live-crosscheck.md`、28 頁簡報 PPTX）

## 下一步（依 STATUS-MATRIX）

1. 使用者拍板 `docs/decisions.md` 中「待使用者確認」項目（金流、規模、價格、前端框架等）。
2. ~~建 GitHub repos 並 push~~ 已 done：`Bowei`（monorepo 快照）與 `hwyuan-gitops` 已上 GitHub；若要拆獨立 repo，依 `docs/git-strategy.md` 續行。
3. ~~GitOps 落地~~ 大致 done：Lab 叢集 Argo CD 已接管 `hwyuan-gitops`（root app + ApplicationSet，30 餘個平台 Application）；剩餘：核對本地骨架與線上 repo 同步、元件逐項 hand over 明細。
4. 回填文件：runbook `[待實測]` 步驟、decisions 的 Region 機型實測結果。
5. 法遵文件送律師審閱；PSL 申請、Cloudflare/DNS 委派屬對外動作，需使用者確認後執行。
6. Lab 資源若不再使用，執行 `lab/teardown*.sh` 避免持續計費。