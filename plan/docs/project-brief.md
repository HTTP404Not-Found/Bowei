# hwyuan.uk 容器租借平台：Docker Hub 商店 + AWS RKE2（Kubernetes）+ GitOps

> 文件版本：v0.11（2026-12-16）｜狀態：規劃中
> v0.11 變更：介紹網站新增公開的**架構圖頁** `/architecture.html`（15 張架構與流程圖）；風險新增 R25。
>
> v0.10 變更：新增**介紹網站 `cloud.hwyuan.uk`**（S3 私有 bucket＋CloudFront＋ACM，純靜態、無 JavaScript），網頁檔案已一併交付。
>
> v0.9 變更：**營運後台改為 `https://admin.hwyuan.uk` 直接登入**（ALB 先以 Cognito 驗證、強制 MFA），不再需要 SSM 通道；SSM 只留給 kubectl 與緊急維護。
>
> v0.8 變更：**docker-compose.yml 直接部署提前到 MVP**（一份 compose＝一個「堆疊」，每個服務成為一個應用、各自有子網域）；**DNS 保留在 Cloudflare**，只把 `apps`、`tcp`、`node` 三個子網域以 NS 紀錄委派給 Route 53。
>
> v0.7 變更：**API 不外露、一律經反向代理**——網際網路只看得到三個入口（租戶網站、入口網站、租戶 TCP/UDP 埠），營運 API 與內部工具只經 SSM 通道；所有節點沒有公開 IP；專屬節點的 EIP 改為需核准的例外；dind 不開 TCP 埠。
>
> v0.6 變更：**叢集改為 4 台 EC2：1 台控制節點（裝 RKE2 server，同時跑平台元件）管理 3 台工作節點（跑租戶容器與 Traefik）**；取消獨立的系統節點池與 3 台 server 的高可用設計，改以「etcd 資料放獨立 EBS＋每小時快照到 S3」快速復原，並保留日後加 2 台控制節點升級為高可用的路徑。
>
> v0.5 變更：新增〈首批部署：三台真實 EC2 工作節點〉；「動態調整分配」明確定義為四種行為（節點自動增減、容器重新平衡、副本自動擴縮、手動調整資源）；介面規劃另見 **ui-plan.md**（四個畫面的線框圖）。
>
> v0.4 變更：依**獨立審查 agent 的 35 項發現**修正（高 11、中 20、低 4），重點如下：
> - **任意映像**：新增 image-importer（任何公開或私有 registry 都能匯入）、tag 一律解析成 digest、`docker run` 參數逐項對應、映像 VOLUME 改為預設 emptyDir、健康檢查改沿用映像的 HEALTHCHECK、新增 cronjob／interactive 模式、非 amd64／arm64 架構明確處理。
> - **安全**：受限節點標籤＋node-attestor、agent token 與 server token 分離、自架 IRSA 提前到 Phase 1、ValidatingAdmissionPolicy 作為 Kyverno 的第二道防線、修正會擋掉 DNS 的 NetworkPolicy、濫用防護提前到 Phase 1、租戶網域申請 PSL。
> - **全在 AWS**：萬用憑證改用 ACM、告警改用 SNS、節點映像用 EC2 Image Builder 烘焙並從 ECR 取系統映像、租戶 chart 放 ECR。
> - **RKE2 修正**：改用 `cloud-provider-name: external`、CCM 以 bootstrap HelmChart 部署、Windows 驗證版本更正為 2022／2025。
>
> 標記：`[待確認]` = 需要你決定或尚無可靠依據；`[待實測]` = 有文件依據，但必須在實際環境驗證。

---

## 一句話目標

讓外部用戶在網頁商店**搜尋 Docker Hub、挑選範本，或貼上任何 registry（公開或私有）的映像，或直接上傳 docker-compose.yml**，一鍵部署到 AWS EC2 上自建的 **RKE2（Kubernetes）** 叢集（1 台控制節點管理 3 台以上工作節點），自動取得 `https://<應用>-<用戶>.apps.hwyuan.uk`，依用量計費；平台本身全部由 Terraform 與 Argo CD 自動建置、自動部署，執行期只依賴 AWS（以及映像上游 registry）。

---

## 問題陳述

### 現有痛點
- 一般人想跑一個 Docker 映像，必須自己租 VPS、裝 Docker、設反向代理、申請憑證、處理網域，門檻高。
- 現有自架 PaaS 多半是「給自己團隊用」，缺少**租戶隔離、計費、商店**；功能最完整的幾個方案，授權又禁止拿來做對外租借。
- 很多映像需要 privileged、host network、GPU、docker.sock、特定 `docker run` 參數，或放在私有 registry；一般共享型平台直接拒絕，或放行後讓租戶有機會打穿主機。

### 目標使用者 / 使用場景
| 角色 | 需求 |
|---|---|
| **租戶（外部、不受信任）** | 在商店選映像、貼上映像位址（可附私有 registry 憑證）或上傳 docker-compose.yml→ 填少量設定 → 拿到網址；看日誌、終端、重啟、擴縮、備份、刪除；儲值付費 |
| **終端訪客** | 透過 `*.apps.hwyuan.uk`、`*.tcp.hwyuan.uk` 或租戶自訂網域存取服務 |
| **平台營運者（你）** | 管理叢集、方案與價格、監控、帳務、濫用處理 |

---

## 專案目標

### MVP 範圍（必做，Phase 0–1）
1. **AWS 基礎設施即程式碼**：VPC（3 AZ）、NAT、NLB、ALB＋WAF、EC2 ASG、IAM、ECR、S3、RDS、Route 53、Cognito、ACM、Secrets Manager、SSM、SNS、GuardDuty 全部由 Terraform 管理。
2. **RKE2 叢集（4 台 EC2 起，見下節）**：**1 台控制節點**（RKE2 server＋embedded etcd＋所有平台元件）管理 **3 台工作節點**（共享租戶節點池，每 AZ 1 台，可自動擴到 9 台）；租戶專屬節點依訂閱另外建立；CNI 用 Calico（VXLAN Always）。節點映像由 EC2 Image Builder 預先烘焙，系統映像從 ECR 取得。
3. **平台元件 GitOps**：Argo CD 從 GitHub 同步平台元件；租戶應用用的 generic-app chart 以 OCI 格式放在 ECR，租戶部署不依賴 GitHub。
4. **多租戶執行層**（讓「所有映像都能跑」與「租戶互不侵犯」同時成立）：
   - 共享節點池：每個 Pod 跑在 **Kata Containers microVM** 裡（EC2 巢狀虛擬化），privileged 只在 VM 內生效。
   - 租戶專屬節點：需要 host 層級存取（hostNetwork／PID／IPC／hostPath／宿主裝置）、GPU 或只有 arm64 版本的映像，改派到**只屬於該租戶的 EC2**。
   - 隔離相關的節點標籤一律使用受限前綴，並由 **node-attestor** 驗證節點身分後才標記。
   - Kyverno（主要）＋ ValidatingAdmissionPolicy（不依賴 webhook 的第二道防線）。
   - 平台元件使用自架 IRSA，各自持有最小權限的 IAM 角色。
