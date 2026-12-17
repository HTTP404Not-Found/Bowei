# 系統架構：hwyuan.uk 容器租借平台（RKE2 版）

> 文件版本：v0.11（2026-12-16）
> v0.11 變更：介紹網站加上公開的架構圖頁（介面定義 19）；架構圖 11 標題改為「三個平台入口＋介紹網站」；架構圖 6、11 的「你」改為「營運者」，方便直接放上公開頁。
> v0.10 變更：新增介紹網站 `cloud.hwyuan.uk`（私有 S3＋CloudFront OAC＋us-east-1 的 ACM；架構圖 11、資料流 K、介面定義 19）。
> v0.9 變更：**營運後台改為 HTTPS 直接登入**：`https://admin.hwyuan.uk` 經同一台 ALB＋WAF，ALB 先以 Cognito（營運者專用帳號池、強制 MFA）驗證登入才轉送，再以 HTTPS 轉到控制節點的 Traefik-admin；Kubernetes API 仍只經 SSM 通道。
> v0.8 變更：**docker-compose 直接部署**（堆疊＝一個 namespace＋一個 Argo CD Application；架構圖 12、資料流 L、介面定義 17、18）；**DNS 保留 Cloudflare**，Route 53 只管委派出去的 `apps`、`tcp`、`node`。
> v0.7 變更：**API 一律不直接對外、全部經反向代理**——網際網路只看得到三個入口（租戶網站、入口網站、租戶 TCP/UDP 埠），都先經 AWS 負載平衡器再經 Traefik；營運 API、營運畫面、Kubernetes API、Argo CD、Grafana 只能經 SSM 通道存取；所有節點（含專屬節點）沒有公開 IP，EIP 改為需核准的例外；dind 只綁 unix socket（架構圖 11、資料流 K、介面定義 16）。
> v0.6 變更：**叢集改為 1 台控制節點＋3 台工作節點**：控制節點跑 RKE2 server 與全部平台元件；工作節點跑租戶容器與 Traefik；取消系統節點池與 3 台 server；etcd 放獨立 EBS 以快速復原（架構圖 1、8、9，資料流 A、B、H，介面定義 5、6、8、9、13，ADR 2、38）。
> v0.5 變更：共享池首批三台真實 EC2（每 AZ 一個 ASG）；動態調整分配四種機制（架構圖 9、10，資料流 J，介面定義 13–15）；descheduler 與 metrics-server；入口網站營運 API 與 SSE。介面畫面見 ui-plan.md。
> v0.4 變更（依獨立審查修正）：受限節點標籤＋node-attestor、server／agent token 分離、自架 IRSA 提前到 Phase 1、image-importer 與 digest 參照、ValidatingAdmissionPolicy 第二道防線、NetworkPolicy 修正（DNS、TCP 入口）、`docker run` 參數對應、ACM 萬用憑證（NLB TLS）、console 獨立 ALB＋WAF、RKE2 設定改用 `cloud-provider-name: external`、tcp-gateway 直接註冊目標、濫用防護基線。
> 標記：`[待確認]` = 待決策或無可靠依據；`[待實測]` = 有文件依據但需實機驗證

---

## 架構概覽

平台分成四層，每一層解決一個問題：

1. **AWS 基礎設施層（Terraform）**：三 AZ 的 VPC、NLB、ALB＋WAF、EC2 ASG、RDS、ECR、S3、Route 53、Cognito、ACM、GuardDuty、SNS、EC2 Image Builder。任何東西都能 `terraform apply` 重建。
2. **叢集層（RKE2＋平台元件）**：**1 台控制節點**（RKE2 server、embedded etcd，同時跑全部平台元件）管理 **3 台以上工作節點**；Calico、aws-cloud-controller-manager、自架 IRSA、EBS CSI、Cluster Autoscaler、Traefik、Kyverno＋ValidatingAdmissionPolicy、Kata、監控。平台元件由 Argo CD 從 GitHub 同步。
3. **多租戶執行層**：每個租戶一個預設 namespace，每個 docker-compose 堆疊再各有一個 namespace（都帶同一個租戶標籤）；依映像需求自動派到 **共享節點池（Kata microVM）** 或 **租戶專屬 EC2 節點**（x86、GPU、Graviton，Phase 2 加上 Windows Server 2022）。節點的池別與租戶歸屬只看受限前綴標籤，而且只有 node-attestor 能設定。
4. **商店與控制層（自建，FastAPI）**：入口網站、Docker Hub 搜尋、映像解析與匯入、部署精靈、子網域分配、node-broker、node-attestor、tcp-gateway、計量計費、濫用處理。租戶的「期望狀態」存在 RDS，由 app-reconciler 轉成 Argo CD Application。

核心設計決策：
- **API 一律不直接對外**：網際網路只看得到三個入口，全部先經 AWS 負載平衡器、再經 Traefik 反向代理；營運後台 `admin.hwyuan.uk` 必須先登入（Cognito＋MFA）才會被轉送；Kubernetes API 只經 SSM 通道；所有節點沒有公開 IP。
- **一台控制、三台工作**：控制節點只跑 Kubernetes 與平台元件，絕不跑租戶容器；工作節點只跑租戶容器與 Traefik。控制節點停機時租戶服務照常運作。
- **隔離邊界只信任 VM 或 EC2 實例**。共享池用 Kata microVM；Kata 做不到的（host 層級存取、GPU、arm64、Windows）改派到租戶專屬 EC2。
- **節點身分不信任節點自己說的話**：kubelet 只能設定一般標籤；決定排程的標籤都在 `node-restriction.kubernetes.io/` 前綴下，由 node-attestor 以 EC2 API 驗證後設定。
- **租戶永遠拿不到 Kubernetes API**：所有物件都來自 generic-app chart；准入政策是第二層保險。
- **映像一律以 digest 參照，且只能來自平台快取或自己租戶的 repo**。
- **平台元件走 Git（GitHub）**，**租戶應用走資料庫 → Argo CD Application**（chart 放 ECR）。
- **子網域零等待**：萬用 DNS `*.apps.hwyuan.uk`＋ACM 萬用憑證掛在 NLB TLS listener。

---

## 元件清單

### AWS 基礎設施
| 元件 | 職責 | 技術 |
|---|---|---|
| VPC（3 AZ） | 公有子網路（NLB、ALB、NAT）、私有子網路（控制節點、工作節點、RDS）、**專屬節點子網路**（只有私有子網路，獨立 NACL；節點一律沒有公開 IP） | Terraform |
| 公網 NLB（租戶 HTTP） | TCP 80 與 **TLS 443（ACM `*.apps.hwyuan.uk`，ALPN `HTTP2Preferred`）** → Traefik NodePort；目標群組啟用 proxy protocol v2 | Terraform |
| console／admin ALB＋AWS WAF | 依主機名稱分流：`console.hwyuan.uk` → 工作節點上 Traefik 的 console entrypoint（拒絕 `/admin*` 與 `/api/v1/admin/*`）；`admin.hwyuan.uk` → 先執行 `authenticate-cognito`（營運者帳號池）→ 以 HTTPS 轉到控制節點的 Traefik-admin；WAF 速率與管理規則，admin 主機另有更嚴格的速率限制 | Terraform |
| TCP/UDP NLB 池 | 共享方案租戶的對外連接埠；每台最多 50 個 listener；tcp-gateway 直接註冊工作節點實例為目標 | Terraform 建池，tcp-gateway 管 listener |
| 內部 NLB | **9345（RKE2 節點註冊）＋6443（Kubernetes API）**；安全群組在建立時就掛上 | Terraform |
| DNS | **`hwyuan.uk` 留在 Cloudflare**（含 Email Routing 與既有紀錄），Cloudflare 以 NS 紀錄委派 `apps`、`tcp`、`node`（只用於核准的 EIP 例外）給 Route 53；`console`、`admin` 是 Cloudflare 上指向 ALB 的 CNAME，`cloud` 是指向 CloudFront 的 CNAME（都設僅 DNS）；Route 53 另提供 Resolver DNS Firewall | Terraform（AWS 與 Cloudflare provider）＋external-dns |
| ACM | `*.apps.hwyuan.uk`（驗證紀錄在 Route 53）、`console.hwyuan.uk` 與 `admin.hwyuan.uk`（驗證 CNAME 加在 Cloudflare）；介紹網站 `cloud.hwyuan.uk` 的憑證**必須建在 us-east-1**（CloudFront 的規定）；DNS 驗證，自動續約 | Terraform |
| 介紹網站 | 私有 S3 bucket（封鎖公開存取）＋CloudFront（Origin Access Control、回應標頭政策）；只放靜態檔案 | Terraform＋GitHub Actions |
| ECR | 平台映像、RKE2 系統映像、generic-app chart（OCI）、pull-through cache、`mirror-public/*`、`tenants/<租戶>/*`；repository creation template 設 lifecycle | Terraform |
| RDS PostgreSQL（Multi-AZ） | 租戶、應用、方案、用量、帳務、稽核紀錄 | Terraform |
| S3 | etcd 快照（每小時）、Loki、Terraform state、VPC Flow Logs、IRSA OIDC discovery 文件 | Terraform |
| Cognito | 兩個帳號池：**租戶**（自助註冊限 @asia.edu.tw／@live.asia.edu.tw 網域——Cognito PreSignUp Lambda 白名單，其他網域一律拒；登入、Email 驗證；Google 聯合登入 `[待確認]`）與**營運者**（不開放註冊、由營運側以 AdminCreateUser／`POST /v1/admin/invites` 建立、強制 MFA，供 ALB 驗證 admin 主機） | Terraform |
| Secrets Manager | server token、agent token、PTC 上游憑證（`ecr-pullthroughcache/` 前綴）、租戶 registry 憑證、金流金鑰 | Terraform＋ESO |
| SSM | Session Manager（**kubectl 與緊急維護的通道**：port forwarding 到控制節點）、Run Command（交付專屬節點 bootstrap token）、初始化旗標 | Terraform |
| EC2 Image Builder | 烘焙 Linux／Windows AMI（RKE2、airgap 映像、Kata、credential provider、GuardDuty agent） | Terraform |
| GuardDuty | 帳號層級偵測＋EC2 Runtime Monitoring（SSM 部署 agent） | Terraform |
| SNS | 告警與濫用通知（Email／簡訊） | Terraform |

### 叢集與平台元件
| 元件 | 職責 | 節點 |
|---|---|---|
| RKE2 server ×1 | API、etcd、排程；etcd 與 RKE2 資料放獨立 EBS 資料卷 | 控制節點（taint `platform.hwyuan.uk/pool=control:NoSchedule`，只有平台元件容忍） |
| Calico（`cni: calico`） | Pod 網路（`vxlanMode: Always`）、NetworkPolicy 與 GlobalNetworkPolicy；Linux 節點 WireGuard `[待實測]` | 全部節點 |
| aws-cloud-controller-manager | providerID、AZ 標籤、移除 uninitialized taint、刪除已終止實例的 Node；以 RKE2 HelmChart（`bootstrap: true`）部署 | 控制節點 |
| pod-identity-webhook（自架 IRSA） | 依 ServiceAccount 註記注入 AWS web identity token | 控制節點 |
| aws-ebs-csi-driver | gp3 持久卷（`WaitForFirstConsumer`） | controller 在控制節點 |
| Cluster Autoscaler | 工作節點（共享池）三個 ASG 的擴縮（`balance-similar-node-groups`） | 控制節點 |
| metrics-server（RKE2 內建） | 節點與 Pod 的即時 CPU／記憶體，供 HPA、descheduler、入口網站使用 | 控制節點 |
| descheduler（v0.37 系列） | 依實際用量把過載節點上的副本搬到較空節點；遵守 PDB | 控制節點 |
| Traefik（Argo CD 管理；RKE2 `ingress-controller: none`） | 兩組 entrypoint：租戶 web、console；proxy protocol 只信任 VPC CIDR；RBAC 不能讀 Secret | **工作節點**（DaemonSet，runc，容忍共享池 taint） |
| external-dns | `tcp.hwyuan.uk` 紀錄；`node.hwyuan.uk`（只限核准的 EIP 例外） | 控制節點 |
| Traefik-admin | 營運畫面、營運 API、Argo CD UI、Grafana 的反向代理；hostNetwork 監聽控制節點 **8443（HTTPS，自簽憑證）**，安全群組只允許 ALB 連入 | 控制節點 |
| Argo CD 3.6 | 平台元件（GitHub）與租戶應用（DB → Application，chart 來自 ECR） | 控制節點 |
| Kyverno＋ValidatingAdmissionPolicy | Kyverno：mutate／generate／validate；VAP：不依賴 webhook 的關鍵驗證 | 控制節點 |
| Kata Containers（kata-deploy，`k8sDistribution: rke2`） | 共享池 microVM 執行環境 | 共享池 DaemonSet |
| NVIDIA device plugin | GPU 專屬節點的 `nvidia.com/gpu` 資源 | GPU 節點 |
| External Secrets Operator | Secrets Manager → Kubernetes Secret；`ECRAuthorizationToken` generator 供 Argo CD 讀 ECR chart | 控制節點 |
| kube-prometheus-stack、Loki | 指標、日誌（Windows 節點另需 exporter 與收集代理 `[待確認]`） | 控制節點 |
| OpenCost（含 network costs） | 依 namespace 計算用量成本 | 控制節點 |
| system-upgrade-controller（`rancher/rke2-upgrade`） | RKE2 滾動升級 | 控制節點 |
| Velero（Phase 2） | 叢集資源 → S3、PV → EBS snapshot | 控制節點 |
| cert-manager（Phase 2，選用） | 只在自訂網域改走 Let's Encrypt 時使用 | 控制節點 |

