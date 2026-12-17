# 術語對照表（glossary）

> 範圍：hwyuan.uk 容器租借平台計劃內出現的術語，繁體中文解釋。
> 來源：`hwyuan-cloud-plan v0.11`（`docs/architecture.md`、`docs/project-brief.md`）與本工作區各 STATUS／lab 記錄。
> 更新：2026-12-16。每條一句話；縮寫第一次出現附全稱。

## AWS 基礎設施

| 術語 | 全稱 | 解釋 |
|---|---|---|
| VPC | Virtual Private Cloud | AWS 的邏輯隔離網路，平台建在跨 3 個可用區（AZ）的單一 VPC 內，分公有、私有與專屬節點子網路。 |
| AZ | Availability Zone | 可用區，獨立機房層級的故障域；共享節點池每個 AZ 各設一個 ASG。 |
| ASG | Auto Scaling Group | EC2 自動擴充群組，依 Cluster Autoscaler 指示增減工作節點數量。 |
| NLB | Network Load Balancer | 第四層（TCP）負載平衡器，用於租戶 HTTP（TLS 443 終止）、TCP/UDP 埠池與內部 6443／9345 埠。 |
| ALB | Application Load Balancer | 第七層（HTTP）負載平衡器，依主機名稱分流 console 與 admin，並可整合 Cognito 驗證與 WAF。 |
| ACM | Amazon Certificate Manager | AWS 憑證管理服務，簽發並自動續約 `*.apps.hwyuan.uk` 萬用憑證與 CloudFront 憑證（後者必須建在 us-east-1）。 |
| WAF | Web Application Firewall | AWS 網頁應用防火牆，掛在 ALB 上做起始速率限制與管理規則。 |
| Cilium | — | 基於 eBPF 的 CNI 與網路／安全方案，本計畫**未採用**，CNI 選定 Calico。 |
| Calico | — | 本計畫採用的 CNI，提供 Pod 網路（VXLAN Always 模式）與 NetworkPolicy／GlobalNetworkPolicy。 |
| ECR | Elastic Container Registry | AWS 容器映像倉庫，存放平台映像、generic-app chart（OCI 格式）、PTC 快取與租戶映像 repo。 |
| S3 | Simple Storage Service | AWS 物件儲存服務，用於 etcd 每小時快照、Loki 日誌、Terraform state、VPC Flow Logs 與介紹網站檔案。 |
| RDS | Relational Database Service | AWS 受管關聯式資料庫，平台用 PostgreSQL（Multi-AZ）存租戶、應用、帳務與稽核紀錄。 |
| Cognito | Amazon Cognito | AWS 用戶身分服務，設「租戶」與「營運者」兩個帳號池，營運者池不開放註冊且強制 MFA。 |
| STS | Security Token Service | AWS 臨時憑證服務，透過 AssumeRole 等動作發出短效 AWS credentials，是 IRSA 與 OIDC fed 機制的核心。 |
| IAM | Identity and Access Management | AWS 身分與存取管理，定義角色、政策與 permissions boundary（限制角色最大權限的上限）。 |
| IRSA | IAM Roles for Service Accounts | 把 Kubernetes ServiceAccount 綁定到 IAM 角色的機制，讓 Pod 取得短效 AWS 權限；本計畫用自架 pod-identity-webhook 提供。 |
| EC2 | Elastic Compute Cloud | AWS 虛擬機服務，工作節點、租戶專屬節點與控制節點皆為 EC2 實例。 |
| EBS | Elastic Block Store | AWS 區塊儲存卷，控制節點的 etcd 與 RKE2 資料放獨立資料卷以利快速復原。 |
| Graviton | — | AWS 自研 ARM 晶片執行個體家族（arm64 專屬節點用）。 |
| EC2 Image Builder | — | AWS 服務，預烘焙 Linux／Windows AMI（內含 RKE2、airgap 映像、Kata、GuardDuty agent）。 |
| NAT | Network Address Translation | NAT _gateway，放在公有子網路，讓私有子網路的節點能連外。 |
| CloudFront | — | AWS CDN，介紹網站 `cloud.hwyuan.uk` 的唯一入口，搭配 OAC 讓私有 S3 bucket 只允許 CloudFront 讀取。 |
| OAC | Origin Access Control | CloudFront 存取私有 S3 origin 的機制，bucket 本身封鎖公開存取。 |
| Route 53 | — | AWS DNS 服務，只管委派出去的 `apps`、`tcp`、`node` 子網域，並提供 Resolver DNS Firewall；`hwyuan.uk` 主域留在 Cloudflare。 |