5. **任意映像取得**：PTC 支援的公開上游走 ECR pull-through cache；其他公開 registry（MCR、nvcr.io、gcr.io 等）與**任何私有映像**（租戶登錄自己的憑證）由 **image-importer** 匯入 ECR；所有部署一律以 digest 參照。
6. **映像自動偵測與參數對應**：讀取 manifest 與 config（OS、OS 版本、架構、ExposedPorts、Volumes、Env、Cmd、Entrypoint、User、WorkingDir、Healthcheck、StopSignal、解壓後大小），自動預填部署表單；`docker run` 常用參數（cap-add、sysctl、shm-size、tmpfs、ulimit、read-only、init、add-host、hostname、device…）逐項對應或改派節點。
7. **執行模式**：service、job、cronjob、interactive（stdin＋tty）；健康檢查預設沿用映像的 HEALTHCHECK。
8. **入口網站（四個畫面，見 ui-plan.md）**：Amazon Cognito 登入；①商店與部署精靈（Docker Hub 搜尋、精選範本、自填映像）；②我的應用（狀態、副本分佈、日誌、網頁終端、attach、擴縮與資源調整、刪除）；③帳單與用量；④營運者專用的節點與容器分配總覽。入口網站走獨立的 ALB＋WAF。
9. **自動子網域**：HTTP 應用 `<應用>-<用戶>.apps.hwyuan.uk`，萬用 DNS＋ACM 萬用憑證（在 NLB TLS listener 終止），部署完成即可 HTTPS；TCP/UDP 應用另給 `<應用>-<用戶>.tcp.hwyuan.uk`。
10. **計量與計費**：每 5 分鐘依 requests 預估扣款、每小時以 OpenCost（含網路成本）對帳；預付儲值、欠費 5 分鐘內停機。金流服務商 `[待確認]`。
11. **動態調整分配（四種，全部 MVP）**：
    - **EC2 節點自動增減**：Cluster Autoscaler 依 Pending Pod 擴容、依低使用率縮減；共享池最少 3 台（每 AZ 1 台）。
    - **容器在節點間重新平衡**：descheduler 依**實際用量**把過載節點上的副本搬到較空的節點；只搬「允許自動搬移」、無持久卷的副本，遵守 PDB。
    - **容器副本自動擴縮**：HPA 依 CPU／記憶體增減副本，受方案配額限制。
    - **手動調整資源**：租戶在介面調整副本數與每副本 CPU／記憶體（滾動更新），營運者可調整節點池上下限、封鎖或排空節點。
    - 專屬節點由 node-broker 依訂閱建立與回收（不參與上述自動增減）。
12. **濫用防護基線**：GuardDuty（含 Runtime Monitoring）、VPC Flow Logs、Route 53 Resolver DNS Firewall、帳號信任分級（未付款帳號封鎖郵件埠與 UDP 放大埠、只能用最小方案）、每應用限流。
13. **對外暴露面最小化（API 不外露）**：
    - 平台的公開入口只有三個：`*.apps.hwyuan.uk`（租戶網站）、`console.hwyuan.uk`（入口網站）、`*.tcp.hwyuan.uk:<已分配的埠>`（租戶 TCP/UDP）；全部先經 AWS 負載平衡器，再經 Traefik 反向代理。
    - 介紹網站 `cloud.hwyuan.uk` 是第四個公開入口，但只有靜態檔案、沒有任何 API；S3 bucket 不公開，只有 CloudFront 能讀。
    - 平台 API（portal-api）沒有獨立網域，只經 `console.hwyuan.uk/api/` 反向代理。
    - **營運後台 `https://admin.hwyuan.uk`**：用一般 HTTPS 登入；ALB 先以 Cognito 營運者帳號池驗證（不開放註冊、強制 MFA），通過後才轉送到控制節點，未登入的請求到不了後端。Argo CD、Grafana 也放在後台底下。
    - Kubernetes API（6443）與 RKE2 註冊埠（9345）**完全不對外**，kubectl 經 AWS SSM Session Manager 通道。
    - 所有 EC2（控制、工作、專屬節點）都在私有子網路、沒有公開 IP、不開 SSH。
14. **備份**：etcd 資料放在控制節點的獨立 EBS 資料卷，另每小時快照到 S3；RDS 自動備份；server token 列為 DR 關鍵資產。Velero、AWS Backup 跨帳號跨區複寫、租戶自助備份排在 Phase 2，但屬於上線前必做。
15. **docker-compose.yml 直接部署**：上傳或貼上 compose 檔（可附 `.env` 與專案壓縮檔）→ 平台在隔離環境正規化並轉換 → 顯示逐欄位的**轉換報告**（已對應／已調整／不支援）→ 確認後部署成一個**堆疊**：每個服務成為一個應用、服務之間用原本的服務名稱互連、`depends_on` 決定啟動順序、具名卷變成持久卷、`ports` 變成子網域或 TCP 埠。轉換結果走跟單一應用完全相同的映像解析、配額、費用預覽與准入政策，租戶仍然碰不到 Kubernetes。含 `build:` 的服務需先推映像（Phase 2 支援從 Git 建置）。
16. **介紹網站 `cloud.hwyuan.uk`**：純靜態（HTML＋CSS，不用 JavaScript、不載入外部資源），放在私有 S3 bucket，經 CloudFront（Origin Access Control）提供 HTTPS；繁體中文、明亮簡潔；按鈕連到 `console.hwyuan.uk` 註冊與登入；GitHub Actions 自動部署。另有**架構圖頁** `/architecture.html`，公開規劃文件中的 15 張架構與流程圖（預先轉成 SVG，不需要 JavaScript）。

### 叢集組成：4 台真實 EC2（1 台控制＋3 台工作）
全部由 Terraform 建立，不是模擬。**控制節點上裝 Kubernetes（RKE2 server），由它管理另外三台跑容器的工作節點。**