### 商店與控制層（自建）
| 元件 | 職責 | 技術 |
|---|---|---|
| console（前端） | 商店、部署精靈、我的應用、帳單 | `[待確認]` Next.js 或 Vue |
| portal-api | REST API、驗證 Cognito JWT、配額／餘額／信任等級檢查、限流；SSE 事件串流。Service 只有 ClusterIP；租戶 API 只經公開 console 的 `/api/` 路徑，`/v1/admin/*` 營運 API 只經 `admin.hwyuan.uk`（Traefik-admin） | Python FastAPI |
| catalog-service | Docker Hub 搜尋快取、精選範本庫 | FastAPI 模組＋PostgreSQL |
| image-inspector | 解析 tag → digest；讀 manifest／config（OS、OS 版本、架構、ExposedPorts、Volumes、Env、Cmd、Entrypoint、User、WorkingDir、Healthcheck、StopSignal、大小） | Python，以 Kata Pod 執行，只能連網際網路 |
| image-importer | 把 PTC 不支援的公開映像與租戶私有映像複製進 ECR | crane 或 skopeo，以 Kata Job 執行，只能連網際網路與 ECR |
| compose-normalizer | 以 Compose 官方 CLI（`docker compose config --format json`）把上傳的 compose、`.env`、`extends`、本機 `include` 正規化成單一 JSON | Kata Job，**完全不能連網**；拒絕遠端 `include`／`extends` |
| compose-converter | 把正規化後的 JSON 逐服務轉成 generic-app values，產生轉換報告、依賴順序、卷與網路設定 | portal-api 內的 Python 模組 |
| app-reconciler | 讓 DB 中的應用與堆疊狀態與 Argo CD Application 一致（單一應用一個 Application，每個堆疊一個 Application） | Python |
| node-broker | 建立／回收租戶專屬 EC2、IAM 角色（permissions boundary）、安全群組、Elastic IP（僅核准例外）、bootstrap token | Python（boto3＋Kubernetes client） |
| node-attestor | 驗證新節點的 EC2 來源，設定 `node-restriction.kubernetes.io/*` 標籤並移除 startup taint。以 **static pod** 跑在控制節點（hostNetwork，使用 `rke2-server` 角色與只能讀寫 Node 的 kubeconfig），不依賴標籤就能啟動，並負責替控制節點與工作節點加上受限標籤 | Python |
| tcp-gateway | 分配 NLB 池連接埠；建立 listener、target group、NodePort Service；同步工作節點目標（隨 CA 增減） | Python |
| billing-worker | 每 5 分鐘預估扣款、每小時以 OpenCost 對帳、欠費停機 | Python |
| abuse-worker | 接收 GuardDuty／EventBridge 事件與檢舉，停用應用或租戶並通知 | Python |

以上元件都跑在**控制節點**；只有 image-inspector、image-importer 與 compose-normalizer 以 Kata 跑在工作節點（它們處理租戶提供的位址、映像與 compose 檔，視同不受信任）。

---

## 架構圖

### 1. AWS 整體架構

```mermaid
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

```mermaid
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

```mermaid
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

```mermaid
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

### 5. 租戶專屬節點生命週期（node-broker＋node-attestor）

```mermaid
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

### 6. 平台本身的 CI/CD（GitHub → ECR → Argo CD）

```mermaid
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

```mermaid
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

```mermaid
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

> 只有一台控制節點時，ASG（大小 1、只用可用區 a）在實例故障時自動補一台；新實例掛回同一個 EBS 資料卷，因為私有 IP 已改變，先以 `--cluster-reset` 用本機資料把 etcd 重設為單一成員再啟動 `[待實測]`。工作節點經內部 NLB 的固定位址重新連上，不需要改設定。資料卷遺失或可用區 a 整區故障時，才從 S3 快照還原（`--cluster-reset-restore-path`），並需要**原本的 server token**，所以 server token 要跨 Region 備份。可用區 a 故障時是否在其他可用區重建由你決定（runbook），避免舊節點恢復後出現兩台控制節點。日後加 2 台控制節點升級為高可用時，新 server 帶 `server:` 參數經 9345 加入。

### 9. 1 台控制節點、3 台工作節點與四種動態分配

```mermaid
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

```mermaid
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

### 11. 對外暴露面（三個平台入口＋介紹網站）

```mermaid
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

### 12. 從 docker-compose.yml 部署一個堆疊

```mermaid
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

---

## 資料流說明

### A. 訪客存取租戶應用（HTTP）
1. 訪客解析 `nginx-alice.apps.hwyuan.uk` → `apps.hwyuan.uk` zone 的萬用 ALIAS → 公網 NLB。
2. NLB TLS 443 listener 以 ACM 萬用憑證終止 TLS（ALPN `HTTP2Preferred`，讓 gRPC／HTTP/2 用戶端可協商 h2）→ 以 proxy protocol v2 轉到**工作節點**上 Traefik 的 NodePort，保留客戶端 IP。
3. Traefik 依 Host 規則轉到 `t-alice` namespace 的 Service；`backendProtocol`（http、https、h2c、grpc）與 `timeouts` 依應用設定。h2 經 NLB 解密後以明文 HTTP/2 進入 Traefik 的行為 `[待實測]`。
4. Service → Kata microVM 中的 Pod，或專屬節點上的 Pod；Calico VXLAN 負責跨節點與跨 AZ 傳輸。
5. TCP 80 listener 同樣轉給 Traefik，一律轉址到 HTTPS（Phase 2 若採用 HTTP-01，`/.well-known/acme-challenge/` 路徑例外）。

### A2. 租戶使用入口網站
`console.hwyuan.uk` → console ALB（ACM 憑證＋WAF：AWS 管理規則與速率限制）→ 工作節點上 Traefik 的 console entrypoint（獨立 NodePort）→ 控制節點上的 console；`/api/*` 由 Traefik 去掉前綴後轉給 portal-api（同源，沒有獨立的 API 網域）。`/admin*` 與 `/api/v1/admin/*` 在 console 主機上被 ALB 與 Traefik 兩層拒絕。營運後台是另一個主機名稱 `admin.hwyuan.uk`：ALB 先以 Cognito 營運者帳號池驗證（強制 MFA），通過後才以 HTTPS 轉到控制節點的 Traefik-admin；ALB 會把已驗證的使用者資訊放在簽章標頭中，portal-api 另外驗證營運者群組。控制節點停機時入口網站與後台無法使用，租戶網站不受影響。Cookie 使用 `__Host-` 前綴、`Secure`、`SameSite=Lax`，不設定 `Domain`。

### B. 訪客存取租戶應用（TCP/UDP）
- **共享方案**：tcp-gateway 在租戶 namespace 建立帶平台標註的 NodePort Service（例如 `31045`），挑一台還有空 listener 的 NLB，建立同號 listener 與 target group，並**直接註冊所有工作節點**的實例 ID。tcp-gateway 監看工作節點的增減（Cluster Autoscaler 擴縮）並同步所有 target group。對外位址 `<應用>-<用戶>.tcp.hwyuan.uk:31045`。
  - 不把 target group 掛在 ASG 上：每個 ASG 最多掛 50 個 target group，而且無法調整。
  - 容量：每台 NLB 可用 listener 數 = min(50, ⌊500 ÷ 工作節點數⌋)，3–9 台工作節點時都是 50；NodePort 範圍 30000–32767 扣掉 Traefik 用的連接埠。
  - 不經 Traefik：Traefik 的 entrypoint 屬於靜態設定，動態增加連接埠必須重啟。
  - NetworkPolicy 須允許來自工作節點子網路的入站（NodePort 轉發後來源可能變成節點 IP）。
- **專屬方案**：專屬節點同樣在私有子網路、沒有公開 IP。HTTP 經 Traefik；TCP/UDP 由 tcp-gateway 把**該專屬節點**註冊為 NLB 目標（hostNetwork 應用直接指向宣告的連接埠，其他指向 NodePort），對外位址同樣是 `<應用>-<用戶>.tcp.hwyuan.uk:<埠>`。
- **EIP 例外**：只有 NLB 做不到的需求（例如連接埠範圍）才可申請，需營運者核准；node-broker 把節點放進專用的公開子網路並綁 EIP，external-dns 建 `<應用>-<用戶>.node.hwyuan.uk`，安全群組只開核准的埠 `[待確認 是否開放]`。

### C. 租戶部署（見架構圖 3）
DB 是唯一事實來源 → app-reconciler 保證每筆應用都有對應的 Argo CD Application → Argo CD 從 ECR 取 generic-app chart 渲染並持續修正漂移。

### D. 映像取得（三條路徑）
| 路徑 | 適用 | 流程 | 存放位置 |
|---|---|---|---|
| ① PTC | Docker Hub、GHCR、Quay、ECR Public、registry.k8s.io、GitLab、Azure CR、Chainguard 的**公開**映像 | image-inspector 直接向上游解析 tag → digest；Pod 以 `<ECR>/<前綴>/<repo>@sha256:...` 拉取，PTC 在第一次拉取時建立 repo | `docker-hub/`、`ghcr/`、`quay/` 等 PTC 前綴 |
| ② 公開匯入 | 其他公開 registry（mcr.microsoft.com、nvcr.io、gcr.io、*.pkg.dev、lscr.io、自架） | image-importer 以 `crane copy` 複製需要的平台到 ECR，依 digest 去重 | `mirror-public/<registry>/<repo>` |
| ③ 私有匯入 | 任何私有映像（包括 Docker Hub 私有 repo） | 租戶在入口網站登錄 registry 憑證（存 Secrets Manager `tenants/<租戶>/registry/<id>`）→ image-importer 複製 | `tenants/<租戶>/mirror/<registry>/<repo>` |

- **一律以 digest 參照**：PTC 對同一 tag 至少每 24 小時才回上游檢查一次，用 tag 可能拿到舊版；digest 也讓「重新部署」可重現。PTC 以 digest 拉取的行為 `[待實測]`。
- **PTC 上游帳號**：Docker Hub PAT 權限只給 Repo Public Read-only；GHCR 用沒有任何私有 package 的機器人帳號，避免租戶經快取讀到平台的私有映像。
- **IAM**：會觸發 PTC 的節點角色需要 `ecr:BatchImportUpstreamImage`；快取 repo 還不存在時另需 `ecr:CreateRepository`。
- **准入**：映像必須符合「PTC 前綴、`mirror-public/`、`platform-helpers/`，或 `tenants/<自己>/`」且帶 `@sha256:`（VAP＋Kyverno 雙重驗證）。共享池節點角色能讀所有租戶 repo，所以這條政策是跨租戶拉取的唯一防線。
- **成本**：repository creation template 讓 PTC 與匯入建立的 repo 都套用 lifecycle（例如 30 天未拉取即刪）`[待確認 天數]`；importer 只複製需要的平台以節省空間。
- **映像大小**：方案設定壓縮後大小上限；超過者只能用專屬節點。

