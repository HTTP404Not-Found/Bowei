# 工作包 W2 — UA6 残項目（0.28／1.27a／1.26／1.36a）

> 2026-12-17。承接 `WORKPKG-UA6.md` 四項「待處理」（Lab session 撤銷期間擱置）。
> 環境：`AWS_PROFILE=hwyuan`、`KUBECONFIG=lab/kubeconfig.yaml`、region us-west-2、
> account 175827184138、Lab 已重開（5 節點 Ready、RKE2 v1.37.3-rke2r1）。
> 規則：只動 `hwyuan-operators/**`（本文件除外）；不刪不搬檔；未改 STATUS-MATRIX.md；
> 未寫入任何金鑰；同一失敗未超過 3 次即標「待處理」；繁體中文。

## 總覽

| 項目 | UA6 狀態 | W2 結果 | 證據 |
|---|---|---|---|
| 0.28 node-attestor manifest apply | ⏸ 待處理 | ✅ **完成**（含真實 SNS 告警實收） | mirror pod Running＋pod 日誌＋SQS 實收訊息 |
| 1.27a 登錄表 S3 持久化 | ⏸ 待處理 | ✅ **完成** | bucket＋E2E PASS＋82 tests＋0.28 執行期真实讀取 |
| 1.26 真實部署 | ⏸ 待處理 | ◐ **部分**：LabRole 替代**可行**（EC2 啟動層實測）；IAM 建角路徑仍 implicitDeny → 完整 DoD 待處理 | 真实 RunInstances running→terminated（全清場） |
| 1.36a 私有 registry | ⏸ 待處理 | ⏸ **待處理**（無 PAT，外部依赖）；私有 ECR crane 路徑已補證 | crane manifest／digest／config 自私有 ECR 拉取成功 |

---

## 0.28：node-attestor static pod 真實部署 ✅

### 做了什麼

1. **補齊部署層**（UA6 標記「無 func main／Dockerfile」的缺口）：
   - `node-attestor/cmd/node-attestor/main.go`（452 行）：aws-sdk-go-v2 真实綁定
     （`ec2:DescribeInstances`、`sns:Publish`、`s3:GetObject` 讀登錄表）；
     flags `--api-server`／`--token-file`／`--ca-file`／`--interval`；
     `ParseProviderID` → EC2 查证实例 → 登錄表比對 → `Attest` 決策 →
     通過 patch Node 標籤／不通過送 SNS 告警。
   - `node-attestor/Dockerfile`：alpine certs stage → scratch、`USER 65534:65534`；
     本機 `GOOS=linux GOARCH=amd64 CGO_ENABLED=0` 交叉編譯＋`docker build --platform linux/amd64`。
   - **ECR push**：`175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan/node-attestor:w2`，
     digest `sha256:4e01337ee9ecbcff26582ff6566040acbb4c6caa046d6800dc2821a5b6f102dd`。
2. **集群側資源**（kube-system）：RBAC 三件（SA／ClusterRole／ClusterRoleBinding
   `node-attestor`，最小權限只讀寫 Node）＋ secret `node-attestor-token`
   （service-account-token 型，token controller 自动填 `token`／`ca.crt`，
   SA UID `5321c63d-38df-4a15-b744-1308c78e2d6d`）。
3. **static pod 落地**（控制節點 `i-089739bd5c907ece9`，经 SSM `AWS-RunShellScript`）：
   - `/var/lib/rancher/rke2/agent/pod-manifests/node-attestor.yaml`（RKE2 static pod 目錄，實測確認）；
   - `/etc/node-attestor/config.yaml`＋`/etc/node-attestor/sa/{token,ca.crt}`
     （hostPath 预置，`chown 65534:65534`、`chmod 600/700`，容器 nonroot 可讀）；
   - 映像預拉：`docker save`（9.2MB tar.gz）→ S3 `hwyuan-node-broker/tmp/` →
     presigned URL（1h 效期，不落 repo）→ 節點 `ctr -n k8s.io images import`
     （socket `/run/k3s/containerd/containerd.sock`）→ digest 比对通過。

