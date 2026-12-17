# Phase 0 覆蓋率表（0.1–0.28）

> 日期：2026-12-16（Asia/Taipei）
> 範圍：hwyuan-cloud-plan v0.11 `docs/tasks.md` Phase 0 全部 32 項（含 0.6a、0.14a、0.19a、0.20a）。
> 狀態定義：**完成**＝DoD 達成且有證據；**部分**＝主體已做但有缺口；**未開始**＝無交付物；**本機無法**＝Learner Lab 權限禁止，需正式帳號。
> 主要依據：`STATUS-MATRIX.md`（2026-12-16 第二輪，含本機 kubectl／AWS API 唯讀重驗）、`docs/phase0-baseline.md`、`docs/decisions.md`、`docs/IAC-STATE.md`、`docs/STATUS.md`、`lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`、_aws-preflight.md（外部暫存檔、無 repo 副本）。

## 覆蓋率表

| id | 標題 | 狀態 | 證據檔 | 缺口 |
|---|---|---|---|---|
| 0.1 | 確認開工參數 | 部分 | docs/decisions.md；docs/STATUS.md | decisions.md 26 項草稿完成（≥18 要求已滿足），但多項「待使用者確認」或【推定】，未拍板前不算 DoD 完成 |
| 0.2 | 驗證 Region 機型供應 | 部分 | docs/phase0-baseline.md §0.2；_aws-preflight.md | DryRun 實測 large/medium＋Graviton 允許、xlarge／GPU 被拒；Windows AMI 未測、未逐 AZ 記錄、未回填 decisions.md |
| 0.3 | RKE2 細節定案 | 部分 | lab/DEPLOY_STATE.md；docs/phase0-baseline.md §0.3 | 版本實測通過（v1.37.3+rke2r1，4 台 Ready）；DoD 六個子項（bootstrap token、etcd-s3、calico values、system-default-registry、NodeRestriction、service-account-issuer）未逐項實測；實際用 rke2-canal 非 calico |
| 0.4 | AWS 帳號基線 | 本機無法 | docs/phase0-baseline.md §0.4；_aws-preflight.md | root MFA／Identity Center／CloudTrail／Budgets 不適用 Learner Lab；Service Quotas API 被拒；僅帳號盤點已實測，需正式帳號執行 |
| 0.5 | 映像上游帳號與權杖 | 未開始 | docs/phase0-baseline.md §0.5 | Docker 訂閱等級待使用者拍板；PAT 未建、Secrets Manager 存放未實測；0.15 pull-through rules 未建（無消費端） |
| 0.6 | 法遵與條款草稿 | 未開始 | docs/STATUS.md | 條款草稿無 STATUS；docs/STATUS.md 僅標「對外動作需使用者確認」 |
| 0.6a | Public Suffix List 申請 | 未開始 | docs/STATUS.md | PSL 提交屬對外動作，列為待使用者確認 |
| 0.7 | 建立 GitHub repos | 未開始 | hwyuan-gitops/STATUS.md | 各 repo 骨架未 push（STATUS 註記「尚未 push」） |
| 0.8 | Terraform state bootstrap | 部分 | hwyuan-infra/STATUS.md；docs/IAC-STATE.md | lab/versions.tf 僅保留 S3 backend 註解；無任何 tfstate，state 未初始化 |
| 0.9 | GitHub OIDC 與 IAM 角色 | 本機無法 | hwyuan-infra/STATUS.md；_aws-preflight.md | `iam:CreateRole` simulate=implicitDeny；只能沿用 LabRole／LabInstanceProfile，OIDC 角色建不了 |
| 0.10 | Terraform CI | 未開始 | — | 無 CI workflow、無 STATUS 檔 |
| 0.11 | VPC 模組 | 部分 | hwyuan-infra/STATUS.md | modules/network 程式碼已寫（3 AZ、NAT×3、Flow Logs）；未 apply、「destroy 後可重建」未實測 |
| 0.12 | VPC endpoints | 部分 | hwyuan-infra/STATUS.md | S3 gateway＋interface endpoints 程式碼已寫；費用待估、未 apply |
| 0.13 | 安全群組與 NACL | 部分 | hwyuan-infra/STATUS.md；docs/IAC-STATE.md | 節點 SG／NLB SG／NACL 已寫；〈介面定義 8〉完整規則細目未逐條對應；實際 Lab SG 為 CLI 堆疊、不在 Terraform 內 |
| 0.14 | DNS：Cloudflare 委派給 Route 53 | 未開始 | hwyuan-infra/STATUS.md | 需 Cloudflare provider 與 API token；Route 53 hosted zone 可建性不確定（simulate allowed 但 SCP 不評估），超出 Lab 範圍 |
| 0.14a | ACM 憑證 | 未開始 | hwyuan-infra/STATUS.md | 依賴 0.14，未做 |
| 0.15 | ECR | 部分 | hwyuan-infra/STATUS.md；docs/IAC-STATE.md；lab/AWS_RESOURCES.md | 模組已寫（scan/IMMUTABLE/KMS/lifecycle＋可選 pull-through）；8 條 pull-through rules 與 template 未完整；Lab 實建 backend／frontend 兩 repo，但模組命名（單一 `hwyuan-portal`）與實際不符 |
| 0.16 | S3 buckets | 部分 | hwyuan-infra/STATUS.md；lab/AWS_RESOURCES.md | 模組已寫；etcd 快照／Loki／IRSA bucket 未逐一建；Lab 實建 `hwyuan-lab-artifacts`（AES256），與程式碼 `hwyuan-lab-logs`（KMS）不同資源 |
| 0.17 | RDS PostgreSQL | 部分 | hwyuan-infra/STATUS.md；lab/RDS-STATE.md | 程式碼已寫（PG16、gp3、加密）；未 apply；實際 Lab RDS 為 18.3／db.t3.micro／gp2，與程式碼多處不符；multi_az 預設 false（正式環境應改 true）；instance class 可建性未實測 |
| 0.18 | Cognito | 部分 | hwyuan-infra/STATUS.md；lab/AWS_RESOURCES.md | 租戶池模組已寫；Lab 實建 `hwyuan-tenants` 池＋no-secret client，但模組名與 auth 模式（OAuth vs SRP）不符；Google 联合登入【待確認】、營運者池未做 |
| 0.19 | IAM 節點角色 | 本機無法 | hwyuan-infra/STATUS.md；_aws-preflight.md | Lab 禁止 `iam:CreateRole`；無 per-node 最小權限，只能共用 LabRole＋LabInstanceProfile |
| 0.19a | SNS 告警主題 | 部分 | hwyuan-infra/STATUS.md；lab/AWS_RESOURCES.md；docs/IAC-STATE.md | 模組已寫（platform-alerts、abuse-alerts）；Lab 實建 `hwyuan-platform-alerts`，但模組名無前綴、abuse-alerts 不存在；訂閱與送達驗證未做 |
| 0.20 | 控制節點 Launch Template、etcd 資料卷與 user-data | 部分 | lab/DEPLOY_STATE.md | Lab 簡化部署：控制 EC2 直接啟動＋userdata（rke2-server、tls-san）；Launch Template／etcd 資料卷／Terraform 版未做 |
| 0.20a | EC2 Image Builder AMI 管線 | 未開始 | — | 無交付物；AMI 仍用 Ubuntu 24.04 公開 AMI（`ami-07c8d811e6ed3823c`） |
| 0.21 | 內部 NLB（9345 + 6443） | 未開始 | _aws-preflight.md | ELBv2 可讀、建立未實測；worker 現直連 control 公網 IP 9345，無內部 NLB |
| 0.22 | 控制節點 ASG（大小 1）並啟動叢集 | 未開始 | — | 控制節點為手工 EC2，無 ASG |
| 0.23 | 控制節點自動復原驗證 | 未開始 | — | 無 ASG 即無復原可驗（依赖 0.22） |
| 0.24 | etcd 快照上傳 S3 | 未開始 | docs/phase0-baseline.md §0.3 | etcd-s3 未啟用；bucket 亦未建（屬 0.16 缺口） |
| 0.25 | Calico 驗證 | 未開始 | lab/DEPLOY_STATE.md | 4 台 Ready 且 demo 跨節點連通（間接證明 CNI 可用），但實際用 rke2-canal；vxlanMode／MTU 8951／deny-all／WireGuard 未實測 |
| 0.26 | 控制節點資源保護與平台元件放置 | 未開始 | — | 無交付物 |
| 0.27 | aws-cloud-controller-manager | 未開始 | docs/phase0-baseline.md §0.3 | 部署未設 `cloud-provider-name: external`，CCM 未安裝 |
| 0.28 | node-attestor（控制節點與工作節點） | 部分 | hwyuan-operators/STATUS.md | Attest() 決策邏輯＋12 單元測試完成；manifest 僅範例（image 佔位）、未 apply、IAM 綁定未做 |