### E. 計量與計費
1. billing-worker **每 5 分鐘**依 DB 中各應用的 requests × 方案費率預估扣款（不依賴 OpenCost，欠費可在 5 分鐘內反應）。
2. **每小時**讀 OpenCost Allocation API（含 network costs）對帳，補差額；出網流量另計。
3. 餘額不足 → 通知 → 寬限期後把該租戶所有應用縮到 0 並撤除路由；儲值後恢復。
4. 專屬節點（含 Windows 授權費）依實例小時計費。

### F. 平台元件更新（見架構圖 6）

### G. 機密
Secrets Manager →（ESO，IRSA 角色限 `platform/*` 與 `tenants/*`）→ Kubernetes Secret。租戶機密存在 `tenants/<租戶>/<應用>`，只同步到該租戶 namespace；ExternalSecret 物件只由平台產生。

### H. 備份與災難復原
- etcd：資料放在控制節點的獨立 EBS 資料卷（實例替換時掛回）；另每小時快照上傳 S3（`etcd-s3`），保留 24 份＝1 個 etcd 節點 × 24 個週期；EBS 資料卷每日另做 EBS 快照。
- **server token**：復原叢集的必要條件，Secrets Manager 跨 Region 複寫。
- RDS：自動備份＋時間點還原。
- Phase 2：Velero（叢集資源＋EBS CSI snapshot）、AWS Backup 跨帳號跨 Region、租戶自助備份。
- Git（平台設定）與 Terraform state（S3 versioning）。

### I. 濫用偵測與處理（Phase 1）
1. **偵測**：GuardDuty（VPC Flow Logs、DNS 紀錄、EC2 Runtime Monitoring）；Kata 客體內的程序在宿主 agent 看到的是 VM 程序，客體內可見度有限 `[待實測]`，因此網路層訊號（Flow Logs、DNS Firewall）是共享池的主要依據。
2. **預防**：Route 53 Resolver DNS Firewall 阻擋已知惡意網域；Calico GlobalNetworkPolicy 依信任等級封鎖 TCP 25／465／587 與常見 UDP 放大埠；Pod 出網頻寬與連線數上限 `[待實測]`。
3. **信任分級**：新帳號只能用最小方案、不能開 TCP/UDP 對外連接埠、不能用專屬節點；付款驗證後升級。
4. **處理**：GuardDuty finding → EventBridge → SNS（通知你）＋abuse-worker（自動停用該應用；嚴重等級高時停用租戶）；租戶申訴流程 `[待確認]`。

### J. 動態調整分配（見架構圖 9、10）
| 機制 | 觸發 | 流程 | 邊界 |
|---|---|---|---|
| **EC2 節點自動增減** | Pod 因資源不足 Pending；或節點 requests 低於 50% 持續 10 分鐘（CA 預設） | CA 依 node-template tag 模擬 → 調高某個 AZ 的 ASG → 新 EC2 加入 → attestor 驗證 → 排程（架構圖 7）；縮減時先 drain 再移除 | 每個 AZ 最少 1 台，所以永遠至少 3 台；上限由 ASG 最多值控制 |
| **容器重新平衡** | descheduler 每 10 分鐘執行：有節點實際用量超過高門檻、且有節點低於低門檻 | 驅逐過載節點上允許搬移的 Pod → ReplicaSet 重建 → 排程到其他節點（架構圖 10） | 只搬有 `platform.hwyuan.uk/rebalance=allowed` 標籤、沒有 PVC 的 Pod；遵守 PDB；每輪每台過載節點最多驅逐 1 個 |
| **副本自動擴縮** | HPA 每個應用依 CPU 或記憶體目標 | metrics-server → HPA 調整 Deployment replicas；Argo CD 以 `ignoreDifferences` 忽略 replicas | 最少／最多受方案配額與 ResourceQuota 限制 |
| **手動調整資源** | 租戶或營運者在入口網站操作 | `PATCH /v1/apps/{id}` → 檢查配額與費用 → DB → app-reconciler 更新 Application values → Argo CD 滾動更新 | 無狀態應用先起新副本再停舊副本，不中斷；有持久卷的 StatefulSet 會短暫中斷；In-Place Pod Resize 在 Phase 2 評估 |

營運者的手動控制（調整 ASG 最少／最多、封鎖、排空、重新平衡的門檻與暫停）經 `/v1/admin/*` 執行（只經 `admin.hwyuan.uk` 並需登入，見資料流 K）並寫入稽核紀錄，詳見 ui-plan.md。

### K. 對外暴露面與反向代理（見架構圖 11）
**公開入口只有三個負載平衡器**（ALB 上有 console 與 admin 兩個主機名稱），全部先經 AWS 負載平衡器，再經 Traefik 反向代理（TCP/UDP 為 NLB 四層轉發）：

| 入口 | 經過 | 最後到達 | 不會到達 |
|---|---|---|---|
| `*.apps.hwyuan.uk` 80／443 | 公網 NLB（TLS 在此終止）→ 工作節點 Traefik | 租戶應用的 Service | 平台任何 API |
| `console.hwyuan.uk` 443 | ALB＋WAF → 工作節點 Traefik console entrypoint | console 前端；`/api/*` → portal-api 的租戶端點 | `/admin*`、`/api/v1/admin/*`（ALB 與 Traefik 都拒絕） |
| `admin.hwyuan.uk` 443 | ALB＋WAF → **登入驗證（Cognito 營運者帳號池＋MFA）** → HTTPS → 控制節點 Traefik-admin | 營運畫面、`/api/v1/admin/*`、Argo CD、Grafana | 未登入或不在營運者帳號池的請求（ALB 直接導向登入頁，不會到達後端） |
| `*.tcp.hwyuan.uk:<已分配的埠>` | TCP/UDP NLB 池 → NodePort | 租戶應用 | 其他任何埠（安全群組只放行 NLB） |
| `cloud.hwyuan.uk` 443 | CloudFront → 私有 S3（OAC） | 介紹網站的靜態檔案 | 任何 API；叢集內的任何東西（完全不經 VPC） |

**不對外的 API 與連線方式**：
| API／服務 | 位置 | 誰能連 | 怎麼連 |
|---|---|---|---|
| Kubernetes API 6443、RKE2 註冊 9345 | 控制節點，經內部 NLB | 節點；你 | 你經 SSM 通道（`AWS-StartPortForwardingSession` 到 6443，kubeconfig 指向 `127.0.0.1`） |
| Prometheus、Alertmanager 的原始 API | 控制節點 | Grafana、你 | 只有 ClusterIP；需要時經 SSM 通道 |
| etcd 2379-2381 | 控制節點本機 | RKE2 server | 不開放 |
| kubelet 10250、containerd socket | 每個節點 | 控制節點 | 不開放給其他來源 |
| Kyverno、pod-identity-webhook、metrics-server | 叢集內 | Kubernetes API | 只有 ClusterIP |
| RDS 5432 | 私有子網路 | 控制節點上的平台元件 | 安全群組只放行控制節點 |
| IMDS | 每個節點 | 節點本身 | Pod 一律擋（hop limit 1＋GlobalNetworkPolicy） |
| 租戶 Pod 內的 dind | Kata VM 內 | 同一 Pod 的應用容器 | 只有 unix socket，不開 TCP 埠 |

- 營運後台用一般 HTTPS 登入：ALB 的 `authenticate-cognito` 只能用在 HTTPS listener，未登入的請求會被導去 Cognito 登入頁，到不了後端；營運者帳號池不開放註冊、強制 MFA，可另加 WAF 來源 IP 白名單 `[待確認]`。
- ALB 到 Traefik-admin 也走 HTTPS：ALB 不驗證目標的憑證，所以 Traefik-admin 用自簽憑證即可，流量在 VPC 內仍加密。
- Kubernetes API 不經後台：kubectl 與緊急維護走 SSM Session Manager（不需要開 SSH、不需要公開 IP，權限由 IAM 控制並要求 MFA）；port forwarding 的工作階段內容不會寫入 Session Manager 日誌，但開啟工作階段的動作會記在 CloudTrail。
- 控制節點的 RKE2 憑證預設包含 `127.0.0.1`，所以 kubectl 經通道連 `https://127.0.0.1:6443` 可以通過憑證檢查 `[待實測]`。

### L. docker-compose 直接部署（見架構圖 12）
1. **上傳**：入口網站或 `POST /api/v1/stacks:convert` 接收 compose 檔（≤ 256 KiB）、`.env`、選填的專案壓縮檔（≤ 10 MiB，供相對路徑掛載、`env_file`、`secrets`／`configs` 的檔案）`[上限待確認]`。
2. **正規化**：compose-normalizer 在**不能連網**的 Kata Job 內解壓（拒絕絕對路徑與 `..`）、執行 `docker compose config --format json`；遠端 `include`、`extends`（`oci://`、git）一律拒絕；缺少的 `${變數}` 回報給精靈要求填寫。
3. **轉換**：compose-converter 依〈介面定義 17〉把每個服務轉成 generic-app values；每個映像走與單一應用相同的解析與匯入；需要 host 層級或 GPU 的服務照樣改派專屬節點。
4. **轉換報告**：逐欄位標示「已對應／已調整／提醒／阻擋」；有任何「阻擋」就不能部署。租戶可在報告中改每個連接埠是 HTTP 還是 TCP、每個服務的方案與擴縮設定。
5. **部署**：一個堆疊＝一個 namespace＋一個 Argo CD Application（〈介面定義 18〉）；依 `depends_on` 的拓撲順序設定 sync wave，Argo CD 等前一個 wave Healthy 才部署下一個；循環依賴在轉換時就拒絕。
6. **更新**：重新上傳 compose → 顯示與目前版本的差異（新增、移除、變更的服務與卷）→ 確認後只同步有變動的部分；移除具名卷要另外確認。
7. **刪除與匯出**：刪除堆疊會刪除 namespace，持久卷要另外確認；可匯出「目前執行中的 compose」（映像已鎖定 digest、帶 `x-hwyuan` 設定），本機 `docker compose` 也能直接使用。

---

## 介面定義

### 1. 子網域規則
| 項目 | 規則 |
|---|---|
| 格式 | `<應用>-<用戶>.apps.hwyuan.uk`；TCP/UDP 為 `<應用>-<用戶>.tcp.hwyuan.uk` |
| compose 堆疊 | 每個有對外埠的服務一個子網域：`<服務>-<堆疊>-<用戶>.apps.hwyuan.uk`（應用名稱＝`<服務>-<堆疊>`）；沒有 `ports` 的服務沒有子網域，只能被同一堆疊的服務以原本的服務名稱連到 |
| 副本 | 同一個應用的多個副本共用同一個子網域，由 Traefik 分流 |
| DNS 紀錄 | `*.apps.hwyuan.uk` 是 Route 53 上的一筆萬用紀錄，個別子網域不需要新增 DNS 紀錄；`*.tcp.hwyuan.uk` 由 external-dns 逐筆建立 |
| 用戶名稱 | `[a-z0-9]{3,20}`，**不得含 `-`**；以標籤中最後一個 `-` 區分應用與用戶 |
| 應用名稱 | `[a-z0-9-]`，不得以 `-` 開頭或結尾，不得含 `--`；整個標籤 ≤ 63 字元 |
| 唯一性 | DB unique index；保留字（`www`、`api`、`console`、`admin`、`mail` 等）不可使用 |
| 回收 | 應用刪除後子網域保留 30 天才可被他人使用 `[待確認 天數]` |
| 憑證 | 萬用憑證只涵蓋一層，因此不用多層格式 |
| Public Suffix List | `apps.hwyuan.uk`、`tcp.hwyuan.uk` 提交到 PSL 私有區段 |
| 自訂網域（Phase 2） | 租戶加 TXT `_hwyuan-verify.<網域>` 證明所有權 → CNAME 到自己的子網域 → 憑證（ACM＋NLB SNI 或 Let's Encrypt `[待確認]`） |

