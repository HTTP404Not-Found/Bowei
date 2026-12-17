# hwyuan.uk 容器租借平台 — 架構導讀（摘要版）

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

> 產生日期：2026-12-16。依據：原計畫 `hwyuan-cloud-plan v0.11/docs/architecture.md`（全文 100KB，本檔僅摘要）＋ 實際部署記錄 `lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`、`lab/SITE-STATE.md`。
> 定位：兩頁式導讀。完整介面定義、准入政策細節與 19 張架構圖請見原計畫。
> ⚠️ 本檔不含任何金鑰、token 或憑證內容；`lab/kubeconfig.yaml` 含憑證，勿提交或外流。

## 一、平台定位

hwyuan.uk 是多租戶 GPU 共享容器平台：租戶透過入口網站（portal）部署單一應用或 docker-compose 堆疊，
平台以 RKE2（Kubernetes）＋ Kata Containers（microVM 隔離）＋ Argo CD（GitOps）承載，
支援共享池與租戶專屬節點（node-broker）兩種方案，並含計費、配額、信任分級與濫用處理。

目前狀態（STATUS-MATRIX，166 項任務）：完成 3、部分 64、未開始 97、本機無法 2。
程式碼與文件大多已寫好但**尚未 push 到 GitHub、未接 Argo CD 實際 apply**；
僅 AWS Academy Learner Lab 上建立了 RKE2 四節點叢集做部署驗收。

## 二、元件表格（元件｜角色｜位置）

### 2.1 實際已部署（Learner Lab，2026-12-16）

| 元件 | 角色 | 位置 |
|---|---|---|
| RKE2 control plane（v1.37.3+rke2r1） | K8s API、etcd、排程；tls-san 含公網 IP 供本機 kubectl | EC2 `hwyuan-control`（i-089739bd5c907ece9，us-west-2c） |
| RKE2 worker ×3 | 承載工作負載 | EC2 `hwyuan-worker-1/2/3`（us-west-2a/b/c） |
| rke2-canal CNI | Pod 網路（實際用 canal，非計畫的 Calico） | 全部 4 節點，2/2 Running |
| coredns | 叢集 DNS | kube-system |
| demo 工作負載（nginx ×3、whoami ×2） | 部署驗收：NodePort 30080/30081，4 節點外部 curl 全 OK | `demo` namespace，NodePort |
| 靜態介紹網站（nginx:1.27-alpine） | `cloud.hwyuan.uk` 內容預覽：NodePort 30082；25 檔經 ConfigMap 掛載 | `site-demo` namespace，replicas=1（DiskPressure 降副本） |
| portal backend（FastAPI，ECR `lab-amd64`） | 租戶 API；`/health` 回 ok；ClusterIP 不對外 | `hwyuan-portal` namespace，1/1 Running |
| portal frontend（Next.js standalone，ECR `lab-slim`） | 入口網站 UI；NodePort 30090 外部全 200 | `hwyuan-portal` namespace，1/1 Running |
| ECR ×2、S3、SNS、Cognito 池 | 共享 AWS 資源（見 §四） | account 175827184138 / us-west-2 |

### 2.2 計畫中元件（程式碼已寫／骨架，未部署）