### 踩坑記錄（kubelet static pod 三限制，全部實測）

| 限制 | kubelet 錯誤 | 解法 |
|---|---|---|
| 不得引用 `serviceAccountName` | `static pods may not reference serviceaccounts` | 移除；SA token 改 hostPath 挂载 |
| 不得引用 secret volumes | `static pods may not reference secrets` | volumes 改 hostPath `/etc/node-attestor/` |
| **不得引用 `imagePullSecrets`**（同一錯誤字樣） | `static pods may not reference secrets` | 節點 `ctr import` 預拉＋`imagePullPolicy: IfNotPresent` |

教訓：`imagePullSecrets` 也属「reference secrets」檢查範圍——第一次只移
serviceAccountName 時仍被拒，kubelet.log（`/var/lib/rancher/rke2/agent/logs/kubelet.log`，
每 5s 重試）定位。另：Hermes 終端遮罩器會把 `$(aws …)` 类指令替换为 `***` 造成
syntax error，凭據處理一律改 python `subprocess` 内部完成。

### 验证（全通過）

- `kubectl get pods -n kube-system -l app=node-attestor` →
  **`node-attestor-ip-172-31-8-178  1/1  Running`**（mirror pod）。
- pod 日誌（每 60s 一輪）：`登錄表：hwyuan-node-broker/registrations.json`
  （**1.27a 联动实证**）→ 5 節點全數 `拒絕驗證（critical/invalid-provider-id）`
  （providerID `rke2://…` 不符 `aws:///<zone>/<instance-id>`，即 Lab 手動加入節點）→
  `本輪完成：5 節點，通過 0，拒絕 5（告警已送 …node-attestor-alerts）`。
- **SNS 告警實收**：建 SQS queue＋显式 policy Allow `sns:SendMessage`（CLI 訂閱不會
  自动加 policy，前兩次收不到訊的原因）→ 收到真实訊息：
  `Subject: node-attestor invalid-provider-id ip-172-31-0-41`、
  `Message: {"Severity":"critical","Type":"invalid-provider-id",…}`（00:19:04Z）。
  驗證後.unsubscribe＋delete queue 清場。
- **DoD「ASG 外手動加入的 EC2 不會被標記」**：`kubectl get nodes -L` →
  控制節點 pool 標籤空、4 worker 維持 `shared`（Lab 既有標籤），attestor 未加任何
  `node-restriction.kubernetes.io/` 標記。✅
- `go test ./node-attestor/... -count=1` ok；`go vet` 通過。

### 残留（待處理）

- 正向路徑（ASG＋LT＋AMI 全符合 → 標記通過＋移除 startup taint）未實測：
  Lab 無 `tag:project=hwyuan` 的 ASG／可用 LT（`hwyuan-dedicated-x86` DefaultVersion=null），
  且建角被拒（見 1.26）。拒绝路徑（本輪実測）已覆盖 DoD 的告警側。
- `kube-system/ecr-pull` secret（本輪為 pull 而建，v4 manifest 已不引用）保留未刪
  （規則：不刪檔／資源）；`hwyuan-node-broker/tmp/node-attestor-w2.tar.gz`（9.2MB）
  保留作为映像传递軌跡。

---

## 1.27a：登錄表 S3 持久化 ✅

（詳見 `../node-broker/STATUS.md` W2 節；此為摘要）

- 新增 `node-broker/node_broker/registry_s3.py`（`S3RegistrationStore`，與記憶體版
  `registry.py` 同介面，走 `broker.py` 既有注入插槽，零侵入）；
  `node_broker/errors.py` 加 `S3UnavailableError`；
  `tests/test_registry_s3.py` 10 測試；`scripts/s3_registry_e2e.py` E2E。
