# 開發任務清單：hwyuan.uk 容器租借平台（RKE2 版）

> 文件版本：v0.11（2026-12-16）
> v0.11 變更：1H 新增 1.68 架構圖頁。
> v0.10 變更：新增 1H 介紹網站（1.65–1.67）；0.7 加 `hwyuan-site` repo、0.9 加 `gha-site-deploy` 角色、3.1a 加入 S3 直接存取檢查。
> v0.9 變更：1.6a 改為營運後台 `admin.hwyuan.uk` HTTPS 登入（ALB 的 Cognito 驗證＋MFA）；0.14a、0.18、1.43d、3.1a 隨之更新；SSM 只留給 kubectl。
> v0.8 變更：新增 1G docker-compose 直接部署（1.56–1.64，原 Phase 2 的 2.6 提前並擴充）；2.6 改為 compose 進階功能；0.14／0.14a 改為「DNS 保留 Cloudflare、委派三個子網域給 Route 53」。
> v0.7 變更：API 不外露、一律反向代理——新增 1.6a 營運 SSM 通道與 Traefik-admin、1.6b 反向代理安全設定、3.1a 外部暴露掃描；0.11／0.13／1.6／1.23／1.25／1.28／1.30／1.43d 依「沒有公開 IP、營運只經 SSM」改寫。
> v0.6 變更：叢集改為 **1 台控制節點＋3 台工作節點**——0.20–0.24 改為單一控制節點（含 etcd 資料卷與自動復原）、0.26 由「系統節點 ASG」改為「控制節點資源保護與平台元件放置」、0.28 attestor 改為 static pod、1.5／1.6／1.30 的流量目標改為工作節點；新增 2.29 升級為 3 台控制節點（選做）；3.5、3.6、3.9 依新架構改寫。
> v0.5 變更：1.11 改為「首批三台真實 EC2」；新增 1F 動態調整分配（1.50–1.55，含三台 EC2 端到端驗收）；介面任務依 ui-plan.md 擴充（1.41–1.43、1.43a–d）；Phase 2 新增 2.27 原地調整資源、2.28 負載感知排程評估。
> v0.4 變更：依獨立審查新增或改寫任務——node-attestor（0.28、1.27a）、專屬節點憑證盤點（1.27b）、自架 IRSA 提前（1.2a）、AMI 烘焙（0.20a）、PSL（0.6a）、ACM 與 console ALB（0.14a、1.6）、VAP（1.17a）、Kata 缺口驗證（1.13a–d）、儲存上限（1.11a）、values 擴充與健康檢查（1.21a）、HPA（1.21b）、cronjob／interactive（1.22a）、image-importer 與 digest（1.36a、1.36b）、`docker run` 參數對應（1.37a）、濫用防護提前（1.48、1.49）、租戶自助備份（2.1a）、營運任務（2.22–2.26）。原 1.6 cert-manager 移除；原 2.3 濫用防護拆到 1.48／1.49；原 2.10 IRSA 評估已提前為 1.2a。
> 預估：S = 4 小時以內。每個任務都已拆到 S，並附**完成標準（DoD）**。
> 標記：`[待確認]` 需先決策；`[待實測]` 需實機驗證後才能定案。

---

## 階段劃分

### Phase 0：環境與基礎建設

#### 0A 決策與帳號
- [ ] **0.1 確認開工參數**（S｜2h）
  - DoD：`docs/decisions.md` 寫明 Region、DNS 托管與 `apps`／`tcp`／`node` 子 zone 委派、金流服務商、Google 聯合登入與否、方案與價格草案（含信任等級與 Windows 專屬方案）、Docker 訂閱等級、前端框架、首年規模目標、子網域回收天數
- [ ] **0.2 驗證 Region 機型供應**（S｜2h）
  - DoD：選定 Region 3 個 AZ 都有可巢狀虛擬化的 Intel 機型、目標 GPU 機型、Graviton 機型、Windows Server 2022 AMI；記錄於 decisions.md
- [ ] **0.3 RKE2 細節定案**（S｜3h）`[待實測]`
  - DoD：從 stable channel 選定 patch 版（≥ v1.37.2+rke2r1，才能用 `cloud-provider-name: external` 自動停用內建 CCM）；實測並記錄：bootstrap token 是否只能加入 agent、etcd-s3 能否只靠 instance profile、`rke2-calico` values 路徑、`system-default-registry` 指向 ECR 的格式與認證、NodeRestriction 已在 kube-apiserver 參數中、`service-account-issuer` 改為 S3 URL 後叢集正常
- [ ] **0.4 AWS 帳號基線**（S｜3h）
  - DoD：root MFA、IAM Identity Center 管理員、CloudTrail、AWS Budgets 告警；Service Quotas 檢查（NLB 數量、EC2 vCPU、Elastic IP、ACM 憑證數、每 NLB 憑證數）
- [ ] **0.5 映像上游帳號與權杖**（S｜1h）
  - DoD：Docker 付費帳號的 PAT 權限只給 **Repo Public Read-only**，存入 `ecr-pullthroughcache/docker-hub`；GHCR 機器人帳號（沒有任何私有 package）的 PAT 存入 `ecr-pullthroughcache/ghcr`；GitLab、Azure CR、Chainguard 視需要比照
- [ ] **0.6 法遵與條款草稿**（S｜4h）`[待確認]`
  - DoD：使用條款、可接受使用政策（含禁止挖礦、垃圾郵件、釣魚）、隱私權政策、檢舉與申訴流程草稿
- [ ] **0.6a Public Suffix List 申請**（S｜2h）
  - DoD：網域續約到 2 年以上；`_psl.apps.hwyuan.uk`、`_psl.tcp.hwyuan.uk` TXT 紀錄；向 publicsuffix/list 提交 PR（審核需數週，盡早送出）

#### 0B Repo 與 CI 基線
- [ ] **0.7 建立 GitHub repos**（S｜2h）
  - DoD：`hwyuan-infra`、`hwyuan-gitops`、`hwyuan-portal`、`hwyuan-operators`、`hwyuan-charts`、`hwyuan-site`；main 分支保護
- [ ] **0.8 Terraform state bootstrap**（S｜2h）
  - DoD：S3 bucket（versioning、加密、封鎖公開存取）；backend `use_lockfile = true`；同時 apply 會被鎖住
- [ ] **0.9 GitHub OIDC 與 IAM 角色**（S｜3h）
  - DoD：`gha-terraform-plan`、`gha-terraform-apply`、`gha-platform-push`（含推送 `charts/`）、`gha-site-deploy`（只能寫介紹網站 bucket、只能對它的 distribution 建立失效），trust policy 以 `sub` 限定 repo 與分支
- [ ] **0.10 Terraform CI**（S｜3h）
  - DoD：PR 自動跑 fmt / validate / tflint / plan 並留言；merge 後需環境審核才 apply

#### 0C 網路與共用資源（Terraform）
- [ ] **0.11 VPC 模組**（S｜3h）
  - DoD：3 AZ 公有子網路（只放 NLB、ALB、NAT）／私有子網路、**專屬節點私有子網路（獨立 NACL）**、NAT ×3；任何 EC2 都不配公開 IP（Launch Template 關閉 `AssociatePublicIpAddress`）、VPC Flow Logs 到 S3；destroy 後可完整重建
- [ ] **0.12 VPC endpoints**（S｜2h）
  - DoD：S3 gateway；ECR api/dkr、STS、SSM、Secrets Manager、EC2、GuardDuty interface endpoints `[費用待估]`
