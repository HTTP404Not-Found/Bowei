# hwyuan 剩餘任務工作分解（WORK-BREAKDOWN-REMAIN）

> 產生日期：2026-12-16。來源：`STATUS-MATRIX.md`（166 項）＋ _task-index.json（外部暫存檔之 hours 欄位、無 repo 副本）＋ 各 repo STATUS 檔。
> 範圍：所有**非完成**任務（部分 64、未開始 96、本機無法 2），共 **162 項、合計 521 小時**。完成 4 項（1.17、1.25、1.32、1.56）不在本檔範圍。
> 分組：19 個工作包（≤20 上限），依 repo／主題分組；每包含任務 id、估時（_task-index.json hours 相加）、阻塞原因、建議下一步、可否在 Learner Lab 做。

## 總覽

| 包 | 名稱 | 任務數 | 估時 | Lab 可做？ |
|---|---|---|---|---|
| A | hwyuan-infra：Terraform 共用資源模組收尾 | 10 | 25h | 大部分可（0.9 不可） |
| B | hwyuan-infra：DNS／TLS／網域 | 3 | 5h | 部分（Route 53 不確定） |
| C | lab：RKE2 叢集正式化＋端到端驗收 | 11 | 33h | 可（已有 4 節點叢集） |
| D | Kata Containers 全套 | 8 | 26h | 可（已有集群） |
| E | hwyuan-gitops：平台元件與 GitOps 主幹 | 14 | 45h | 大部分可（1.2a 不可） |
| F | hwyuan-gitops：准入政策與租戶層 | 3 | 9h | 可 |
| G | hwyuan-charts：tenant-stack | 6 | 19h | 可 |
| H | hwyuan-charts：generic-app | 9 | 29h | 可（2.19 受 Windows 限制） |
| I | hwyuan-operators：node-broker／attestor | 7 | 25h | 部分（IAM 角色不可） |
| J | hwyuan-operators：tcp-gateway 與映像管線 | 7 | 27h | 可 |
| K | hwyuan-operators：計量計費 | 4 | 14h | 可 |
| L | hwyuan-portal backend | 10 | 34h | 可（Cognito 池已建） |
| M | hwyuan-portal frontend | 8 | 30h | 可（:30090 已上） |
| N | hwyuan-site：介紹網站 | 4 | 10h | 部分（CloudFront 不可） |
| O | docs：決策、法遵與文件回填 | 7 | 18h | 可（對外動作需使用者確認） |
| P | Repo 與 CI 基線＋雜項 | 9 | 29h | 部分（IAM／GPU 受限） |
| Q | Phase 2：備份、升級、安全與營運強化 | 13 | 42h | 可（多為文件／程式碼層） |
| R | Phase 2：評估類與 Windows Server 支援 | 17 | 59h | 部分（Windows 需節點） |
| S | Phase 3：驗收、測試與上線 | 12 | 42h | 可（集群已備） |
| | **合計** | **162** | **521h** | |

Lab 全域限制（影响判断，摘錄 STATUS-MATRIX）：IAM role 不可建、CloudFront 不可用、xlarge 以上機型全拒、Route 53 不確定、STS 憑證會過期。

---

## A｜hwyuan-infra：Terraform 共用資源模組收尾（10 項、25h）

- **任務**：0.8 state bootstrap（2h）、0.11 VPC（3h）、0.12 VPC endpoints（2h）、0.13 SG/NACL（3h）、0.15 ECR（3h）、0.16 S3（2h）、0.17 RDS（3h）、0.18 Cognito（3h）、0.19a SNS（1h）——以上全「部分」；0.9 GitHub OIDC（3h，本機無法）。
- **阻塞**：模組程式碼多已寫好但未 apply；0.9 被 Lab `iam:CreateRole=implicitDeny` 擋死。0.17 RDS 可建 instance class 未實測；0.18 Google 联合登入【待確認】、營運者池未做。
- **下一步**：① 用 Lab 帳號實際 apply 各模組（S3／ECR／SNS／Cognito 已部分存在，先對齊再補齊）；② 0.17 先用 db.t4g.micro 小規格實測；③ 0.9 標記為「正式環境任務」，Lab 沿用 LabRole，写進 decisions.md 替代方案。
- **Lab 可做**：✅ 除 0.9 外全部可做。