| 角色 | 數量與位置 | 跑什麼 | 機型 |
|---|---|---|---|
| **控制節點** | 1 台，固定在可用區 a；ASG 大小 1（壞了自動補一台） | RKE2 server（API、etcd、排程）＋所有平台元件（Argo CD、Kyverno、Cluster Autoscaler、descheduler、監控、入口網站 portal-api 與 console、計費等）；**不跑任何租戶容器** | 建議 `m8i.2xlarge` 起步（不需巢狀虛擬化）`[待確認]` |
| **工作節點** | 3 台，每個 AZ 1 台；每個 AZ 一個 ASG（`shared-a`／`shared-b`／`shared-c`），最少 1、期望 1、最多 3 → 合計 3–9 台 `[最多值待確認]` | 租戶容器（每個跑在 Kata microVM 內）＋Traefik（接收租戶網站流量） | 支援巢狀虛擬化的 Intel 機型，建議 `m8i.xlarge`（4 vCPU／16 GiB）起步，依任務 1.14 基準測試調整 `[待確認]` |
| 租戶專屬節點 | 依訂閱建立 | 只屬於單一租戶的容器 | 依方案 |

- 工作節點開機設定：Launch Template 的 CPU 選項 `NestedVirtualization=enabled`、IMDSv2 required、Image Builder 烘焙的 AMI；加入叢集後由 node-attestor 驗證才可排程。同一應用的副本以 topology spread 分散到三台。
- 控制節點開機設定：etcd 與 RKE2 資料放在**獨立的 EBS 資料卷**；實例被替換時，新實例掛回同一個資料卷繼續運作。

**控制節點只有一台的代價（你需要知道）**：
| 控制節點停機時 | 狀況 |
|---|---|
| 已在跑的租戶網站與服務 | **繼續運作**（工作節點上的容器與 Traefik 不需要控制節點就能服務） |
| 入口網站、部署、擴縮、重新平衡、新節點加入、計費 | **暫停**，直到控制節點恢復 |
| 恢復方式 | ASG 自動補一台 → 掛回 EBS 資料卷 → `rke2 server --cluster-reset` 以本機資料重設成員 → 恢復運作 `[待實測 RTO]`；資料卷也損毀時，從 S3 快照還原（最多遺失 1 小時的變更） |
| 可用區 a 整區故障 | 依 runbook 在其他可用區從 S3 快照重建控制節點（人工決定，避免兩台同時當控制節點） |
| 日後升級 | 內部 NLB 的固定註冊位址從第一天就建好；需要高可用時再加 2 台控制節點即可，不必重建叢集 `[待實測]` |

**驗收示範**：部署 nginx（3 副本）、whoami（2 副本＋自動擴縮）、redis（1 副本）、postgres（持久卷）；依序示範：壓測觸發副本擴縮 → 副本放不下觸發第 4 台工作節點 → 負載下降後縮回 3 台 → 人為造成單台過載觸發重新平衡 → 在介面手動調整 CPU 與副本數 → 停掉控制節點，確認租戶網站仍可存取、控制節點自動恢復。

### 進階功能（Phase 2 之後）
- **原地調整資源（不重啟）**：Kubernetes 1.35 起 In-Place Pod Resize 為 GA；Kata 是否支援 `[待實測]`，MVP 先用滾動更新。
- **Windows Server 2022 映像**：租戶專屬 Windows EC2 節點池（Phase 2；架構在 MVP 即預留）。
- 租戶自助快照／還原／下載備份；AWS Backup 跨帳號、跨 Region。
- 租戶綁定自訂網域（TXT 驗證所有權）。
- docker-compose 進階：含 `build:` 的專案（併入從 Git 建置）、命令列工具 `hwyuan compose up`、部署 Compose OCI 套件。
- 從租戶的 Git repo 直接建置映像（BuildKit 跑在 Kata 內）。
- Sysbox 執行環境評估、staging 環境、Spot 節點、EFS 跨 AZ 共享卷、租戶 API / CLI。
- 方案配額模板、日誌與稽核保留、帳號刪除、SLA 與支援、每租戶成本保護。

### 明確不在範圍內（Out of scope）
| 項目 | 原因 |
|---|---|
| ppc64le、s390x、riscv64、mips 等架構的映像 | AWS 沒有對應硬體 |
| Docker Schema 1 manifest、非映像的 OCI artifact（Helm chart、WASM 等） | containerd 2.x 預設停用 Schema 1；不是可執行映像 |
| 需要 cgroup v1 的映像 | 節點與 Kata 客體都是 cgroup v2（Kata 客體已實測 cgroup v2 unified `[WORKPKG-FR 2026-12-16]`；節點 RKE2 預設 cgroup v2） |
| 用 docker.sock **管理租戶其他應用**（Portainer、Watchtower 這類） | 平台不開放 Docker API 控制租戶工作負載；「Pod 內私有 Docker daemon」則支援 |
| 只有 IPv6 的服務 | 本期 VPC 不規劃雙堆疊 |
| Windows Server 2022 以外的 Windows 映像、privileged／HostProcess Windows 容器 | 本期只開 2022 節點池以控制成本（2025 技術上可行，視需求於 Phase 3 開放）；HostProcess 直接跑在宿主上 |
| 需要 AWS 沒有提供之硬體的映像 | 例如特定 FPGA、實體 USB 裝置 |
| 讓租戶 SSH 登入節點 / 取得 AWS 帳號權限 | 平台只提供容器層級操作 |
| 電子發票、會計系統 | 只保留帳務資料匯出介面 |
| 多 Region 主動服務 | 本期單 Region、三 AZ；備份會跨 Region |
| 違反使用條款的映像（挖礦、垃圾郵件、釣魚等） | 「能跑但不允許跑」 |

---

## 映像相容性矩陣（「任何 Docker 映像都能部署」的具體定義）

> 判斷依據 = 映像中繼資料自動偵測 ＋ 精選範本的已知需求 ＋ 租戶在部署精靈勾選的 `docker run` 參數。
>
> 2026-12-16 回填：本矩陣原 `[待實測]` 已依 Lab 實測結果（m8i.large＋NestedVirtualization KVM 節點、Kata 4.4.0 runtime-rs；證據 `docs/WORKPKG-FR.md`、`docs/WORKPKG-HZ.md`）替換，明細見 `docs/WORKPKG-LM.md`。未實測列（linux/arm/v7、v6、`--init` 等）維持 `[待實測]` 原樣。