- [ ] **0.13 安全群組與 NACL**（S｜3h）
  - DoD：依 architecture.md〈介面定義 8〉建立；**沒有任何安全群組接受網際網路直接連入節點**，也不開 22 埠；專屬節點獨立安全群組（不能連其他節點的 10250、不能連 RDS）；ICMP type 3 code 4 放行；NLB 的安全群組在建立時就掛上
- [ ] **0.14 DNS：Cloudflare 委派給 Route 53**（S｜2h）
  - DoD：Route 53 建立 `apps.hwyuan.uk`、`tcp.hwyuan.uk`、`node.hwyuan.uk` 三個 hosted zone；Terraform 以 Cloudflare provider 在 `hwyuan.uk` 加入對應的 NS 紀錄（Cloudflare API token 只給這個 zone 的 DNS 編輯權限，存 Secrets Manager）；`dig NS apps.hwyuan.uk` 回傳 Route 53 名稱伺服器；既有紀錄（`code`、`n8n`、`wiki`、`aws`、MX、SPF、DKIM 等）與 Email Routing 不受影響；若 `hwyuan.uk` 開了 DNSSEC，確認委派方式不會讓子網域解析失敗 `[待實測]`
- [ ] **0.14a ACM 憑證**（S｜1h）
  - DoD：`*.apps.hwyuan.uk` 的驗證紀錄寫入 Route 53；`console.hwyuan.uk`、`admin.hwyuan.uk` 的驗證 CNAME 由 Terraform 寫入 Cloudflare（僅 DNS）；憑證簽發並自動續約；Cloudflare 上 `console`、`admin` 的 CNAME 指向同一台 ALB、Proxy 為「僅 DNS」
- [ ] **0.15 ECR**（S｜3h）
  - DoD：平台 repo、`charts/`、`platform-helpers/`、`rke2-system/`、`mirror-public/`、`tenants/` 前綴；8 條 pull-through rules（Docker Hub、GHCR、Quay、ECR Public、registry.k8s.io、GitLab、Azure CR、Chainguard，需要的才建）；repository creation template（lifecycle、掃描、加密）
- [ ] **0.16 S3 buckets**（S｜2h）
  - DoD：etcd 快照、Loki、Flow Logs、IRSA OIDC discovery（只公開 `/.well-known/openid-configuration` 與 `keys.json`）；版本控制、加密、生命週期
- [ ] **0.17 RDS PostgreSQL**（S｜3h）
  - DoD：Multi-AZ、私有子網路、自動備份、密碼存 Secrets Manager
- [ ] **0.18 Cognito**（S｜3h）
  - DoD：租戶帳號池（Email 驗證、自助註冊限 @asia.edu.tw／@live.asia.edu.tw 網域白名單【WORKPKG-RP，2026-12-17 需求更新；其他網域一律拒】、Google 聯合登入 `[待確認]`、`console.hwyuan.uk` callback）；**營運者帳號池**（不開放自行註冊、強制 MFA、App client 產生 client secret 並使用授權碼流程，callback 為 `admin.hwyuan.uk` 的 ALB 路徑）
- [ ] **0.19 IAM 節點角色**（S｜3h）
  - DoD：`rke2-server`（含掛載 etcd 資料卷）、`rke2-shared`、租戶節點 permissions boundary 依〈介面定義 9〉；IAM Access Analyzer 無高風險發現
- [ ] **0.19a SNS 告警主題**（S｜1h）
  - DoD：`platform-alerts`、`abuse-alerts` 兩個主題；Email 訂閱確認；測試訊息送達

#### 0D RKE2 控制節點（1 台）
- [ ] **0.20 控制節點 Launch Template、etcd 資料卷與 user-data**（S｜4h）
  - DoD：使用 0.20a 的 AMI；`IMDSv2 required`、hop limit 1；Terraform 在可用區 a 建立獨立 gp3 **etcd 資料卷**（加 tag）；user-data 取 server 與 agent token、依 tag 掛上資料卷到 `/var/lib/rancher/rke2`；寫入〈介面定義 6〉的 `config.yaml`（不寫 `server:`、`cloud-provider-name: external`、`agent-token-file`、credential provider、IRSA issuer、`pool=control` taint、kubelet 保留資源）、`rke2-calico` HelmChartConfig、aws-ccm `HelmChart`（`bootstrap: true`）；依 architecture 圖 8 決定初始化、重設或還原
- [ ] **0.20a EC2 Image Builder AMI 管線**（S｜4h）
  - DoD：Ubuntu 24.04 Linux AMI 內含鎖定版 RKE2、airgap 映像 tarball、ecr-credential-provider（放在 RKE2 預設目錄）；每次建置跑漏洞掃描並產生版本號；Launch Template 以參數選 AMI
- [ ] **0.21 內部 NLB（9345 + 6443）**（S｜2h）
  - DoD：兩個 listener 都指向控制節點 ASG；私有 DNS `rke2-reg.internal.hwyuan.uk`；工作節點一律經此位址連線（控制節點換 IP 不用改設定，日後升級高可用也沿用）
- [ ] **0.22 控制節點 ASG（大小 1）並啟動叢集**（S｜3h）
  - DoD：`control` ASG 只綁可用區 a、固定 1／1／1；`kubectl get nodes` 看到 1 台控制節點；etcd 單一成員健康；SSM 初始化旗標已寫入
- [ ] **0.23 控制節點自動復原驗證**（S｜3h）`[待實測]`
  - DoD：終止控制節點 → ASG 補新實例 → 掛回同一資料卷 → `--cluster-reset` 後叢集恢復，所有 Kubernetes 物件仍在；工作節點自動重新連上；記錄實際 RTO；停機期間已部署的測試網站仍可存取
- [ ] **0.24 etcd 快照上傳 S3**（S｜2h）
  - DoD：每小時快照出現在 S3、保留 24 份；etcd 資料卷每日 EBS 快照；server token 已跨 Region 複寫；用 S3 快照在新資料卷還原成功一次
- [ ] **0.25 Calico 驗證**（S｜3h）`[待實測]`
  - DoD：`vxlanMode: Always`、MTU 8951；跨 AZ Pod 互通；Pod 出網下載大檔無 PMTU 卡住；deny-all NetworkPolicy 生效；WireGuard 開啟後吞吐與 MTU 記錄
- [ ] **0.26 控制節點資源保護與平台元件放置**（S｜3h）
  - DoD：kubelet `kube-reserved`／`system-reserved` 生效；平台元件的 Helm values 統一使用 `node-restriction.kubernetes.io/pool=control` 選擇器、`pool=control` toleration、requests／limits 與 PriorityClass；壓測平台元件時 etcd 延遲與 API 回應仍正常 `[待實測]`
- [ ] **0.27 aws-cloud-controller-manager**（S｜3h）
  - DoD：確認內建 CCM 未執行；所有節點 providerID 為 `aws:///<zone>/<instance-id>`、有 zone 標籤、uninitialized taint 被移除；終止實例後 Node 自動刪除
- [ ] **0.28 node-attestor（控制節點與工作節點）**（S｜4h）
  - DoD：以 static pod 跑在控制節點（hostNetwork，使用 `rke2-server` 的 `ec2:DescribeInstances` 與只能讀寫 Node 的 kubeconfig）；先替控制節點加上 `pool=control`；VAP 拒絕 kubelet 自行設定 `node-role.kubernetes.io/*`；新節點的 providerID、ASG、Launch Template、AMI 都符合才設定 `node-restriction.kubernetes.io/pool` 並移除 startup taint；**手動在 ASG 外用 agent token 加入的 EC2 不會被標記**、SNS 收到告警

---

### Phase 1：核心功能（MVP）

#### 1A 平台元件（GitOps）
- [ ] **1.1 安裝 Argo CD 與 root app**（S｜3h）
  - DoD：Argo CD 跑在控制節點；`bootstrap/root-app.yaml` 是唯一手動 apply 的檔案；之後 Argo CD 管理自己