### 2. 租戶應用 → Argo CD Application（由 app-reconciler 產生）
```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: t-alice--nginx
  namespace: argocd
  labels:
    platform.hwyuan.uk/tenant: alice
    platform.hwyuan.uk/app-id: "a1b2c3"
spec:
  project: tenants
  source:
    repoURL: <帳號>.dkr.ecr.<region>.amazonaws.com/charts   # OCI Helm repo，憑證由 ESO ECRAuthorizationToken 輪替
    chart: generic-app
    targetRevision: 1.4.2                                    # 固定版本
    helm:
      releaseName: nginx
      valuesObject:
        tier: shared                 # shared | dedicated
        os: linux                    # linux | windows（Phase 2）
        mode: service                # service | job | cronjob | interactive
        schedule: ""                 # cronjob 用
        image:
          repository: <帳號>.dkr.ecr.<region>.amazonaws.com/docker-hub/library/nginx
          digest: sha256:<64 字元>
        command: []                  # 覆寫 ENTRYPOINT；空 = 沿用映像
        args: []                     # 覆寫 CMD；空 = 沿用映像
        workingDir: ""
        user: ""                     # "uid:gid"；空 = 沿用映像
        stdin: false
        tty: false
        restartPolicy: Always        # job／cronjob 為 OnFailure 或 Never
        stopSignal: ""               # 來自映像 StopSignal
        terminationGracePeriodSeconds: 30
        ports:
          - name: http
            containerPort: 80
            protocol: TCP
            expose: http             # http | tcp | udp | none
            backendProtocol: http    # http | https | h2c | grpc
            timeouts: { read: 60s, idle: 180s }
        hostname: nginx-alice.apps.hwyuan.uk
        healthcheck:                 # 來自映像 HEALTHCHECK；none = 不設探針
          source: image              # image | custom | none
        volumes:                     # 映像 VOLUME 預設 emptyDir
          - { path: /var/cache/nginx, type: emptyDir }
        resources:
          requests: { cpu: 250m, memory: 256Mi, ephemeral-storage: 1Gi }
          limits:   { cpu: "1",  memory: 512Mi, ephemeral-storage: 4Gi }
        replicas: 1
        autoscaling: { enabled: false, min: 1, max: 3, cpu: 70 }
        env: []
        secretEnv: []                # 參照 Secrets Manager tenants/alice/nginx
        runOptions:                  # docker run 參數對應，見介面 4
          capAdd: []
          sysctls: []
          shmSize: ""
          tmpfs: []
          readOnlyRootFilesystem: false
          init: false
          hostAliases: []
          devices: []
          privileged: false          # Windows 一律 false
          dockerSocket: false        # Pod 內私有 daemon；Windows 一律 false
  destination:
    server: https://kubernetes.default.svc
    namespace: t-alice
  syncPolicy:
    automated: { prune: true, selfHeal: true }
  ignoreDifferences:
    - group: apps
      kind: Deployment
      jsonPointers: [/spec/replicas]   # HPA 啟用時由 HPA 控制
```

**AppProject `tenants`**：`sourceRepos` 只允許 ECR charts repo；`destinations` 只允許 `t-*` namespace；`clusterResourceWhitelist` 為空；`namespaceResourceWhitelist` 只列 chart 會產生的種類。generic-app chart 不對租戶字串使用 `tpl`，避免樣板注入。

### 3. generic-app chart 會產生的資源
| 條件 | 資源 |
|---|---|
| `mode: service` | Deployment；有持久卷時改 StatefulSet；Service |
| `mode: job` / `cronjob` | Job / CronJob |
| `mode: interactive` | 單一副本 Deployment，`stdin: true`、`tty: true`，供 `attach` 使用 |
| `expose: http` | Traefik IngressRoute（Host 規則）；`backendProtocol: https` 時加 ServersTransport |
| `expose: tcp/udp` | ClusterIP Service；對外 NodePort 與 NLB listener 由 tcp-gateway 建立（共享與專屬都一樣）；EIP 只限核准例外 |
| `healthcheck.source: image` | HEALTHCHECK `CMD` → exec readinessProbe；`CMD-SHELL` → `/bin/sh -c`；interval／timeout／retries／start-period 對應到 periodSeconds／timeoutSeconds／failureThreshold／startupProbe；**預設不設 livenessProbe** |
| 映像沒有 HEALTHCHECK | 不設探針（與 Docker 行為一致）；`expose: http` 時可選 TCP readiness |
| `volumes[].type: emptyDir` | emptyDir（等同 Docker 匿名 volume，重建即清空） |
| `volumes[].type: persistent` | PVC（`ebs-gp3`，`WaitForFirstConsumer`）＋volume-seed initContainer（以同一映像把原目錄內容複製到空卷）＋`fsGroup` |
| `runOptions.dockerSocket: true`（僅 Linux） | dind sidecar（privileged，只在 Kata VM 內），以 `dockerd --host=unix:///var/run/docker.sock` 啟動、**不開任何 TCP 埠**；socket 放在兩個容器共用的 emptyDir，應用容器設 `DOCKER_HOST=unix:///var/run/docker.sock` `[待實測]` |
| `os: windows` | `spec.os.name: windows`、`runtimeClassName: windows-2022`；不產生 dind、不允許 privileged |
| 一律 | `enableServiceLinks: false`、`automountServiceAccountToken: false`、ephemeral-storage requests／limits、PDB（replicas>1）、HPA（啟用時） |

### 4. `docker run` 參數對應
| Docker 參數 | Kubernetes 對應 | 可用節點 | 備註 |
|---|---|---|---|
| `--entrypoint` / CMD | `command` / `args` | 全部 | — |
| `-w`、`-u` | `workingDir`、`securityContext.runAsUser/runAsGroup` | 全部 | 使用者名稱需轉成 UID `[待實測]` |
| `-i -t` | `stdin`、`tty` | 全部 | interactive 模式 |
| `--restart` | Deployment 或 Job `restartPolicy` | 全部 | `no` → job 模式 |
| `--cap-add` | `securityContext.capabilities.add` | 共享 Kata、專屬 | 共享池只影響客體核心 |
| `--sysctl`（可命名空間化） | `securityContext.sysctls`（kubelet `allowed-unsafe-sysctls` 依池別設定） | 共享 Kata、專屬 | — |
| `--sysctl vm.max_map_count` 等節點層級 | Kata 客體核心參數（kernelTuning） | 共享 Kata | `[待實測]` |
| `--shm-size` | `/dev/shm` 掛 Memory emptyDir（`sizeLimit`） | 全部 | 計入記憶體 |
| `--tmpfs` | Memory emptyDir | 全部 | — |
| `--read-only` | `readOnlyRootFilesystem: true` | 全部 | — |
| `--ulimit` | 全域：containerd `base_runtime_spec`；個別：shell 包裝 `ulimit` | 全部 | containerd 2.0 起不再預設提高 LimitNOFILE，需明確設定 `[待實測]` |
| `--init` | `shareProcessNamespace: true` | 全部 | `[待實測]` |
| `--add-host` | `hostAliases` | 全部 | — |
| `-h/--hostname` | `hostname` | 全部 | — |
| `--device /dev/fuse`、`/dev/net/tun` | Kata：客體裝置；專屬：device plugin 或 privileged | 共享 Kata、專屬 | `[待實測]` |
| `--privileged` | `privileged: true` | 共享 Kata（VM 內）、專屬 Linux | Windows 不支援 |
| `-v /var/run/docker.sock` | Pod 內私有 dind | 共享 Kata | 管理其他應用不支援 |
| `--network host`、`--pid host`、`--ipc host`、`-v /宿主路徑` | `hostNetwork`、`hostPID`、`hostIPC`、`hostPath` | 只限專屬 | — |
| `--gpus` | `nvidia.com/gpu` | 專屬 GPU | — |
| `-p 宿主埠:容器埠` | `expose: tcp/udp` → tcp-gateway（NLB）；**不使用 hostPort**；EIP 只限核准例外 | 全部 | — |
| `--memory`、`--cpus` | `resources.limits` | 全部 | 受方案限制 |

### 5. 節點標籤、taint、RuntimeClass
| 節點池 | 受限標籤（node-attestor 設定） | 註冊時的 taint | RuntimeClass |
|---|---|---|---|
| control（1 台） | `node-restriction.kubernetes.io/pool=control`（attestor 確認是控制節點 ASG 的實例後設定） | `platform.hwyuan.uk/pool=control:NoSchedule` | runc |
| shared（工作節點，Traefik 也在這裡） | `node-restriction.kubernetes.io/pool=shared` | `startup-taint.cluster-autoscaler.kubernetes.io/unverified=true:NoSchedule`、`platform.hwyuan.uk/pool=shared:NoSchedule` | `kata`（scheduling：`node-restriction.kubernetes.io/pool: shared` 與 `katacontainers.io/kata-runtime: "true"`；overhead 依實測設定） |
| dedicated（Linux） | `node-restriction.kubernetes.io/pool=dedicated`、`node-restriction.kubernetes.io/tenant=<租戶>` | startup taint、`platform.hwyuan.uk/tenant=<租戶>:NoSchedule` | runc／`nvidia` |
| dedicated（Windows 2022，Phase 2） | 同上；另有 Kubernetes 自動加的 `kubernetes.io/os=windows`、`node.kubernetes.io/windows-build=10.0.20348` | startup taint、`os=windows:NoSchedule`、租戶 taint | `windows-2022` |

- 平台元件以 `node-restriction.kubernetes.io/pool=control` 選擇控制節點並容忍其 taint。**不以 RKE2 自動加的 `node-role.kubernetes.io/control-plane` 作為依據**：NodeRestriction 只保護 `node-restriction.kubernetes.io/` 前綴；另以 VAP 拒絕 `system:nodes` 群組自行設定 `node-role.kubernetes.io/*` 標籤 `[待實測]`。
- node-attestor 以 **static pod** 跑在控制節點（使用只能讀寫 Node 的專用 kubeconfig），不依賴任何標籤就能啟動，也就能為控制節點本身加上標籤。
- kubelet 依 NodeRestriction 無法自行設定 `node-restriction.kubernetes.io/` 前綴的標籤；節點自己帶的一般標籤（例如 `katacontainers.io/kata-runtime`）**不作為信任依據**，只作輔助條件。
- startup taint 使用 Cluster Autoscaler 的 `startup-taint.cluster-autoscaler.kubernetes.io/` 前綴：CA 模擬時會忽略它，否則新節點永遠無法容納 Pod，CA 就不會擴容。
- node-attestor 驗證項目：providerID 對應的實例存在且 running；所屬 ASG 或 node-broker 紀錄；Launch Template ID 與版本；AMI ID；專屬節點的租戶 tag 與訂閱一致。任何一項不符就保留 taint、通知 SNS、由 node-broker 終止實例。
- 平台 DaemonSet（kata-deploy、Traefik、監控、日誌）以受限標籤選擇節點；租戶專屬節點只跑必要的 DaemonSet（Calico、kube-proxy、EBS CSI node、GuardDuty 不在叢集內），其餘排除（見風險 R13）。