- **資源**：bucket `hwyuan-node-broker` 建立；正式 key `registrations.json`
  ＝`{"registrations": []}`（22 bytes）。
- **验证**：E2E（真 boto3、独立 key、测後清場）**RESULT: PASS**；
  `pytest tests/` **82 passed**；0.28 attestor 執行期真实讀取同一 key（上行日誌為證）。
- **残留（待處理）**：强一致多寫者需 DynamoDB（現行 single-writer＋lock 假设已標明）；
  node-broker 常駐部署無 CLI／`main` 实例化點（部署層缺口，屬 1.26 範疇）。

---

## 1.26：真實部署 — LabRole 替代可行性定性 ◐

### 問題

UA6 待處理：「IAM 建角被拒；LabRole 替代可行？」node-broker 設計上须
`iam:CreateRole` 建 `tenant-<租戶>` 角色＋`iam:PassRole` 給 RunInstances。

### 權限実測（voclabs／LabRole 双重）

| 動作 | 結果 |
|---|---|
| `iam:CreateRole` | **implicitDeny**（voclabs 与 LabRole 皆拒） |
| `iam:PassRole` | **implicitDeny** |
| `ec2:RunInstances`／`CreateSecurityGroup`／`CreateTags` | allowed |
| `autoscaling:CreateAutoScalingGroup`／`sqs:*`／`s3:CreateBucket`／`ecr:*` | allowed |

### LabRole 替代：真实 launch 測試（回答「可行？」）

不建角、直接用既有 `LabInstanceProfile` 走完整啟動鏈：

1. `ec2:CreateSecurityGroup w2-probe-…` → `sg-0a744ceb08f15d980`（tag project=hwyuan）；
2. `ec2:RunInstances`（`ami-09233953b3b64def8`、t3.micro、
   `--iam-instance-profile Name=LabInstanceProfile`、控制節點同款 subnet）→
   **`i-0637abd5a9405ddfa` 真实到達 `running`**，describe 确认
   `Profile: arn:aws:iam::175827184138:instance-profile/LabInstanceProfile`；
3. `terminate-instances` → `running→shutting-down`→`terminated`；
4. `delete-security-group` 清場。**PROBE-CLEANED，無費用残留。**

### 結論

- **EC2 啟動層：LabRole 替代可行**（不需 PassRole、不需建角，实例直接带
  LabInstanceProfile 启动；attestor 所需 `ec2:DescribeInstances`／`sns:Publish`／
  `s3:GetObject` LabRole 皆 allowed → 0.28 正是靠它运行）。
- **租戶隔离層：不可行**——node-broker 的 `tenant-<租戶>` 专属角色设计依赖
  `CreateRole`＋`PassRole`，Lab 全拒 → **完整 DoD（多租戶角色隔离）標「待處理」**，
  需非 Lab 環境（真实账号 IAM 权限）补测。
- 附帶實測：账号内無 `tag:project=hwyuan` 的既有 SG；LT `hwyuan-dedicated-x86`
  無 SecurityGroupIds／IamInstanceProfile、DefaultVersion=null → 直接以 LT 啟動
  的路徑在 Lab 不可用（需自建 SG＋显式 profile，本輪 probe 已证此替代链可行）。

---

## 1.36a：私有 registry ⏸ 待處理（無 PAT）＋私有 ECR 補證

### 为什么待處理

DoD 残差为「私有 Docker Hub／私有 GHCR」——两者都需租戶提供 PAT
（`docker.io` private repo／`ghcr.io` private package 的 pull token）。
Lab 環境無任何 PAT，且規則明記「**不猜密码**」→ 无法自造凭據验证，標「待處理」。

### 本輪補證：私有 registry（ECR）crane 路徑已通

用本輪自建私有 ECR repo（`hwyuan/node-attestor`，IAM token auth、無長效密码）
以 `gcrane v0.20.7` 实測（image-importer 同款工具链）：