- [ ] **1.2 platform ApplicationSet**（S｜2h）
  - DoD：`platform/*` 每個子目錄自動成為一個 Application
- [ ] **1.2a 自架 IRSA**（S｜4h）`[待實測]`
  - DoD：S3 上的 OIDC discovery 文件與 JWKS（來自 RKE2 service account 簽章金鑰）；IAM OIDC provider；pod-identity-webhook 部署；測試 Pod 以 web identity 取得指定角色、拿不到節點角色
- [ ] **1.3 EBS CSI 與 StorageClass**（S｜3h）
  - DoD：使用 `irsa-ebs-csi`；`ebs-gp3` 為預設、`WaitForFirstConsumer`；測試 PVC 綁定成功
- [ ] **1.4 Cluster Autoscaler**（S｜4h）
  - DoD：使用 `irsa-cluster-autoscaler`；版本與 Kubernetes minor 相同；〈介面定義 12〉的 tag；`--balance-similar-node-groups`；只管理三個工作節點 ASG（控制節點 ASG 不給 CA 管）；從每 AZ 1 台擴容與縮回各一次，startup taint 不阻擋擴容
- [ ] **1.5 Traefik 與公網 NLB**（S｜4h）
  - DoD：確認 RKE2 未部署內建 ingress；Argo CD 以 **DaemonSet 在工作節點**安裝 Traefik（RBAC 不能讀 Secret；租戶 entrypoint 30080/30443、console entrypoint 30090）；公網 NLB 目標為三個工作節點 ASG；NLB TLS 443 使用 ACM 萬用憑證、ALPN `HTTP2Preferred`、proxy protocol v2；Traefik 只信任 VPC CIDR 的 proxy protocol；HTTP 轉 HTTPS；客戶端 IP 正確出現在存取日誌
- [ ] **1.6 console ALB＋WAF**（S｜3h）
  - DoD：`console.hwyuan.uk` → ALB（ACM）→ 工作節點的 console entrypoint → 控制節點上的 console；`/api/*` 去掉前綴後轉 portal-api；ALB listener 規則與 Traefik 都拒絕 `/admin*`、`/api/v1/admin/*`；WAF 管理規則與速率規則啟用；租戶子網域無法經 ALB 存取 console
- [ ] **1.6a 營運後台 HTTPS 登入與 Traefik-admin**（S｜3h）
  - DoD：Traefik-admin 以 hostNetwork 在控制節點監聽 8443（自簽憑證），安全群組只允許 ALB；ALB 的 `admin.hwyuan.uk` 規則先 `authenticate-cognito`（營運者帳號池）再以 HTTPS 轉送；未登入時被導到登入頁，租戶帳號登入不了；後台提供營運畫面、`/api/v1/admin/*`、Argo CD、Grafana（各自再以 OIDC 接同一個帳號池 `[待實測]`）；kubectl 只能經 SSM 通道（只有你的 IAM Identity Center 角色、要求 MFA），CloudTrail 記錄每次 StartSession
- [ ] **1.6b 反向代理安全設定**（S｜3h）
  - DoD：依 architecture〈介面定義 16〉設定 TLS 政策、來源 IP 信任範圍、限流、console 的 HSTS／CSP／Cookie、移除平台版本標頭、請求大小與逾時；Traefik dashboard 與 ping 不對外；以 securityheaders 類工具檢查 console 得到預期結果
- [ ] **1.7 萬用 DNS 與測試應用**（S｜2h）
  - DoD：`*.apps.hwyuan.uk` ALIAS → 公網 NLB；`whoami.apps.hwyuan.uk` 可 HTTPS 存取；gRPC 測試服務經 h2 可呼叫 `[待實測]`
- [ ] **1.8 External Secrets Operator**（S｜3h）
  - DoD：使用 `irsa-eso`；ClusterSecretStore 連 Secrets Manager；`ECRAuthorizationToken` generator 產生 Argo CD 的 ECR OCI repo 憑證並定期輪替；Argo CD 可讀 `charts/generic-app`
- [ ] **1.9 基礎監控**（S｜4h）
  - DoD：kube-prometheus-stack 跑在控制節點並設本機保留期與磁碟上限；Grafana 儀表板；Alertmanager 經 SNS 通知；控制節點停機告警另由 CloudWatch 告警經 SNS 發送（不依賴叢集內監控）
- [ ] **1.10 Loki 日誌**（S｜3h）
  - DoD：使用 `irsa-loki`；Loki（S3 後端）＋收集代理（不在租戶專屬節點上執行）；可依 namespace 查日誌

#### 1B 多租戶執行層
- [ ] **1.11 三台工作節點（真實 EC2）**（S｜3h）
  - DoD：Terraform 建立 `shared-a`／`shared-b`／`shared-c` 三個 ASG（各綁一個 AZ，最少／期望／最多 = 1／1／3，三個值設 `ignore_changes`）與 Launch Template（〈介面定義 13〉）；**三台 EC2 實際運作**；節點內 `/dev/kvm` 存在；IMDSv2 required、hop limit 1；三台都由 node-attestor 標記為 `pool=shared`
- [ ] **1.11a 儲存與映像大小上限**（S｜3h）
  - DoD：根磁碟大小與 kubelet eviction 門檻定案；LimitRange 預設 ephemeral-storage requests／limits；超過方案映像大小上限時部署精靈拒絕或導向專屬節點；寫爆 ephemeral storage 的 Pod 被驅逐而節點不進入 DiskPressure
- [ ] **1.12 安裝 kata-deploy**（S｜4h）`[待實測]`
  - DoD：`k8sDistribution: rke2`，DaemonSet 以 `node-restriction.kubernetes.io/pool=shared` 選節點；RuntimeClass `kata` 的 scheduling 同時要求受限標籤與 `katacontainers.io/kata-runtime`；Kata Pod 在節點上看得到 VM 程序
- [ ] **1.13 Kata privileged 行為驗證**（S｜3h）`[待實測]`
  - DoD：`privileged_without_host_devices = true`；privileged Pod 內看不到宿主的 `/dev` 區塊裝置
- [ ] **1.13a Kata 卷語意**（S｜3h）`[待實測]`
  - DoD：EBS PVC、emptyDir、Memory emptyDir、ConfigMap／Secret 在 Kata 內行為記錄；generic-app 不使用 Kata 不支援的 subPath
- [ ] **1.13b Kata 客體核心能力**（S｜4h）`[待實測]`
  - DoD：測試並記錄 `/dev/fuse`、`/dev/net/tun`、linux/386 執行、`vm.max_map_count` 等節點層級 sysctl、systemd（cgroup v2）、ulimit；結果回填 project-brief 相容性矩陣
- [ ] **1.13c Kata annotation 鎖定**（S｜2h）
  - DoD：Kata 設定 `enable_annotations` 只留必要項目；帶 `io.katacontainers.*` annotation 的 Pod 被准入政策拒絕
- [ ] **1.13d Kata overhead 校準**（S｜3h）`[待實測]`
  - DoD：量測每個 Kata Pod 的額外記憶體與 CPU，填入 RuntimeClass `overhead`；排程與 CA 模擬使用正確數值
- [ ] **1.14 Kata 效能基準**（S｜4h）`[待實測]`
  - DoD：runc 與 Kata 的啟動時間、CPU、記憶體、網路吞吐比較表，含同節點鄰居干擾；決定定價係數或是否改 bare metal
- [ ] **1.15 Kata＋EBS＋Calico 相容性**（S｜3h）`[待實測]`
  - DoD：Kata Pod 可掛 EBS PVC；Calico NetworkPolicy 與 GlobalNetworkPolicy 對 Kata Pod 生效；Kata Pod 連不到 IMDS