## 統計

| 狀態 | 數量 | 項目 |
|---|---|---|
| 完成 | 0 | — |
| 部分 | 14 | 0.1、0.2、0.3、0.8、0.11、0.12、0.13、0.15、0.16、0.17、0.18、0.19a、0.20、0.28 |
| 未開始 | 15 | 0.5、0.6、0.6a、0.7、0.10、0.14、0.14a、0.20a、0.21、0.22、0.23、0.24、0.25、0.26、0.27 |
| 本機無法 | 3 | 0.4、0.9、0.19 |

> 精確統計（以表列逐項點算，共 32 項）：**完成 0｜部分 14｜未開始 15｜本機無法 3**。

## 備註

- **與 STATUS-MATRIX 的差異**：矩陣把 0.4 記「部分」（帳號盤點已實測）；本表依 phase0-baseline.md §0.4 的結論「全部不適用於 Learner Lab、需正式帳號執行」記「本機無法」。两者取一可，建議以矩陣口徑為準時改回「部分（僅盤點）」。
- **0.3／0.25 關聯**：Lab 叢集實為 rke2-canal；0.3 的 DoD 以 calico 為前提，故即使版本已實測，Calico 相關子項仍屬缺口。
- **IaC 現況**：docs/IAC-STATE.md 顯示 Terraform 從未 apply、0 項資源被 state 接管；0.11–0.19a 的「部分」多指程式碼骨架，非已部署。
- 本文件依規則不記錄任何金鑰內容。
