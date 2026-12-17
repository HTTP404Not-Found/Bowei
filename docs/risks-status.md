# 風險緩解現況對照（R1–R25）

> 產生日期：2026-12-16。來源：`plan/docs/project-brief.md` 第 248–277 行（原風險表）；現況依據：`/home/ubuntu/hwyuan/STATUS-MATRIX.md`、`docs/REVIEW-2026-12-16.md`、`docs/known-issues.md`、`lab/*.md`、`hwyuan-gitops/KYVERNO-CLI-TESTS.md`、各 repo STATUS 檔。
> 狀態定義：**已做**＝DoD 達成且有證據；**部分**＝有實作／草稿但缺關鍵驗證或未部署；**未做**＝無對應產出。
> 環境注意：目前全部驗證在 AWS Academy Learner Lab（帳號 175827184138）Lab 叢集進行，IAM role 不可建、CloudFront 被拒（STATUS-MATRIX「硬限制清單」），多項安全設計只能在正式帳號驗證。

| # | 風險 | 緩解措施目前狀態 | 證據檔 | 缺口 |
|---|------|------------------|--------|------|
| R1 | 租戶逃逸（共享池） | **部分** | `hwyuan-gitops/KYVERNO-CLI-TESTS.md`（5 政策 CLI 20/20 通過）、`lab/VAP-TEST.md`（VAP 真機拒絕違規 Pod）、`STATUS-MATRIX.md` 1.17／1.17a | Kata 未安裝（1.12）；Kyverno 未部署到叢集（known-issues P1 #9，webhook 曾故障 P0 #1）；Calico 實為 rke2-canal、GNP 未實測（0.25／1.19a）；自架 IRSA 不可行（Lab 禁建 role）；Phase 3 滲透測試（3.2）未做 |
| R2 | Kata 巢狀虛擬化效能開銷 | **未做** | `STATUS-MATRIX.md` 1.12／1.14（未開始） | Kata 基準測試（含鄰居干擾）未做；Lab 節點為 t3.large，巢狀虛擬化機型可用性未驗證（decisions.md）；bare metal 備援未評估 |
| R3 | NAT IP 被列黑名單／帳號遭處置 | **部分** | `docs/abuse-baseline.md`（GuardDuty＋EventBridge→SNS 設計、信任分級 new 層封 TCP 25/465/587）、`hwyuan-operators/abuse-worker/`（28 測試，REVIEW F9） | DNS Firewall 被 Lab 權限拒絕（abuse-baseline §3.3）； abuse-worker 未接 SNS、信任自動升降邏輯未實作（§4）；封鎖埠的 GNP 未在叢集生效；Flow Logs 模組未 apply（0.11） |
| R4 | Docker Hub 限流與條款 | **未做** | `STATUS-MATRIX.md` 1.34／1.35（未開始） | 付費訂閱＋PTC 未辦；搜尋快取與精選範本未做；Hub 條款「待確認」 |
| R5 | 控制平面自管、升級風險 | **部分** | `docs/runbooks/rke2-upgrade.md`、`docs/runbooks/etcd-restore.md`（草稿）、`hwyuan-gitops/platform/system-upgrade-controller/`（骨架） | CI 逐 minor 升版檢查未做（0.10）；etcd 快照上傳 S3 未做（0.24）；system-upgrade-controller 僅 placeholder；runbook 演練未做 |
| R6 | NLB listener／目標容量 | **未做** | `hwyuan-operators/tcp-gateway/STATUS.md`（容量計算邏輯＋15 測試，純 mock） | 真實 AWS NLB client、external-dns、連通性實測未做；NLB 尚未建立（0.21 未開始） |
| R7 | EBS 只能掛同 AZ | **部分** | `hwyuan-charts`（1.22 PVC／StatefulSet 模板完成） | EBS CSI StorageClass 未建（1.3）；`WaitForFirstConsumer`、每 AZ 一個 ASG、AZ 故障 RTO 未實測；Lab 根碟 8 GiB 已 DiskPressure（known-issues P0 #2） |
| R8 | 成本（NAT、NLB、Kata、PTC 多架構快取等） | **部分** | `docs/cost-model.md`（3.10，實查盤點＋推定估算約 $243/月）、`hwyuan-infra/STATUS.md` 1.15（ECR lifecycle） | cost-model 數字多為【推定】；ECR 30 天 lifecycle rules 未完整；OpenCost 未安裝（1.44 placeholder）；NLB／NAT 費用未入模型（資源尚未建） |
| R9 | 跨租戶拉取私有映像 | **部分** | `hwyuan-gitops/KYVERNO-CLI-TESTS.md`（tenant-images 4/4）、`lab/VAP-TEST.md`（image-source 規則修正 CEL 實機可拒） | 政策未在真叢集 webhook enforcing（Kyverno 未安裝，known-issues P1 #9）；「一律 digest」僅 import 流程設計（1.36a），執行層未做；專屬節點角色僅限自己 repo 未實作（node-broker 純 mock） |
| R10 | Windows 節點隔離限制 | **未做** | `hwyuan-charts/charts/generic-app/STATUS-FOLLOWUP.md`（2.19 os:windows 模板完成，未實測） | Phase 2 全系未開始（2.13–2.21）；Calico for Windows 限制、VXLAN 偽造風險條款、ECR 拉取方式待確認 |
| R11 | Calico MTU／PMTUD | **部分** | `hwyuan-charts/charts/STATUS-tenant-stack.md`（GNP yaml 已寫）、`STATUS-MATRIX.md` 0.25 | Lab 實際跑 rke2-canal 非 Calico，vxlanMode／MTU 8951／WireGuard 未實測；ICMP type 3 code 4 SG 放行未設；Pod 出網 MTU 測試未做 |
| R12 | 授權、法規與金流 | **部分** | `docs/legal/`（terms-of-service、privacy-policy、acceptable-use-policy、abuse-report-process 四份草稿）、`STATUS-MATRIX.md` 0.6 | 法遵草稿無 STATUS 追蹤、未經使用者核可；金流服務商「待確認」、1.47 未開始；發票流程未做 |
| R13 | 專屬節點租戶持有 root | **部分** | `hwyuan-infra/STATUS-1.25.md`（三份 dedicated launch template，validate 通過）、`hwyuan-operators/node-broker/STATUS.md`（permissions boundary＋RunInstances 限制，22 測試） | 1.27b 憑證盤點與攻擊面實測未開始；Linux Calico WireGuard「待實測」；真實 AWS／SSM／RKE2 整合未做；Lab 禁建 IAM role，boundary 無法真驗證 |
| R14 | 共用 `hwyuan.uk`（cookie tossing、釣魚連坐） | **部分** | `docs/decisions.md` 第 6 項（PSL 方向定案）、`STATUS-MATRIX.md` 0.6a（未開始） | PSL 提交待使用者確認（對外動作）；`__Host-` cookie、console 獨立 ALB 未做（1.6 未開始）；Cloudflare 委派未做（0.14，Lab 限制） |
| R15 | SSRF 與 IAM 提權 | **部分** | `hwyuan-operators/image-inspector/STATUS.md`（SSRF 守衛，45 測試）、`node-broker/STATUS.md`（boundary＋PassRole 條件，22 測試） | importer「禁止連私有網段」實際執行層（Kata Job＋crane）未做（1.36a）；permissions boundary／RunInstances 條件在真 IAM 未驗證（Lab 禁建 role）；PassRole 條件未部署 |
| R16 | 執行期外部相依（Docker Hub、金流、Google 登入） | **部分** | `hwyuan-operators/image-importer/STATUS.md`（digest 去重＋crane 命令產生，29 測試） | 實際 crane 執行、五種 registry 驗證【待實測】；上游映像帳號未建（0.5）；金流與 Google 登入「待確認」，需使用者核可 |
| R17 | 重新平衡造成中斷 | **部分** | `hwyuan-charts/charts/generic-app/STATUS-FOLLOWUP.md`（1.52 rebalance label、PDB、topologySpread 完成） | descheduler 未安裝（1.51 placeholder），「單副本不搬／每台最多驅逐 1 個／遵守 PDB」政策未實作驗證；rebalance 標籤名【推定】待與 descheduler policy 核對；介面提示未做（1.43c 佔位） |
| R18 | descheduler 與 Cluster Autoscaler 拉扯 | **未做** | `hwyuan-gitops/platform/descheduler/`、`platform/cluster-autoscaler/`（皆 placeholder） | 雙高／雙低門檻邏輯未寫；驅逐／縮減次數觀察未做；kube-scheduler 放回原節點問題與負載感知排程（2.28）未評估 |
| R19 | 真實 EC2 持續計費 | **部分** | `docs/cost-model.md`（4×t3.large ≈ $243/月、夜間縮減可省至 ≈$150/月【推定】）、`lab/teardown*.sh`（撤銷脚本存在） | 夜間排程縮減未實作；正式費用估算未定案；Lab 殘留資源靠手動 teardown（未執行） |
| R20 | 單一控制節點 | **部分** | `docs/runbooks/control-node-replacement.md`、`docs/runbooks/etcd-restore.md`（草稿）、`lab/CLUSTER-STATUS.md`（4 節點 Ready 快照） | 每小時 S3 etcd 快照未做（0.24）；cluster-reset 快速復原未演練（3.5／3.8）；kubelet 資源預留與平台元件上限未做（0.26）；3 台控制節點（2.29）未做；實際风险已浮現：control-plane DiskPressure=True（CLUSTER-STATUS） |
| R21 | Traefik 與租戶容器同節點 | **未做** | `hwyuan-gitops/platform/traefik/`（placeholder，1.5 未開始） | TLS 在 NLB 終止、Traefik 不持憑證、RBAC 禁讀 Secret 皆未部署驗證；NLB 未建；依賴的 R1／R3 緩解本身未落地 |
| R22 | API／管理介面外露、後台帳號被盜 | **部分** | `docs/EXPOSURE-SCAN.md`（3.1a 實測掃描＋SG 實查）、`hwyuan-gitops`（VAP 禁 NodePort/LB，CLI＋真機通過） | Lab 例外：NodePort 30080/30081/30090 對 0.0.0.0/0 開放（APPLY_STATE／EXPOSURE-SCAN WARN），與「公開入口只有三個」設計不符，上線前須收斂；console ALB＋WAF＋MFA 未做（1.6／1.6a）；控制節點 SG 未設「不接受網際網路入站」（Lab SG 放行 6443/9345 自本機 IP）；每日外部掃描排程未做；ALB／Traefik `/admin` 雙層拒絕未做 |
| R23 | compose 與 Kubernetes 語意不同 | **部分** | `hwyuan-operators/compose-normalizer/STATUS.md`（1.56 完成，26 測試）、`compose-converter`（17 測試＋四類報告）、`hwyuan-charts/charts/STATUS-tenant-stack.md`（sync wave、共用卷同節點） | 轉換報告仍有欄位未涵蓋（links、os:windows、ulimits）；volume-seed 單檔、dind 未接（1.59）；awesome-compose 相容性測試未做（1.64）；Argo wave 行為需真叢集實測；前端 1-D compose 部署未做（1.63） |
| R24 | 惡意 compose 檔 | **部分** | `hwyuan-operators/compose-normalizer/STATUS.md`（DoD ✅：大小上限、安全解壓、拒絕遠端 include/extends、僅相對路徑） | 正規化「在無網路的 Kata Job 內執行」的執行層未做（Kata 未安裝）；YAML 炸彈／別名展開上限值多為【推定】；對抗性樣本測試未做 |
| R25 | 公開架構圖資訊外露 | **部分** | `hwyuan-site/STATUS.md`／`STATUS-PHASE2-DOCS`（1.68：本機 /architecture.html 200、15 張 SVG、無金鑰）、`hwyuan-site/site/architecture.html` | 未上線部署（CloudFront 被 Lab 拒、1.67 自動部署未做）；「圖中無帳號 ID／IP／金鑰」未做正式掃描確認；撤下流程（刪档再部署）未驗證 |

## 總覽

- **已做（DoD 達成）**：0 條（R1 最接近，但准入政策尚未在真叢集 enforcing）。
- **部分**：19 條（R1、R3、R5、R7、R8、R9、R11、R12、R13、R14、R15、R16、R17、R19、R20、R22、R23、R24、R25——其中 R12 與 R25 偏文件／頁面層）。
- **未做**：6 條（R2、R4、R6、R10、R18、R21）。
- 共同缺口：(1) 准入政策（Kyverno／VAP）只有 CLI／局部真機證據，未在完整部署的叢集 enforcing；(2) Kata 未安裝，所有 tenant 隔離的「執行層」驗證（R1、R2、R15、R24）都卡住；(3) Learner Lab 禁建 IAM role／CloudFront，R13、R15、R25 的正式驗證需換帳號。