- [ ] **1.16 Kyverno 安裝**（S｜2h）
  - DoD：3 副本（都在控制節點）；webhook 失敗時 fail-closed；控制節點停機時不影響已在跑的租戶 Pod
- [ ] **1.17 Kyverno 政策：共享池**（S｜4h）
  - DoD：〈介面定義 10〉共享池 mutate 與 validate 全部有 Kyverno CLI 測試案例並通過
- [ ] **1.17a ValidatingAdmissionPolicy**（S｜4h）
  - DoD：〈介面定義 10〉標示 VAP 的規則全部實作（映像來源與 digest、runtimeClassName、節點選擇、host namespaces、hostPort、privileged、Kata annotation、Service 類型）；**Kyverno 縮到 0 副本時違規 Pod 仍被拒絕**
- [ ] **1.18 Kyverno 政策：映像與專屬池**（S｜3h）
  - DoD：非允許前綴或沒有 digest 的映像被拒；專屬池親和性注入；跨租戶的節點選擇被拒
- [ ] **1.19 tenant chart**（S｜3h）
  - DoD：namespace（PSA `privileged`）、ResourceQuota、LimitRange、〈介面定義 10〉修正後的網路政策；**同 namespace 互通、DNS 解析、Traefik 入站都正常**；IMDS 與 Pod／Service／VPC CIDR 被擋
- [ ] **1.19a Calico GlobalNetworkPolicy**（S｜2h）
  - DoD：全域拒絕 `169.254.0.0/16`；依 namespace 的信任等級標籤拒絕 TCP 25／465／587 與 UDP 放大埠；租戶政策無法覆蓋
- [ ] **1.20 Argo CD AppProject `tenants`**（S｜2h）
  - DoD：`sourceRepos` 只限 ECR charts；`destinations` 只限 `t-*`；cluster-scoped 資源禁止；namespace 資源白名單
- [ ] **1.21 generic-app chart：基本資源**（S｜4h）
  - DoD：Deployment、Service、IngressRoute、PDB；`enableServiceLinks: false`、`automountServiceAccountToken: false`；ephemeral-storage；`helm template` 快照測試；chart 以 OCI 推到 ECR
- [ ] **1.21a generic-app chart：values 擴充與健康檢查**（S｜4h）
  - DoD：`command`、`args`、`workingDir`、`user`、`stdin`、`tty`、`restartPolicy`、`stopSignal`、`terminationGracePeriodSeconds`；HEALTHCHECK → readiness（含 CMD 與 CMD-SHELL 兩種）、預設不設 liveness；沒有 HEALTHCHECK 時不設探針；多埠、UDP、沒有 EXPOSE 的映像都能部署
- [ ] **1.21b generic-app chart：HPA**（S｜2h）
  - DoD：`autoscaling.enabled` 產生 HPA；Argo CD `ignoreDifferences` 忽略 replicas；擴縮不被 selfHeal 拉回
- [ ] **1.22 generic-app chart：持久化與 Job**（S｜4h）
  - DoD：映像 VOLUME 預設 emptyDir；`persistent` 卷產生 StatefulSet＋PVC＋volume-seed initContainer＋`fsGroup`；postgres、mysql、mariadb、mongo、jenkins 首次啟動成功且重啟後資料仍在；`mode: job` 產生 Job
- [ ] **1.22a generic-app chart：cronjob 與 interactive**（S｜3h）
  - DoD：`mode: cronjob` 產生 CronJob；`mode: interactive` 開啟 stdin／tty，可經 attach 互動
- [ ] **1.23 generic-app chart：dind**（S｜3h）`[待實測]`
  - DoD：`dockerSocket: true` 注入 dind sidecar，以 `dockerd --host=unix:///var/run/docker.sock` 啟動（不用 `DOCKER_TLS_CERTDIR=""` 的預設 0.0.0.0:2375），socket 放共用 emptyDir；Pod 內 `ss -lnt` 看不到 2375／2376；Kata 內 `docker ps`、`docker build` 可用
- [ ] **1.24 generic-app chart：TCP/UDP、後端協定、schema、os**（S｜3h）
  - DoD：`expose: tcp/udp` 產生 ClusterIP Service 與入站 NetworkPolicy；`backendProtocol`（https 用 ServersTransport）與 `timeouts`；`os: windows` 產生 `spec.os.name` 與 RuntimeClass；`values.schema.json`；CI 跑 helm lint 與 unittest；不對租戶字串使用 `tpl`
- [ ] **1.25 專屬節點 Launch Templates（Linux）**（S｜3h）
  - DoD：x86、GPU、Graviton 三種；放在專屬節點**私有**子網路與安全群組、沒有公開 IP；**user-data 不含 token**，等待 SSM 交付；註冊帶 startup taint 與租戶 taint；GPU 版裝 NVIDIA 驅動與 container toolkit
- [ ] **1.26 node-broker：建立節點**（S｜4h）
  - DoD：使用 `irsa-node-broker`；建立 `tenant-<租戶>` 角色（必須帶 permissions boundary，否則 IAM 拒絕）、安全群組、RunInstances（只能用租戶 Launch Template）；嘗試建立無 boundary 的角色或傳遞其他角色會失敗；OS 為參數
- [ ] **1.27 node-broker：token 交付與健康**（S｜4h）
  - DoD：實例 running 後以 `rke2 token create --ttl 15m` 建 token，經 SSM Run Command 寫入並啟動 agent；Node 出現後立即刪除 token；健康檢查失敗自動替換
- [ ] **1.27a node-attestor：專屬節點**（S｜3h）
  - DoD：node-broker 在啟動前登錄預期的實例 ID 與租戶；attestor 比對後設定 `pool=dedicated` 與 `tenant=<租戶>`；不在登錄表中的節點保留 taint 並告警；節點以自己的 kubelet 憑證設定受限標籤會被拒絕
- [ ] **1.27b 專屬節點憑證盤點與攻擊面測試**（S｜4h）`[待實測]`
  - DoD：列出專屬節點 root 可取得的所有憑證（kubelet、Calico、各 DaemonSet ServiceAccount、IMDS 角色）及其 RBAC／IAM 權限；只保留必要的 DaemonSet；測試偽造來源 IP 的 VXLAN 封包能否打到其他租戶 Pod（WireGuard 開與關）；結論回填風險 R13
- [ ] **1.28 node-broker：回收與 EIP 例外**（S｜3h）
  - DoD：退租時 drain → 終止 → 刪 IAM／SG／登錄；EIP 只有在營運者核准的申請（例如連接埠範圍）存在時才配置，並由 external-dns 建 `<應用>-<用戶>.node.hwyuan.uk`；沒有核准紀錄時 API 拒絕配置
- [ ] **1.29 NVIDIA device plugin**（S｜3h）
  - DoD：GPU 專屬節點出現 `nvidia.com/gpu`；`runtimeClassName: nvidia` 的 CUDA 範例可執行
- [ ] **1.30 tcp-gateway**（S｜4h）
  - DoD：使用 `irsa-tcp-gateway`；分配連接埠 → NodePort Service → 挑 NLB 建同號 listener 與 target group → **直接註冊所有工作節點實例**（專屬方案則註冊該租戶的專屬節點）；工作節點隨 CA 增減時自動同步；容量依 min(50, ⌊500 ÷ 工作節點數⌋) 計算；`<應用>-<用戶>.tcp.hwyuan.uk` 解析正確；外部 `nc` TCP 與 UDP 皆可連通；池滿時提示改用專屬方案