## B｜hwyuan-infra：DNS／TLS／網域（3 項、5h）

- **任務**：0.14 Cloudflare 委派（2h）、0.14a ACM（1h）、1.7 萬用 DNS 與測試應用（2h）——全未開始。
- **阻塞**：需 Cloudflare API token＋provider；Route 53 hosted zone 在 Lab 能否建立**不確定**（simulate allowed 但 SCP 不評估）；1.7 依賴 0.14/1.5。
- **下一步**：先在 Lab 建一個測試 hosted zone 驗證可行性；不行则整包改列正式環境、Lab 以 NodePort＋tls-san 取代（現況即如此）。
- **Lab 可做**：⚠️ 取決於 Route 53 實測結果。

## C｜lab：RKE2 叢集正式化＋端到端驗收（11 項、33h）

- **任務**：0.3 RKE2 定案（3h）、0.20 控制節點 LT/userdata（4h）、1.11 三工作節點（3h）、1.55 端到端驗收（4h）——部分；0.21 內部 NLB（2h）、0.22 控制 ASG（3h）、0.23 自動復原（3h）、0.24 etcd 快照 S3（2h）、0.25 Calico 驗證（3h）、0.26 資源保護（3h）、0.27 CCM（3h）——未開始。
- **阻塞**：Lab 現況是簡化部署（直接 EC2＋userdata），無 Launch Template/ASG；CLB NLB 建立未實測；etcd-s3 instance profile 需 IAM（受限）；0.25 需換掉 rke2-canal 或接受 canal 並記偏差；控制節點 DiskPressure 87% 未清。
- **下一步**：① 先清控制節點 disk（或重建）；② 0.24 用 S3 bucket＋LabRole 試 rke2 etcd-s3（instance profile 权限是關鍵測試點）；③ 0.21 建內部 NLB（ELBv2 simulate allowed，可行）；④ 1.55 補做 HPA、postgres 持久卷、停控制節點演練、截圖存檔。
- **Lab 可做**：✅ 大部分可；etcd-s3 的 instance profile 权限需實測。

## D｜Kata Containers 全套（8 項、26h）

- **任務**：1.12 kata-deploy（4h）、1.13 privileged 驗證（3h）、1.13a 卷語意（3h）、1.13b 客體核心（4h）、1.13c annotation 鎖定（2h，部分）、1.13d overhead 校準（3h）、1.14 效能基準（4h）、1.15 Kata＋EBS＋Calico（3h）——除 1.13c 外全未開始。
- **阻塞**：需集群實測環境（已備：4 節點 Ready）；1.13c 的 VAP 規則未 apply；1.15 依賴 Calico 決策（見 0.25）。
- **下一步**：直接 `kubectl apply -f kata-deploy` 到現有 Lab 叢集，依序跑 1.12→1.13→1.13a/b/d→1.14；1.13c 把 F 包 VAP YAML apply 後實測 CEL。
- **Lab 可做**：✅ 全部可做（t3.large 非嵌套虛擬化環境，Kata 以 QEMU 跑，可行但效能數據僅供參考）。

## E｜hwyuan-gitops：平台元件與 GitOps 主幹（14 項、45h）

- **任務**：1.1 Argo CD（3h）、1.2 ApplicationSet（2h）——部分；1.3 EBS CSI（3h）、1.4 Cluster Autoscaler（4h）、1.5 Traefik＋公網 NLB（4h）、1.6 console ALB＋WAF（3h）、1.6a 營運後台登入（3h）、1.6b 反向代理安全（3h）、1.8 External Secrets（3h）、1.9 監控（4h）、1.10 Loki（3h）、1.16 Kyverno 安裝（2h）、1.51 descheduler（4h）——未開始；1.2a 自架 IRSA（4h，Lab 不可）。
- **阻塞**：Argo CD 未實際安裝；多數 platform 目錄僅 placeholder；1.5/1.6 需 NLB/ALB＋公網（Lab SG 已開 80/443，NLB 可試）；1.4 Cluster Autoscaler 需 ASG（Lab 可建，autoscaling:CreateAutoScalingGroup allowed）；1.2a 被 IAM 擋死。
- **下一步**：① 先 1.16 裝 Kyverno＋1.1 裝 Argo CD（骨架已備，最低成本解鎖 F/G/H 三包）；② 1.3 EBS CSI（Lab gp3 可用）；③ 1.9/1.10 監控日誌用 kube-prometheus-stack＋Loki 直接上集群；④ 1.2a 記「正式環境」。
- **Lab 可做**：✅ 除 1.2a 外可做。