| 元件 | 角色 | 計畫位置 |
|---|---|---|
| VPC（3 AZ）、公網 NLB、console/admin ALB＋WAF、TCP/UDP NLB 池、內部 NLB | 網路與對外暴露面（三個平台入口＋介紹網站） | Terraform（hwyuan-infra，未 apply） |
| Argo CD 3.6＋root-app＋ApplicationSet | 平台元件與租戶應用的 GitOps 部署 | 控制節點（骨架完成，未安裝） |
| Kyverno＋ValidatingAdmissionPolicy | 准入：mutate/validate、租戶 namespace 隔離 | 控制節點（CLI 政策已實跑） |
| Traefik（租戶 web＋console entrypoint）、Traefik-admin | 反向代理；admin 經 ALB＋Cognito MFA | 工作節點／控制節點（placeholder） |
| Calico、Kata Containers、Cluster Autoscaler、descheduler、metrics-server | 隔離、擴縮、重新平衡、即時指標 | 共享池 DaemonSet／控制節點 |
| aws-ebs-csi-driver、pod-identity-webhook（自架 IRSA）、ESO、external-dns | 儲存、IAM 身分、機密同步、DNS | 控制節點 |
| OpenCost、kube-prometheus-stack、Loki、Velero | 計量、監控日誌、備份 DR | 控制節點 |
| console（前端）、portal-api、catalog-service、app-reconciler | 商店、租戶 API、映像目錄、DB→Argo CD 同步 | 控制節點（portal-api 已有可跑原型） |
| image-inspector、image-importer、compose-normalizer | 映像解析／匯入、compose 正規化（不受信任，一律 Kata Job 執行） | 工作節點（Kata） |
| node-broker、node-attestor、tcp-gateway | 專屬節點建立／回收、來源驗證、TCP/UDP 連接埠分配 | 控制節點（node-attestor 決策邏輯＋12 單元測試完成） |
| billing-worker、abuse-worker | 計費扣款、濫用停用 | 控制節點 |
| RDS PostgreSQL（Multi-AZ）、Cognito（租戶＋營運者池）、Secrets Manager、GuardDuty、SNS | 資料、身分、機密、偵測、告警 | Terraform（未 apply） |

## 三、資料流

### 3.1 部署流（租戶部署一個映像／堆疊）

1. 租戶在入口網站提交映像位址或 compose 檔（≤256KiB）＋`.env`（選填壓縮檔 ≤10MiB）。
2. compose-normalizer 在**不能連網**的 Kata Job 內正規化（`docker compose config --format json`）；拒絕遠端 include/extends、絕對路徑與 `..`。
3. compose-converter 逐服務轉成 generic-app values，產生轉換報告；任何「阻擋」欄位即禁止部署。
4. 映像一律解析成 digest，走三條路徑之一進 ECR：①PTC 快取（公開映像）②image-importer 匯入公開鏡像（`mirror-public/`）③租戶私有匯入（`tenants/<租戶>/mirror/`）。
5. DB 是唯一事實來源 → app-reconciler 產生 Argo CD Application → Argo CD 從 ECR 取 chart 渲染部署、持續修正漂移。堆疊＝一個 namespace＋一個 Application，sync wave 依 depends_on 拓撲。
6. Lab 現況：無此流程，僅手工 kubectl apply portal manifest（lab-override）。

### 3.2 請求流（訪客 → 租戶應用）

1. `*.apps.hwyuan.uk` → 公網 NLB（ACM 憑證終止 TLS）→ 工作節點 Traefik（proxy protocol v2 保留客戶端 IP）→ 租戶 Service → Kata microVM Pod 或專屬節點 Pod。
2. `console.hwyuan.uk`：ALB＋WAF → Traefik console entrypoint → portal frontend；`/api/*` → portal-api（ClusterIP）。`admin.hwyuan.uk`：ALB 先做 Cognito 營運者池驗證（強制 MFA）再轉 Traefik-admin。
3. TCP/UDP：tcp-gateway 分配 NLB 池 listener → NodePort，直接註冊工作節點實例為目標（不掛 ASG、不經 Traefik）。
4. `cloud.hwyuan.uk`：CloudFront → 私有 S3（OAC），完全不經 VPC。
5. Lab 現況：無 LB／DNS／憑證，直接 `http://<節點公網 IP>:3008x` 存取 NodePort。

### 3.3 計費流

1. billing-worker 每 5 分鐘依 DB 中各應用 requests × 方案費率預估扣款（不依賴 OpenCost，欠費可快速反應）。
2. 每小時讀 OpenCost Allocation API（含 network costs）對帳補差額；出網流量另計。
3. 餘額不足 → 通知 → 寬限期後該租戶所有應用縮到 0 並撤除路由；儲值後恢復。
4. 專屬節點（含 Windows 授權費）依實例小時計費。信任分級：新帳號限最小方案、不能開對外埠與專屬節點。
5. Lab 現況：未實作；portal backend 使用 SQLite（`sqlite:////tmp/dev.db`）僅為驗收，非 RDS。

## 四、與計畫的差異（Learner Lab 實際部署）