#### 1C 商店與控制層
- [ ] **1.31 portal-api 骨架**（S｜3h）
  - DoD：FastAPI、Cognito JWT 驗證、Alembic migration、健康檢查、每租戶與每 IP 限流中介層；CI 推 ECR 並由 Argo CD 部署
- [ ] **1.32 資料模型**（S｜3h）
  - DoD：tenants（含信任等級）、apps（含 os、mode、runOptions）、subdomains（unique＋保留字＋回收時間）、registries、image_imports、plans、usage_records、wallet、audit_logs、abuse_reports
- [ ] **1.33 租戶建立流程**（S｜3h）
  - DoD：首次登入選用戶名稱（`[a-z0-9]{3,20}`，不得含 `-`）→ 建立租戶 → namespace 與配額就緒
- [ ] **1.34 catalog：Docker Hub 搜尋與快取**（S｜4h）`[待確認 Docker 條款]`
  - DoD：以平台帳號查詢；結果快取於 PostgreSQL；有速率限制與退避
- [ ] **1.35 catalog：精選範本**（S｜4h）
  - DoD：至少 30 個熱門映像範本（環境變數、連接埠、卷、持久化路徑、建議方案）；資料庫類範本預設 `persistent` 卷；範本以 YAML 存在 repo
- [ ] **1.36 image-inspector**（S｜4h）
  - DoD：以 Kata Job 執行、只能連網際網路；直接向上游解析 tag → digest；讀 manifest list 與 config：OS、`os.version`、所有平台、ExposedPorts、Volumes、Env、Entrypoint、Cmd、User、WorkingDir、Healthcheck、StopSignal、壓縮後大小；拒絕 Schema 1 與非映像 artifact；連往私有網段的位址被拒
- [ ] **1.36a image-importer**（S｜4h）
  - DoD：crane 以 Kata Job 執行；其他公開 registry → `mirror-public/`（依 digest 去重）；私有映像 → `tenants/<租戶>/mirror/`；只複製需要的平台；支援租戶提供的自簽 CA `[待實測]`；MCR、nvcr.io、私有 Docker Hub、私有 GHCR、自架 registry 各成功一次
- [ ] **1.36b 租戶 registry 憑證**（S｜3h）
  - DoD：`/v1/registries` 寫入 Secrets Manager `tenants/<租戶>/registry/<id>`，API 不回傳明文；刪除後無法再匯入；稽核紀錄
- [ ] **1.37 派送決策引擎**（S｜3h）
  - DoD：實作 architecture 圖 2；單元測試涵蓋 Windows 2022、其他 Windows、amd64、386、arm64-only、arm/v7、ppc64le、GPU、hostNetwork、privileged、超大映像；Phase 2 前 Windows 2022 顯示「即將支援」
- [ ] **1.37a `docker run` 參數對應**（S｜4h）
  - DoD：〈介面定義 4〉每一列都能從部署精靈設定並轉成 values；可貼上一行 `docker run` 指令自動解析成設定，不支援的參數明確提示；需要 host 層級的參數自動改派專屬節點
- [ ] **1.38 應用 CRUD 與 app-reconciler**（S｜4h）
  - DoD：建立／修改／刪除應用時 Argo CD Application 同步；DB 與叢集不一致時自動修正
- [ ] **1.39 子網域分配**（S｜2h）
  - DoD：依〈介面定義 1〉產生並保證唯一；刪除後進入回收期；衝突時自動加後綴
- [ ] **1.40 日誌、網頁終端、attach**（S｜4h）
  - DoD：WebSocket 串流日誌；網頁終端只能 exec 進自己的 Pod；interactive 模式可 attach
- [ ] **1.41 前端：版面與商店頁**（S｜4h）
  - DoD：依 ui-plan.md 畫面 1；AppShell 與 AdminShell；Cognito 登入；搜尋、範本卡片、映像詳情、貼上映像位址與私有憑證選擇
- [ ] **1.42 前端：部署精靈**（S｜4h）
  - DoD：依 ui-plan.md 畫面 1-A／1-B／1-C 的五個步驟；步驟 3 含方案、每副本資源滑桿、副本數、自動擴縮、自動搬移、費用預覽；步驟 4 含 `docker run` 參數與貼上指令解析
- [ ] **1.43 前端：我的應用**（S｜4h）
  - DoD：依 ui-plan.md 畫面 2／2-A；列表、狀態徽章（ui-plan §4.4 的狀態定義）、各可用區副本分佈、CPU 曲線、事件、日誌、終端、attach、重啟、執行 job、刪除
- [ ] **1.43a 前端：擴縮與資源分頁**（S｜3h）
  - DoD：依 ui-plan.md 畫面 2-B；手動改副本數與每副本 CPU／記憶體、自動擴縮設定、自動搬移開關；送出前顯示費用變化與配額檢查結果
- [ ] **1.43b 前端：帳單與用量**（S｜4h）
  - DoD：依 ui-plan.md 畫面 4；餘額、本月已用、預估月底、每日費用圖、依應用費用表、交易紀錄、低餘額提醒設定、CSV 匯出
- [ ] **1.43c 前端：營運節點與容器分配總覽**（S｜4h）
  - DoD：依 ui-plan.md 畫面 3；三個可用區欄位、節點卡片（要求與實際用量並列、容器方塊）、KPI、ASG 表、重新平衡面板、事件時間軸；畫面數字與 `kubectl` 查詢一致
- [ ] **1.43d 事件串流與營運權限**（S｜3h）
  - DoD：`/v1/events/stream` 與 `/v1/admin/events/stream`（SSE，每 20 秒心跳，經 ALB 不斷線）；租戶只收到自己的事件且不含節點名稱；`/v1/admin/*` 與營運事件串流只在 `admin.hwyuan.uk` 提供，須先通過 ALB 登入，portal-api 再驗證營運者群組，變更寫入 audit_logs

#### 1D 計量計費
- [ ] **1.44 OpenCost**（S｜3h）
  - DoD：依 namespace 回傳 CPU、記憶體、GPU、PV、網路成本；與 AWS 帳單抽樣比對誤差可接受
- [ ] **1.45 billing-worker：預估與對帳**（S｜4h）
  - DoD：每 5 分鐘依 requests 預估扣款；每小時以 OpenCost 對帳補差額；專屬節點依實例小時計
- [ ] **1.46 欠費停機與恢復**（S｜3h）
  - DoD：餘額不足 → 通知 → 寬限期後 5 分鐘內縮到 0 並撤除路由；儲值後恢復
- [ ] **1.47 金流串接**（S｜4h）`[待確認服務商]`
  - DoD：儲值成功後回呼入帳；退款與失敗流程有紀錄

#### 1E 濫用防護基線（上線前必做）
- [ ] **1.48 偵測與自動處理**（S｜4h）
  - DoD：GuardDuty 與 EC2 Runtime Monitoring 開啟（記錄 Kata 客體內的可見度 `[待實測]`）；Route 53 Resolver DNS Firewall 規則群組套用到 VPC；GuardDuty finding → EventBridge → SNS 與 abuse-worker；測試 finding 能自動停用對應應用
- [ ] **1.49 信任分級與檢舉**（S｜3h）
  - DoD：新帳號只能用最小方案、不能開 TCP/UDP 對外與專屬節點；付款驗證後升級並更新 namespace 信任標籤（連動 1.19a）；公開檢舉入口 `/v1/abuse/reports`；處理紀錄寫入 audit_logs

#### 1F 動態調整分配
- [ ] **1.50 metrics-server 與 HPA 驗證**（S｜2h）
  - DoD：RKE2 內建 metrics-server 正常；Kata Pod 的 CPU／記憶體用量可由 `kubectl top` 取得 `[待實測]`；測試應用在壓測下由 HPA 擴縮
