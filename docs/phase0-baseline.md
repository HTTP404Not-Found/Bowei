# Phase 0 基線紀錄（任務 0.2–0.5）

> 文件：`docs/phase0-baseline.md`（新建）
> 日期：2026-12-16（Asia/Taipei）
> 依據：`tasks.md` v0.11 第 24–31 行（任務 0.2–0.5 之 DoD）
> 資料來源：
> - _aws-preflight.md（外部暫存檔、無 repo 副本；AWS Learner Lab 唯讀能力盤點：DryRun、服務可用性）
> - `lab/DEPLOY_STATE.md`（實際部署的 AMI／機型／RKE2 版本與驗證輸出）
> - `docs/decisions.md`（開工參數決策表 v0.1）
> 狀態標記：**已實測**＝本次有工具輸出佐證；**未實測**＝受限或尚未執行，不得視為完成。

---

## 0.2 驗證 Region 機型供應

### DoD（tasks.md 第 24–25 行）
選定 Region 3 個 AZ 都有可巢狀虛擬化的 Intel 機型、目標 GPU 機型、Graviton 機型、Windows Server 2022 AMI；記錄於 decisions.md。

### 本次實際查到（已實測）
- **Region**：僅 `us-west-2` 可用（Learner Lab 限制；decisions.md §一）。該 Region 有 4 個可用區（us-west-2a/b/c/d），滿足「3 個 AZ」需求。
- **巢狀虛擬化 Intel 機型**（`run-instances --dry-run` 實測，Ubuntu 24.04 amd64 AMI `ami-07c8d811e6ed3823c`）：
  - ✅ ALLOWED：`t3.medium`、`t3.large`、`m5.large`、`c5.large`、`m6i.large`、`m7i.large`、`m8i.large`
  - ❌ DENIED：`t3.xlarge`、`m5.xlarge`、`c5.xlarge`、`m8i.xlarge`、`g4dn.xlarge`（全部被 `Pvoclabs2` identity policy explicit deny，`UnauthorizedOperation`）
  - 巢狀虛擬化（Intel VT-x / KVM）：**2026-12-16 依實測更正（WORKPKG-GN）**。原敘述「t3、m5、m6i、m7i、m8i 世代均支援」有誤；`describe-instance-types` 的 `ProcessorInfo.SupportedFeatures` 實測（us-west-2，見 `lab/KATA-KVM-OPTIONS.md` §3.1、`docs/WORKPKG-CX.md` §2.2）：**t3、m5、c5、m6i 不支援 NV**（SupportedFeatures 為空）；僅 **m7i、m8i**（及 c7i／c8i／r7i／r8i／i7i／x8i 機群）支援。**DryRun 通過 ≠ 支援 NV**：t3.large DryRun 通過但實機無 `/dev/kvm`、無 `vmx`（WORKPKG-AV）。Lab 尺寸上限（≤ large）內 NV 支援機型共 18 型，僅 `m7i.large`、`m8i.large` 有 DryRun ALLOWED 記錄。**未逐機型做嵌套虛擬化開機實測**（唯讀限制，僅 DryRun）。
- **GPU 機型**：❌ `g4dn.xlarge` 被 explicit deny → **GPU 方案在 Learner Lab 內無法驗證**。
- **Graviton 機型**：✅ `t4g.medium`、`t4g.large`、`c6g.large`、`c7g.large` DryRun 通過（需 arm64 AMI `ami-04b89bf604c0781ec`；用 amd64 AMI 時回 `InvalidParameterValue`，屬架構不符、非權限問題）。
- **Windows Server 2022 AMI**：**未實測**——preflight 未搜尋 Windows AMI，也未 DryRun Windows 執行個體。decisions.md §一原即標「不確定」。〔WORKPKG-UA13 補測（2026-12-17）：`describe-images`（filter `*Windows_Server-2022*Base*`）回 147 張；最新 **`ami-05f22be9d69060583`**＝`TPM-Windows_Server-2022-English-Full-Base-2026.12.10`（Public=true）；DryRun × `m7i.large`／`t3.large` 均 **ALLOWED**。實際開機未測〕
- 每 AZ 機型供應：DryRun 結果未區分 AZ（未指定 placement）；實際部署時 4 台節點落在 2a/2b/2c 三個 AZ 均成功啟動（DEPLOY_STATE.md），間接證明三 AZ 皆有 t3 級供應。〔WORKPKG-UA13 補測（2026-12-17）：`--placement AvailabilityZone=us-west-2a/b/c/d` × `m7i.large`（Ubuntu `ami-07c8d811e6ed3823c`）DryRun **四 AZ 全 ALLOWED**，正式記錄每 AZ 供應（`decisions.md` §七.1）〕