## F｜hwyuan-gitops：准入政策與租戶層（3 項、9h）

- **任務**：1.17a VAP（4h）、1.18 Kyverno 映像與專屬池政策（3h）、1.20 AppProject tenants（2h）——全部分。
- **阻塞**：1.18 被 3 個政策語法 bug 擋住（dedicated-mutate 0/2、dedicated-validate 1/3、tenant-images 無法載入），修正提案 A/B/C 在 `KYVERNO-CLI-TESTS.md`，**待使用者確認**；1.17a CEL 未真集群實測、system:nodes 防偽造一條未實作；1.20 ECR 佔位符未回填。
- **下一步**：① 請使用者確認 A/B/C 修正提案（唯一硬阻塞）；② 修正後重跑 Kyverno CLI；③ 1.17a apply 到集群實測 CEL。
- **Lab 可做**：✅（需先解使用者確認）。

## G｜hwyuan-charts：tenant-stack（6 項、19h）

- **任務**：1.19 tenant chart（3h）、1.19a Calico GNP（2h）、1.58 stack chart 部署順序（4h）、1.59 卷與檔案（4h）、1.60 網路（3h）、1.61 namespace 配額（3h）——全部「部分」，卡在集群實測。
- **阻塞**：chart 層已過 helm lint；连通性、GNP 語法、共用卷讀寫、network_mode: service 等需實際集群；1.19a 需真 Calico（現況 canal，見 0.25）。
- **下一步**：在 Lab 叢集 helm install tenant-stack 全套，逐項回填 STATUS；Calico GNP 若 canal 環境則先記偏差、待 0.25 決策。
- **Lab 可做**：✅。

## H｜hwyuan-charts：generic-app（9 項、29h）

- **任務**：1.21（4h）、1.21a（4h）、1.21b HPA（2h）、1.22 持久化與 Job（4h）、1.22a cronjob/interactive（3h）、1.23 dind（3h）、1.24 TCP/UDP/schema/os（3h）、1.52 分佈預設（3h）——全部「部分」；2.19 Windows 模式（3h，部分）。
- **阻塞**：helm-unittest 快照未建；OCI push ECR 未做；postgres 等首啟重啟、attach 互動需集群；dind privileged 集群政策例外未定；2.19 需 Windows 節點（Lab 無、且 xlarge 限制外 Windows LT 也未建，屬 R 包）。
- **下一步**：① 用 Lab 已建 ECR repo 做 OCI push 實測；② helm install generic-app examples 到集群驗 1.22/1.22a/1.23；③ 2.19 延後至 R 包 Windows 節點就緒。
- **Lab 可做**：✅ 除 2.19 外。

## I｜hwyuan-operators：node-broker／attestor（7 項、25h）

- **任務**：0.28 attestor（4h）、1.26 建立節點（4h）、1.27 token 交付（4h）、1.27a 專屬節點（3h）、1.28 回收與 EIP（3h）——部分（邏輯＋測試完成，純 mock）；1.27b 攻擊面測試（4h，未開始）；0.19 IAM 節點角色（3h，本機無法）。
- **阻塞**：真實 boto3/SSM/RKE2 整合未做；**Lab 禁止建 IAM role**（1.26 的 `tenant-<租戶>` 角色、IRSA 全不可行）；0.19 同因。
- **下一步**：① 1.27 的 SSM Run Command＋`rke2 token create` 可在 Lab 現有 4 節點實測（不需要建 role，SSM 已上）；② 1.26/1.28 的 IAM 部分只能以 mock＋文件交付，標「正式環境驗證」；③ 1.27b 憑證盤點可用 Lab 節點做唯讀掃描。
- **Lab 可做**：⚠️ 部分（SSM/token 流程可；IAM role 建立不可）。