- [ ] **1.51 descheduler**（S｜4h）`[待實測]`
  - DoD：依〈介面定義 14〉以 Deployment 模式部署（v0.37 系列）；只作用於共享池、只搬有 `rebalance=allowed` 標籤且沒有 PVC 的 Pod；人為讓單台實際 CPU 超過 70% 時，下一輪把 1 個副本搬到較空節點；PDB 被遵守；每次驅逐都產生可查的事件
- [ ] **1.52 generic-app：分佈與搬移預設**（S｜3h）
  - DoD：〈介面定義 15〉的 topologySpreadConstraints、PDB、搬移標籤、滾動更新參數；3 副本應用在三台工作節點上各有 1 個
- [ ] **1.53 手動調整資源 API**（S｜4h）
  - DoD：`PATCH /v1/apps/{id}` 支援 `replicas`、`resources`、`autoscaling`、`rebalance`；`:preview` 回傳費用變化與配額檢查；超過方案配額被拒；開啟 HPA 時不接受手動副本數
- [ ] **1.54 營運 API：節點、ASG、重新平衡**（S｜4h）
  - DoD：`/v1/admin/nodes`（要求與實際用量、Pod 分佈）、cordon、drain；`/v1/admin/autoscaling/groups/{asg}` 修改最少／最多後 CA 採用新值；`/v1/admin/rebalance` 改門檻、立即執行、暫停與恢復；全部寫入 audit_logs
- [ ] **1.55 四台 EC2（1 控制＋3 工作）端到端驗收**（S｜4h）
  - DoD：在三台工作節點上部署 nginx（3 副本）、whoami（2 副本＋HPA）、redis、postgres（持久卷）；依序完成 project-brief〈動態調整分配〉五項成功指標：副本分散、HPA 擴縮、第 4 台工作節點自動加入與縮回、重新平衡、手動調整；最後停掉控制節點，確認租戶網站仍可存取且控制節點自動恢復；過程以營運畫面截圖與事件紀錄存檔

#### 1G docker-compose 直接部署
- [ ] **1.56 compose-normalizer**（S｜4h）
  - DoD：Kata Job、完全不能連網；接收 compose（≤ 256 KiB）、`.env`、專案壓縮檔（≤ 10 MiB）；解壓時拒絕絕對路徑、`..` 與符號連結；執行 `docker compose config --format json`；遠端 `include`／`extends` 被拒；YAML 別名展開與執行時間有上限；缺少的變數列成清單回傳
- [ ] **1.57 compose-converter 與轉換報告**（S｜4h）
  - DoD：依 architecture〈介面定義 17〉逐欄位轉成 generic-app values；報告分「已對應／已調整／提醒／阻擋」；`ports` 依常見埠推測 HTTP 或 TCP 並可覆寫；支援 `x-hwyuan`；每個映像走 1.36 的解析與匯入；單元測試涵蓋表中每一列
- [ ] **1.58 stack chart 與部署順序**（S｜4h）
  - DoD：generic-app 拆出可重用的範本；`stack` chart 逐服務產生資源與同名 headless Service；`depends_on` 轉成 sync wave（循環依賴被拒）與等待依賴的 initContainer；`service_completed_successfully` 依賴轉成 Job；Argo CD 依 wave 部署，前一個 wave 未 Healthy 時不部署下一個
- [ ] **1.59 堆疊的卷與檔案**（S｜4h）`[待實測]`
  - DoD：具名卷 → PVC；共用同一具名卷的服務排在同一節點並能同時讀寫；壓縮檔內的單一檔案經 ConfigMap＋volume-seed 放到目標路徑（不用 subPath）；`secrets` 掛在 `/run/secrets/<名稱>`；`/var/run/docker.sock` 轉成私有 dind
- [ ] **1.60 堆疊的網路**（S｜3h）
  - DoD：自訂 `networks` 轉成 NetworkPolicy（只有同網路的服務互通）；`aliases`、`links`、`container_name` 建立額外的 headless Service；`network_mode: service:<名稱>` 併成同一個 Pod `[待實測]`；堆疊之間預設不互通，開啟設定後才可
- [ ] **1.61 堆疊 namespace 與配額**（S｜3h）
  - DoD：`t-<用戶>--<堆疊>` namespace 帶租戶標籤；所有准入政策與預設網路政策照常生效；每個 namespace 有 ResourceQuota，portal-api 檢查租戶總量；每個堆疊最多 10 個服務 `[待確認]`
- [ ] **1.62 堆疊 API**（S｜4h）
  - DoD：`/v1/stacks:convert`、`/v1/stacks`、`:diff`、`:update`、匯出 compose、刪除（持久卷另外確認）；更新時只同步有變動的服務，具名卷資料保留；所有操作寫入 audit_logs
- [ ] **1.63 前端：compose 部署與轉換報告**（S｜4h）
  - DoD：依 ui-plan.md 畫面 1-D、1-E；上傳或貼上 compose、`.env`、壓縮檔；填寫缺少的變數；轉換報告可改連接埠類型與每個服務的方案；「我的應用」以堆疊分組（畫面 2）
- [ ] **1.64 compose 相容性測試**（S｜4h）
  - DoD：以 awesome-compose 中不含 `build:` 的範例自動部署並檢查健康，達成 project-brief〈docker-compose 直接部署〉的成功指標；失敗案例逐一分類回填轉換器

#### 1H 介紹網站（`cloud.hwyuan.uk`）
- [ ] **1.65 S3＋CloudFront＋ACM**（S｜3h）
  - DoD：Terraform 建立私有 bucket（封鎖公開存取、加密、版本控制）、OAC、CloudFront distribution（預設根物件、HTTPS 轉址、TLS 1.2、403／404 → `/404.html`、回應標頭政策含 CSP 與 HSTS）、us-east-1 的 ACM 憑證；Cloudflare 的驗證 CNAME 與 `cloud` CNAME（僅 DNS）；直接用 S3 網址存取被拒
- [ ] **1.66 網頁內容**（S｜3h）
  - DoD：依交付的 `site/` 檔案上線；繁中、明亮簡潔；沒有 JavaScript 與外部資源；所有按鈕連到 `console.hwyuan.uk`；價格未定前不顯示數字；手機與桌面版截圖檢查；HTML 驗證無錯誤
- [ ] **1.67 自動部署**（S｜2h）
  - DoD：`hwyuan-site` push 到 main → GitHub Actions 以 OIDC 取得 `gha-site-deploy` → `aws s3 sync --delete` → 建立 CloudFront 失效；部署紀錄可在 Actions 查看；PR 先跑 HTML 驗證與連結檢查
- [ ] **1.68 架構圖頁**（S｜2h）
  - DoD：`/architecture.html` 上線，15 張圖全部載入；`diagrams/*.mmd` 與規劃文件內容一致；`tools/render_diagrams.py` 產生的 SVG 不含 `<style>`、`style` 屬性與 foreignObject；正式 CSP 下沒有被擋的資源；手機可左右捲動；首頁導覽與頁尾都有連結

---

### Phase 2：功能完善

#### 2A 營運強化
- [ ] **2.1 Velero**（S｜3h）
  - DoD：使用 IRSA；每日排程；還原單一租戶 namespace 成功
- [ ] **2.1a 租戶自助備份**（S｜4h）
  - DoD：租戶可對持久卷建立快照、還原、下載備份；費用計入帳單
- [ ] **2.1b AWS Backup 跨帳號跨 Region**（S｜3h）
  - DoD：RDS 與 EBS 快照複製到備份帳號與第二 Region；還原演練成功