- `gcrane manifest <ECR>@sha256:4e01337e…` → 回傳 OCI index（schemaVersion 2）✅
- `gcrane digest <ECR>:w2` → `sha256:4e01337e…f102dd`（与 push digest 一致）✅
- `gcrane config <ECR>@sha256:4e01337e…` → 真实拉取 config blob
  （`architecture: amd64`、`User: 65534:65534`）✅

備注：`gcrane auth login` 對 ECR 报
`registries must be valid RFC 3986 URI authorities`（gcrane 不认 ECR 端點格式），
但 go-containerregistry 的 AWS credential chain 自动完成 ECR token auth，
manifest／digest／config 全部成功——即「私有 registry＋IAM token」路徑在
crane 層已验证；Docker Hub／GHCR 私有 repo 的 PAT 路径仍缺外部凭據。

### 残留（待處理）

- 私有 Docker Hub／私有 GHCR 各一次真实 pull（需租戶 PAT）。
- Kata Job 內 crane 检视（`lab/kata-ja-build/**` 素材；该目录在 `hwyuan-operators/`
  之外，本包只读未改）。
- 自架 registry＋自簽 CA（UA6 記 smoke 已覆蓋，未重測）。

---

## 改了哪些檔（全在 `hwyuan-operators/**`）

| 檔案 | 变更 |
|---|---|
| `go.mod`／`go.sum` | ＋aws-sdk-go-v2（config／ec2／sns／s3）、yaml.v3 |
| `node-attestor/cmd/node-attestor/main.go` | **新增**（452 行，`func main`＋真实 AWS 绑定） |
| `node-attestor/cmd/node-attestor/node-attestor` | 新增（amd64 编译产物，binary） |
| `node-attestor/Dockerfile` | 新增（scratch＋nonroot 65534） |
| `manifests/node-attestor.yaml` | v4：digest image＋`IfNotPresent`；移除 serviceAccountName／secret volumes／imagePullSecrets → hostPath；`--api-server=https://127.0.0.1:6443` |
| `node-broker/node_broker/registry_s3.py` | 新增（`S3RegistrationStore`） |
| `node-broker/node_broker/errors.py` | ＋`S3UnavailableError` |
| `node-broker/tests/test_registry_s3.py` | 新增（10 測試） |
| `node-broker/scripts/s3_registry_e2e.py` | 新增（真 S3 E2E） |
| `node-attestor/STATUS.md` | ＋W2 節（0.28 完成記錄） |
| `node-broker/STATUS.md` | ＋W2 節（1.27a 完成記錄） |

未動：`STATUS-MATRIX.md`、`lab/**`、任何金鑰／凭據檔案。
工具腳本（一次性，在 repo 外）：`~/.hermes/profiles/mian/cache/scratch/w2_{deploy,satoken,preset,import,diag*}.py|sh`。

## 通過驗證總表

| 驗證 | 結果 |
|---|---|
| 0.28 mirror pod | ✅ `node-attestor-ip-172-31-8-178` Running 1/1 |
| 0.28 拒绝路径＋不標記 | ✅ 5 節點全拒、標籤維持原狀 |
| 0.28 SNS 告警實收 | ✅ SQS 收到 `invalid-provider-id` critical 訊息（實名订阅、测後清場） |
| 1.27a E2E | ✅ RESULT: PASS；bucket＋正式 key 就位 |
| 1.27a 集群联动 | ✅ attestor 每輪真实讀取 `registrations.json` |
| 1.26 LabRole 替代 | ✅ 真实 RunInstances running→terminated（全清場）；IAM 建角仍 implicitDeny → 完整 DoD 待處理 |
| 1.36a 私有 ECR crane | ✅ manifest／digest／config 拉取成功；Docker Hub／GHCR 私有待 PAT → 待處理 |
| 回归 | ✅ node-broker pytest 82 passed；node-attestor go test ok＋vet 通過 |
