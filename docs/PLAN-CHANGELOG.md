# hwyuan.uk 容器租借平台：計畫文件變更史（PLAN-CHANGELOG）

> 本檔整理 `docs/tasks.md` 與 `docs/project-brief.md` 檔頭 changelog 段的變更重點。
> 涵蓋範圍：v0.4 → v0.11（目前最新版本 v0.11，2026-12-16）。
> 用途：快速了解各版本的設計決策轉向，不必翻閱整份任務清單。

---

## v0.11（2026-12-16）

**重點：介紹網站補上架構圖頁。**

- project-brief：介紹網站新增公開的**架構圖頁** `/architecture.html`，收錄 15 張架構與流程圖；風險清單新增 R25。
- tasks：1H 段落新增任務 1.68「架構圖頁」。

---

## v0.10

**重點：介紹網站（cloud.hwyuan.uk）落地成正式任務。**

- project-brief：新增**介紹網站 `cloud.hwyuan.uk`**——S3 私有 bucket＋CloudFront＋ACM，純靜態、無 JavaScript；網頁檔案已一併交付。
- tasks：
  - 新增 1H「介紹網站」（任務 1.65–1.67）。
  - 0.7 新增 `hwyuan-site` repo。
  - 0.9 新增 `gha-site-deploy` 角色（只能寫介紹網站 bucket、只能對其 distribution 建立失效）。
  - 3.1a 加入 S3 直接存取檢查（確保介紹網站 bucket 不對外直連，只能經 CloudFront）。

---

## v0.9

**重點：營運後台從 SSM 通道改為 HTTPS 直接登入。**

- project-brief：**營運後台改為 `https://admin.hwyuan.uk` 直接登入**——ALB 先以 Cognito 驗證、強制 MFA；不再需要 SSM 通道，SSM 只留給 kubectl 與緊急維護。
- tasks：
  - 1.6a 改為營運後台 `admin.hwyuan.uk` HTTPS 登入（ALB 的 Cognito 驗證＋MFA）。
  - 0.14a、0.18、1.43d、3.1a 隨之上線方式更新。
  - SSM 用途縮減：只留給 kubectl。

---

## v0.8

**重點：docker-compose 部署提前到 MVP；DNS 改為「Cloudflare 委派子網域給 Route 53」。**

- project-brief：
  - **docker-compose.yml 直接部署提前到 MVP**：一份 compose 檔＝一個「堆疊」，每個服務成為一個應用、各自有子網域。
  - **DNS 保留在 Cloudflare**，只把 `apps`、`tcp`、`node` 三個子網域以 NS 紀錄委派給 Route 53。
- tasks：
  - 新增 1G「docker-compose 直接部署」（1.56–1.64；原 Phase 2 的 2.6 提前並擴充）。
  - 原 2.6 改為 compose 進階功能。
  - 0.14／0.14a 改為「DNS 保留 Cloudflare、委派三個子網域給 Route 53」：Route 53 建三個 hosted zone，Cloudflare 加 NS 紀錄，既有紀錄與 Email Routing 不受影響。

---

## v0.7

**重點：API 不外露、一律反向代理；節點全面取消公開 IP。**

- project-brief：**API 不外露、一律經反向代理**——網際網路只看得到三個入口（租戶網站、入口網站、租戶 TCP/UDP 埠）；營運 API 與內部工具只經 SSM 通道；所有節點沒有公開 IP；專屬節點的 EIP 改為需核准的例外；dind 不開 TCP 埠。
- tasks：
  - 新增 1.6a 營運 SSM 通道與 Traefik-admin。
  - 新增 1.6b 反向代理安全設定。
  - 新增 3.1a 外部暴露掃描。
  - 0.11／0.13／1.6／1.23／1.25／1.28／1.30／1.43d 依「沒有公開 IP、營運只經 SSM」改寫。

---

## v0.6

**重點：叢集縮為「1 台控制節點＋3 台工作節點」，放棄 3-server 高可用。**