- [ ] **2.2 system-upgrade-controller**（S｜3h）
  - DoD：`rancher/rke2-upgrade` 的 server plan（一次一台）與 agent plan；版本鎖在 GitOps repo；CI 檢查只能逐 minor 往上升、不得降版；AMI 同步更新
- [ ] **2.3 濫用防護進階**（S｜4h）
  - DoD：手機驗證、高風險映像清單、出網流量異常告警、CPU 長時間滿載告警
- [ ] **2.4 自訂網域綁定**（S｜4h）
  - DoD：TXT 驗證所有權 → CNAME → 憑證（ACM＋NLB SNI，或經核可的 Let's Encrypt）→ 路由生效；憑證數量配額已確認
- [ ] **2.5 租戶用量儀表板**（S｜3h）
  - DoD：入口網站顯示各應用 CPU、記憶體、流量與費用
- [ ] **2.6 docker-compose 進階**（S｜4h）
  - DoD：命令列工具 `hwyuan compose up -f docker-compose.yml`（經 `/api/`）；含 `build:` 的服務改用 2.7 從 Git 建置後部署；評估支援 Compose OCI 套件（只允許平台審核過的來源）
- [ ] **2.7 從 Git repo 建置**（S｜4h）
  - DoD：BuildKit 在 Kata 內建置，推到 `tenants/<租戶>/` 並以 digest 部署；compose 中 `build:` 指向的 context 也能建置
- [ ] **2.8 Sysbox 節點池評估**（S｜4h）`[待實測]`
  - DoD：比較 Sysbox 與 Kata＋dind 在 docker.sock 類映像的相容性與成本
- [ ] **2.9 Spot 共享池**（S｜3h）
  - DoD：priority expander 優先 Spot；中斷時 Pod 遷移成功
- [ ] **2.10 EFS 跨 AZ 共享卷評估**（S｜3h）`[待實測]`
  - DoD：EFS CSI 在 Kata 內的可用性與效能；作為「AZ 故障時資料仍可用」的方案選項
- [ ] **2.11 Argo CD 效能調校**（S｜3h）`[待實測]`
  - DoD：2,000 個測試 Application 壓測；必要時開 controller sharding
- [ ] **2.12 staging 環境**（S｜4h）
  - DoD：同一套 Terraform 以變數產生 staging

#### 2B Windows Server 2022 支援
- [ ] **2.13 Windows 映像匯入**（S｜3h）`[待實測]`
  - DoD：image-importer 可把 MCR 的 Windows Server 2022 映像（servercore、nanoserver）匯入 `mirror-public/`；處理 Windows 映像的層與 manifest 特性
- [ ] **2.14 Windows 2022 Launch Template 與 AMI**（S｜4h）
  - DoD：Image Builder 烘焙 Windows Server 2022 AMI；user-data 啟用 Containers 功能並重開機、寫 `c:/etc/rancher/rke2/config.yaml`（`cni: calico`、`token-file`、taint）、等待 SSM 交付 token、`rke2.exe agent service --add`；節點 Ready 且帶 `node.kubernetes.io/windows-build=10.0.20348`
- [ ] **2.15 Calico on Windows 驗證**（S｜3h）`[待實測]`
  - DoD：Linux Pod ↔ Windows Pod 跨節點互通（VXLAN）；NetworkPolicy 在 Windows 節點生效；記錄 Windows 不支援 WireGuard 的影響
- [ ] **2.16 Windows ECR 拉取**（S｜3h）`[待確認]`
  - DoD：Windows 版 ecr-credential-provider 可用，或改由控制器每 6 小時輪替 imagePullSecret；私有 ECR 映像可拉
- [ ] **2.17 RuntimeClass 與准入政策（Windows）**（S｜3h）
  - DoD：RuntimeClass `windows-2022`（OS、build nodeSelector＋toleration）；Kyverno 注入租戶親和性；Kyverno 與 VAP 拒絕 privileged 與 HostProcess；測試案例通過
- [ ] **2.18 node-broker 與 attestor：Windows 支援**（S｜4h）
  - DoD：可建立／回收 Windows 2022 專屬節點並由 attestor 標記；授權費納入計費；EIP 流程可用
- [ ] **2.19 generic-app：Windows 模式**（S｜3h）
  - DoD：`os: windows` 產生 `spec.os.name: windows`、RuntimeClass、健康檢查；不產生 dind
- [ ] **2.20 Windows 監控與日誌**（S｜3h）`[待確認]`
  - DoD：Windows 節點指標進 Prometheus、容器日誌進 Loki
- [ ] **2.21 Windows 映像相容性測試**（S｜4h）
  - DoD：至少 5 個代表映像（servercore ltsc2022、nanoserver ltsc2022、IIS、ASP.NET on .NET Framework、PowerShell）部署並通過健康檢查；非 2022 映像被正確拒絕

#### 2C 營運與商業
- [ ] **2.22 方案與配額模板**（S｜3h）
  - DoD：每個方案對應 ResourceQuota、LimitRange、映像大小上限、可用 tier 與連接埠數；變更方案時自動套用
- [ ] **2.23 日誌與稽核保留**（S｜2h）
  - DoD：Loki、Flow Logs、CloudTrail、audit_logs 的保留期與刪除規則定案並設定 `[待確認 法規需求]`
- [ ] **2.24 帳號刪除與資料匯出**（S｜3h）
  - DoD：租戶可匯出應用設定與備份；刪除帳號時清除 namespace、ECR `tenants/<租戶>/`、Secrets Manager、專屬節點與 DNS 紀錄
- [ ] **2.25 SLA、支援與狀態頁**（S｜3h）`[待確認]`
  - DoD：SLA 條款、支援管道、公開狀態頁（例如 S3＋CloudFront 靜態頁）
- [ ] **2.26 每租戶成本保護**（S｜3h）
  - DoD：出網流量與連接埠數上限；單一租戶費用異常時暫停並通知；AWS Budgets 依方案分類告警

#### 2D 動態分配進階
- [ ] **2.27 原地調整資源評估**（S｜3h）`[待實測]`
  - DoD：測試 In-Place Pod Resize（Kubernetes 1.35 起 GA）在 Kata Pod 上是否生效；可行則讓「只改 CPU」的手動調整不必重建副本，並決定如何與 Argo CD 期望狀態同步
- [ ] **2.28 負載感知排程評估**（S｜4h）`[待實測]`
  - DoD：評估依實際用量排程的方案（例如 scheduler-plugins），解決「替代副本依 requests 被放回原節點」的問題；比較搬移次數與節點用量差距
- [ ] **2.29 升級為 3 台控制節點（選做）**（S｜4h）`[待實測]`
  - DoD：在可用區 b、c 各加 1 台控制節點，經內部 NLB 9345 加入既有叢集；etcd 3 個成員健康；開放控制節點之間 2379-2380；任一控制節點停機時 API 不中斷；平台元件改為跨三台分散

---

### Phase 3：測試與部署
- [ ] **3.1 租戶隔離自動化測試**（S｜4h）
  - DoD：跨租戶連線、IMDS、Kubernetes API、宿主裝置、**跨租戶拉取私有映像、偽造節點、受限標籤竄改、Kyverno 停擺時的 VAP、VXLAN 偽造**全部被擋，CI 每日執行
- [ ] **3.1a 外部暴露掃描**（S｜2h）
  - DoD：每日從 AWS 外部掃描 NLB、ALB 與所有 EIP（若有）：只看得到 80／443、console 與 admin 的 443、已分配的租戶 TCP/UDP 埠；console 主機上的 `/admin`、`/api/v1/admin/*` 回傳拒絕；admin 主機未登入時一律被導到登入頁；6443、9345、控制節點 8443 從外部都連不到；介紹網站 bucket 的 S3 網址直接存取被拒；結果異常時經 SNS 告警