## 安全與威脅偵測

| 術語 | 全稱 | 解釋 |
|---|---|---|
| GuardDuty | — | AWS 威脅偵測服務，含帳號層級偵測與 EC2 Runtime Monitoring（經 SSM 部署 agent），事件送 abuse-worker 處理。 |
| EventBridge | — | AWS 事件匯流排，把 GuardDuty 等平台事件路由給訂閱者（如 abuse-worker）。 |
| SNS | Simple Notification Service | AWS 訊息發布訂閱服務，告警與濫用通知經它發 Email／簡訊。 |
| SSM | Systems Manager | AWS 受管執行個體服務，Session Manager 是 kubectl 與緊急維護的唯一通道（Kubernetes API 6443 不對外）。 |
| VPC Flow Logs | — | VPC 層級的網路流量紀錄，存到 S3 供濫用偵測與稽核。 |
| PSL | Public Suffix List | 公開字尾清單，把 `apps.hwyuan.uk` 提交到私有區段，防止租戶子網域間的 cookie／憑證越權。 |
| trust tier | 帳號信任分級 | 依帳號狀態（如是否已付款）分級，未付款帳號封鎖郵件埠與 UDP 放大埠、只能用最小方案。 |

## Kubernetes 核心與排程

| 術語 | 全稱 | 解釋 |
|---|---|---|
| RKE2 | Rancher Kubernetes Engine 2 | Rancher 的 Kubernetes 發行版（內嵌 etcd 與 Calico），平台四節點叢集以此建置。 |
| etcd | — | Kubernetes 的分散式鍵值儲存，是叢集狀態的唯一真相來源；放獨立 EBS 並每小時快照到 S3。 |
| Kubelet | — | 每個節點上的 agent，負責啟動並監看 Pod、回報節點狀態；只能設定一般標籤，不能碰受限前綴標籤。 |
| taint | 節點汙點 | 加在節點上的標記，讓不容忍該汙點的 Pod 無法排程；如控制節點池 `pool=control:NoSchedule` 與新節點 startup taint。 |
| startup taint | — | 新工作節點加入時先掛上的汙點，node-attestor 驗證 EC2 來源後才移除，節點隨即開始接新 Pod。 |
| RuntimeClass | — | Kubernetes 物件，讓 Pod 指定用哪種容器執行環境（如共享池的 Kata）；由 Kyverno 在部署時自動注入。 |
| NodePort | — | Kubernetes Service 類型之一，在每個節點開固定埠（30000–32767）對外；NLB 以 NodePort 指向工作節點上的 Traefik。 |
| NetworkPolicy | — | Kubernetes 網路隔離政策，限制 Pod 間的流量；本計畫由 Calico 執行，並修正過會誤擋 DNS 的寫法。 |
| PDB | Pod Disruption Budget | 中斷預算，限制自發性中斷（如 descheduler 驅逐）時可同時不可用的副本數，保護服務可用性。 |
| HPA | Horizontal Pod Autoscaler | 水平_pod 自動擴縮器，依 CPU／記憶體用量增減副本數，受方案配額限制。 |
| CA | Cluster Autoscaler | 集群自動擴縮器，依 Pending Pod 與低使用率調整共享池三個 ASG 的 EC2 數量。 |
| descheduler | — | 依 metrics-server 回報的實際用量，把過載節點上「允許自動搬移」且無持久卷的副本驅逐到較空節點，遵守 PDB。 |
| metrics-server | — | 提供節點與 Pod 即時 CPU／記憶體用量的元件（RKE2 內建），供 HPA、descheduler 與入口網站使用。 |
| static pod | 靜態 pod | 由 kubelet 直接讀本機 manifest 檔啟動的 pod，不經 API server 排程；node-attestor 以此形式跑在控制節點。 |
| DaemonSet | — | 一種工作負載類型，保證每個（符合條件的）節點各跑一個 pod；Kata 與 Traefik 以此部署。 |
| namespace | — | Kubernetes 的資源隔離單位，每個租戶一個預設 namespace、每個 compose 堆疊各一個，都帶同一租戶標籤。 |
| CCM | aws-cloud-controller-manager | AWS provider 控制器，負責 providerID、AZ 標籤、移除 uninitialized taint 與清理已終止實例的 Node。 |
| EBS CSI | aws-ebs-csi-driver | AWS EBS 儲存驅動，提供 gp3 持久卷（WaitForFirstConsumer 模式）。 |
| Velero | — | 叢集備份工具（Phase 2），把 Kubernetes 資源存到 S3、PV 存成 EBS snapshot。 |