### 與計畫的差異（Learner Lab 限制）
- 原規劃控制節點 `m8i.2xlarge`、工作節點 `m8i.xlarge` → **全部不可用**，降級為 `m6i.large`／`t3.large` 等級（decisions.md §三）。
- GPU 方案（專屬 GPU 方案）無法在 Learner Lab 驗證，需正式帳號。
- xlarge 以上一律被 deny；large/medium 全允許。

### 待補事項
- [x] Windows Server 2022 AMI **可用性**（DryRun）——UA13 2026-12-17 已補：`ami-05f22be9d69060583` × m7i.large／t3.large ALLOWED；「可啟動性」（實際開機）仍待補（需啟動執行個體，非文件包範圍）。
- [ ] 巢狀虛擬化逐機型開機驗證（至少一台 **m7i.large 或 m8i.large**＋`--cpu-options "NestedVirtualization=enabled"` 開機後 `grep -c vmx /proc/cpuinfo`；m6i.large 不支援 NV，不適用此驗證）。
- [x] DryRun 加 `--placement AvailabilityZone=us-west-2a/b/c/d` 逐 AZ 重測——UA13 2026-12-17 已完成：四 AZ × m7i.large 全 ALLOWED（`decisions.md` §七.1）。
- [x] 將本節結果回填 decisions.md——WORKPKG-LK §六.1 已回填；UA13 §七.1 補 Windows AMI／逐 AZ 兩項（2026-12-17）。

---

## 0.3 RKE2 細節定案 `[待實測]`

### DoD（tasks.md 第 26–27 行）
從 stable channel 選定 patch 版（≥ v1.37.2+rke2r1，才能用 `cloud-provider-name: external` 自動停用內建 CCM）；實測並記錄：bootstrap token 是否只能加入 agent、etcd-s3 能否只靠 instance profile、`rke2-calico` values 路徑、`system-default-registry` 指向 ECR 的格式與認證、NodeRestriction 已在 kube-apiserver 參數中、`service-account-issuer` 改為 S3 URL 後叢集正常。

### 本次實際查到（已實測部分）
- **實際部署版本**：`v1.37.3+rke2r1`（≥ v1.37.2+rke2r1 門檻，符合）——`kubectl get nodes` 實測輸出，4 台全 Ready（DEPLOY_STATE.md〈最終驗證〉）。
- **實際拓撲**：1 台 control（`i-089739bd5c907ece9`，us-west-2c，rke2-server）＋ 3 台 worker（us-west-2a/2b/2c，rke2-agent），與計畫 0.20「1 控制＋3 工作」一致。
- **CNI**：實際用 `rke2-canal`（4 台全 2/2 Running），**非計畫的 rke2-calico**——偏離原規劃。
- **kube-apiserver 參數**：本次部署未設 `cloud-provider-name: external`、未設自訂 `service-account-issuer`；control 僅 tls-san 指向公網 IP。DEPLOY_STATE.md 記錄兩個坑：IMDS 在 userdata 階段回空、`node-external-ip` 導致 ClusterIP 不通（已移除 node-external-ip 修正）。
- **etcd-s3／instance profile**：未實測（本次未啟用 etcd-s3 備份）。
- **system-default-registry → ECR**：未實測。
- **NodeRestriction**：未查驗（未擷取 kube-apiserver 參數清單）。
- **bootstrap token 只能加入 agent**：未實測（本次 worker _join 用 agent token，未測試 server token 行為）。