## J｜hwyuan-operators：tcp-gateway 與映像管線（7 項、27h）

- **任務**：1.30 tcp-gateway（4h）、1.36 image-inspector（4h）、1.36a image-importer（4h）、1.37 派送決策引擎（3h，未開始）、1.37a docker run 參數對應（4h）、1.57 compose-converter（4h）、1.64 compose 相容性測試（4h，未開始）。
- **阻塞**：1.30 真實 NLB client／external-dns 未做（NLB 可建）；1.36/1.36a 真實 registry 抓取、crane 執行、自簽 CA 未實測（本機可跑）；1.37 無任何 STATUS（全新）；1.57〈介面定義 17〉部分欄位未涵蓋。
- **下一步**：① 1.36a 先本機跑 crane 對 Docker Hub/ghcr 實測（不需 AWS）；② 1.37 派送決策引擎排新 agent 從零寫；③ 1.30 用 Lab 建測試 NLB 驗證 Port 分配邏輯。
- **Lab 可做**：✅。

## K｜hwyuan-operators：計量計費（4 項、14h）

- **任務**：1.44 OpenCost（3h，未開始）、1.45 billing-worker（4h，部分）、1.46 欠費停機（3h，部分）、1.48 偵測與自動處理（4h，未開始）。
- **阻塞**：OpenCost 未部署（可裝到 Lab 集群，替代 AMP 被拒的問題——OpenCost 自建不依賴 APS）；1.45 費率為示例值、無持久化；1.46 實際停機（縮 0、撤路由）未接集群；1.48 無 STATUS。
- **下一步**：① Lab 集群裝 OpenCost（helm）解 1.44；② 1.45 接真实 OpenCost client＋SQLite/Postgres 持久化；③ 1.46 用 Lab 的 whoami deployment 演練縮 0。
- **Lab 可做**：✅。

## L｜hwyuan-portal backend（10 項、34h）

- **任務**：1.31 骨架（3h，已部署 Lab）、1.33 租戶建立（3h）、1.36b registry 憑證（3h，未開始）、1.38 應用 CRUD（4h）、1.39 子網域（2h）、1.40 日誌/終端/attach（4h，未開始）、1.49 信任分級（3h）、1.53 手動調資源 API（4h，未開始）、1.54 營運 API（4h，未開始）、1.62 堆疊 API（4h，未開始）。
- **阻塞**：真實 Cognito 串接未做（Lab 已建 `hwyuan-tenants` 池＋no-secret client，**可直接接**）；Alembic 初始 revision 未生成；1.40 需集群 exec/attach 能力；1.53/1.54/1.62 全新。
- **下一步**：① 用既有 Cognito client 串 1.31/1.33 真實登入；② 生成 Alembic revision；③ 1.40 依序做 logs（kubectl pods/log）→exec→attach；④ 1.53/1.54/1.62 各派一個 agent 從 STATUS 需求寫起。
- **Lab 可做**：✅（backend 已在 Lab 跑，直接擴充）。

## M｜hwyuan-portal frontend（8 項、30h）

- **任務**：1.41 版面商店頁（4h）、1.42 部署精靈（4h）、1.43 我的應用（4h）、1.43a 擴縮資源（3h）、1.43b 帳單用量（4h）、1.43c 營運總覽（4h）——部分（已部署 :30090）；1.43d 事件串流（3h）、1.63 compose 部署（4h）——未開始。
- **阻塞**：Cognito 登入未做（依赖 L 包）；多處 mock data 未接真实 API；1.42 步驟 4「解析」按鈕無功能；1.43 CPU 曲線／日誌／終端僅佔位。
- **下一步**：① 等 L 包 API 就緒後逐頁接真实端點；② 1.42 解析按鈕接 backend；③ 1.43d 用 k8s event stream（SSE）實作。
- **Lab 可做**：✅（frontend 已在 Lab NodePort 30090）。

## N｜hwyuan-site：介紹網站（4 項、10h）