## 隔離與多租戶執行層

| 術語 | 全稱 | 解釋 |
|---|---|---|
| Kata | Kata Containers | 以輕量虛擬機（microVM）跑容器的執行環境，是共享節點池的隔離邊界，privileged 只在 VM 內生效。 |
| microVM | — | 極簡化的虛擬機，Kata 讓每個 Pod 得到獨立核心與隔離層，是「只信任 VM 或 EC2 實例」設計的核心。 |
| Kyverno | — | Kubernetes 政策引擎，做 mutate／generate／validate，在部署時自動替共享池 Pod 加上 Kata 執行環境。 |
| VAP | ValidatingAdmissionPolicy | Kubernetes 原生的準入驗證機制（CEL 表達式），不依賴 webhook，作為 Kyverno 的第二道防線。 |
| admission webhook | 準入webhook | API server 在物件寫入前呼叫的外掛驗證／修改器，Kyverno 以此實作政策。 |
| privileged | 特權容器 | 幾乎等於直接用宿主核心的容器，共享池只允許在 Kata VM 內生效，host 層級存取則改派專屬節點。 |
| hostNetwork | — | Pod 直接使用節點網路命名空間的模式，只有租戶專屬 EC2 節點才允許。 |
| dind | Docker-in-Docker | 在容器內跑 Docker daemon 的模式，本計畫只綁 unix socket、不開 TCP 埠，以降低打穿宿主的風險。 |
| 受限節點標籤 | node-restriction.kubernetes.io/* | 決定排程的節點標籤前綴，只有 node-attestor 能設定， kubelet 與租戶都無權修改。 |
| node-attestor | — | 自建元件（static pod 跑在控制節點），以 EC2 API 驗證新節點真的屬於該租戶訂閱後，才設定受限標籤並移除 startup taint。 |
| node-broker | — | 自建元件，依訂閱建立／回收租戶專屬 EC2、IAM 角色（含 permissions boundary）、安全群組與 bootstrap token。 |

## 映像、交付與 GitOps

| 術語 | 全稱 | 解釋 |
|---|---|---|
| digest | 映像摘要 | 映像內容的 sha256 雜湊（`sha256:...`），平台部署一律以 digest 而非 tag 參照，保證immutable。 |
| PTC | Pull-Through Cache | ECR 的映像穿透快取功能，PTC 支援的公開上游映像按需快取進 ECR，節點只從平台快取拉取。 |
| crane | — | Go 寫的容器 registry CLI 工具，可複製映像、讀 manifest 與取得 digest，image-importer 用它把映像匯入 ECR。 |
| skopeo | — | 與 crane 同類的工具，可作為 image-importer 的替代方案。 |
| image-importer | — | 自建元件，把 PTC 不支援的公開映像與租戶私有映像以 Kata Job 複製進 ECR（只能連網際網路與 ECR）。 |
| image-inspector | — | 自建元件，解析 tag→digest 並讀取映像的 OS、架構、ExposedPorts、Volumes 等設定，自動預填部署表單。 |
| Argo CD | — | GitOps Continuous Delivery 工具，從 GitHub 同步平台元件，並把 DB 中的租戶狀態轉成 Application 部署租戶應用。 |
| GitOps | — | 以 Git 為唯一真相來源、由工具自動同步集群狀態的運維模式；出問題 git revert 即可回滾。 |
| Helm | — | Kubernetes 套件管理器，generic-app chart 是所有租戶部署的唯一模板（放 ECR、OCI 格式）。 |
| generic-app chart | — | 平台自建的通用 Helm chart，租戶與堆疊的所有 Kubernetes 物件都由它產生，租戶拿不到 Kubernetes API。 |
| OCI | Open Container Initiative | 開放容器標準，generic-app chart 以 OCI artifact 格式存放在 ECR。 |
| OIDC | OpenID Connect | 身分聯合協議，GitHub Actions 用 OIDC 向 AWS 換取短效憑證（不存長期金鑰），IRSA 也靠 web identity token。 |
| ESO | External Secrets Operator | 把 AWS Secrets Manager 的密鑰同步成 Kubernetes Secret 的元件，含 ECRAuthorizationToken generator。 |
| compose-normalizer | — | 自建元件，用 Compose 官方 CLI 在完全無網的 Kata Job 裡把上傳的 docker-compose.yml 正規化成單一 JSON。 |
| compose-converter | — | portal-api 內的模組，把正規化 JSON 逐服務轉成 generic-app values，產生轉換報告與 depends_on 依賴順序。 |
| 堆疊（stack） | — | 一份上傳的 docker-compose.yml，轉換後成為一個 namespace 加一個 Argo CD Application，每個服務各得子網域。 |
| app-reconciler | — | 自建元件，讓 RDS 中的應用／堆疊狀態與 Argo CD Application 保持一致。 |

## 網路入口與計費

| 術語 | 全稱 | 解釋 |
|---|---|---|
| Traefik | — | 反向代理／ingress controller，DaemonSet 跑在工作節點，分租戶 web 與 console 兩組 entrypoint，是三個公開入口的第二層。 |
| external-dns | — | 自動維護 DNS 紀錄的元件，管 `tcp.hwyuan.uk` 與核準 EIP 例外的 `node.hwyuan.uk` 紀錄。 |
| tcp-gateway | — | 自建元件，為租戶 TCP/UDP 應用分配 NLB 池連接埠，管理 listener、target group 與 NodePort Service。 |
| proxy protocol v2 | — | 負載平衡器把客戶端真實來源位址傳給後端的協定，NLB 目標群組啟用、Traefik 只信任 VPC CIDR。 |
| OpenCost | — | 開源雲成本分攤工具（含網路成本），每小時對帳、依 namespace 計算用量成本，供 billing-worker 扣款。 |
| billing-worker | — | 自建元件，每 5 分鐘依 requests 預估扣款、每小時以 OpenCost 對帳，欠費 5 分鐘內停機。 |
| abuse-worker | — | 自建元件，接收 GuardDuty／EventBridge 事件與檢舉，停用違規應用或租戶並經 SNS 通知。 |
| portal-api | — | 入口網站後端（FastAPI），驗證 Cognito JWT、檢查配額／餘額／信任等級、限流，只提供 ClusterIP Service。 |

## 平台自建元件總覽

| 術語 | 解釋 |
|---|---|
| 商店與控制層 | 平台自建的 FastAPI 服務群（portal-api、catalog-service、image-inspector、image-importer、node-broker、node-attestor、tcp-gateway、billing-worker、abuse-worker 等），負責搜尋、部署、派節點與計費。 |
| 共享節點池 | 3 台以上跨 AZ 的工作節點，一般 Linux 映像的 Pod 全部跑在 Kata microVM 裡，由 Cluster Autoscaler 自動增減。 |
| 租戶專屬節點 | 需要 GPU、host 層級存取、arm64 或 Windows 的映像改派到的獨立 EC2，由 node-broker 依訂閱建立、不參與自動增減。 |
| 三個平台入口 | 網際網路唯一看得到的三個入口：`*.apps.hwyuan.uk`（租戶網站）、`console.hwyuan.uk`（入口網站）、`*.tcp.hwyuan.uk:<埠>`（租戶 TCP/UDP），全部先經 NLB／ALB 再經 Traefik。 |
| admin.hwyuan.uk | 營運後台網址，經 ALB 先以 Cognito 營運者帳號池驗證（強制 MFA）才轉送到控制節點，未登入的請求到不了後端。 |