### 映像來源
| 來源 | 取得方式 | 支援 | 說明 |
|---|---|---|---|
| PTC 支援的公開上游（Docker Hub、GHCR、Quay、ECR Public、registry.k8s.io、GitLab、Azure CR、Chainguard） | ECR pull-through cache，以 digest 參照 | 支援 | PTC 對同一 tag 至少每 24 小時才回上游檢查，所以一律先解析 digest |
| 其他公開 registry（mcr.microsoft.com、nvcr.io、gcr.io、*.pkg.dev、lscr.io、自架等） | image-importer 匯入 `mirror-public/` | 支援 | PTC 不支援這些上游 |
| 任何私有映像 | 租戶登錄 registry 憑證 → image-importer 匯入 `tenants/<租戶>/mirror/` | 支援 | PTC 每個上游只能設一組平台憑證 |

### CPU 架構與格式
| 映像 | 派送 | 隔離邊界 | 支援 | 理由 |
|---|---|---|---|---|
| linux/amd64 | 共享 Kata | 每 Pod 一個 microVM | 支援 | — |
| linux/386 | 改專屬 x86（共享 Kata 不可行） | VM 或 EC2 | **不支持**（共享 Kata）`[WORKPKG-FR 2026-12-16 實測]` | 客體核心無 `CONFIG_IA32_EMULATION`：i386 映像 exit 8 無法啟動，runc 對照組正常 |
| 只有 linux/arm64 | 專屬 Graviton | EC2 | 支援 | 巢狀虛擬化目前只有 Intel 機型 |
| linux/arm/v7、v6 | 專屬 Graviton | EC2 | 有條件 `[待實測]` | 取決於該世代是否支援 AArch32 |
| ppc64le、s390x、riscv64、mips | — | — | 不支援 | AWS 無對應硬體 |
| Schema 1、非映像 artifact | — | — | 不支援 | 見 Out of scope |
| Windows Server 2022（10.0.20348） | 專屬 Windows（Phase 2） | EC2 | 支援 | 只有 process 隔離 |
| 其他版本 Windows | — | — | 不支援 | 範圍選擇 |

### 映像設定與 `docker run` 參數
| 需求 | 派送 | 支援 | 對應方式 |
|---|---|---|---|
| 覆寫 ENTRYPOINT／CMD／WORKDIR／USER | 任一池 | 支援 | `command`、`args`、`workingDir`、`user` |
| 映像有 HEALTHCHECK | 任一池 | 支援 | 轉成 readinessProbe（預設不設 liveness） |
| 沒有 EXPOSE、多個埠、含 UDP | 任一池 | 支援 | 不再用「第一個埠」當健康檢查 |
| 映像有 VOLUME（預設） | 任一池 | 支援 | emptyDir，等同 Docker 匿名 volume |
| 需要持久資料（資料庫等） | 共享 Kata＋EBS | 支援 | volume-seed initContainer 複製映像原內容；AZ 故障期間不可用 |
| `--cap-add`、可命名空間化的 `--sysctl` | 共享 Kata | 支援 | 只影響客體核心 |
| `vm.max_map_count` 等節點層級 sysctl | 共享 Kata（kernelTuning） | 支援（客體核心獨立，須經 kernelTuning／configuration 注入；宿主值不會傳入）`[WORKPKG-FR 實測]` | 每 Pod 有獨立客體核心：實測客體改 262144 時宿主仍 1048576 |
| `--shm-size`、`--tmpfs`、`--read-only`、`--add-host`、`--hostname` | 任一池 | 支援 | Memory emptyDir、readOnlyRootFilesystem、hostAliases、hostname |
| `--ulimit` | 任一池 | 有條件 | 全域值用 containerd `base_runtime_spec`；個別值需 shell 包裝 |
| `--init` | 任一池 | 有條件 `[待實測]` | shareProcessNamespace |
| `/dev/fuse`、`/dev/net/tun` | 共享 Kata | 支援（功能實測通過）`[WORKPKG-HZ 2026-12-16]` | 客體核心 `CONFIG_FUSE_FS=y`／`CONFIG_TUN=y`；bindfs／squashfuse 實際掛載（讀寫、umount 正常）、tuntap persist tap＋userspace ICMP 往返 3/3；裝置節點需 Pod 內 `mknod`；可跑 WireGuard／tailscale 類工具 |
| privileged（DinD、mount、iptables） | 共享 Kata | 支援（行為層實測）`[WORKPKG-FR 2026-12-16]` | 只能存取客體裝置：privileged Kata Pod `/dev` 僅客體標準裝置，宿主 `/dev/nvme*`／`xvd*`／`sd*` 皆不可見；`privileged_without_host_devices` 鍵在 runtime-rs 4.4.0 不存在，行為等價 |
| docker.sock（Pod 內私有 daemon，如 CI runner） | 共享 Kata dind | 支援 | dind 只開 unix socket（共用 emptyDir），不開 TCP 埠 |
| systemd 當 PID 1（cgroup v2） | 共享 Kata privileged | 有條件（設定層查證通過；systemd-as-PID1 功能實測未做）`[WORKPKG-FR]` | 客體 cmdline 有 `systemd.unit=kata-containers.target`、cgroup v2 unified |
| 宿主裝置、`/dev/kvm` | 專屬 x86 | 支援 | /dev/kvm 需巢狀虛擬化機型 |
| hostNetwork、hostPID、hostIPC、hostPath | 專屬 x86 或 Graviton | 支援 | Kata 不支援 host network；租戶持有節點 root（見 R13） |
| 核心模組、特定核心版本、eBPF | 專屬 | 有條件 | 核心版本由 AMI 決定 |
| GPU（`--gpus`） | 專屬 GPU | 支援 `[待確認 機型]` | 巢狀虛擬化環境無法直通 GPU |
| 超大映像（超過方案上限） | 專屬 | 有條件 | 避免共享節點 DiskPressure |

### 執行模式與網路
| 需求 | 派送 | 支援 | 對應方式 |
|---|---|---|---|
| 一次性 CLI | job 模式 | 支援 | — |
| 排程任務 | cronjob 模式 | 支援 | — |
| 互動式（`-it`） | interactive 模式 | 支援 | stdin＋tty、`attach` |
| HTTP、WebSocket、gRPC、h2c、只有 HTTPS 的後端、大檔上傳 | 任一池 | 支援 | `backendProtocol`、`timeouts` |
| 單一 TCP/UDP 埠 | 共享 Kata＋tcp-gateway | 支援 | 容量依 R6 公式 |
| 連接埠範圍 | 專屬＋EIP | **需營運者核准的例外** `[待確認]` | NLB 不支援連接埠範圍；這是唯一允許節點有公開 IP 的情況 |
| docker-compose 多容器 | 依各服務的需求分別派送 | 支援（MVP） | 一份 compose＝一個堆疊；`build:`、`volumes_from`、外部網路與遠端 `include` 不支援，轉換報告會標出 |
| 只有 IPv6 | — | 不支援 | 見 Out of scope |