### 與計畫的差異（Learner Lab 限制）
- Learner Lab 不能建 IAM role → etcd-s3 若需自訂 role 不可行，只能靠預建 `LabRole`（preflight §3 simulate：iam:CreateRole = implicitDeny）。
- 無私有子網路／NLB（0.21 未做），worker 直連 control 公網 IP 9345，與計畫「一律經內部 NLB」不同。
- 4 台節點全部使用公網 IP＋SG 僅對本機 IP 開 6443/9345，屬驗證環境特例，非正式架構。

### 待補事項
- [ ] 逐項實測 DoD 六個子項（bootstrap token 語意、etcd-s3＋instance profile、calico values 路徑、system-default-registry ECR 格式與 credential provider 認證、NodeRestriction 參數、service-account-issuer S3 URL）。
- [ ] 評估是否改用 rke2-calico（或記錄偏離理由）。
- [ ] 記錄 stable channel 選版程序與鎖定版策略（搭配 0.20a AMI 烘焙）。

---

## 0.4 AWS 帳號基線

### DoD（tasks.md 第 28–29 行）
root MFA、IAM Identity Center 管理員、CloudTrail、AWS Budgets 告警；Service Quotas 檢查（NLB 數量、EC2 vCPU、Elastic IP、ACM 憑證數、每 NLB 憑證數）。

### 本次實際查到（已實測部分）
- **帳號身分**：`arn:aws:sts::175827184138:assumed-role/voclabs/user3871534=112021004@live.asia.edu.tw`（`sts get-caller-identity` 實測）——Learner Lab 角色制，非正式帳號。
- **IAM 現況**：0 個 user、24 個 role（含預建 LabRole）、2 個 instance profile（`LabInstanceProfile`、`EMR_EC2_DefaultRole`）（preflight §1、§3）。
- **CloudTrail**：CloudWatch Logs `describe-log-groups` 回空 list → **無任何 log group，CloudTrail 未啟用**（preflight §3）。GuardDuty `list-detectors` 回空 → 未啟用。
- **Service Quotas 查詢**：❌ `service-quotas get-service-quota` 回 `AccessDeniedException` → **NLB／vCPU／EIP／ACM 配額無法從 API 讀取**（preflight §3）。
- **EC2 account attributes**：`describe-account-attributes` 回 `null`（無特別 limit）；vCPU 上限無法確認，先前 lab 經驗值 9 instances／32 vCPU 屬【推定】，本次未實測。
- **IAM Identity Center**：未查驗（preflight 未測 `sso-admin`／`sso-directory`）。
- **AWS Budgets**：未查驗（preflight 未測 `budgets` API）。
- **root MFA**：Learner Lab 角色制下無 root 登入概念，無法套用此項。

### 與計畫的差異（Learner Lab 限制）
- 0.4 的根帳號治理項（root MFA、Identity Center、CloudTrail、Budgets）**全部不適用於 Learner Lab**：帳號由 Lab 託管、無 root 存取、Service Quotas 與 CloudTrail 相關 API 被拒或未啟用。
- 此基線項應移至**正式帳號**執行；Learner Lab 內僅能記錄「不可行」證據。

### 待補事項
- [ ] 正式帳號上完成：root MFA、IAM Identity Center 管理員、組織级 CloudTrail、Budgets 告警。
- [ ] Learner Lab 內改以其他方式記錄配額現況（如 `describe-instances` 間接推算、或於正式帳號執行 `service-quotas` 查詢）。
- [ ] 補測 `sso-admin list-accounts`、`budgets describe-budgets`（預期被拒，留证据）。