- [ ] **3.2 外部滲透測試**（S｜4h 準備）`[待確認預算]`
  - DoD：範圍含 console、portal-api、image-inspector／importer 的 SSRF、node-broker IAM；高風險項目全數修復
- [ ] **3.3 映像相容性測試（Linux）**（S｜4h）
  - DoD：Docker Hub 前 100 名官方映像分服務型、工具型、基底型自動測試，整體成功率達成功指標；五種來源（私有 Docker Hub、私有 GHCR、MCR、nvcr.io、自架 registry）各通過
- [ ] **3.4 特殊映像測試**（S｜4h）
  - DoD：privileged、docker.sock、hostNetwork、GPU、arm64-only 各 2 個代表映像通過；postgres、mysql、mariadb、mongo、jenkins 持久化測試通過（Windows 見 2.21）
- [ ] **3.5 混沌測試：控制節點**（S｜3h）
  - DoD：終止控制節點，租戶網站與 TCP 服務持續可用；入口網站顯示維護頁；控制節點在目標 RTO 內自動恢復，期間累積的計費與事件補齊
- [ ] **3.6 混沌測試：AZ 故障**（S｜4h）
  - DoD：停掉可用區 b 或 c 的全部節點，入口網站與「無狀態且副本數 ≥ 2」的租戶服務持續可用；可用區 a 故障時依 runbook 在其他可用區從 S3 快照重建控制節點；記錄 EBS 應用與控制節點的 RTO
- [ ] **3.7 壓力測試**（S｜4h）
  - DoD：k6 壓測 → HPA 擴 Pod → CA 擴節點 → attestor 標記；記錄 Pending 到 Ready 的時間
- [ ] **3.8 災難復原演練 1：叢集重建**（S｜4h）
  - DoD：destroy 叢集層 → 重建 → Argo CD bootstrap → 平台元件全部 Healthy
- [ ] **3.9 災難復原演練 2：資料還原**（S｜4h）
  - DoD：模擬 etcd 資料卷遺失，以跨 Region 複寫的 server token＋S3 快照執行 `rke2 server --cluster-reset` 還原；Velero 還原租戶資料；量測實際 RTO／RPO
- [ ] **3.10 成本模型與定價**（S｜3h）
  - DoD：AWS Pricing Calculator 估算固定與變動成本（含 Windows 授權、PTC 多架構儲存、出網與跨 AZ 流量）；方案價格覆蓋成本與毛利
- [ ] **3.11 Runbooks**（S｜4h）
  - DoD：server 替換、etcd 還原、RKE2 升級、attestor 拒絕節點、映像匯入失敗、租戶停權、濫用處理、Windows 節點故障
- [ ] **3.12 上線檢查與公開**（S｜2h）
  - DoD：條款上線、PSL 已收錄或已提交、監控告警齊全、備份驗證、濫用防護基線運作、金流正式環境、`console.hwyuan.uk` 對外開放

---

## 相依關係

```mermaid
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

關鍵路徑與注意事項：
- **0.2（機型供應）與 0.3（RKE2 細節）最先完成**：缺巢狀虛擬化機型要改共享池設計；0.3 的實測結果影響 0.20、0.28、1.25–1.27。
- **0.6a（PSL）盡早送出**：審核需要時間，但不擋開發。
- **0.20a（AMI）與 0.28（node-attestor）在 Phase 0 完成**：控制節點要先被 attestor 標記為 `pool=control`，平台元件才排得上去；attestor 以 static pod 執行，避免「需要 IRSA 才能啟動 IRSA」與「需要標籤才能排程」的循環。
- **IRSA 的 issuer 參數在 0.20 就寫進 RKE2 設定**：建叢集後再改 issuer 會讓既有 token 失效。
- **0.25（Calico 驗證）**要在任何租戶工作負載之前通過：CNI 在叢集建立後很難更換。
- **1.12–1.15（Kata 驗證）是最大技術風險**，建議與 1A 平行提早做 PoC。
- **1.17a（VAP）、1.27b（憑證盤點）、1.48–1.49（濫用防護）是對外開放的前提**，不能延到上線後。
- **2B Windows** 只依賴 1B 與 1C，可以在 MVP 上線後獨立推進，不擋 Linux 上線。
- **1G compose** 依賴 1.21–1.24（generic-app）、1.36–1.37a（映像解析與參數對應）與 1.41–1.43（前端骨架）；1.58 要先把 generic-app 拆成可重用的範本。
- **0.14 DNS 委派**只需要在 Cloudflare 加 NS 紀錄，不動既有紀錄，可以最先做。
- **1H 介紹網站**不依賴叢集，只要 0.8–0.9（Terraform state、GitHub OIDC）完成就能上線，適合當第一個對外成果。
- **1.11（三台工作節點）在 0.28 attestor 之後就能開**；1.55 端到端驗收需要 1.4（CA）、1.21b（HPA）、1.51–1.54 與 1.43a、1.43c 的畫面都完成。
- 1.43c 營運畫面可以先接 1.54 的 API、用真實 4 台 EC2 的資料開發，不必等租戶商店完成。

---

## 優先級矩陣

| 任務 | 影響 | 難度 | 優先順序 |
|---|---|---|---|
| 0.2 Region 機型驗證、0.3 RKE2 細節 | 高 | 低 | **P0** |
| 0.20–0.28 RKE2 控制節點與自動復原、AMI、Calico、CCM、node-attestor | 極高 | 中 | **P0** |
| 1.12–1.15 Kata 驗證（含 1.13a–d） | 極高 | 高 | **P0** |
| 1.17–1.20 隔離政策、VAP、tenant chart | 極高 | 中 | **P0** |
| 1.2a 自架 IRSA | 高 | 中 | **P0** |
| 1.25–1.28 node-broker、1.27a–b 專屬節點驗證與盤點 | 極高 | 高 | P1 |
| 1.36–1.37a 映像解析、匯入、派送、參數對應 | 高 | 中 | P1 |
| 1.21–1.24 generic-app chart | 高 | 中 | P1 |
| 1.5–1.7 Traefik、ACM、console ALB、萬用 DNS | 高 | 低 | P1 |
| 1.44–1.47 計量計費 | 高 | 中 | P1 |
| 1.48–1.49 濫用防護基線 | 極高 | 中 | P1（上線前必做） |
| 2.1–2.2 Velero、租戶備份、升級 | 高 | 中 | P1（上線前必做） |
| 3.1 隔離自動化測試 | 極高 | 中 | P1（上線前必做） |
| 1.11 三台工作節點、1.50–1.55 動態調整分配 | 高 | 中 | P1 |
| 1.41–1.43d 四個畫面與事件串流 | 高 | 中 | P1 |
| 1.6a–1.6b 營運後台登入、反向代理安全設定、3.1a 暴露掃描 | 極高 | 低 | **P0** |
| 1.30 tcp-gateway | 中 | 中 | P2 |
| 2.13–2.21 Windows 2022 | 中 | 高 | P2 |
| 2.22–2.26 營運與商業 | 中 | 低 | P2 |
| 2.4 自訂網域 | 中 | 低 | P2 |
| 1.56–1.64 docker-compose 直接部署 | 高 | 中 | P1 |
| 1.65–1.68 介紹網站 | 中 | 低 | P1（可最先上線） |
| 2.6–2.10 compose 進階、Git 建置、Sysbox、Spot、EFS | 中 | 中 | P3 |
| 2.27–2.28 原地調整資源、負載感知排程 | 中 | 高 | P3 |
| 2.29 升級為 3 台控制節點 | 高 | 中 | P2（有付費租戶或 SLA 時） |
