# 架構與流程圖（Architecture）

> 本檔彙整 hwyuan 平台全部 15 張 Mermaid 流程圖，以 mermaid 程式碼區塊嵌入，GitHub 可直接算繪。
> 圖的原始檔在 [`hwyuan-site/diagrams/*.mmd`](../hwyuan-site/diagrams/)，已算繪的 SVG 在 [`hwyuan-site/site/assets/diagrams/`](../hwyuan-site/site/assets/diagrams/)；
> 權威文字規格見 [`plan/docs/architecture.md`](../plan/docs/architecture.md)（v0.11）、[`plan/docs/ui-plan.md`](../plan/docs/ui-plan.md) 與 [`plan/docs/tasks.md`](../plan/docs/tasks.md)。
> 每張圖的 .mmd 檔首註解標示來源；**改圖請兩邊一起改**（.mmd 與來源規格文件）。
> 本檔不含任何金鑰／token／密碼值；節點 IP 與帳號 ID 等敏感環境資訊不寫入本檔，權威值見 `lab/AWS_RESOURCES.md`。

## 系統總覽

hwyuan 是一個「多租戶容器出租平台」：租戶在商店挑選映像或上傳 docker-compose 堆疊，平台把容器派到共享池（Kata microVM）或租戶專屬節點，
經 Traefik 萬用子網域對外服務，並按用量計費。四個層面（詳見 `plan/docs/architecture.md`）：

| 層面 | 內容 |
|---|---|
| **AWS 環境** | 單帳號、3 AZ VPC；公有子網路放 NLB／ALB＋WAF，私有子網路放 RKE2 節點；RDS Multi-AZ PostgreSQL、ECR、S3、Secrets Manager、GuardDuty、EC2 Image Builder |
| **RKE2 平台** | 控制節點（server＋etcd 獨立 EBS 卷＋平台元件）＋工作節點（租戶容器＋Traefik＋kubelet＋CSI）；共享池節點採巢狀虛擬化（m8i）跑 Kata microVM |
| **多租戶隔離** | namespace 配額／NetworkPolicy ＋ Kyverno mutate/validate ＋ ValidatingAdmissionPolicy ＋ node-attestor 節點池別驗證；host 級需求派租戶專屬 EC2 |
| **商店與控制層** | portal（FastAPI＋Next.js）：搜尋／映像解析／部署精靈／compose 轉換／帳單／SSE；經 Argo CD 部署租戶 Application |

### 主要元件

| 元件 | 角色 |
|---|---|
| portal frontend / backend | 租戶入口網站（商店、部署精靈、我的應用、帳單）與控制層 API |
| Argo CD | GitOps：平台元件（`hwyuan-gitops` repo）與租戶 Application 都由它部署 |
| Traefik | 租戶／主控台入站代理；TCP/UDP 租戶埠走 traefik-instances |
| ALB＋WAF | console／admin 入口；admin 先經 Cognito＋MFA |
| 公網 NLB／TCP NLB 池 | `*.apps.hwyuan.uk` 80/443（ACM 萬用憑證）與 `*.tcp.hwyuan.uk` |
| RKE2 | K8s 叢集；控制節點自動開機與復原見圖 8 |
| Kata Containers | 共享池 strong isolation（microVM）；巢狀虛擬化節點（m8i）上驗證 |
| ECR | 平台映像、租戶 mirror、generic-app chart（OCI）；PTC 上游鏡射 |
| Cognito | 租戶帳號池（hwyuan-tenants，無 secret app client）與營運者帳號池（MFA） |
| Kyverno＋VAP | 准入雙層：image 來源／digest、runtime、節點選取、privileged、hostPath 等 |
| node-attestor／node-broker | 節點池別標籤的唯一寫入者；專屬節點生命週期 |
| image-importer／image-inspector／compose-normalizer／compose-converter | 映像與堆疊的匯入、偵測、正規化、轉換 |
| Cluster Autoscaler／descheduler／metrics-server | 共享池擴縮、重新平衡、實際用量指標 |
| external-secrets | ClusterSecretStore 經節點 IAM role（IMDS），不在 repo 放金鑰 |

### 現況（2026-12-18，Lab）

- 6 節點 RKE2 v1.37.3+rke2r1：控制節點＋worker-1／worker-kvm／worker-kvm-2 排程中；worker-2／worker-3 已 drain（SchedulingDisabled，EC2 仍 running，縮減中）。
- Argo CD 由 `HTTP404Not-Found/hwyuan-gitops` 接管（root app＋30 餘個 platform-* Application）；本 repo（Bowei）為 monorepo 工作樹的打包快照（WORKPKG-BX1，secrets scrubbed）。
- 入口網站與狀態頁：`cloud.hwyuan.uk/status`（NodePort 30082）。
- 完整部署事實與資源 ID 見 `lab/DEPLOY_STATE.md`、`lab/AWS_RESOURCES.md`（權威）。

## 跨帳號重建（新增，2026-12-19）