### 6. RKE2 設定（摘要）
```yaml
# /etc/rancher/rke2/config.yaml（控制節點）
# 只有一台控制節點，所以不寫 server 這一行；日後加入的第 2、3 台控制節點才寫：
#   server: https://rke2-reg.internal.hwyuan.uk:9345
data-dir: /var/lib/rancher/rke2                     # 掛載獨立 EBS 資料卷（gp3），實例替換時掛回
token-file: /etc/rancher/rke2/server-token          # 開機時從 Secrets Manager 取得
agent-token-file: /etc/rancher/rke2/agent-token     # agent 用的 token 與 server token 分開
node-name: <IMDS local-hostname>                    # 符合 AWS CCM 的 IP-based 命名
tls-san: [rke2-reg.internal.hwyuan.uk]               # 工作節點一律經內部 NLB 連線，控制節點換 IP 也不用改
cni: calico
ingress-controller: none                            # Traefik 改由 Argo CD 管理
cloud-provider-name: external                       # v1.36.6+rke2r1 / v1.37.2+rke2r1 起自動停用內建 CCM
image-credential-provider-bin-dir: /var/lib/rancher/credentialprovider/bin
image-credential-provider-config: /var/lib/rancher/credentialprovider/config.yaml
kube-apiserver-arg:                                 # 自架 IRSA；必須在建叢集時就設定 [待實測]
  - service-account-issuer=https://<oidc-bucket>.s3.<region>.amazonaws.com
  - service-account-jwks-uri=https://<oidc-bucket>.s3.<region>.amazonaws.com/keys.json
  - api-audiences=https://kubernetes.default.svc,sts.amazonaws.com
node-taint: ["platform.hwyuan.uk/pool=control:NoSchedule"]   # 只有平台元件容忍
kubelet-arg:                                        # 保留資源給 etcd、API 與系統，數值依實測 [待實測]
  - kube-reserved=cpu=1,memory=2Gi
  - system-reserved=cpu=500m,memory=1Gi
etcd-snapshot-schedule-cron: "0 * * * *"            # 只有一台，改為每小時
etcd-s3: true
etcd-s3-bucket: hwyuan-rke2-etcd-snapshots
etcd-s3-region: <region>                            # 以 instance profile 認證 [待實測]
etcd-s3-retention: 24                               # 1 台 etcd × 保留 24 個週期（一天）
```
- **NodeRestriction**：RKE2 預設已在 kube-apiserver 啟用（依 CIS 自評文件），不另外加參數；建好後以 `ps` 檢查參數確認 `[待實測]`。
- **外部 CCM**：把 aws-cloud-controller-manager 寫成 RKE2 `HelmChart`（`spec.bootstrap: true`）放在 `/var/lib/rancher/rke2/server/manifests/`；不要手動加 kubelet `cloud-provider=external`。
- **Calico**：HelmChartConfig `rke2-calico` 設 `bgp: Disabled`、ipPool `encapsulation: VXLAN`（Windows 不支援 CrossSubnet）、MTU 8951（9001 − 50）；必須在第一次啟動前放進 manifests 目錄 `[待實測 values 路徑]`。Linux 節點啟用 WireGuard 以防止偽造來源 IP 的 VXLAN 封包 `[待實測]`。
- **系統映像**：RKE2 airgap 映像 tarball 烘焙進 AMI；其餘系統映像以 `system-default-registry` 指向 ECR 中的鏡像 `[待實測 路徑格式與認證]`。
- **Linux agent（工作節點）**：`server`、`token-file`（內容是 agent token）、`node-name`、`cloud-provider-name: external`、credential provider 兩個選項、`node-taint`（見介面 5）。
- **專屬節點**：user-data 不含 token；node-broker 以 `rke2 token create --ttl 15m` 建立 bootstrap token，經 SSM Run Command 寫入 `token-file` 並啟動 agent；節點註冊後立即 `rke2 token delete`。bootstrap token 是否只能加入 agent `[待實測]`。
- **Windows 2022 agent（Phase 2）**：啟用 Windows Containers 功能 → `c:/etc/rancher/rke2/config.yaml` 寫 `server`、`token-file`、`cni: calico`、`node-name`、`node-taint` → `rke2.exe agent service --add`。Windows 版 ECR credential provider 是否可用 `[待確認]`。
- **控制節點負載**：平台元件都設 requests／limits 與較低的 PriorityClass，避免擠壓 etcd 與 API server；Prometheus、Loki 的本機保留期與磁碟上限要設定。
- **所有節點**：IMDSv2 必要（`HttpTokens=required`）、hop limit 1。

### 7. kubelet ECR credential provider（Linux）
```yaml
# /var/lib/rancher/credentialprovider/config.yaml
apiVersion: kubelet.config.k8s.io/v1
kind: CredentialProviderConfig
providers:
  - name: ecr-credential-provider
    matchImages: ["*.dkr.ecr.*.amazonaws.com"]
    defaultCacheDuration: "0"          # 依官方範例，快取時間由 provider 回傳值決定
    apiVersion: credentialprovider.kubelet.k8s.io/v1
```

### 8. 安全群組與網路 ACL
| 協定/連接埠 | 來源 → 目的 | 用途 |
|---|---|---|
| TCP 9345、6443 | 所有節點、內部 NLB → 控制節點 | RKE2 註冊、Kubernetes API |
| TCP 2379-2381 | 控制節點本機（日後升級高可用時開放控制節點之間） | etcd |
| UDP 4789 | Linux／Windows 節點 ↔ 節點 | Calico VXLAN（不得對外） |
| UDP 51820 | Linux 節點 ↔ Linux 節點 | Calico WireGuard `[待實測]` |
| TCP 5473 | 所有節點 → Typha | Calico Typha（若啟用） |
| TCP 10250 | 控制節點 → 所有節點 | kubelet、metrics-server；**專屬節點之間與專屬 → 其他節點不開** |
| TCP 30080/30443 | 公網 NLB → 工作節點 | Traefik 租戶 entrypoint |
| TCP 30090 | console ALB → 工作節點 | Traefik console entrypoint |
| TCP 8443 | ALB → 控制節點 | Traefik-admin（營運後台，HTTPS） |
| TCP/UDP 30000-32767 | TCP/UDP NLB 池 → 工作節點 | tcp-gateway NodePort |
| ICMP type 3 code 4 | VPC 內與網際網路 → 所有節點 | Path MTU Discovery |
| 租戶宣告的連接埠 | TCP/UDP NLB 池 → 該租戶專屬節點 | 專屬方案對外服務（不接受網際網路直接連入；EIP 例外另設安全群組） |
| 任何埠 | 網際網路 → 任何節點 | **一律拒絕**；所有節點沒有公開 IP，管理用 SSH 也不開（改用 SSM） |

- 專屬節點使用**獨立安全群組與子網路**：只能出站到控制節點（9345、6443）、Calico 所需的節點間埠、NAT 與自己宣告的入站埠；子網路 NACL 阻擋對 RDS 子網路與控制節點管理埠以外的流量。
- 控制節點的安全群組不接受任何來自網際網路的入站；租戶流量只到工作節點。
- NLB 的安全群組只能在建立時指定，因此 Terraform 建立 NLB 時就要掛上。

### 9. IAM 角色
| 角色 | 給誰 | 權限重點 |
|---|---|---|
| `rke2-server` | 控制節點（instance profile；CCM 與 node-attestor 共用） | SSM、讀 server／agent token、寫 etcd 快照 bucket、掛載自己的 etcd 資料卷（`ec2:AttachVolume` 限 tag）、CCM 所需 EC2 describe 與 ELB 權限、`autoscaling:DescribeAutoScalingGroups`、ECR 讀 |
| `rke2-shared` | 工作節點（instance profile） | SSM、讀 agent token、ECR 讀＋`ecr:BatchImportUpstreamImage`＋`ecr:CreateRepository`（限 PTC 前綴） |
| `tenant-<租戶>` | 該租戶專屬節點（instance profile，套 permissions boundary） | SSM、ECR 讀限 PTC 前綴＋`mirror-public/*`＋`tenants/<租戶>/*`；沒有其他權限 |
| `irsa-cluster-autoscaler` | CA | 限本叢集 tag 的 ASG |
| `irsa-ebs-csi` | EBS CSI controller | EBS 建立、掛載、快照（限 tag） |
| `irsa-eso` | ESO | `secretsmanager:GetSecretValue` 限 `platform/*`、`tenants/*`；`ecr:GetAuthorizationToken` |
| `irsa-external-dns` | external-dns | 只限 `tcp`、`node` 兩個 zone |
| `irsa-node-broker` | node-broker | `ec2:RunInstances` 只限租戶 Launch Template（`ec2:LaunchTemplate` 條件）；`iam:CreateRole` 必須帶指定 permissions boundary（`iam:PermissionsBoundary` 條件）；`iam:PassRole` 只限 `/tenant-nodes/*` 且只能傳給 EC2；安全群組、EIP 限 tag；`ssm:SendCommand` 限租戶節點 tag |
| `irsa-tcp-gateway` | tcp-gateway | ELB listener／target group 操作限 NLB 池 tag |
| `irsa-image-importer` | image-importer | ECR 推送限 `mirror-public/*`、`tenants/*/mirror/*`；讀 `tenants/*/registry/*` |
| `irsa-loki` | Loki | 日誌 bucket |
| `irsa-abuse-worker` | abuse-worker | 讀 GuardDuty findings |
| `gha-platform-push` | GitHub Actions（OIDC，限 repo 與 main） | 推送平台映像與 charts |
| `gha-terraform-plan` / `-apply` | GitHub Actions | plan 唯讀；apply 只限 main 且需環境審核 |

### 10. 准入政策（租戶 namespace 標籤 `platform.hwyuan.uk/tenant`）
| 類型 | 政策 | Kyverno | VAP |
|---|---|---|---|
| mutate | `tier=shared`：`runtimeClassName: kata`、共享池 nodeSelector 與 toleration | ✓ | — |
| mutate | `tier=dedicated`：`node-restriction.kubernetes.io/tenant=<租戶>` 親和性與租戶 toleration | ✓ | — |
| mutate | `os=windows`：`runtimeClassName: windows-2022` 與租戶親和性（Phase 2） | ✓ | — |
| validate | 映像必須是允許的 ECR 前綴或 `tenants/<自己>/`，且以 digest 參照 | ✓ | ✓ |
| validate | `runtimeClassName` 必須等於依 tier 計算出的值；租戶不得自行指定 | ✓ | ✓ |
| validate | 專屬 Pod 的節點選擇只能指向自己租戶；不得設定 `nodeName` | ✓ | ✓ |
| validate | 共享池拒絕 `hostNetwork`、`hostPID`、`hostIPC`、`hostPath`、`hostPort` | ✓ | ✓ |
| validate | privileged 只在 `kata` 或自己租戶的專屬節點允許；Windows 拒絕 privileged 與 HostProcess | ✓ | ✓ |
| validate | 拒絕任何 `io.katacontainers.*` annotation（另在 Kata 設定 `enable_annotations` 白名單） | ✓ | ✓ |
| validate | 租戶不得建立 NodePort／LoadBalancer Service（tcp-gateway 的 ServiceAccount 例外） | ✓ | ✓ |
| validate | `system:nodes` 群組（kubelet）不得自行設定 `node-role.kubernetes.io/*` 標籤（防偽造節點吸走平台元件）`[待實測]` | — | ✓ |
| validate | 必須有 resources（含 ephemeral-storage） | ✓ | — |
| generate | 新租戶 namespace：ResourceQuota、LimitRange、預設 NetworkPolicy | ✓ | — |

VAP 範例（映像來源；實作時以 kubectl 實測）：
```yaml
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingAdmissionPolicy
metadata:
  name: tenant-image-source
spec:
  failurePolicy: Fail
  matchConstraints:
    namespaceSelector:
      matchExpressions:
        - { key: platform.hwyuan.uk/tenant, operator: Exists }
    resourceRules:
      - apiGroups: [""]
        apiVersions: ["v1"]
        operations: ["CREATE", "UPDATE"]
        resources: ["pods"]
  variables:
    - name: tenant
      expression: "namespaceObject.metadata.labels['platform.hwyuan.uk/tenant']"
    - name: images
      expression: >-
        object.spec.containers.map(c, c.image) +
        (has(object.spec.initContainers) ? object.spec.initContainers.map(c, c.image) : []) +
        (has(object.spec.ephemeralContainers) ? object.spec.ephemeralContainers.map(c, c.image) : [])
  validations:
    - expression: >-
        variables.images.all(img,
          img.matches('^<ECR>/(docker-hub|ghcr|quay|ecr-public|k8s|gitlab|azurecr|chainguard|mirror-public|platform-helpers)/[^@]+@sha256:[a-f0-9]{64}$') ||
          img.matches('^<ECR>/tenants/' + variables.tenant + '/[^@]+@sha256:[a-f0-9]{64}$'))
      message: "映像必須來自平台快取或自己租戶的 repo，且以 digest 參照"
---
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingAdmissionPolicyBinding
metadata:
  name: tenant-image-source
spec:
  policyName: tenant-image-source
  validationActions: [Deny]
```

租戶 namespace 的 Pod Security Admission 設為 `privileged`（否則 privileged 映像會被擋），實際把關由 Kyverno＋VAP 負責；若 RKE2 開啟 CIS profile，需確認 namespace 標籤能覆寫叢集預設 `[待實測]`。

**網路政策（修正後）**：
| 方向 | 規則 | 實作 |
|---|---|---|
| 入站 | 允許同 namespace | NetworkPolicy |
| 入站 | 允許 Traefik（租戶 entrypoint）所在 namespace | NetworkPolicy |
| 入站 | `expose: tcp/udp` 的 Pod：允許工作節點子網路的對應埠 | NetworkPolicy（chart 依應用產生） |
| 出站 | 允許 CoreDNS（`kube-system`，UDP／TCP 53） | NetworkPolicy |
| 出站 | 允許同 namespace | NetworkPolicy |
| 出站 | 允許網際網路，但排除 Pod CIDR、Service CIDR、VPC CIDR | NetworkPolicy |
| 出站 | 拒絕 `169.254.0.0/16`（含 IMDS） | Calico GlobalNetworkPolicy（deny，優先序高於租戶政策） |
| 出站 | 依信任等級拒絕 TCP 25／465／587 與 UDP 放大埠 | Calico GlobalNetworkPolicy |