---

## 現成方案評估（商店 / 租借平台部分）

| 方案 | 功能吻合度 | 授權 / 狀態 | 能否直接拿來做對外租借 |
|---|---|---|---|
| **Sealos** | 最高：多租戶共用 Kubernetes、自動分配子網域、App Launchpad、應用商店、帳務中心 | Sealos Sustainable Use License，**禁止對第三方提供雲端服務** | ❌ 需商業授權 |
| **Rainbond** | 高：多租戶、應用市場、映像部署 | 授權條款含「多租戶 SaaS 限制」 | ❌ 需商業授權 |
| **KubeSphere** | 中：多租戶、Helm 應用商店 | 2025 年 8 月曾突然停止提供開源版下載，後續狀態 `[待確認]` | ❌ 不建議 |
| **Kubero** | 中：Docker 映像部署、160+ 範本 | GPL-3.0 | ⚠️ 缺租戶強隔離、計費、Docker Hub 搜尋 |

**結論**：自建商店入口與租戶控制層（Python FastAPI），底層全部用成熟開源元件。備案：向 Sealos 詢價商業授權 `[待確認]`。

---

## 技術選型理由

| 類別 | 選擇 | 原因 | 主要替代方案（捨棄原因） |
|---|---|---|---|
| Kubernetes | **RKE2**（stable channel，目前為 v1.37.x，實作時鎖定 patch） | EC2 自建；**官方驗證 Windows Server 2022／2025 LTSC worker**；內建 embedded etcd HA、etcd → S3 快照、system-upgrade-controller | k3s（不支援 Windows）；kubeadm（全部自己組）；EKS（託管） |
| 控制平面 | **1 台控制節點（RKE2 server＋embedded etcd），同時承載平台元件**；內部 NLB 提供固定註冊位址（9345、6443）；etcd 放獨立 EBS＋每小時 S3 快照 | 依你的指定：一台控制、三台跑容器；EC2 數量最少；控制節點停機不影響已在跑的租戶服務；日後加 2 台即成高可用 | 3 台 server 高可用＋3 台系統節點（共 9 台，成本高） |
| 加入憑證 | **server token 與 agent token 分離**；專屬節點用 `rke2 token create --ttl 15m`，用後刪除 | server token 等同叢集管理員；agent token 預設與 server token 相同；bootstrap token 預設 24 小時 | 共用單一 token |
| CNI | **Calico，`vxlanMode: Always`** | 只有 Calico 與 Flannel 支援 Windows，而 Flannel 不執行 NetworkPolicy；Windows 不支援 CrossSubnet 模式 | Canal、Cilium（不支援 Windows）；Flannel |
| 雲端整合 | **`cloud-provider-name: external`＋aws-cloud-controller-manager（RKE2 bootstrap HelmChart）** | RKE2 v1.36.6／v1.37.2 起此設定會自動停用內建 CCM；官方建議以 `bootstrap: true` 的 HelmChart 部署 | `disable-cloud-controller`＋手動 kubelet 參數（舊做法） |
| 節點映像 | **EC2 Image Builder 烘焙 AMI**（RKE2、airgap 映像、Kata、ecr-credential-provider）；`system-default-registry` 指向 ECR | 開機不依賴外部下載；全在 AWS | 開機時從網路安裝 |
| 共享池隔離 | **Kata Containers**（kata-deploy，`k8sDistribution: rke2`），巢狀虛擬化 Intel 機型 | 每 Pod 一個 microVM | runc＋政策；bare metal |
| 節點身分 | **受限前綴標籤（`node-restriction.kubernetes.io/`）＋node-attestor** | kubelet 無法自行設定受限標籤；attestor 以 EC2 API 驗證實例來源後才標記 | 一般標籤（新節點可自稱共享池） |
| 准入控制 | **Kyverno＋ValidatingAdmissionPolicy** | VAP 在 API server 內執行，Kyverno 停擺時關鍵規則仍有效 | 只用 Kyverno |
| Pod 的 AWS 權限 | **自架 IRSA**（S3 發布 OIDC discovery＋pod-identity-webhook） | 每個平台元件獨立最小權限；所有節點 IMDSv2＋hop limit 1 | 節點 instance profile（任一 Pod 被攻破即取得全部權限） |
| 節點擴縮 | **Cluster Autoscaler**（node-template label／taint tag；共享池每 AZ 一個 ASG，最少 1） | 非 EKS 環境的成熟方案；依 requests 判斷，預設節點要求低於 50% 持續 10 分鐘才縮減 | Karpenter（官方只記載與 EKS 整合） |
| 容器重新平衡 | **descheduler（LowNodeUtilization＋`metricsUtilization` 依實際用量）** | 排程是一次性的，之後負載不均需要搬移；依實際用量比依 requests 更貼近真實熱點；會遵守 PDB | 不做重新平衡；HighNodeUtilization（只依 requests，且需改排程計分） |
| 副本擴縮 | **HPA＋RKE2 內建 metrics-server** | Kubernetes 原生 | KEDA（MVP 不需要事件驅動） |
| 手動調整資源 | **滾動更新**；In-Place Pod Resize 列入 Phase 2 評估 | 與 GitOps 一致、所有節點類型都適用 | 直接修改 Pod（與 Argo CD 期望狀態衝突） |
| 專屬節點供應 | **自建 node-broker**（IAM permissions boundary＋限定 Launch Template） | 生命週期跟訂閱綁定；防止 IAM 提權 | 每租戶一個 ASG |
| 映像取得 | **ECR PTC＋image-importer＋digest 參照** | 涵蓋任何公開與私有 registry；避開 PTC 24 小時 tag 刷新延遲 | 只用 PTC |
| HTTP 入口與憑證 | **公網 NLB TLS listener＋ACM 萬用憑證 → Traefik**（proxy protocol v2 保留客戶端 IP） | 全在 AWS；免費自動續約 | cert-manager＋Let's Encrypt（外部服務） |
| DNS | **`hwyuan.uk` 保留在 Cloudflare；`apps`、`tcp`、`node` 以 NS 紀錄委派給 Route 53** | Cloudflare Email Routing 必須由 Cloudflare 當權威 DNS；委派在 Cloudflare 免費方案即可使用；租戶子網域全由 AWS 自動管理 | 整個網域搬到 Route 53（收信會失效、要搬 18 筆既有紀錄） |
| 介紹網站 | **私有 S3＋CloudFront（OAC）＋ACM（us-east-1）** | S3 網站端點不支援 HTTPS；OAC 讓 bucket 保持私有；CloudFront 回應標頭政策可加 CSP 等安全標頭 | 公開 S3 網站端點（沒有 HTTPS、bucket 要公開）；放在叢集裡（控制節點停機時介紹頁也掛） |
| compose 部署 | **Compose 官方 CLI 正規化（`docker compose config`）＋自建轉換器 → generic-app** | 插值、`extends`、`include`、`.env` 由官方工具處理，結果一致；轉成平台自己的設定，不產生租戶可控的 Kubernetes YAML | Kompose 直接產生 Kubernetes YAML（會繞過平台的派送與政策） |
| 入口網站入口 | **獨立 ALB＋AWS WAF** | 與租戶流量分離；租戶被攻擊不影響 console | 與租戶共用 Traefik |
| 對外暴露與營運連線 | **三個公開負載平衡器＋反向代理；營運後台 HTTPS 登入（ALB 內建 Cognito 驗證＋MFA）；kubectl 經 SSM** | API 不外露；後台用瀏覽器直接登入，未登入的請求到不了後端；Kubernetes API 不必對外 | 後台只經 SSM 通道（使用不便）；AWS Client VPN（另計費）；跳板機（要開 SSH） |
| Ingress | **Traefik（Argo CD 管理）**，RKE2 `ingress-controller: none` | RKE2 v1.37 已移除 ingress-nginx；版本獨立管理 | RKE2 內建 Traefik |
| TCP/UDP | **NLB 池，tcp-gateway 自行註冊目標** | 每個 ASG 最多 50 個目標群組（不可調整），不能把目標群組掛在 ASG | 目標群組掛 ASG |
| 平台 GitOps | **Argo CD 3.6** | 平台元件從 GitHub；租戶應用由 DB 產生 Application，chart 來自 ECR | Flux |
| 映像上游帳號 | **付費 Docker 訂閱，PAT 權限 Repo Public Read-only；GHCR 用無私有 package 的機器人帳號** | 避免限流；避免租戶經快取讀到平台私有映像 | 個人帳號 |
| 登入 | **Amazon Cognito**（Email／密碼；Google 聯合登入 `[待確認]`） | 全在 AWS；Cognito 原生社群登入不含 GitHub | 自建 |
| 告警 | **Amazon SNS** | 全在 AWS | Telegram |
| 計量 | **OpenCost（含 network costs）** | CNCF Incubating | 自算 |
| 入口網站 | **後端 FastAPI；前端 `[待確認]`（Next.js 或 Vue）** | 你的主力語言是 Python | — |
| IaC | **Terraform ≥1.11（S3 backend `use_lockfile`）** | DynamoDB 鎖已棄用 | CDK |
| CI | **GitHub Actions + AWS OIDC** | 你同意 Git／CI 留在 GitHub | CodeBuild |