把整套平台搬到另一個 AWS 帳號時的順序與對應的 repo 內容。每一步在哪個目錄、改哪些變數，見 [`NEW-ACCOUNT-REBUILD-RUNBOOK.md`](NEW-ACCOUNT-REBUILD-RUNBOOK.md)；
帳號專屬值（帳號 ID、Cognito 池／client、Route53 zone、region）可用 `scripts/new-account/retarget.sh` 一次替換（預設 dry-run）。

```mermaid
%% 來源：docs/NEW-ACCOUNT-REBUILD-RUNBOOK.md §0、§3；改圖請兩邊一起改
graph TD
    CFG["config.env<br/>新帳號 ID、region、Cognito 池 ID"]
    TFS["1 tfstate S3 bucket<br/>手動建一次"]
    TF1["2 terraform lab<br/>VPC、SG、ECR、S3、RDS、SNS、GuardDuty"]
    TF2["3 terraform ca-iam、rke2-ccm<br/>IAM 與 IRSA"]
    TF3["4 terraform lab-control-asg、lab-cluster*<br/>EC2 control 與 worker，RKE2 userdata"]
    TF4["5 terraform account-extras<br/>WAF、CloudTrail、Backup、Budgets"]
    DNS["6 terraform dns<br/>Route53 與 ACM，Cloudflare 委派"]
    COG["7 Cognito 兩個池與 Lambda presignup"]
    RT["8 retarget.sh<br/>替換 repo 內舊帳號 ID 與池 ID"]
    IMG["9 build 並推送映像到新 ECR<br/>回填新 digest"]
    ARGO["10 apply bootstrap root-app<br/>Argo CD 同步 platform 與 policies"]
    OK["11 驗證 checklist<br/>節點 Ready、portal、HTTPS、備份"]

    CFG --> RT
    TFS --> TF1 --> TF2 --> TF3 --> ARGO
    TF1 --> TF4
    TF1 --> DNS --> COG
    COG --> RT --> IMG --> ARGO --> OK
    TF4 --> OK
```

AWS 託管服務在新帳號的來源：

| 服務 | 由誰建立 |
|---|---|
| VPC、SG、ECR、S3、RDS Multi-AZ、SNS、GuardDuty | `hwyuan-infra/terraform/lab` |
| EC2 control 與 worker、RKE2、SSM token（照線上現況：預設 VPC、單一 SG、6 台） | `lab-replica`（理想版 ASG 設計見 `lab-control-asg`、`lab-cluster*`） |
| IAM／IRSA、Cloud Controller Manager 權限 | `ca-iam`、`rke2-ccm` |
| WAF、CloudTrail、AWS Backup（含跨 Region DR）、Budgets | `account-extras`（新增，取代舊帳號手動建立） |
| Route53、ACM | `dns` |
| Cognito 租戶池／營運者池、presignup Lambda | `modules/cognito`＋`hwyuan-portal/lambda`（見 runbook §7） |
| API Gateway、DynamoDB、Step Functions、CloudFormation 示範 | `scripts/aws-extras/deploy.py`（新帳號用 `ROLE_ARN` 指定執行角色） |
| 平台元件與政策（Argo CD） | `hwyuan-gitops` repo（`bootstrap/` → `platform/`、`policies/`） |

## 圖索引