- **任務**：1.65 S3＋CloudFront＋ACM（3h，部分）、1.66 網頁內容（3h，部分）、1.67 自動部署（2h，未開始）、1.68 架構圖頁（2h，部分）。
- **阻塞**：**CloudFront 在 Lab 整個服務 AccessDenied**——部署面做不了；1.67 OIDC 角色不可建＋repos 未 push；1.66 截圖與手機實測未做。
- **下一步**：① Lab 替代方案：S3 static website hosting（bucket 可建）＋本機 curl 驗證，標 CloudFront 為正式環境項；② 1.68 補 mmd 一致性檢查與手機捲動截圖。
- **Lab 可做**：⚠️ CloudFront 部署面不可；S3  hosting 替代可行。

## O｜docs：決策、法遵與文件回填（7 項、18h）

- **任務**：0.1 開工參數（2h）、0.2 Region 機型（2h）、0.4 帳號基線（3h）、3.11 Runbooks（4h）——部分；0.5 映像上游權杖（1h）、0.6 法遵條款（4h）、0.6a PSL 申請（2h）——未開始。
- **阻塞**：0.1 多項待使用者確認／【推定】未拍板；0.6/0.6a 屬**對外動作**，docs/STATUS.md 規定需使用者確認；3.11 的 [待實測] 標記需集群驗證後回填。
- **下一步**：① 彙整【推定】項目列成一張「待拍板清單」給使用者一次確認（解 0.1）；② 0.2/0.4 把既有 preflight 實測結果回填 STATUS；③ 3.11 隨 C/S 包集群實測逐份回填。
- **Lab 可做**：✅（文件工作）；對外提交需使用者。

## P｜Repo 與 CI 基線＋雜項（9 項、29h）

- **任務**：0.7 建立 GitHub repos（2h）、0.10 Terraform CI（3h）、1.47 金流串接（4h）——未開始；0.20a Image Builder AMI（4h）、1.11a 儲存映像上限（3h）、1.29 NVIDIA device plugin（3h）、1.34 Docker Hub 目錄（4h）、1.35 精選範本（4h）、1.50 metrics-server（2h）——未開始。
- **阻塞**：0.7 所有 repo 尚未 push（gitea skill 可用：code.hwyuan.uk）；0.10 依赖 0.7＋OIDC（0.9 受限，可先用Lab 手动 CI 替代）；1.47 金流服務商**待確認**；1.29 需 GPU 執行個體（g4dn 被 Lab explicit deny）；1.34 Docker Hub 條款待確認。
- **下一步**：① 0.7 優先（用 Gitea skill 建 repo＋push，解鎖後續 CI）；② 1.50 metrics-server 直接裝 Lab 集群（HPA 前置，也解 1.55 殘留）；③ 1.29 標正式環境；④ 1.47/1.34 列待使用者確認。
- **Lab 可做**：⚠️ 部分（0.7/1.50 可；0.20a/1.29/0.10-OIDC 受限）。

## Q｜Phase 2：備份、升級、安全與營運強化（13 項、42h）

- **任務**：2.1 Velero（3h）、2.1a 租戶自助備份（4h）、2.1b AWS Backup 跨帳號（3h）、2.2 system-upgrade-controller（3h）、2.3 濫用防護進階（4h）、2.4 自訂網域綁定（4h）、2.5 用量儀表板（3h）、2.6 compose 進階（4h）、2.22 方案配額模板（3h）、2.23 日誌稽核保留（2h）、2.24 帳號刪除匯出（3h）、2.25 SLA 狀態頁（3h）、2.26 每租戶成本保護（3h）——全未開始。
- **阻塞**：2.1 Velero 需 S3 bucket（已建 `hwyuan-lab-artifacts`，可做）；2.1b 跨帳號在單帳號 Lab 做不了；2.4 依赖 DNS（B 包）；docs/ops/ 已有對應草稿（cost-protection、retention、sla 等）可当起點。
- **下一步**：① 2.1 Velero 直接裝 Lab 集群（S3 已備）；② 2.22/2.23/2.25/2.26 以 docs/ops/ 草稿為本改寫成正式文件；③ 2.1b 標正式環境。
- **Lab 可做**：✅ 大部分（2.1b 除外）。