---

## 已知風險與相依性

| # | 風險 | 影響 | 緩解 |
|---|---|---|---|
| R1 | **租戶逃逸** | 極高 | 共享池 Kata；受限標籤＋node-attestor；Kyverno＋VAP；Calico NetworkPolicy；自架 IRSA；Phase 3 滲透測試 |
| R2 | **Kata 在巢狀虛擬化上的效能開銷** | 高 | Phase 1 基準測試（含鄰居干擾）；必要時改 bare metal |
| R3 | **濫用導致 NAT IP 被列黑名單或 AWS 帳號遭處置** | 極高 | Phase 1 濫用防護基線（GuardDuty、Flow Logs、DNS Firewall、信任分級、封鎖 25／465／587） |
| R4 | **Docker Hub 限流與條款**；官方 Hub API 文件沒有搜尋端點 | 高 | 付費訂閱＋PTC；搜尋結果快取；精選範本為主 `[待確認條款]` |
| R5 | **控制平面自管**；system-upgrade-controller 不擋跳版、RKE2 升級映像目前不檢查降版 | 高 | 版本鎖在 GitOps repo＋CI 檢查只能逐 minor 往上升；etcd 快照；runbook 與演練 |
| R6 | **TCP/UDP 容量**：NLB 每台最多 50 個 listener；跨區負載平衡時每台最多 500 個目標，一個目標掛在 N 個目標群組算 N 個 | 中 | 目標是所有工作節點（3–9 台）；每台 NLB 可用 listener 數 = min(50, ⌊500 ÷ 工作節點數⌋)；超量導向專屬＋EIP |
| R7 | **EBS 只能掛在同一 AZ** | 中 | `WaitForFirstConsumer`；每 AZ 一個 ASG；AZ 故障時 EBS 應用的 RTO 另列 |
| R8 | **成本**：3 NAT、多台 NLB／ALB、RDS Multi-AZ、Kata 開銷、專屬節點閒置、Windows 授權、**PTC 會快取多架構映像的所有架構**、出網與跨 AZ 流量 | 高 | ECR repository creation template（30 天未拉取即刪）；OpenCost 網路成本；Phase 3 成本建模 `[費用待估]` |
| R9 | **跨租戶拉取私有映像** | 高 | VAP／Kyverno 限定映像前綴必須屬於該租戶；一律 digest；專屬節點角色只能讀自己的 repo |
| R10 | **Windows 節點（Phase 2）**：只有 process 隔離；Calico for Windows 不支援 WireGuard 與 host endpoint 政策；映像大、ECR 拉取方式 `[待確認]` | 中 | 只做租戶專屬；Windows 專屬池保留 VXLAN 偽造風險並在條款中載明 |
| R11 | **Calico MTU／PMTUD**：VPC 內 MTU 9001，經 IGW 出網上限 1500 | 中 | 安全群組放行 ICMP type 3 code 4；Pod 出網下載測試 |
| R12 | **授權、法規與金流** | 高 | 自建；金流與發票流程 `[待確認]` |
| R13 | **專屬節點的租戶持有叢集節點 root**：可取得 Calico CNI 與 DaemonSet 的憑證、可發送 VXLAN 封包 | 極高 | 專屬節點獨立子網路＋NACL＋嚴格安全群組；DaemonSet 明確排除；Linux 啟用 Calico WireGuard `[待實測]`；憑證盤點與實測（任務 1.27b） |
| R14 | **租戶與平台共用 `hwyuan.uk`**：cookie tossing、整個網域因釣魚被列黑 | 高 | `apps.hwyuan.uk` 申請加入 Public Suffix List；console cookie 用 `__Host-`；console 獨立 ALB |
| R15 | **SSRF 與 IAM 提權**：image-inspector／importer 依租戶輸入連線；node-broker 可建立 IAM 角色 | 極高 | importer 跑在 Kata 且禁止連私有網段；permissions boundary；PassRole 與 RunInstances 條件限制 |
| R16 | **執行期外部相依**：Docker Hub 等上游、金流、Google 登入（若採用） | 中 | 映像以 digest 匯入 ECR 後不再依賴上游；其餘需你核可 `[待確認]` |
| R17 | **重新平衡造成中斷**：搬移會重建副本，臨時空間清空 | 中 | 只搬有「允許自動搬移」標籤、無持久卷的副本；單副本預設不搬；遵守 PDB；每次每台過載節點最多驅逐 1 個；介面提示 |
| R18 | **descheduler 與 Cluster Autoscaler 互相拉扯**：一個依實際用量分散、一個依 requests 縮減 | 中 | descheduler 只在「有節點超過高門檻且有節點低於低門檻」時動作；觀察期間記錄驅逐與縮減次數並調整門檻 `[待實測]`。另一個限制：kube-scheduler 依 requests 放置替代副本，可能放回原節點；方案的 requests 要貼近實際用量，Phase 2 評估負載感知排程 `[待實測]` |
| R19 | **真實 EC2 持續計費**：1 台控制節點＋3 台工作節點全天運作 | 中 | 開發階段可用排程在夜間縮減非正式環境；正式費用於任務 3.10 估算 `[費用待估]` |
| R20 | **單一控制節點**：停機期間無法部署、擴縮、重新平衡，入口網站也無法使用；平台元件與 etcd 搶資源 | 高 | 租戶服務不受影響；EBS 資料卷掛回＋cluster-reset 快速復原、每小時 S3 快照；kubelet 為系統與 Kubernetes 預留資源、平台元件設資源上限；有付費租戶或需要 SLA 時升級為 3 台控制節點（任務 2.29） |
| R21 | **Traefik 與租戶容器同在工作節點**：若租戶突破 Kata microVM 取得宿主權限，可能影響經過該節點的流量 | 中 | TLS 在 NLB 終止，Traefik 不持有憑證；Traefik 的 RBAC 不能讀 Secret；Kata 隔離與入侵偵測（R1、R3） |
| R22 | **API 或管理介面外露**：誤設 Service 類型、安全群組或 ALB 規則；後台帳號被盜 | 極高 | 公開入口只有三個；後台主機在 ALB 層先驗證登入、營運者帳號池強制 MFA、不開放註冊；VAP 禁止租戶建立 NodePort／LoadBalancer；控制節點安全群組不接受網際網路入站；ALB 與 Traefik 兩層拒絕 `/admin`；每日從外部掃描連接埠（任務 3.1a） |
| R23 | **compose 與 Kubernetes 語意不同**：`depends_on` 只管啟動順序、多服務共用的具名卷、相對路徑掛載單一檔案、主機埠、自訂網路 | 中 | 部署前顯示逐欄位轉換報告並要求確認；部署順序用 Argo CD sync wave；共用卷的服務排在同一節點；單一檔案經 volume-seed 放到位置（Kata 不支援 subPath）；以 awesome-compose 範例做相容性測試（任務 1.64） |
| R24 | **惡意 compose 檔**：遠端 include、路徑穿越、YAML 炸彈、超大檔案 | 高 | 正規化在無網路的 Kata Job 內執行；拒絕遠端 `include`／`extends`；只允許壓縮檔內的相對路徑；限制檔案大小與別名展開 |
| R25 | **公開架構圖**：架構圖頁公開了入口、連接埠、平台元件與節點驗證流程，攻擊者能更快了解系統 | 低 | 已決定公開；圖中沒有 AWS 帳號 ID、IP 位址或任何金鑰；安全不依賴架構保密，R22 的控制照常有效；要撤下時刪除 `architecture.html` 與 `assets/diagrams/` 再部署即可 |