### 11. portal-api 主要端點
| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/v1/catalog/search?q=` | Docker Hub 搜尋（快取）＋精選範本 |
| GET | `/v1/catalog/templates/{id}` | 精選範本詳情 |
| POST / GET / DELETE | `/v1/registries` | 租戶 registry 憑證（寫入 Secrets Manager，不回傳明文） |
| POST | `/v1/images/resolve` | 解析 tag → digest、必要時建立匯入工作，回傳偵測結果與建議方案 |
| GET | `/v1/images/imports/{id}` | 匯入進度 |
| POST | `/v1/apps` | 建立應用（檢查配額、餘額、信任等級、子網域） |
| GET / PATCH / DELETE | `/v1/apps/{id}` | 查詢、修改、刪除 |
| POST | `/v1/apps/{id}:restart`、`/v1/apps/{id}:run` | 重啟；手動執行 job |
| GET | `/v1/apps/{id}/logs` | 串流日誌（WebSocket） |
| GET | `/v1/apps/{id}/terminal` | 網頁終端（WebSocket → `exec`） |
| GET | `/v1/apps/{id}/attach` | 互動模式（WebSocket → `attach`） |
| GET | `/v1/billing/usage`、`/v1/billing/balance` | 用量與餘額 |
| POST | `/v1/billing/topup` | 儲值（轉金流） |
| POST | `/v1/abuse/reports` | 公開檢舉入口 |
| POST | `/v1/apps/{id}:preview` | 變更前後的每小時費用與配額檢查 |
| GET | `/v1/apps/{id}/placement`、`/v1/apps/{id}/metrics` | 各可用區副本數（不含節點名稱）、CPU／記憶體曲線 |
| GET | `/v1/events/stream` | 租戶事件（SSE） |
| POST | `/v1/stacks:convert` | 上傳 compose、`.env`、專案壓縮檔 → 回傳轉換報告與預估費用（不部署） |
| POST / GET / DELETE | `/v1/stacks`、`/v1/stacks/{id}` | 部署、查詢、刪除堆疊（刪除持久卷需另外確認） |
| POST | `/v1/stacks/{id}:diff`、`/v1/stacks/{id}:update` | 上傳新版 compose → 差異報告 → 套用 |
| GET | `/v1/stacks/{id}/compose` | 匯出目前執行中的 compose（映像鎖定 digest） |
| GET / POST | `/v1/admin/nodes`、`/v1/admin/nodes/{name}:cordon`、`:drain` | 營運：節點總覽、封鎖、排空 |
| GET / PATCH | `/v1/admin/autoscaling/groups/{asg}` | 營運：ASG 最少／最多 |
| GET / PATCH / POST | `/v1/admin/rebalance`、`:run`、`:pause`、`:resume` | 營運：重新平衡門檻與控制 |
| GET | `/v1/admin/events/stream` | 營運：全平台事件（SSE） |

公開時的實際路徑是 `https://console.hwyuan.uk/api/v1/...`（Traefik 去掉 `/api` 前綴後轉給 portal-api）。`/v1/admin/*` 不經 console，只在 `https://admin.hwyuan.uk/api/v1/admin/...` 提供，ALB 先要求營運者登入（Cognito＋MFA），portal-api 再驗證營運者群組；所有變更寫入 audit_logs。各畫面使用哪些端點見 ui-plan.md。

全部端點經 portal-api 的限流中介層（每租戶、每 IP）；console ALB 的 WAF 另有速率規則。

### 12. Cluster Autoscaler 用的 ASG tag
| Tag | 值 |
|---|---|
| `k8s.io/cluster-autoscaler/enabled` | `true` |
| `k8s.io/cluster-autoscaler/hwyuan-prod` | `owned` |
| `kubernetes.io/cluster/hwyuan-prod` | `owned` |
| `k8s.io/cluster-autoscaler/node-template/label/node-restriction.kubernetes.io/pool` | `shared` |
| `k8s.io/cluster-autoscaler/node-template/taint/platform.hwyuan.uk/pool` | `shared:NoSchedule` |
| `k8s.io/cluster-autoscaler/node-template/resources/ephemeral-storage` | 依根磁碟大小 |

CA 參數：`--balance-similar-node-groups`、`--node-group-auto-discovery=asg:tag=k8s.io/cluster-autoscaler/enabled,k8s.io/cluster-autoscaler/hwyuan-prod`；縮減沿用預設（`--scale-down-utilization-threshold=0.5`、`--scale-down-unneeded-time=10m`、`--scale-down-delay-after-add=10m`）。startup taint 不需要寫進 tag。CA 以自動探索讀取 ASG 的最少／最多值，所以營運畫面改 ASG 後 CA 會自動採用。

### 13. 控制節點與三台工作節點（ASG 與 Launch Template）
| 項目 | 控制節點 | 工作節點 |
|---|---|---|
| ASG | `control`，只綁可用區 a 的私有子網路 | `shared-a`、`shared-b`、`shared-c`，各自只綁一個 AZ 的私有子網路 |
| 最少／期望／最多 | 1／1／1（固定一台，壞了自動替換） | 各 1／1／3（合計 3–9 台）`[最多值待確認]` |
| 機型 | `m8i.2xlarge` `[待確認]`；不需巢狀虛擬化 | `m8i.xlarge` `[待確認]`；必須是支援巢狀虛擬化的 Intel 家族（M7i、M8i、C7i、C8i、R7i、R8i 等） |
| CPU 選項 | 預設 | `NestedVirtualization=enabled` |
| Metadata | `HttpTokens=required`、`HttpPutResponseHopLimit=1` | 同左 |
| AMI | EC2 Image Builder 烘焙的 Linux AMI | 同左 |
| 磁碟 | 根磁碟 gp3＋**etcd 資料卷**（gp3，獨立 EBS，Terraform 建立並加 tag，大小與 IOPS `[待確認]`） | 根磁碟 gp3，大小依任務 1.11a 定案 `[待確認]` |
| user-data | 取 server／agent token → 掛上 etcd 資料卷 → 依架構圖 8 初始化、重設或還原 → 啟動 RKE2 server | 從 Secrets Manager 取 agent token → 經內部 NLB 啟動 RKE2 agent（帶 startup taint 與 `platform.hwyuan.uk/pool=shared:NoSchedule`） |
| Terraform | 固定 1／1／1 | 建立時給初始值；`min_size`、`max_size`、`desired_capacity` 設 `ignore_changes`，之後由 CA 與營運畫面調整 |
| Tags | — | 〈介面定義 12〉的 CA tag；控制節點 ASG 不給 CA 管理 |

### 14. descheduler policy（示意）
```yaml
# 欄位名稱以 descheduler v0.37 文件為準 [待實測]
apiVersion: descheduler/v1alpha2
kind: DeschedulerPolicy
metricsProviders:
  - source: KubernetesMetrics                  # 使用 metrics-server 的實際用量
profiles:
  - name: shared-pool-rebalance
    pluginConfig:
      - name: DefaultEvictor
        args:
          nodeSelector: "node-restriction.kubernetes.io/pool=shared"
          labelSelector:
            matchLabels:
              platform.hwyuan.uk/rebalance: allowed
          ignorePvcPods: true                  # 有持久卷的 Pod 不搬
          evictLocalStoragePods: true          # 預設卷是 emptyDir，必須允許才搬得動
          nodeFit: true                        # 其他節點放得下才驅逐
      - name: LowNodeUtilization
        args:
          thresholds:       { cpu: 30, memory: 30 }
          targetThresholds: { cpu: 70, memory: 70 }
          metricsUtilization:
            source: KubernetesMetrics
      - name: RemovePodsViolatingTopologySpreadConstraint
        args:
          constraints: [DoNotSchedule, ScheduleAnyway]
    plugins:
      balance:
        enabled:
          - LowNodeUtilization
          - RemovePodsViolatingTopologySpreadConstraint
```
以 Deployment 模式執行，`deschedulingInterval: 10m`；門檻由營運畫面寫入 DB，再由 portal-api 產生此 ConfigMap（Argo CD 對它設 `ignoreDifferences`）。

### 15. generic-app 的分佈、擴縮與搬移預設
| 項目 | 預設 |
|---|---|
| topologySpreadConstraints | `topology.kubernetes.io/zone` 與 `kubernetes.io/hostname` 兩條，`maxSkew: 1`、`whenUnsatisfiable: ScheduleAnyway` |
| PDB | 副本數 ≥ 2 時 `maxUnavailable: 1` |
| 搬移標籤 | `rebalance: true` 且沒有持久卷時加上 `platform.hwyuan.uk/rebalance: allowed`；副本數 ≥ 2 預設開啟 |
| HPA | `autoscaling/v2`，CPU 或記憶體使用率目標；縮減沿用 HPA 預設的穩定視窗 |
| 手動調整 | 改 Deployment 範本的 resources 或 replicas → 滾動更新（`maxUnavailable: 0`、`maxSurge: 1`） |

### 16. 反向代理的安全設定
| 項目 | 租戶網站（`*.apps`） | 入口網站（`console`） | 營運後台（`admin`） |
|---|---|---|---|
| TLS | NLB 終止，TLS 1.2 以上的安全政策 | ALB 終止，TLS 1.2 以上 | ALB 終止（TLS 1.2 以上），再以 HTTPS 轉到控制節點 |
| 登入 | 租戶應用自己處理 | portal-api 驗證租戶帳號池 JWT | ALB `authenticate-cognito`（營運者帳號池、MFA）＋portal-api 驗證群組；工作階段逾時縮短 `[待確認]` |
| 來源 IP | proxy protocol v2，只信任 VPC CIDR | ALB `X-Forwarded-For`，只信任 ALB | 同 console；可加 WAF IP 白名單 `[待確認]` |
| 拒絕的路徑 | — | `/admin*`、`/api/v1/admin/*` | — |
| 限流 | 每應用、每來源 IP（Traefik middleware） | WAF 速率規則＋portal-api 每租戶與每 IP 限流 | WAF 較嚴格的速率規則 |
| 回應標頭 | 移除平台的 `Server` 版本資訊；不改租戶自己的標頭 | HSTS、CSP、`X-Content-Type-Options`、`frame-ancestors 'none'`；Cookie `__Host-`、`Secure`、`SameSite=Lax` | 同 console |
| 請求大小與逾時 | 依應用的 `timeouts`；本文大小上限依方案 | API 本文上限、讀寫逾時 | 同 console |
| 健康與狀態端點 | 不對外（Traefik dashboard、ping 只在叢集內） | `/healthz` 只在叢集內 | — |

### 17. docker-compose 欄位對應
狀態：**已對應**＝行為相同；**已調整**＝可部署但行為與本機 compose 不同，報告會說明；**提醒**＝忽略此欄位；**阻擋**＝不能部署。