## R｜Phase 2：評估類與 Windows Server 支援（17 項、59h）

- **任務（評估類）**：2.7 Git repo 建置（4h）、2.8 Sysbox（4h）、2.9 Spot 共享池（3h）、2.10 EFS（3h）、2.11 Argo CD 調校（3h）、2.12 staging 環境（4h）、2.27 原地調整（3h）、2.28 負載感知排程（4h）、2.29 三控制節點（4h，選做）——全未開始，docs/evaluations/ 已有對應評估草稿。
- **任務（Windows）**：2.13 映像匯入（3h）、2.14 LT 與 AMI（4h）、2.15 Calico on Windows（3h）、2.16 ECR 拉取（3h）、2.17 RuntimeClass（3h）、2.18 broker/attestor（4h）、2.20 監控日誌（3h）、2.21 相容性測試（4h）——全未開始。
- **阻塞**：評估類多可直接在 Lab 集群實測（草稿已備）；Windows 系列需 Windows 節點（Lab 可建 Windows AMI EC2，但 xlarge 限制下只能 t3.large Windows，授權與磁碟空間是風險）；2.29 需再多控制節點（ Lab 配额不确定）。
- **下一步**：① 評估類每項對照 docs/evaluations/ 草稿在 Lab 集群跑實測回填；② Windows 系列先做 2.13/2.14（建一台 t3.large Windows 試）再決定全套；③ 2.29 列選做、最後做。
- **Lab 可做**：⚠️ 評估類可；Windows 有風險但可試；2.29 視配額。

## S｜Phase 3：驗收、測試與上線（12 項、42h）

- **任務**：3.1 隔離自動化（4h）、3.1a 外部暴露掃描（2h）、3.2 滲透測試（4h）、3.3 Linux 映像相容（4h）、3.4 特殊映像（4h）、3.5 混沌：控制節點（3h）、3.6 混沌：AZ 故障（4h）、3.7 壓力測試（4h）、3.8 叢集重建演練（4h）、3.9 資料還原演練（4h）、3.10 成本模型定價（3h）、3.12 上線檢查公開（2h）——全未開始；docs/phase3/ 已有 chaos/stress/dr/pentest 计划草稿。
- **阻塞**：全部依赖前面上層（C/E/F/G/H/L/M）就緒；3.2 滲透測試屬對外動作需授權與使用者確認；3.6 AZ 故障需多 AZ 節點（Lab 4 節點分佈 3 AZ，可演練）；3.8 叢集重建會摧毀現有 Lab 叢集（排最後）。
- **下一步**：① 3.1/3.1a/3.3 可較早做（只讀測試）；② 3.5/3.7 在 Lab 集群排程；③ 3.8/3.9 全部任務完成後才做；④ 3.12 等使用者拍板上線。
- **Lab 可做**：✅（3.2 需使用者授權）。

---

## 建議執行順序（給 20-agent 調度參考）

1. **第一批（解阻塞、低成本）**：O（拍板清單）→ E-1.16/1.1（裝 Kyverno＋Argo CD）→ F（政策修正，需使用者確認 A/B/C）→ P-0.7（Gitea push）。
2. **第二批（集群實測大宗）**：C、D、G、H、K、S 之唯讀項——全部依赖 4 節點 Ready 叢集（已備）。
3. **第三批（產品層）**：L→M（backend 先、frontend 跟）→ J → I（SSM 部分）。
4. **第四批（Phase 2/3 收尾）**：Q、R、S 剩餘、N（S3 替代方案）。
5. **正式環境 only（Lab 不做）**：0.9、0.19、1.2a、2.1b、1.29、N-CloudFront 部署面、B 包 Route 53（若實測不可建）。

## 覆蓋性檢查

- 166 項總計：完成 4（1.17、1.25、1.32、1.56，不在本檔）＋ 162 項非完成 → 本檔 19 包合計 162 項、**無遺漏、無重複**（以程式比對 _task-index.json 166 ids 全數對映）。
- 估時合計 521h（部分 202h＋未開始 313h＋本機無法 6h）。