### 外部相依
- **AWS（執行期全部）**：EC2（巢狀虛擬化機型、Windows Server 2022 AMI）、EC2 Image Builder、VPC、NLB、ALB、WAF、ACM、ECR、S3、RDS、Route 53（含 Resolver DNS Firewall）、Cognito、Secrets Manager、SSM、SNS、GuardDuty、AWS Backup、CloudWatch
- **GitHub**：平台程式碼、GitOps repo、Actions（只影響平台更新，不影響租戶部署）
- **映像上游**：Docker Hub（付費訂閱）及租戶指定的 registry
- **Cloudflare**：`hwyuan.uk` 的權威 DNS 與 Email Routing；平台只依賴其中三組 NS 委派紀錄與 `console` 的 CNAME
- **待你核可**：金流服務商 `[待確認]`；Google 聯合登入 `[待確認]`；自訂網域若改用 Let's Encrypt `[待確認]`

---

## 成功指標

### 功能性
- [ ] 從商店選 `nginx` 到網址可用：**≤ 2 分鐘**（映像已快取時）`[目標值待確認]`
- [ ] Docker Hub 前 100 名官方 Linux 映像分三類計算，**整體 ≥ 95%** 達標：服務型通過 readiness、工具型 exit 0、基底型能進終端 `[目標值待確認]`
- [ ] 私有 Docker Hub、私有 GHCR、MCR、nvcr.io、自架 registry（自簽 CA）五種來源都能部署
- [ ] 〈映像相容性矩陣〉中每個「支援」列至少 1 個測試映像通過；privileged、docker.sock、hostNetwork、GPU、arm64-only 各至少 2 個
- [ ] postgres、mysql、mariadb、mongo、jenkins 持久化模式首次啟動成功、重啟後資料仍在
- [ ] （Phase 2）至少 5 個代表性 Windows Server 2022 映像可正常運作
- [ ] 每個應用自動取得唯一子網域與有效 HTTPS
- [ ] 欠費時 5 分鐘內自動停機；儲值後可恢復

### 安全
- [ ] 跨租戶網路連線、存取 IMDS、存取 Kubernetes API、跨租戶拉取私有映像皆被阻擋（自動化測試，每日執行）
- [ ] 共享池 privileged 容器無法看到宿主裝置與其他租戶程序
- [ ] 帶一般共享池標籤的偽造節點無法吸到任何 Kata Pod；專屬節點 root 無法讓其他租戶的 Pod 排程上來
- [ ] Kyverno 縮到 0 副本時，違規 Pod 仍被 VAP 拒絕