| Compose 欄位 | 平台對應 | 狀態 |
|---|---|---|
| `services.<名稱>` | 一個應用；在堆疊 namespace 內建立同名的 headless Service，其他服務用原本的名稱連線 | 已對應 |
| `name`（專案名稱） | 堆疊名稱預設值 | 已對應 |
| `image` | 解析 digest、必要時匯入 ECR（與單一應用相同） | 已對應 |
| `build` | — | **阻擋**（請先推映像；Phase 2 支援從 Git 建置） |
| `command`、`entrypoint`、`working_dir`、`user`、`stdin_open`、`tty`、`stop_signal`、`stop_grace_period` | values 同名欄位 | 已對應 |
| `environment`、`env_file`、`.env` 插值 | 環境變數；缺少的變數由精靈要求填寫；標為機密的值存 Secrets Manager | 已對應 |
| `ports` | 容器埠 → `expose: http`（預設）或 `tcp`／`udp`，可在報告或 `x-hwyuan` 改；**主機埠不使用** | 已調整 |
| `expose` | 只在堆疊內可連的埠 | 已對應 |
| `healthcheck` | readinessProbe（與單一應用相同） | 已對應 |
| `depends_on`（`service_started`、`service_healthy`、`service_completed_successfully`、`required`） | Argo CD sync wave 決定部署順序；另加 initContainer 等待依賴服務有 Ready 的端點（Pod 重啟時也有效）；`service_completed_successfully` 的依賴轉成 Job | 已對應；`restart: true` 為提醒 |
| `deploy.replicas`、`scale` | 副本數 | 已對應 |
| `deploy.resources`、`cpus`、`mem_limit`、`mem_reservation` | limits／requests，受方案上限；未設定時套用方案預設 | 已調整 |
| `gpus`、`deploy.resources.reservations.devices`（GPU） | 改派專屬 GPU 節點 | 已調整 |
| `deploy.placement`、`deploy.mode: global`、`deploy.update_config` | — | 提醒 |
| `restart` | 長時間執行的服務一律自動重啟；`no`／`on-failure` 且被當成 `service_completed_successfully` 依賴時轉成 Job | 已調整 |
| 具名卷（top-level `volumes`） | 每個堆疊各自的 PVC，大小預設依方案；多個服務共用同一個具名卷時以 podAffinity 排在同一節點 `[待實測]` | 已調整 |
| 相對路徑掛載（例如 `./nginx.conf:/etc/nginx/nginx.conf:ro`） | 專案壓縮檔中的檔案轉成 ConfigMap，經 volume-seed initContainer 放到目標路徑（Kata 不支援 subPath）；單檔 ≤ 1 MiB `[待實測]` | 已調整 |
| 絕對宿主路徑 | 轉成持久卷並提醒；`/var/run/docker.sock` 轉成 Pod 內私有 dind | 已調整 |
| `tmpfs`、`shm_size`、`read_only`、`init`、`cap_add`、`cap_drop`、`sysctls`、`ulimits`、`extra_hosts`、`hostname`、`privileged`、`devices` | 〈介面定義 4〉的 `docker run` 對應 | 已對應或改派 |
| `network_mode: host`、`pid: host`、`ipc: host` | 改派專屬節點 | 已調整 |
| `network_mode: service:<名稱>` | 併入該服務的同一個 Pod（sidecar，共用網路） `[待實測]` | 已對應 |
| `networks`（自訂網路、`aliases`） | NetworkPolicy 只允許同網路的服務互連；`aliases` 建立額外的 headless Service | 已對應 |
| `networks` 的 `external: true` | — | **阻擋**（堆疊之間互通改用堆疊設定） |
| `links`、`container_name` | 額外的 headless Service 名稱 | 已對應 |
| `volumes_from` | — | **阻擋**（請改用具名卷） |
| `secrets`、`configs`（`file:` 來源） | Secret／ConfigMap，掛在 compose 的預設路徑（secrets 為 `/run/secrets/<名稱>`） | 已對應 |
| `secrets`、`configs` 的 `external: true` | — | **阻擋** |
| `jobs`（Compose 實驗性功能） | `triggers.manual` → Job（入口網站「執行」）；`triggers.schedule.cron` → CronJob | 已對應 |
| `pre_start` | initContainers（依宣告順序）；`per_replica: false` 改為部署前執行一次的 Job（Argo CD PreSync） `[待實測]` | 已對應 |
| `post_start`、`pre_stop` | 容器 lifecycle hook `[待實測]` | 已對應 |
| `profiles` | 只部署預設 profile 與租戶勾選的 profile | 已對應 |
| `platform` | 參與架構派送 | 已對應 |
| `include`、`extends`（壓縮檔內的本機檔案） | 由正規化處理 | 已對應 |
| `include`、`extends`（`oci://`、git 等遠端來源） | — | **阻擋** |
| `pull_policy`、`labels`、`logging`、`develop`、`attach`、`provider`、`security_opt`、`userns_mode`、`cgroup_parent`、`runtime`、`isolation`、`storage_opt`、`oom_score_adj`、`mac_address`、`blkio_config`、`cpu_shares` 等 | — | 提醒 |
| `x-hwyuan`（平台擴充欄位） | 對外方式、方案、自動擴縮、自動搬移、子網域名稱 | 已對應（Compose 會忽略 `x-` 開頭的欄位，同一份檔案在本機照樣能用） |

### 18. 堆疊的結構
| 項目 | 規則 |
|---|---|
| namespace | `t-<用戶>--<堆疊>`，帶 `platform.hwyuan.uk/tenant=<用戶>` 標籤，所以所有准入政策、網路政策、配額照常適用 |
| 堆疊之間 | 預設不互通（與 compose 專案預設隔離一致）；租戶可開啟「同租戶的堆疊互通」 |
| 配額 | 每個 namespace 有 ResourceQuota；租戶的總量由 portal-api 檢查 |
| Argo CD | 每個堆疊一個 Application，chart 為 `stack`（逐服務引用 generic-app 的範本）；sync wave 依 `depends_on` 拓撲順序 |
| 應用 | 每個服務在 DB 中仍是一個應用：有自己的狀態、子網域、擴縮、費用；「我的應用」以堆疊分組顯示 |
| 上限 | 每個堆疊最多 10 個服務 `[待確認]` |

`x-hwyuan` 範例：
```yaml
services:
  wordpress:
    image: wordpress:6
    ports: ["8080:80"]
    x-hwyuan:
      expose: { 80: http }          # 80 埠以 HTTP 子網域對外
      plan: shared-m
      autoscaling: { min: 2, max: 4, cpu: 70 }
      rebalance: true
  db:
    image: mariadb:11
    volumes: ["db-data:/var/lib/mysql"]
    x-hwyuan:
      volumeSize: { db-data: 10Gi }
volumes:
  db-data: {}
```

### 19. 介紹網站（`cloud.hwyuan.uk`）
| 項目 | 設定 |
|---|---|
| S3 | 一般 bucket（**不開啟**靜態網站託管），封鎖所有公開存取、預設加密；bucket policy 只允許指定 CloudFront distribution 經 OAC 讀取（`AWS:SourceArn` 條件） |
| CloudFront | 原點用 S3 REST 端點＋OAC；預設根物件 `index.html`；HTTP 一律轉 HTTPS；最低 TLS 1.2；403／404 改回傳 `/404.html`（狀態碼 404）；啟用壓縮（HTML、CSS 與 SVG 都在 CloudFront 會壓縮的類型內） |
| 憑證與網域 | ACM 憑證建在 us-east-1，驗證 CNAME 加在 Cloudflare；Cloudflare 的 `cloud` CNAME 指向 CloudFront 網域（僅 DNS） |
| 回應標頭政策 | `Content-Security-Policy: default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`；HSTS；`X-Content-Type-Options: nosniff`；`Referrer-Policy: strict-origin-when-cross-origin` |
| 快取 | HTML 短快取（例如 5 分鐘）；CSS、字型、圖示與架構圖 SVG 長快取；部署時對 `/*` 建立失效請求 |
| 部署 | repo `hwyuan-site`；GitHub Actions 以 OIDC 取得 `gha-site-deploy` 角色（只能寫這個 bucket、只能對這個 distribution 建立失效）→ `aws s3 sync --delete` → `cloudfront create-invalidation` |
| 內容 | 繁體中文、明亮簡潔；純 HTML＋CSS，**不用 JavaScript、不載入外部資源**（網址與程式碼用的等寬字型自己託管，約 20 KB），所以 CSP 可以設到最嚴；按鈕連到 `console.hwyuan.uk`；檔案見 `hwyuan-site/` |
| 架構圖頁 | `/architecture.html` 公開本文件與其他規劃文件的 15 張 Mermaid 圖，分五組並附說明。圖用 `tools/render_diagrams.py` 預先轉成 SVG：樣式寫成 SVG 屬性，不含 `<style>`、`style` 屬性與 foreignObject，所以不必為了圖放寬 CSP；寬圖在頁面上最少顯示原尺寸的 70%，其餘左右捲動。原始碼在 `hwyuan-site/diagrams/*.mmd`，改圖時與本文件一起改 |

---

## 設計決策記錄（ADR lite）