| 面向 | 計畫 | Lab 實際 | 原因 |
|---|---|---|---|
| 身分／IAM | per-node 最小權限角色、自架 IRSA、GitHub OIDC | 共用 LabRole／LabInstanceProfile | Lab 禁止 `iam:CreateRole`（implicitDeny） |
| 節點供給 | EC2 Image Builder AMI＋Launch Template＋ASG＋Terraform | 4 台 EC2 直接啟動＋userdata（SSM RunShellScript 交付） | Lab 無 ASG/AMI 管線；快速驗收 |
| 網路 | VPC 3 AZ、私有子網路、節點無公網 IP、NLB/ALB | default VPC、節點皆有公網 IP、NodePort 直連 | Lab 限制＋驗收需要外部可達 |
| DNS／憑證 | Cloudflare 委派 Route 53、ACM、external-dns | 無（純 IP:port） | 需 Cloudflare token／對外動作，未做 |
| CNI | Calico（vxlan、WireGuard 待實測） | rke2-canal（RKE2 預設） | 未改 `cni: calico`；demo 跨節點連通間接驗證 |
| 控制節點 | 獨立 EBS etcd 卷、etcd-s3 快照、內部 NLB | 單台控制、無快照、無內部 NLB | 未實作 |
| 機密 | Secrets Manager＋ESO | `ecr-pull-secret`（imagePullSecret）直接建於 namespace | 簡化 |
| 映像 | PTC／mirror-public／digest 三徑＋准入驗證 | 手工交叉建置 amd64 推 ECR（`lab-amd64`/`lab-slim` tag） | ECR `latest` 為 arm64、節點 amd64；qemu binfmt 損壞 |
| 儲存 | RDS PostgreSQL Multi-AZ | backend 用 SQLite /tmp | Lab 未建 RDS |
| GitOps | Argo CD 全套 | 未安裝；manifest 直接 kubectl apply | repo 未 push、root-app 為 placeholder |
| 暴露面 | 三入口 LB＋WAF＋Traefik | SG 開 80/443/30080-30090 給 0.0.0.0/0 | 驗收用途 |

部署過程兩個關鍵修正（見 DEPLOY_STATE.md）：①userdata 階段 IMDS 回空導致 node-external-ip 失效，改經 SSM 修 config；②`node-external-ip` 造成 kube-proxy hairpin 不通、Canal 起不來、全部 NotReady——移除後（保留 tls-san）4 台轉 Ready。教訓：此環境不要設 node-external-ip。

## 五、未實作部分（依 STATUS-MATRIX 與计划）

- **GitOps 全鏈**：GitHub repos 未建立／未 push；Argo CD 未安裝；platform ApplicationSet 的元件 manifest 為 placeholder。
- **商店控制層**：catalog-service、image-inspector、image-importer、compose-normalizer、compose-converter、app-reconciler、tcp-gateway、billing-worker、abuse-worker、node-broker 皆未部署（node-attestor 僅邏輯＋測試完成）。
- **隔離與擴縮**：Kata Containers、Cluster Autoscaler、descheduler、HPA 配額、专属節點生命週期未部署。
- **安全與合規**：Kyverno/VAP 僅 CLI 實跑未進叢集；GuardDuty、DNS Firewall、信任分級未部署；法遵文件（ToS/隱私/AUP）待律師審閱；PSL 申請未做。
- **observability／DR**：Prometheus stack、Loki、OpenCost、Velero、etcd 快照、AWS Backup 未部署。
- **對外基礎設施**：NLB/ALB/WAF/CloudFront、ACM、Route 53 委派、RDS、Terraform state bucket 全部未 apply（程式碼已寫、fmt/validate 通過）。
- **本機無法**（Lab 權限禁止）：GitHub OIDC 角色、per-node IAM 角色。
- **残留風險**：control plane 節點 DiskPressure=True（87%）；大量 Evicted/Completed 歷史 pod 未清；Lab 資源若不再使用應执行 `lab/teardown*.sh` 避免計費。

## 六、快速入口

- 總覽：`STATUS-MATRIX.md`（166 項逐條）
- 部署事實：`lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`、`lab/SITE-STATE.md`
- 原計畫全文：`plan/docs/architecture.md`（repo 內副本；原外部 scratch 路徑已失效）
- 結案報告：`docs/結案報告-2026-12-16.md`、文件索引：`docs/INDEX.md`