### 可用性 / 效能
- [ ] 控制節點故障時，已在跑的租戶服務持續可用；控制節點在 30 分鐘內自動恢復 `[目標值待確認]`
- [ ] 工作節點所在任一 AZ 故障時，「無狀態且副本數 ≥ 2」的租戶服務持續可用；EBS 應用 RTO 另行公告；可用區 a 故障時控制節點依 runbook 重建
- [ ] Pending Pod 觸發共享池擴容（含從 0 擴容）到新節點 Ready：≤ 5 分鐘 `[待實測]`

### 介紹網站
- [ ] `https://cloud.hwyuan.uk` 正常顯示，HTTP 自動轉 HTTPS；手機與桌面版面正常
- [ ] 直接存取 S3 bucket 的網址一律被拒絕
- [ ] 回應帶有 CSP、HSTS、`X-Content-Type-Options` 等安全標頭；頁面沒有任何外部資源與 JavaScript
- [ ] push 到 main 後 5 分鐘內上線 `[目標值待確認]`
- [ ] 架構圖頁 15 張圖在正式 CSP 下全部載入；寬圖可左右捲動，顯示時不小於原尺寸的 70%

### docker-compose 直接部署
- [ ] awesome-compose 中不含 `build:` 的範例，≥ 80% 不修改即可部署並通過健康檢查 `[目標值待確認]`
- [ ] 每個不支援的欄位都在轉換報告中標出原因與替代做法，沒有「靜默忽略」
- [ ] 依 `depends_on: service_healthy` 宣告的資料庫，一定在依賴它的服務啟動前通過健康檢查
- [ ] 重新上傳修改後的 compose，只更新有變動的服務；具名卷資料保留

### 動態調整分配（4 台 EC2 驗收）
- [ ] 三台工作節點分屬三個 AZ，同一應用的多個副本分散在不同節點
- [ ] 壓測時 HPA 在 2 分鐘內增加副本 `[目標值待確認]`；副本放不下時自動新增第 4 台 EC2，負載消失後縮回 3 台
- [ ] 人為讓單台節點實際 CPU 超過高門檻時，下一輪 descheduler 把允許搬移的副本移到較空節點，服務不中斷
- [ ] 租戶在介面手動調整副本數或 CPU／記憶體後，5 分鐘內完成滾動更新且費用預覽與實際扣款一致 `[目標值待確認]`
- [ ] 節點總覽畫面與實際叢集狀態一致（節點數、每台容器數、要求與實際用量）
- [ ] 平台可用性 99.9% `[待確認]`；RPO ≤ 24h、RTO ≤ 4h `[待確認]`

---

## 開工前需要你決定的參數

| 參數 | 建議 | 說明 |
|---|---|---|
| **hwyuan.uk 的 DNS 托管** | **保留 Cloudflare**；在 Cloudflare 加 NS 紀錄把 `apps`、`tcp`、`node` 委派給 Route 53；`console` 在 Cloudflare 設 CNAME（僅 DNS） | 現有 18 筆紀錄與 Email Routing 不受影響；委派出去的子網域不能開 Cloudflare 代理（本來就用 AWS 的入口） |
| 介紹網站網址與名稱 | `cloud.hwyuan.uk`、平台名稱暫定「hwyuan Cloud」 `[待確認]` | 改名只要改 Terraform 變數與網頁標題 |
| compose 上限 | 每個堆疊最多 10 個服務、compose 檔 256 KiB、專案壓縮檔 10 MiB `[待確認]` | 依方案調整 |
| 堆疊之間互通 | 預設不互通（與 compose 專案預設隔離一致），租戶可開啟 | — |
| **Public Suffix List** | 將 `apps.hwyuan.uk`（及 `tcp`）提交到 PSL 私有區段 | 網域須續約超過 2 年；需 `_psl` TXT 紀錄 |
| 子網域格式 | `<應用>-<用戶>.apps.hwyuan.uk`；用戶名稱只能用 `[a-z0-9]`（不得含 `-`），以最後一個 `-` 區分應用與用戶 | 避免 `a-b-c` 歧義 |
| 入口網站網域 | `console.hwyuan.uk`（獨立 ALB＋WAF）；API 走同網域 `/api/` | 不另開 `api.hwyuan.uk` |
| 營運後台 | `https://admin.hwyuan.uk`，Cognito 營運者帳號池＋MFA；是否再加 WAF 來源 IP 白名單 `[待確認]` | kubectl 經 SSM 通道 |
| EIP 例外 | 預設不開放，只在租戶需要連接埠範圍且你核准時使用 `[待確認]` | — |
| AWS Region | `[待確認]` | 需 3 個 AZ，且有巢狀虛擬化 Intel 機型、GPU 機型、Windows Server 2022 |
| 金流服務商 | `[待確認]` | 例如 Stripe、綠界、TapPay |
| Google 聯合登入 | `[待確認]` | 屬外部依賴；預設只開 Email／密碼 |
| 自訂網域憑證（Phase 2） | 優先 ACM（租戶加 CNAME 驗證）`[待確認 數量配額]`；替代 Let's Encrypt 需你核可 | — |
| 方案與價格 | `[待確認]` | 共享、專屬 Linux、專屬 GPU、專屬 Windows（含授權費） |
| Docker 付費訂閱 | 建議 Team 或 Business | — |
| 前端框架 | `[待確認]` | Next.js 或 Vue |
| 控制節點機型 | `m8i.2xlarge` 起步 `[待確認]` | 要同時跑 etcd、API 與全部平台元件，記憶體不能太小 |
| 工作節點機型 | `m8i.xlarge` 起步 `[待確認]` | 依 Kata 基準測試調整 |
| 工作節點上限 | 每 AZ 最多 3 台（合計 9 台） `[待確認]` | 也是費用上限 |
| 何時升級為 3 台控制節點 | 有付費租戶或要承諾 SLA 時 `[待確認]` | 任務 2.29 |
| 重新平衡門檻 | 低 30%／高 70%，每 10 分鐘 `[待實測]` | 營運畫面可調 |
| 自動搬移預設 | 副本數 ≥ 2 預設開啟、單副本預設關閉 | 租戶可在應用設定中改 |
| 首年規模目標 | `[待確認]` | 租戶數、同時運行應用數 |