- project-brief：**叢集改為 4 台 EC2**——1 台控制節點（RKE2 server＋embedded etcd，同時跑平台元件）管理 3 台工作節點（租戶容器與 Traefik）；取消獨立系統節點池與 3 台 server 的高可用設計，改以「etcd 資料放獨立 EBS＋每小時快照到 S3」快速復原，並保留日後加 2 台控制節點升級為高可用的路徑。
- tasks：
  - 0.20–0.24 改為單一控制節點（含 etcd 資料卷與自動復原）。
  - 0.26 由「系統節點 ASG」改為「控制節點資源保護與平台元件放置」。
  - 0.28 attestor 改為 static pod。
  - 1.5／1.6／1.30 流量目標改為工作節點。
  - 新增 2.29「升級為 3 台控制節點」（選做）。
  - 3.5、3.6、3.9 依新架構改寫。

---

## v0.5

**重點：首批部署定案三台真實 EC2；動態調整分配與介面規劃成形。**

- project-brief：新增〈首批部署：三台真實 EC2 工作節點〉；「動態調整分配」明確定義為四種行為（節點自動增減、容器重新平衡、副本自動擴縮、手動調整資源）；介面規劃另見 **ui-plan.md**（四個畫面的線框圖）。
- tasks：
  - 1.11 改為「首批三台真實 EC2」。
  - 新增 1F「動態調整分配」（1.50–1.55，含三台 EC2 端到端驗收）。
  - 介面任務依 ui-plan.md 擴充（1.41–1.43、1.43a–d）。
  - Phase 2 新增 2.27 原地調整資源、2.28 負載感知排程評估。

---

## v0.4

**重點：依獨立審查 agent 的 35 項發現（高 11、中 20、低 4）大修。**

- project-brief 修正重點：
  - **任意映像**：新增 image-importer（任何公開或私有 registry 都能匯入）、tag 一律解析成 digest、`docker run` 參數逐項對應、映像 VOLUME 改為預設 emptyDir、健康檢查沿用映像的 HEALTHCHECK、新增 cronjob／interactive 模式、非 amd64／arm64 架構明確處理。
  - **安全**：受限節點標籤＋node-attestor、agent token 與 server token 分離、自架 IRSA 提前到 Phase 1、ValidatingAdmissionPolicy（VAP）作為 Kyverno 的第二道防線、修正會擋掉 DNS 的 NetworkPolicy、濫用防護提前到 Phase 1、租戶網域申請 Public Suffix List（PSL）。
  - **全在 AWS**：萬用憑證改用 ACM、告警改用 SNS、節點映像用 EC2 Image Builder 烘焙並從 ECR 取系統映像、租戶 chart 放 ECR。
  - **RKE2 修正**：改用 `cloud-provider-name: external`、CCM 以 bootstrap HelmChart 部署、Windows 驗證版本更正為 2022／2025。
- tasks 對應任務：
  - 新增或改寫：node-attestor（0.28、1.27a）、專屬節點憑證盤點（1.27b）、自架 IRSA 提前（1.2a）、AMI 烘焙（0.20a）、PSL（0.6a）、ACM 與 console ALB（0.14a、1.6）、VAP（1.17a）、Kata 缺口驗證（1.13a–d）、儲存上限（1.11a）、values 擴充與健康檢查（1.21a）、HPA（1.21b）、cronjob／interactive（1.22a）、image-importer 與 digest（1.36a、1.36b）、`docker run` 參數對應（1.37a）、濫用防護提前（1.48、1.49）、租戶自助備份（2.1a）、營運任務（2.22–2.26）。
  - 移除與拆分：原 1.6 cert-manager 移除；原 2.3 濫用防護拆到 1.48／1.49；原 2.10 IRSA 評估提前為 1.2a。

---

## 文件標記慣例（沿用至 v0.11）

- `[待確認]`：需要你決定或尚無可靠依據。
- `[待實測]`：有文件依據，但必須在實際環境驗證後才能定案。
- 任務規模標記：`S` = 4 小時以內；每個任務都已拆到 S，並附完成標準（DoD）。