| # | 圖 | 類型 | 來源規格 | 原始檔 |
|---|---|---|---|---|
| 1 | [AWS 整體架構](#1-aws-整體架構) | 架構圖（graph TB） | plan/docs/architecture.md 第 1 張 | `diagrams/aws-overview.mmd` |
| 2 | [映像取得與派送決策](#2-映像取得與派送決策) | 決策流程圖（flowchart TD） | plan/docs/architecture.md 第 2 張 | `diagrams/image-routing.mmd` |
| 3 | [從商店部署一個映像](#3-從商店部署一個映像) | 時序圖（sequenceDiagram） | plan/docs/architecture.md 第 3 張 | `diagrams/deploy-from-store.mmd` |
| 4 | [多租戶隔離分層](#4-多租戶隔離分層) | 架構圖（graph LR） | plan/docs/architecture.md 第 4 張 | `diagrams/tenant-isolation.mmd` |
| 5 | [租戶專屬節點生命週期](#5-租戶專屬節點生命週期) | 狀態機（stateDiagram-v2） | plan/docs/architecture.md 第 5 張 | `diagrams/dedicated-node-lifecycle.mmd` |
| 6 | [平台本身的 CI/CD](#6-平台本身的-cicd) | 時序圖（sequenceDiagram） | plan/docs/architecture.md 第 6 張 | `diagrams/platform-cicd.mmd` |
| 7 | [共享池自動擴縮](#7-共享池自動擴縮) | 時序圖（sequenceDiagram） | plan/docs/architecture.md 第 7 張 | `diagrams/shared-pool-autoscaling.mmd` |
| 8 | [控制節點開機與自動復原](#8-控制節點開機與自動復原) | 狀態機（stateDiagram-v2） | plan/docs/architecture.md 第 8 張 | `diagrams/control-node-recovery.mmd` |
| 9 | [節點與容器分配](#9-節點與容器分配) | 架構圖（graph TB） | plan/docs/architecture.md 第 9 張 | `diagrams/nodes-and-allocation.mmd` |
| 10 | [重新平衡（descheduler）](#10-重新平衡descheduler) | 時序圖（sequenceDiagram） | plan/docs/architecture.md 第 10 張 | `diagrams/rebalancing.mmd` |
| 11 | [對外暴露面](#11-對外暴露面) | 架構圖（graph LR） | plan/docs/architecture.md 第 11 張 | `diagrams/public-entrypoints.mmd` |
| 12 | [從 docker-compose.yml 部署堆疊](#12-從-docker-composeyml-部署堆疊) | 時序圖（sequenceDiagram） | plan/docs/architecture.md 第 12 張 | `diagrams/deploy-compose.mmd` |
| 13 | [入口網站頁面導覽](#13-入口網站頁面導覽) | 導覽圖（graph LR） | plan/docs/ui-plan.md 第 1 張 | `diagrams/console-navigation.mmd` |
| 14 | [應用生命週期狀態](#14-應用生命週期狀態) | 狀態機（stateDiagram-v2） | plan/docs/ui-plan.md 第 2 張 | `diagrams/app-states.mmd` |
| 15 | [build 階段依賴](#15-build-階段依賴) | 階段圖（graph LR） | plan/docs/tasks.md 第 1 張 | `diagrams/build-phases.mmd` |

---

## 圖詳解

### 1. AWS 整體架構

**類型**：架構圖（graph TB）　**來源**：plan/docs/architecture.md 第 1 張　**原始檔**：[`hwyuan-site/diagrams/aws-overview.mmd`](../hwyuan-site/diagrams/aws-overview.mmd)　**SVG**：[`site/assets/diagrams/aws-overview.svg`](../hwyuan-site/site/assets/diagrams/aws-overview.svg)

平台全貌：3 AZ 的 VPC 分公有／私有／專屬節點子網路；控制節點跑 RKE2 與平台元件、工作節點跑租戶容器與 Traefik；對外流量一律先經 NLB／ALB，再對接 ECR、S3、Secrets Manager、GuardDuty、EC2 Image Builder 等 AWS 託管服務。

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

### 2. 映像取得與派送決策

**類型**：決策流程圖（flowchart TD）　**來源**：plan/docs/architecture.md 第 2 張　**原始檔**：[`hwyuan-site/diagrams/image-routing.mmd`](../hwyuan-site/diagrams/image-routing.mmd)　**SVG**：[`site/assets/diagrams/image-routing.svg`](../hwyuan-site/site/assets/diagrams/image-routing.svg)

映像來源分三條路徑：PTC 支援的公開上游改寫為 ECR pull-through、其他公開 registry 由 image-importer 匯入 mirror-public、私有映像以租戶憑證匯入 tenants/<租戶>/mirror；經 image-inspector 偵測 OS／架構／GPU／host 需求後，決定派往共享池（Kata microVM）或專屬節點（x86／GPU／Graviton／Windows 2022）。

```mermaid
%% 來源：architecture.md 第 2 張圖，改圖請兩邊一起改
flowchart TD
    Start["租戶選擇映像或貼上映像位址"] --> Src{"映像來源"}
    Src -- "PTC 支援的公開上游" --> PTC["解析 tag 成 digest<br/>改寫為 ECR pull-through 路徑"]
    Src -- "其他公開 registry" --> ImpPub["image-importer 匯入<br/>mirror-public"]
    Src -- "私有映像" --> ImpPriv["image-importer 以租戶憑證匯入<br/>tenants/租戶/mirror"]
    PTC --> Inspect["image-inspector 讀取 manifest 與 config"]
    ImpPub --> Inspect
    ImpPriv --> Inspect
    Inspect --> Merge["合併：偵測結果、範本需求<br/>租戶勾選的 docker run 參數"]
    Merge --> IsWin{"OS 是 Windows？"}
    IsWin -- 是 --> IsWs2022{"os.version 為 10.0.20348.*？"}
    IsWs2022 -- 是 --> WinDed["專屬 Windows 2022 節點<br/>Phase 2"]
    IsWs2022 -- 否 --> Reject["拒絕部署並說明原因"]
    IsWin -- 否 --> Arch{"可用的 Linux 架構"}
    Arch -- "amd64 或 386" --> NeedGPU{"需要 GPU？"}
    Arch -- "只有 arm64、arm/v7、arm/v6" --> ArmDed["專屬 Graviton 節點"]
    Arch -- "其他架構或 Schema 1" --> Reject
    NeedGPU -- 是 --> GpuDed["專屬 GPU 節點"]
    NeedGPU -- 否 --> NeedHost{"需要 hostNetwork、hostPID、hostIPC<br/>hostPath、宿主裝置、核心模組<br/>或映像超過方案上限？"}
    NeedHost -- 是 --> X86Ded["專屬 x86 節點"]
    NeedHost -- 否 --> Shared["共享節點池<br/>Kata microVM"]
    Shared --> Opts["依參數加上 privileged、dind、cap、sysctl<br/>shm、tmpfs、ulimit 等設定"]
```

### 3. 從商店部署一個映像

**類型**：時序圖（sequenceDiagram）　**來源**：plan/docs/architecture.md 第 3 張　**原始檔**：[`hwyuan-site/diagrams/deploy-from-store.mmd`](../hwyuan-site/diagrams/deploy-from-store.mmd)　**SVG**：[`site/assets/diagrams/deploy-from-store.svg`](../hwyuan-site/site/assets/diagrams/deploy-from-store.svg)

商店部署主流程：搜尋映像 → 解析 tag 成 digest（必要時匯入 ECR）→ 檢查配額／餘額／信任等級 → 建立 Argo CD Application → kubelet 以 digest 拉映像 → 經 Traefik 以萬用子網域（*.apps.hwyuan.uk）對外開放。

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

### 4. 多租戶隔離分層

**類型**：架構圖（graph LR）　**來源**：plan/docs/architecture.md 第 4 張　**原始檔**：[`hwyuan-site/diagrams/tenant-isolation.mmd`](../hwyuan-site/diagrams/tenant-isolation.mmd)　**SVG**：[`site/assets/diagrams/tenant-isolation.svg`](../hwyuan-site/site/assets/diagrams/tenant-isolation.svg)

隔離四層：namespace 內 ResourceQuota／LimitRange／NetworkPolicy（＋Calico GlobalNetworkPolicy）；Kyverno mutate（注入 runtimeClassName、節點親和性）＋ValidatingAdmissionPolicy 第二道防線；共享池以 Kata microVM 隔離開租戶 Pod；host 層級需求改派租戶專屬 Linux／Windows EC2，節點池別標籤只能由 node-attestor 設定。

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

### 5. 租戶專屬節點生命週期

**類型**：狀態機（stateDiagram-v2）　**來源**：plan/docs/architecture.md 第 5 張　**原始檔**：[`hwyuan-site/diagrams/dedicated-node-lifecycle.mmd`](../hwyuan-site/diagrams/dedicated-node-lifecycle.mmd)　**SVG**：[`site/assets/diagrams/dedicated-node-lifecycle.svg`](../hwyuan-site/site/assets/diagrams/dedicated-node-lifecycle.svg)

node-broker＋node-attestor 的專屬節點流程：訂閱 → 建 IAM 角色（permissions boundary）與安全群組 → 限定 Launch Template 啟動 EC2（user-data 不含 token）→ SSM 交付 15 分鐘 bootstrap token → 帶 taint 加入叢集 → node-attestor 比對 EC2 與訂閱、設定受限標籤 → 撤銷 token → 可排程；驗證失敗或取消訂閱則 drain 後終止。

```mermaid
%% 來源：architecture.md 第 5 張圖，改圖請兩邊一起改
stateDiagram-v2
    state "租戶訂閱專屬方案" as Ordered
    state "建立租戶 IAM 角色（permissions boundary）<br/>與專屬安全群組" as PrepIAM
    state "以限定 Launch Template 啟動 EC2<br/>user-data 不含任何 token" as Launching
    state "建立 15 分鐘 bootstrap token<br/>經 SSM Run Command 寫入節點" as Deliver
    state "加入叢集<br/>帶 startup taint 與租戶 taint" as Joining
    state "node-attestor 比對 EC2 實例與訂閱<br/>設定 node-restriction 標籤" as Attest
    state "刪除 bootstrap token" as Revoke
    state "可排程該租戶 Pod" as Ready
    state "drain 後終止實例並清除資源" as Draining
    [*] --> Ordered
    Ordered --> PrepIAM
    PrepIAM --> Launching
    Launching --> Deliver
    Deliver --> Joining
    Joining --> Attest
    Attest --> Revoke
    Revoke --> Ready
    Attest --> Draining: 驗證失敗
    Ready --> Launching: 健康檢查失敗，替換實例
    Ready --> Draining: 取消訂閱或欠費
    Draining --> [*]
```

### 6. 平台本身的 CI/CD

**類型**：時序圖（sequenceDiagram）　**來源**：plan/docs/architecture.md 第 6 張　**原始檔**：[`hwyuan-site/diagrams/platform-cicd.mmd`](../hwyuan-site/diagrams/platform-cicd.mmd)　**SVG**：[`site/assets/diagrams/platform-cicd.svg`](../hwyuan-site/site/assets/diagrams/platform-cicd.svg)

平台元件更新鏈：push 到 GitHub → Actions 測試／build／漏洞掃描／helm package → OIDC 換短效憑證 → 推 ECR（映像＋generic-app OCI chart）→ 更新 GitOps repo 的 digest → Argo CD 滾動更新；更新失敗以 git revert 回版。

```mermaid
%% 來源：architecture.md 第 6 張圖，改圖請兩邊一起改
sequenceDiagram
    autonumber
    actor Dev as 平台營運者
    participant Repo as GitHub 平台程式碼 repo
    participant GHA as GitHub Actions
    participant STS as AWS STS
    participant ECR as Amazon ECR
    participant GitOps as GitHub GitOps repo
    participant Argo as Argo CD
    participant K8s as RKE2 叢集

    Dev->>Repo: push 到 main
    Repo->>GHA: 觸發 workflow
    GHA->>GHA: 測試、docker build、漏洞掃描、helm package
    GHA->>STS: 以 OIDC token 換取短效憑證
    STS-->>GHA: 臨時憑證（只限推送平台 repo 與 charts）
    GHA->>ECR: 推送映像與 generic-app OCI chart
    GHA->>GitOps: 更新 platform 目錄中的映像 digest 並 commit
    Argo->>GitOps: 輪詢（webhook 選用）
    Argo->>K8s: 滾動更新平台元件
    alt 更新失敗
        Dev->>GitOps: git revert
        Argo->>K8s: 回到上一版
    end
```

### 7. 共享池自動擴縮

**類型**：時序圖（sequenceDiagram）　**來源**：plan/docs/architecture.md 第 7 張　**原始檔**：[`hwyuan-site/diagrams/shared-pool-autoscaling.mmd`](../hwyuan-site/diagrams/shared-pool-autoscaling.mmd)　**SVG**：[`site/assets/diagrams/shared-pool-autoscaling.svg`](../hwyuan-site/site/assets/diagrams/shared-pool-autoscaling.svg)

擴容鏈：HPA 提高 replicas → Pod Pending（含 Kata overhead）→ Cluster Autoscaler 依 ASG node-template tag 模擬 → ASG 以預烘焙 AMI 啟動新 EC2 → CCM 設 providerID、node-attestor 驗證池別並移除 taint → 排程 Pending Pod；負載下降後 CA 先 drain 低使用率節點再縮減。

```mermaid
%% 來源：architecture.md 第 7 張圖，改圖請兩邊一起改
sequenceDiagram
    autonumber
    participant HPA as HPA
    participant Sched as kube-scheduler
    participant CA as Cluster Autoscaler
    participant ASG as 共享池 ASG（該 AZ）
    participant EC2 as 新 EC2（巢狀虛擬化）
    participant CCM as AWS CCM
    participant AT as node-attestor
    HPA->>HPA: CPU 超過目標，提高 replicas（受租戶配額限制）
    Sched->>Sched: 資源不足（含 Kata Pod overhead），Pod 進入 Pending
    CA->>CA: 依 ASG node-template tag 模擬哪個池能容納
    CA->>ASG: 調高 DesiredCapacity
    ASG->>EC2: 以 Launch Template 啟動（預烘焙 AMI）
    EC2->>EC2: 從 Secrets Manager 取 agent token，經 9345 加入，帶 startup taint
    CCM->>EC2: 設定 providerID 與 AZ 標籤，移除 uninitialized taint
    AT->>AT: 以 providerID 查 EC2，確認屬於共享池 ASG 與 Launch Template
    AT->>EC2: 設定 node-restriction 池別標籤，移除 startup taint
    Sched->>EC2: 排程 Pending Pod
    Note over CA,ASG: 負載下降後，CA 先 drain 低使用率節點再縮減 ASG
```

### 8. 控制節點開機與自動復原

**類型**：狀態機（stateDiagram-v2）　**來源**：plan/docs/architecture.md 第 8 張　**原始檔**：[`hwyuan-site/diagrams/control-node-recovery.mmd`](../hwyuan-site/diagrams/control-node-recovery.mmd)　**SVG**：[`site/assets/diagrams/control-node-recovery.svg`](../hwyuan-site/site/assets/diagrams/control-node-recovery.svg)

控制節點開機流程：讀 IMDS hostname／AZ → 從 Secrets Manager 取 server／agent token → 掛上可用區 a 的 etcd EBS 資料卷（依 tag 尋找）→ 依資料卷與 SSM 初始化旗標分流：第一次建立（新叢集＋寫旗標）、實例被替換（rke2 server --cluster-reset）、或資料卷遺失（從 S3 快照還原）。

```mermaid
%% 來源：architecture.md 第 8 張圖，改圖請兩邊一起改
stateDiagram-v2
    state "讀取 IMDS 的 hostname 與 AZ" as ReadIMDS
    state "從 Secrets Manager 取得 server token 與 agent token" as GetToken
    state "掛上可用區 a 的 etcd 資料卷（EBS，依 tag 尋找）" as Attach
    state "檢查資料卷與 SSM 初始化旗標" as Check
    state "建立新叢集（不帶 server 參數）" as Init
    state "寫入 SSM 旗標" as WriteFlag
    state "rke2 server --cluster-reset<br/>以本機資料重設成員（IP 已改變）" as Reset
    state "從 S3 快照 cluster-reset 還原" as Restore
    state "運作中" as Running
    [*] --> ReadIMDS
    ReadIMDS --> GetToken
    GetToken --> Attach
    Attach --> Check
    Check --> Init: 資料卷是空的且旗標不存在（第一次建立）
    Check --> Reset: 資料卷有資料（實例被替換）
    Check --> Restore: 資料卷是空的但旗標存在（資料卷遺失）
    Init --> WriteFlag
    WriteFlag --> Running
    Reset --> Running
    Restore --> Running
```

### 9. 節點與容器分配

**類型**：架構圖（graph TB）　**來源**：plan/docs/architecture.md 第 9 張　**原始檔**：[`hwyuan-site/diagrams/nodes-and-allocation.mmd`](../hwyuan-site/diagrams/nodes-and-allocation.mmd)　**SVG**：[`site/assets/diagrams/nodes-and-allocation.svg`](../hwyuan-site/site/assets/diagrams/nodes-and-allocation.svg)

三個 AZ 各一個共享池 ASG（最少 1、最多 3，m8i.xlarge＋Kata microVM）；控制節點只跑平台元件不跑租戶容器；HPA（副本擴縮）、Cluster Autoscaler（節點增減）、descheduler（依實際用量搬移）與 portal-api（手動調整，經 Argo CD 滾動更新）四種動態分配並存。

```mermaid
%% 來源：architecture.md 第 9 張圖，改圖請兩邊一起改
graph TB
    subgraph AZA["可用區 a：ASG shared-a（最少 1、最多 3）"]
        EA["EC2 1 m8i.xlarge<br/>Kata microVM"]
        PA1["web 副本 1"]
        PA2["api 副本 1"]
    end
    subgraph AZB["可用區 b：ASG shared-b（最少 1、最多 3）"]
        EB["EC2 2 m8i.xlarge<br/>Kata microVM"]
        PB1["web 副本 2"]
        PB2["redis"]
    end
    subgraph AZC["可用區 c：ASG shared-c（最少 1、最多 3）"]
        EC["EC2 3 m8i.xlarge<br/>Kata microVM"]
        PC1["web 副本 3"]
        PC2["postgres + EBS 持久卷"]
        EN["EC2 4<br/>只在擴容時出現"]
    end

    EA --- PA1
    EA --- PA2
    EB --- PB1
    EB --- PB2
    EC --- PC1
    EC --- PC2

    CTRL["控制節點（可用區 a）<br/>RKE2 server＋平台元件<br/>不跑租戶容器"]
    CTRL -- 管理 --> EA
    CTRL -- 管理 --> EB
    CTRL -- 管理 --> EC
    CTRL -. 執行 .-> HPA
    CTRL -. 執行 .-> CA
    CTRL -. 執行 .-> DS
    HPA["HPA<br/>副本自動擴縮"] -. 增減副本 .-> PA2
    CA["Cluster Autoscaler<br/>節點自動增減"] -. 新增或移除 EC2 .-> EN
    DS["descheduler<br/>依實際用量重新平衡"] -. 驅逐過載節點上允許搬移的副本 .-> PA1
    UI["入口網站<br/>手動調整"] --> API["portal-api"]
    API -. 更新副本數與資源 .-> ARGO["Argo CD 滾動更新"]
    ARGO -.-> PB1
    MS["metrics-server"] -. 實際用量 .-> HPA
    MS -. 實際用量 .-> DS
```

### 10. 重新平衡（descheduler）

**類型**：時序圖（sequenceDiagram）　**來源**：plan/docs/architecture.md 第 10 張　**原始檔**：[`hwyuan-site/diagrams/rebalancing.mmd`](../hwyuan-site/diagrams/rebalancing.mmd)　**SVG**：[`site/assets/diagrams/rebalancing.svg`](../hwyuan-site/site/assets/diagrams/rebalancing.svg)

descheduler 讀 metrics-server 的實際用量 → 在過載節點上找允許搬移且無持久卷的 Pod → 經 Eviction API 驅逐（遵守 PDB）→ ReplicaSet 替代副本依 requests 與 topology spread 排到較空節點 → portal 以 SSE 推送「搬移中→執行中」；注意排程依 requests，方案值要貼近實際用量。

```mermaid
%% 來源：architecture.md 第 10 張圖，改圖請兩邊一起改
sequenceDiagram
    autonumber
    participant DS as descheduler
    participant MS as metrics-server
    participant K8s as RKE2 API
    participant Sched as kube-scheduler
    participant N1 as 過載節點
    participant N2 as 較空節點
    participant API as portal-api
    participant UI as 入口網站
    DS->>MS: 讀取各節點實際 CPU 與記憶體
    MS-->>DS: N1 實際 85%，N2 實際 25%
    DS->>DS: 在 N1 上找允許搬移且沒有持久卷的 Pod
    DS->>K8s: 經 Eviction API 驅逐 1 個 Pod（遵守 PDB）
    K8s->>Sched: ReplicaSet 建立替代 Pod
    Sched->>N2: 依 requests 與 topology spread 選節點
    N2-->>K8s: 新副本 Ready
    K8s-->>API: Pod 與 Event 變更
    API-->>UI: SSE 推送「搬移中」到「執行中」
    Note over Sched,N2: 排程依 requests，替代副本可能放回原節點，因此方案 requests 要貼近實際用量
```

### 11. 對外暴露面

**類型**：架構圖（graph LR）　**來源**：plan/docs/architecture.md 第 11 張　**原始檔**：[`hwyuan-site/diagrams/public-entrypoints.mmd`](../hwyuan-site/diagrams/public-entrypoints.mmd)　**SVG**：[`site/assets/diagrams/public-entrypoints.svg`](../hwyuan-site/site/assets/diagrams/public-entrypoints.svg)

網際網路只看得到四個入口：公網 NLB（*.apps.hwyuan.uk 80/443）、ALB＋WAF（console／admin，admin 先 Cognito＋MFA 登入）、TCP/UDP NLB 池（*.tcp.hwyuan.uk）、CloudFront（cloud.hwyuan.uk 介紹網站，OAC 連私有 S3）；工作與控制節點沒有公開 IP，Kubernetes API 只能經 SSM 通道存取。

```mermaid
%% 來源：architecture.md 第 11 張圖，改圖請兩邊一起改
graph LR
    Net["網際網路"]
    You["營運者的電腦"]

    subgraph PUBLIC["公開入口：全部先經 AWS 負載平衡器"]
        E1["公網 NLB<br/>*.apps.hwyuan.uk 80 / 443"]
        E2["ALB + WAF 443<br/>console.hwyuan.uk、admin.hwyuan.uk"]
        E3["TCP/UDP NLB 池<br/>*.tcp.hwyuan.uk 已分配的埠"]
        E4["CloudFront<br/>cloud.hwyuan.uk 介紹網站"]
    end

    subgraph WORKER["工作節點（沒有公開 IP）"]
        T1["Traefik 租戶 entrypoint<br/>反向代理"]
        T2["Traefik console entrypoint<br/>反向代理"]
        NP["NodePort<br/>只接受 NLB"]
        APP["租戶容器"]
    end

    subgraph CTRL["控制節點（沒有公開 IP）"]
        CON["console 前端"]
        API["portal-api<br/>只有 ClusterIP"]
        TA["Traefik-admin<br/>HTTPS 8443，只接受 ALB"]
        ADM["營運 API、Argo CD、Grafana"]
        K8S["Kubernetes API 6443<br/>RKE2 9345、etcd"]
    end

    Net --> E1 --> T1 --> APP
    Net --> E2 --> T2
    T2 --> CON
    T2 -- "/api/*，拒絕 /api/v1/admin" --> API
    Net --> E3 --> NP --> APP
    Net --> E4 -- OAC --> SITE["私有 S3 bucket<br/>只有靜態檔案"]
    You -- "admin.hwyuan.uk" --> E2
    E2 -- "先登入 Cognito + MFA，再以 HTTPS 轉送" --> TA
    TA --> ADM
    You -- "SSM 通道（kubectl）" --> K8S
    Net -. 無法直接連線 .-x K8S
```

### 12. 從 docker-compose.yml 部署堆疊

**類型**：時序圖（sequenceDiagram）　**來源**：plan/docs/architecture.md 第 12 張　**原始檔**：[`hwyuan-site/diagrams/deploy-compose.mmd`](../hwyuan-site/diagrams/deploy-compose.mmd)　**SVG**：[`site/assets/diagrams/deploy-compose.svg`](../hwyuan-site/site/assets/diagrams/deploy-compose.svg)

堆疊部署鏈：上傳 compose／.env／壓縮檔 → compose-normalizer 在無網路的 Kata 內正規化（插值、展開 extends／include）→ compose-converter 逐服務轉換並解析映像 digest → 顯示轉換報告與總費用 → 檢查配額後建立堆疊 namespace 與 Argo CD Application → 依依賴順序 wave 0／wave 1 同步。

```mermaid
%% 來源：architecture.md 第 12 張圖，改圖請兩邊一起改
sequenceDiagram
    autonumber
    actor U as 租戶
    participant UI as console 前端
    participant API as portal-api
    participant N as compose-normalizer（Kata，無網路）
    participant C as compose-converter
    participant IMG as image-inspector 與 importer
    participant DB as RDS
    participant K8s as RKE2 API
    participant Argo as Argo CD
    U->>UI: 上傳 docker-compose.yml、.env、專案壓縮檔
    UI->>API: POST /api/v1/stacks:convert
    API->>N: 執行 docker compose config --format json
    N-->>API: 正規化後的 compose（已插值、已展開 extends 與 include）
    API->>C: 逐服務轉換
    C->>IMG: 解析每個服務的映像 digest，必要時匯入 ECR
    IMG-->>C: digest、架構、連接埠、健康檢查
    C-->>API: 每個服務的 values、依賴順序、轉換報告
    API-->>UI: 顯示轉換報告與總費用
    U->>UI: 調整後確認部署
    UI->>API: POST /api/v1/stacks
    API->>DB: 檢查配額與信任等級，寫入堆疊與各服務應用
    API->>K8s: 建立堆疊 namespace 與 Argo CD Application
    Argo->>K8s: sync wave 0：資料庫等被依賴的服務
    K8s-->>Argo: wave 0 Healthy（健康檢查通過）
    Argo->>K8s: sync wave 1：依賴它們的服務
    K8s-->>Argo: 全部 Healthy
    Argo-->>API: 同步完成
    API-->>UI: 各服務網址
```

### 13. 入口網站頁面導覽

**類型**：導覽圖（graph LR）　**來源**：plan/docs/ui-plan.md 第 1 張　**原始檔**：[`hwyuan-site/diagrams/console-navigation.mmd`](../hwyuan-site/diagrams/console-navigation.mmd)　**SVG**：[`site/assets/diagrams/console-navigation.svg`](../hwyuan-site/site/assets/diagrams/console-navigation.svg)

租戶端：Cognito 登入 → 商店 → 部署精靈（5 步驟）或 docker-compose 部署 → 我的應用 → 應用詳情（概覽／擴縮與資源／日誌終端 attach／設定事件）＋帳單與用量；營運端：admin.hwyuan.uk 以 MFA 登入 → 節點與容器分配總覽 → 節點詳情。

```mermaid
%% 來源：ui-plan.md 第 1 張圖，改圖請兩邊一起改
graph LR
    Login["登入<br/>Cognito"] --> Store["商店"]
    Store --> Wizard["部署精靈<br/>5 個步驟"]
    Store --> Compose["docker-compose 部署<br/>上傳、轉換報告、資源、確認"]
    Compose --> Apps
    Wizard --> Apps["我的應用"]
    Store --> Apps
    Apps --> Detail["應用詳情"]
    Detail --> T1["概覽"]
    Detail --> T2["擴縮與資源"]
    Detail --> T3["日誌 / 終端 / attach"]
    Detail --> T4["設定 / 事件"]
    Login --> Billing["帳單與用量"]
    AdminLogin["admin.hwyuan.uk<br/>營運者登入（MFA）"] --> Admin["營運：節點與容器分配總覽"]
    Admin --> NodeDetail["節點詳情"]
```

### 14. 應用生命週期狀態

**類型**：狀態機（stateDiagram-v2）　**來源**：plan/docs/ui-plan.md 第 2 張　**原始檔**：[`hwyuan-site/diagrams/app-states.mmd`](../hwyuan-site/diagrams/app-states.mmd)　**SVG**：[`site/assets/diagrams/app-states.svg`](../hwyuan-site/site/assets/diagrams/app-states.svg)

應用的狀態機：部署中 → 執行中；執行中可進入擴縮中（新副本無處可放時等待容量、新 EC2 通過驗證後繼續）、搬移中（平台重新平衡）、更新中（手動調整 CPU／記憶體後滾動更新）；拉取或啟動失敗進入失敗，欠費停用、儲值後恢復。

```mermaid
%% 來源：ui-plan.md 第 2 張圖，改圖請兩邊一起改
stateDiagram-v2
    state "部署中" as Deploying
    state "執行中" as Running
    state "擴縮中" as Scaling
    state "等待容量" as WaitCap
    state "搬移中" as Moving
    state "更新中" as Updating
    state "已停用（欠費）" as Suspended
    state "失敗" as Failed
    [*] --> Deploying
    Deploying --> Running: 所有副本 Ready
    Deploying --> Failed: 拉取或啟動失敗
    Running --> Scaling: 自動擴縮或手動改副本數
    Scaling --> WaitCap: 新副本無處可放
    WaitCap --> Scaling: 新 EC2 通過驗證
    Scaling --> Running: 副本數達標
    Running --> Moving: 平台重新平衡驅逐副本
    Moving --> Running: 新副本 Ready
    Running --> Updating: 手動調整 CPU 或記憶體
    Updating --> Running: 滾動更新完成
    Running --> Suspended: 欠費
    Suspended --> Running: 儲值
```

### 15. build 階段依賴

**類型**：階段圖（graph LR）　**來源**：plan/docs/tasks.md 第 1 張　**原始檔**：[`hwyuan-site/diagrams/build-phases.mmd`](../hwyuan-site/diagrams/build-phases.mmd)　**SVG**：[`site/assets/diagrams/build-phases.svg`](../hwyuan-site/site/assets/diagrams/build-phases.svg)

build 階段依賴：0A 決策與帳號 → 0B Repo 與 CI → 0C 網路與共用資源 → 0D RKE2 控制平面 → 1A–1G（平台元件、多租戶執行層、商店與控制層、計量計費、濫用防護、動態調整分配、compose 直接部署）→ 2A–2C（營運強化、Windows 2022、營運與商業）→ Phase 3 測試與上線。

```mermaid
%% 來源：tasks.md 第 1 張圖，改圖請兩邊一起改
graph LR
    P0A["0A 決策與帳號"] --> P0B["0B Repo 與 CI"]
    P0B --> P0C["0C 網路與共用資源"]
    P0C --> P0D["0D RKE2 控制平面<br/>含 node-attestor"]
    P0D --> P1A["1A 平台元件<br/>含自架 IRSA"]
    P1A --> P1B["1B 多租戶執行層"]
    P1A --> P1C["1C 商店與控制層"]
    P1B --> P1C
    P1C --> P1D["1D 計量計費"]
    P1B --> P1E["1E 濫用防護基線"]
    P1C --> P1E
    P1B --> P1F["1F 動態調整分配<br/>含 4 台 EC2 驗收"]
    P1C --> P1F
    P1F --> P3
    P1C --> P1G["1G docker-compose 直接部署"]
    P1B --> P1G
    P1G --> P3
    P1B --> P2A["2A 營運強化"]
    P1B --> P2B["2B Windows 2022"]
    P1C --> P2B
    P1D --> P3["Phase 3 測試與上線"]
    P1E --> P3
    P2A --> P3
    P2C["2C 營運與商業"] --> P3
```