---

## 0.5 映像上游帳號與權杖

### DoD（tasks.md 第 30–31 行）
Docker 付費帳號的 PAT 權限只給 Repo Public Read-only，存入 `ecr-pullthroughcache/docker-hub`；GHCR 機器人帳號（沒有任何私有 package）的 PAT 存入 `ecr-pullthroughcache/ghcr`；GitLab、Azure CR、Chainguard 視需要比照。

### 本次實際查到
- **無任何實測結果**：本任務為外部帳號（Docker Hub、GHCR 等）設定，與 AWS 帳號無關；preflight 與 DEPLOY_STATE 均未涵蓋。
- **前置決策未定案**：decisions.md 第 14 項「Docker 訂閱等級（Team／Business）」狀態為**待使用者確認**；第 15 項前端框架亦待確認（不影響本項）。
- **金鑰管理路徑未定**：計畫要求存入 Secrets Manager（`ecr-pullthroughcache/*`），但 Learner Lab 內 `secretsmanager list-secrets` 回空（可讀），建立未實測（preflight §3、§4 判定「可試」）。〔WORKPKG-UA13 註（2026-12-17）：`list-secrets` 現回 **5 筆既存 secret**（`rds!db-28770060-…`、`hwyuan/cloudflare-dns-token`、`hwyuan/cognito-ops-admin-client`、`hwyuan/traefik-admin-basic-auth`、`hwyuan/eso-iy-test`；**只列名稱、內容未讀**）——存放端可讀已證、且其他工作包已寫入成功（寫入路徑可用之間接證據）；`ecr-pullthroughcache/docker-hub` **尚不存在**（Docker 訂閱等級待 owner 拍板，PAT 未建）——0.5 標「**待處理**」〕

### 與計畫的差異（Learner Lab 限制）
- 本任務本身不受 Learner Lab 限制（外部帳號），但**存放端（AWS Secrets Manager）在 Learner Lab 未實測可寫**；且 0.15 ECR pull-through rules 尚未建立，PAT 尚無消費端。

### 待補事項
- [ ] 使用者拍板 Docker 訂閱等級（Team／Business）後建立帳號。
- [ ] 建立 Docker Hub PAT（權限限縮 Repo Public Read-only）與 GHCR 機器人帳號（確認無私有 package）PAT。
- [ ] 確認 Learner Lab Secrets Manager 可寫後存入 `ecr-pullthroughcache/docker-hub`、`ecr-pullthroughcache/ghcr`（**不在本文件記錄金鑰內容**）。
- [ ] GitLab／Azure CR／Chainguard 依 0.15 實際要建的 pull-through rules 決定是否需要。

---

## 總結

| 任務 | 完成度 | 關鍵事實 |
|---|---|---|
| 0.2 Region 機型 | 部分完成 | us-west-2 四 AZ；large/medium＋Graviton 可用；xlarge／GPU 全被 deny；NV 支援僅 m7i／m8i 等（2026-12-16 已依實測更正，WORKPKG-GN）〔UA13 2026-12-17：Windows AMI＋逐 AZ 已 DryRun 補測閉環（§七.1）；剩 NV 開機實測〕 |
| 0.3 RKE2 細節 | 部分完成 | v1.37.3+rke2r1 實測 4 台 Ready；DoD 六個子項均未逐項實測；實際用 canal 非 calico |
| 0.4 帳號基線 | 不適用（Learner Lab） | 無 root／CloudTrail／Service Quotas 查詢被拒；需正式帳號執行 |
| 0.5 上游帳號 | 未開始（待處理） | 外部帳號＋Docker 訂閱等級待使用者拍板〔UA13 2026-12-17：Secrets Manager 存放端可讀已證（5 筆既存）；`ecr-pullthroughcache/docker-hub` 尚無〕 |

> 本文件為基線紀錄，所有【推定】值與「未實測」項目不得視為已驗證。正式環境執行前需逐項回填。