| # | 決策 | 選擇 | 原因 | 捨棄的替代方案 |
|---|---|---|---|---|
| 1 | Kubernetes 發行版 | **RKE2 on EC2** | 官方驗證 Windows Server 2022／2025 worker；embedded etcd、etcd S3 快照、自動升級控制器 | k3s（不支援 Windows）；kubeadm；EKS |
| 2 | 控制平面 | **1 台控制節點**（RKE2 server＋平台元件），ASG 大小 1、只用可用區 a；etcd 放獨立 EBS＋每小時 S3 快照；內部 NLB 9345／6443 從第一天建好 | 依你的指定：一台控制、三台工作；EC2 最少；控制節點停機時租戶服務照常；日後加 2 台即成高可用 | 3 台 server＋3 台系統節點（共 9 台）；3 台全合一（租戶容器與控制平面同機） |
| 3 | CNI | **Calico，`vxlanMode: Always`** | Windows 相容；執行 NetworkPolicy；Windows 不支援 CrossSubnet | Canal、Cilium（不支援 Windows）；Flannel（不執行 NetworkPolicy） |
| 4 | 共享池隔離 | Kata microVM | 不受信任租戶不能共用宿主核心 | runc＋政策；gVisor |
| 5 | Kata 宿主 | 巢狀虛擬化 Intel 機型 | 非 bare metal 即可跑 VM | bare metal `[待實測後決定]` |
| 6 | Kata 無法支援的需求 | 租戶專屬 EC2 | host 層級存取、GPU、arm64、Windows 都需要真宿主 | 拒絕部署 |
| 7 | 節點身分 | **受限前綴標籤（pool、tenant）＋node-attestor** | 一般標籤可由新節點自稱；attestor 以 EC2 API 驗證 | 一般標籤＋user-data |
| 8 | 加入憑證 | **server／agent token 分離；專屬節點用 15 分鐘 bootstrap token 經 SSM 交付、用後刪除** | server token 等同叢集管理員；agent token 預設與 server token 相同 | 共用單一 token；token 寫在 user-data |
| 9 | 專屬節點供應 | 自建 node-broker，IAM permissions boundary | 生命週期跟訂閱綁定；防提權 | 每租戶一個 ASG |
| 10 | 節點擴縮 | Cluster Autoscaler＋startup taint | 非 EKS 可用；startup taint 讓 attestor 有時間驗證 | Karpenter（只記載 EKS） |
| 11 | 每 AZ 一個 ASG | 是 | EBS 綁 AZ | 單一跨 AZ ASG |
| 12 | Ingress | Traefik（Argo CD 管理），RKE2 `ingress-controller: none` | 版本獨立；RKE2 v1.37 已移除 ingress-nginx | RKE2 內建 Traefik |
| 13 | HTTP 入口與憑證 | **NLB TLS listener＋ACM 萬用憑證＋proxy protocol v2** | 全在 AWS、自動續約；保留客戶端 IP | cert-manager＋Let's Encrypt |
| 14 | console 入口 | **獨立 ALB＋WAF；`apps.hwyuan.uk` 申請 PSL** | 與租戶流量隔離；防 cookie tossing | 共用 Traefik |
| 15 | 子網域 | 萬用 DNS＋萬用憑證；`apps`／`tcp`／`node` 分 zone | 部署即可用；縮小 DNS 寫入範圍 | 每應用一張憑證 |
| 16 | TCP/UDP 對外 | 共享與專屬都經 NLB 池＋tcp-gateway 直接註冊實例目標；EIP 只限核准例外 | ASG 最多掛 50 個 target group 且不可調；Traefik entrypoint 是靜態設定 | target group 掛 ASG；每應用一台 NLB |
| 17 | 平台部署 | GitHub GitOps＋Argo CD | 可審查、可回滾 | 手動 helm |
| 18 | 租戶部署 | DB → Argo CD Application，**chart 以 OCI 放 ECR** | 租戶部署不依賴 GitHub | chart 放 GitHub |
| 19 | 映像來源 | **PTC＋image-importer＋digest 參照** | 涵蓋任何 registry；避開 tag 24 小時刷新延遲；可重現 | 只用 PTC |
| 20 | 映像 VOLUME | **預設 emptyDir；持久化需明示，並以 volume-seed 複製原內容** | Docker 匿名 volume 隨容器刪除；空 EBS 會蓋掉映像內的預設檔案 | 一律 EBS PVC |
| 21 | 健康檢查 | 沿用映像 HEALTHCHECK 作 readiness；預設不設 liveness | 第一個埠不一定是服務埠；錯誤的 liveness 會造成重啟循環 | 第一個埠的 TCP 檢查 |
| 22 | 准入 | **Kyverno＋VAP** | VAP 在 API server 內執行，webhook 故障時關鍵規則仍有效 | 只用 Kyverno |
| 23 | 平台元件 AWS 權限 | **自架 IRSA（Phase 1）**；所有節點 IMDS hop limit 1 | 每個元件最小權限；Pod 拿不到節點角色 | 節點 instance profile（hop 2） |
| 24 | 雲端整合 | `cloud-provider-name: external`＋CCM bootstrap HelmChart | RKE2 v1.36.6／v1.37.2 起的官方做法 | `disable-cloud-controller`＋手動 kubelet 參數 |
| 25 | 節點映像 | **EC2 Image Builder 烘焙 AMI**；airgap 映像＋ECR | 開機不依賴外部下載；擴容更快 | 開機時安裝 |
| 26 | 映像上游帳號 | 付費 Docker 訂閱，PAT 只給 Repo Public Read-only；GHCR 無私有 package 的機器人帳號 | 避免限流；避免經快取讀到平台私有映像 | 個人帳號 |
| 27 | 登入 | Cognito（Email／密碼；Google `[待確認]`） | 全在 AWS；Cognito 原生社群登入不含 GitHub | 自建 |
| 28 | 告警 | SNS | 全在 AWS | Telegram |
| 29 | 計量 | 5 分鐘預估＋每小時 OpenCost 對帳 | 欠費能及時反應；網路成本可分攤 | 只每小時結算 |
| 30 | 濫用防護 | **Phase 1 上線前就位**：GuardDuty、Flow Logs、DNS Firewall、信任分級 | 對外租借第一天就會遇到 | Phase 2 再做 |
| 31 | Windows 映像 | **只支援 Windows Server 2022，租戶專屬節點，Phase 2** | Kubernetes 只有 process 隔離、映像須與節點同 build；2025 技術可行但先控制範圍與成本 | 多版本節點池；共享 Windows 節點 |
| 32 | IaC | Terraform S3 原生鎖 | DynamoDB 鎖已棄用 | CDK |
| 33 | RKE2 升級 | system-upgrade-controller＋版本鎖在 Git＋CI 檢查逐 minor 升級 | 升級控制器不擋跳版、升級映像不擋降版 | 手動升級 |
| 34 | 共享池首批節點 | **3 台真實 EC2，每 AZ 一個 ASG（1／1／3）** | AZ 容錯；EBS 綁 AZ；CA 以 `balance-similar-node-groups` 平均擴容 | 單一跨 AZ ASG |
| 35 | 容器重新平衡 | **descheduler LowNodeUtilization，依實際用量**；只搬允許搬移且無 PVC 的副本 | 排程只發生一次，之後的熱點需要搬移；遵守 PDB | 不重新平衡；HighNodeUtilization（只依 requests、需改排程計分） |
| 36 | 手動調整資源 | 經 portal-api 改 values → Argo CD 滾動更新 | 與 GitOps 期望狀態一致 | 直接對 Pod 做 in-place resize（Phase 2 評估） |
| 37 | 介面即時更新 | 狀態事件用 SSE，日誌與終端用 WebSocket | SSE 單向、簡單，經 ALB 只需心跳 | 全部 WebSocket；前端輪詢 |
| 38 | Traefik 位置 | **工作節點（DaemonSet）** | 控制節點停機時租戶網站仍可連線；跟著工作節點分散在三個 AZ | 放在控制節點（單點故障，所有租戶網站一起停） |
| 39 | 平台元件放置依據 | 受限標籤 `pool=control`＋attestor 以 static pod 執行＋VAP 禁止 kubelet 自設角色標籤 | 偽造節點無法吸走持有高權限的平台元件 | 依 `node-role.kubernetes.io/control-plane` 選擇 |
| 40 | 對外暴露 | **只有三個公開負載平衡器，全部再經 Traefik 反向代理；營運後台 HTTPS 登入（ALB 先驗證 Cognito＋MFA）；Kubernetes API 只經 SSM** | API 不外露；沒有公開 IP 就沒有直接攻擊面；後台用瀏覽器就能登入，未登入的請求到不了後端 | 後台也只經 SSM 通道（使用不便）；AWS Client VPN（另計費） |
| 41 | compose 部署方式 | **官方 CLI 正規化＋自建轉換器 → generic-app values**，不產生租戶可控的 Kubernetes YAML | 官方工具處理插值與合併最準確；轉換後走同一套派送、配額、政策 | Kompose 直接產生 Kubernetes YAML；只支援單一應用 |
| 42 | 堆疊隔離 | **每個堆疊一個 namespace＋一個 Argo CD Application** | 服務名稱不會跟其他堆疊衝突；compose 專案預設互相隔離；sync wave 只在同一個 Application 內有效 | 全部放租戶的單一 namespace（服務名稱衝突） |
| 43 | DNS 托管 | **Cloudflare 保留 `hwyuan.uk`，委派三個子網域給 Route 53** | 不影響既有紀錄與 Email Routing；租戶子網域全自動 | 整個網域搬到 Route 53 |
| 44 | 介紹網站 | **私有 S3＋CloudFront（OAC），與叢集完全分開** | 控制節點或叢集停機時介紹頁照常；bucket 不公開；可用 CloudFront 加安全標頭 | 公開 S3 網站端點（沒有 HTTPS）；放在叢集裡 |

---

## 參考資料（本次查證）
- RKE2 HA（固定註冊位址、9345）：https://docs.rke2.io/install/ha
- RKE2 需求（Windows Server 2022／2025 LTSC 驗證）：https://docs.rke2.io/install/requirements
- RKE2 server 設定（`agent-token`、`agent-token-file`、`cloud-provider-name`、`system-default-registry`）：https://docs.rke2.io/reference/server_config
- RKE2 Linux agent 設定（`image-credential-provider-*` 預設路徑）：https://docs.rke2.io/reference/linux_agent_config
- RKE2 token（server／agent token、`rke2 token create` 預設 24h）：https://documentation.suse.com/cloudnative/rke2/latest/en/security/token.html
- RKE2 網路選項（只有 Calico／Flannel 支援 Windows）：https://docs.rke2.io/networking/basic_network_options
- RKE2 網路服務（`ingress-controller: none`、外部 CCM、`bootstrap: true`）：https://docs.rke2.io/networking/networking_services
- RKE2 etcd 快照與 S3：https://docs.rke2.io/datastore/backup_restore
- RKE2 自動升級：https://docs.rke2.io/upgrade/automated_upgrade
- RKE2 Windows 安裝：https://documentation.suse.com/cloudnative/rke2/latest/en/install/windows_airgap.html
- RKE2 Kata Containers：https://documentation.suse.com/cloudnative/rke2/latest/en/add-ons/kata.html
- Kubernetes Windows 容器：https://kubernetes.io/docs/concepts/windows/intro
- Windows 容器排程與 `node.kubernetes.io/windows-build`：https://docs.aws.amazon.com/eks/latest/best-practices/windows-scheduling.html
- Dockershim 移除 FAQ：https://kubernetes.io/dockershim
- AWS cloud provider 前置條件：https://cloud-provider-aws.sigs.k8s.io/prerequisites
- ECR credential provider（`defaultCacheDuration: "0"` 範例）：https://cloud-provider-aws.sigs.k8s.io/credential_provider
- Cluster Autoscaler on AWS（node-template tag）：https://github.com/kubernetes/autoscaler/blob/master/cluster-autoscaler/cloudprovider/aws/README.md
- descheduler（LowNodeUtilization、`metricsUtilization`、PDB）：https://github.com/kubernetes-sigs/descheduler
- Compose services（`pre_start`、service 專屬欄位）：https://docs.docker.com/reference/compose-file/services/
- Compose workload（`depends_on` 條件）：https://docs.docker.com/reference/compose-file/workload-spec/
- Compose jobs（實驗性，`triggers`）：https://docs.docker.com/reference/compose-file/jobs/
- Compose include（可引用遠端來源）：https://docs.docker.com/compose/multiple-compose-files/include
- Compose 信任模型：https://docs.docker.com/compose/trust-model/
- `docker compose config`：https://docs.docker.com/engine/reference/commandline/compose_config/
- CloudFront 使用 ACM 憑證須在 us-east-1：https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cnames-and-https-requirements.html
- CloudFront 以 OAC 限制 S3 存取：https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-s3.html
- S3 網站端點不支援 HTTPS：https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/using-https-cloudfront-to-s3-origin.html
- CloudFront 會壓縮的檔案類型（含 image/svg+xml）與大小範圍：https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/ServingCompressedFiles.html
- Cloudflare 委派子網域（免費方案可用）：https://developers.cloudflare.com/dns/manage-dns-records/how-to/subdomains-outside-cloudflare/
- Cloudflare Email Routing（需 Cloudflare 為權威 DNS）：https://developers.cloudflare.com/email-routing/llms-full.txt
- In-Place Pod Resize GA（Kubernetes 1.35）：https://kubernetes.io/blog/2025/12/19/kubernetes-v1-35-in-place-pod-resize-ga
- Cluster Autoscaler FAQ（縮減條件）：https://github.com/kubernetes/autoscaler/blob/master/cluster-autoscaler/FAQ.md
- Cluster Autoscaler startup taint 前綴：https://pkg.go.dev/k8s.io/autoscaler/cluster-autoscaler/utils/taints
- EC2 Auto Scaling 配額（每 ASG 50 個 target group，不可調整）：https://docs.aws.amazon.com/autoscaling/ec2/userguide/ec2-auto-scaling-quotas.html
- NLB 配額：https://docs.aws.amazon.com/elasticloadbalancing/latest/network/load-balancer-limits.html
- NLB TLS listener 與 ALPN：https://docs.aws.amazon.com/elasticloadbalancing/latest/network/load-balancer-listeners.html
- ECR pull-through cache：https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html
- ECR pull-through cache IAM：https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache-iam.html
- Argo CD 讀 ECR OCI chart（ESO `ECRAuthorizationToken`）：https://developer.harness.io/docs/continuous-delivery/gitops/helm-oci-repository-aws-ecr
- 自架 IRSA（pod-identity-webhook）：https://github.com/aws/amazon-eks-pod-identity-webhook
- GuardDuty Runtime Monitoring：https://docs.aws.amazon.com/guardduty/latest/ug/runtime-monitoring.html
- ValidatingAdmissionPolicy：https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/
- Calico WireGuard：https://docs.tigera.io/calico/latest/network-policy/encrypt-cluster-pod-traffic
- Route 53 Resolver DNS Firewall：https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-dns-firewall.html
- Public Suffix List：https://github.com/publicsuffix/list
- Kata 限制：https://github.com/kata-containers/kata-containers/blob/main/docs/Limitations.md
- Kata 與 containerd（`privileged_without_host_devices`）：https://kata-containers.github.io/kata-containers/how-to/containerd-kata
- NodeRestriction 與 `node-restriction.kubernetes.io/`（KEP-279）：https://www.kubernetes.dev/resources/keps/279/
- EC2 巢狀虛擬化：https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/amazon-ec2-nested-virtualization.html
- EC2 巢狀虛擬化擴大機型（2026-06）：https://aws.amazon.com/about-aws/whats-new/2026/06/nested-virtualization-intel-us-gov-cloud/
- Ingress NGINX 退役：https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/
- Argo CD 版本：https://endoflife.date/argo-cd
- Docker Hub 拉取限制：https://docs.docker.com/docker-hub/usage/pulls/
- Docker Hub API：https://docs.docker.com/reference/api/hub/latest/
- GitHub OIDC 與 AWS：https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws
- Terraform S3 backend：https://developer.hashicorp.com/terraform/language/v1.17.x/backend/s3
- Sealos：https://github.com/labring/sealos
- Rainbond 授權：https://gitee.com/rainbond/Rainbond/blob/main/LICENSE
- KubeSphere 停止開源版下載：https://www.theregister.com/2025/08/01/kubesphere_open_source_edition/
- Kubero：https://github.com/kubero-dev/kubero
- OpenCost：https://github.com/opencost/opencost
- Velero AWS plugin：https://github.com/vmware-tanzu/velero-plugin-for-aws
