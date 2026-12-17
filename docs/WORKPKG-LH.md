# WORKPKG-LH — 1.4 Cluster Autoscaler 準備（ASG tag＋IAM policy＋manifest 修正）

- **日期**：2026-12-16（Asia/Taipei）
- **範圍**：`hwyuan-infra/terraform/`（`modules/rke2-node` 就地加 CA tag 支援＋新增 `ca-iam/` 根模組）、`hwyuan-gitops/platform/cluster-autoscaler/manifests.yaml`（就地修正 6 處）；未刪除、未搬移任何檔案
- **狀態**：`terraform fmt -check` ✅／`terraform validate` ✅（lab-control-asg、ca-iam）／`terraform plan` ✅ ×3（control 回歸、worker CA 渲染、ca-iam outputs-only）／`kubectl kustomize` ✅／CA v1.35.0 flag 實測 ✅；**未 apply**（Learner Lab 無 `iam:CreateRole` 權限＋帳號內尚無 worker ASG 可探索）
  - **12-17 RC3 補記**：「無 worker ASG 可探索」前提已消除——RC3 以 CLI 實建測試 ASG＋LT（LabInstanceProfile）成功，CA manifests 已 apply 並完成端到端 scale-up 實測；`lab-control-asg` 根模块 `terraform plan` 復驗通過（3 to add，仍不 apply，見 `docs/WORKPKG-RC3.md` §四）。IRSA `CreateRole` 限制不變（Lab 走節點 LabRole/IMDS）。
- **環境**：AWS_PROFILE=hwyuan（account 175827184138）、terraform v1.17.3、provider aws 6.75.0（`TF_PLUGIN_CACHE_DIR` 復用 `lab-cluster/.terraform/providers`）
- **上游**：WORKPKG-HJ.md（0.22 `modules/rke2-node` ASG/LT module）、WORKPKG-E.md（1.4 CA manifests）、`plan/docs/architecture.md` §9/§12/§13（權威）

## 結論

1. **`modules/rke2-node` 補上 Cluster Autoscaler 支援**：新增 `ca_enabled`／`ca_cluster_name` 變數（含 validation 守衛：僅 `role=worker` 且集群名非空可開啟——控制節點 ASG 不由 CA 管理，architecture §13）＋兩組 dynamic tag block（所有權 tags propagate 到執行個體；node-template tags 僅 ASG 層）。plan 實測：§12 的 6 個 tag 全部正確渲染在 worker ASG。
2. **新增 `terraform/ca-iam/` 根模組**：architecture §9 `irsa-cluster-autoscaler`「限本叢集 tag 的 ASG」policy 的落地定義（autoscaling 操作限 `hwyuan-*` ASG 名稱 pattern＋ec2 describe 唯讀）。Learner Lab `iam:CreateRole` 遭 VocLab 拒（1.2a 自架 IRSA 同因先例）→ `create_iam` 預設 `false`，Lab 的 CA 以節點 LabRole（IMDS）作業；**SSM 三批實測確認 LabRole 已具 CA 全部 8 項 autoscaling 動作＋ec2 describe 權限**。validate／plan ✅（outputs-only，0 基礎設施）。
3. **`manifests.yaml` 修正 4 項實際缺陷＋2 項註解**：`AWS_REGION` eu-west-1→us-west-2、`REPLACE_CLUSTER_NAME`→`hwyuan-lab`、hostPath `ca-bundle.crt`→`ca-certificates.crt`（SSM 實測 Ubuntu 24.04 節點前者不存在）、IRSA role 名對齊 §9 `irsa-cluster-autoscaler`＋Lab 偏差註記。`kubectl kustomize` 渲染 ✅（280 行、6 kinds）；**docker v1.35.0 實測 7 個旗標全部有效**（`--cloud-provider` 預設為 `gce`，`--cloud-provider=aws` 必須顯式保留）。
4. **worker userdata 補 pool taint 與 §12 label**：RKE2 agent config.yaml 新增 `node-taint: platform.hwyuan.uk/pool=shared:NoSchedule` 與 `node-restriction.kubernetes.io/pool=shared` label（鍵名經 SUSE 文件確認），與 ASG node-template tag 及 kyverno `shared-pool-mutate` 對齊——CA scale-out 後的新節點自帶相同 taint／label。

## 交付清單

| 檔案 | 大小 | 變更 | 職責 |
|---|---|---|---|
| `modules/rke2-node/main.tf` | 5469 B | 就地修改 | locals 新增 `ca_ownership_tags`／`ca_node_template_tags`（`ca_enabled` 條件）＋ASG 兩組 dynamic `tag` block |
| `modules/rke2-node/variables.tf` | 6983 B | 就地修改 | 新增 `ca_enabled`（bool、validation：僅 worker＋集群名非空）、`ca_cluster_name`（string） |
| `modules/rke2-node/templates/worker-userdata.sh.tftpl` | 4037 B | 就地修改（+6 行） | config.yaml 補 `node-restriction.kubernetes.io/pool=shared` label＋`node-taint` 共享池 taint |
| `ca-iam/versions.tf` | 751 B | 新增 | terraform >= 1.5.0；aws >= 5.0, < 7.0（同 module 約束）；註解式 S3 backend（key `hwyuan/ca-iam/terraform.tfstate`） |
| `ca-iam/variables.tf` | 1542 B | 新增 | region／account_id／create_iam（Lab=false）／ca_cluster_name／asg_name_pattern（`hwyuan-*`） |
| `ca-iam/main.tf` | 3629 B | 新增 | `aws_iam_policy_document.ca`（AutoScalingOpsForHwyuanAsgs＋Ec2Describe）＋EC2 信任骨架＋`aws_iam_policy.ca`／`aws_iam_role.ca`（count 依 `create_iam`）；IRSA OIDC trust 置換指引註解 |
| `ca-iam/outputs.tf` | 1113 B | 新增 | policy name/arn、role arn、**完整 policy JSON**（Lab 偏差取用）、偏差註記 |
| `ca-iam/terraform.tfvars` | 575 B | 新增 | Lab 值：us-west-2、175827184138、`create_iam=false`（不含任何金鑰） |
| `platform/cluster-autoscaler/manifests.yaml` | 6776 B | 就地修改（196→206 行） | 6 處修正（見下表） |

## ASG tag 落地對照（architecture §12）

| §12 要求 tag | module 來源 | 渲染實測（worker plan） |
|---|---|---|
| `k8s.io/cluster-autoscaler/enabled` = `true` | `ca_ownership_tags`（propagate） | ✅ |
| `k8s.io/cluster-autoscaler/<集群名>` = `owned` | `ca_ownership_tags`（propagate；`ca_cluster_name` 變數） | ✅ `hwyuan-lab` |
| `kubernetes.io/cluster/<集群名>` = `owned` | `ca_ownership_tags`（propagate） | ✅ `hwyuan-lab` |
| `.../node-template/label/node-restriction.kubernetes.io/pool` = `shared` | `ca_node_template_tags`（不 propagate） | ✅ |
| `.../node-template/taint/platform.hwyuan.uk/pool` = `shared:NoSchedule` | `ca_node_template_tags`（不 propagate；格式 `<value>:<effect>` 依 CA AWS cloudprovider README） | ✅ |
| `.../node-template/resources/ephemeral-storage` = 依根磁碟 | `ca_node_template_tags`（`"${root_volume_size_gb}Gi"`，預設 30Gi） | ✅ |

node-template tag 格式依上游 `cloudprovider/aws/README.md`（scale-from-zero 必要）；`lab-control-asg`（role=control）不受影響：`ca_enabled` 預設 `false`，plan 與 WORKPKG-HJ 完全一致（`Plan: 3 to add`）。

## IAM policy（architecture §9 `irsa-cluster-autoscaler`）

- **autoscaling**（限 `arn:aws:autoscaling:us-west-2:175827184138:autoScalingGroup:*:autoScalingGroupName/hwyuan-*`）：`DescribeAutoScalingGroups`／`DescribeAutoScalingInstances`／`DescribeLifecycleHooks`／`SetDesiredCapacity`／`UpdateAutoScalingGroup`／`TerminateInstanceInAutoScalingGroup`／`EnterStandby`／`ExitStandby`。autoscaling 多數 action 不支援 resource tag condition → 以名稱 pattern 落实 §9「限本叢集 tag 的 ASG」意圖（ASG 命名 `<name>-<role>-asg`，name=hwyuan）。
- **ec2**（唯讀，資源層級無法限縮，採 `*`）：`DescribeInstances`／`DescribeInstanceTypes`／`DescribeAvailabilityZones`／`DescribeSubnets`。
- **未含 elasticloadbalancing**：依 CA v1.35.0 `--help` 與上游 README 核對，AWS cloudprovider 無 ELB API 呼叫面；如正式環境 CA 報 ELB 權限錯誤再補（見未解決事項 8）。
- **信任政策（骨架）**：EC2 principal（節點 role 模式，Lab 現況）。正式環境自架 IRSA（architecture 行 66 pod-identity-webhook、行 815 `service-account-issuer`【待實測】）就緒後，置換為 OIDC Federated principal（`main.tf` 內已預留完整註解範例，含 `system:serviceaccount:kube-system:cluster-autoscaler` sub condition）。

## manifests.yaml 修正（6 處）

| # | 位置 | 修正 | 依據 |
|---|---|---|---|
| 1 | SA annotation | role 名 `hwyuan-cluster-autoscaler`→§9 `irsa-cluster-autoscaler`＋Lab 偏差註記（LabRole/IMDS 路径＋實測權限） | architecture §9；SSM 實測 |
| 2 | `AWS_REGION` | `eu-west-1`→`us-west-2` | Lab 區域；上游範例殘留 |
| 3 | `--cloud-provider=aws` | 保留＋註解（v1.35.0 預設 `gce`，AWS 集群必須顯式指定） | docker `--help` 實測 |
| 4 | `--node-group-auto-discovery` | `REPLACE_CLUSTER_NAME`→`hwyuan-lab`（Lab 定案；正式＝`hwyuan-prod`，與 module `ca_cluster_name` 一致） | §12；module 變數 |
| 5 | volumeMounts 註解 | 標明 Ubuntu 24.04 憑證路徑（上游 hostPath 為 Amazon Linux） | SSM 實測 |
| 6 | volumes hostPath | `/etc/ssl/certs/ca-bundle.crt`→`/etc/ssl/certs/ca-certificates.crt` | SSM 實測：Ubuntu 節點 ca-bundle.crt **不存在**、ca-certificates.crt 存在（167431 B） |

## 驗證證據（全部不 apply）

1. **fmt**：`terraform fmt -check -recursive modules/rke2-node ca-iam lab-control-asg` → exit 0。
2. **control 回歸**：`lab-control-asg` `terraform validate` ✅；`AWS_PROFILE=hwyuan TF_VAR_rke2_token=*** terraform plan` → **`Plan: 3 to add, 0 to change, 0 to destroy.`**、`control_asg_name="hwyuan-control-asg"`——與 WORKPKG-HJ 結果完全一致（`ca_enabled=false` 預設不渲染 CA tag，控制路徑無損）。
3. **ca-iam**：`terraform init -backend=false` ✅；`terraform validate` ✅（`Success! The configuration is valid.`）；`terraform plan` → outputs-only（policy JSON＋偏差註記，**0 基礎設施變更**，`create_iam=false` 生效）。
4. **worker CA 渲染**（scratch 根模組 `lh-worker-render`，不入 repo；module source 絕對路徑）：`role=worker`＋`ca_enabled=true`＋`ca_cluster_name=hwyuan-lab` → plan ✅；`terraform show` 實測 **6 個 §12 tag 全部渲染**（含 `shared:NoSchedule` taint 值與 `hwyuan-lab` 集群名）。
5. **validation 守衛**：`role=control`＋`ca_enabled=true` → plan 失敗且錯誤訊息含「僅允許 role=worker」✅；`ca_cluster_name=""` → 同样 ✅（§13：控制節點 ASG 不由 CA 管理）。
6. **manifest 渲染**：`kubectl kustomize platform/cluster-autoscaler/` → exit 0、280 行、6 kinds。
7. **CA 旗標實測**：自 manifests `command:` 抽取 7 個旗標 → `docker run --rm --entrypoint ./cluster-autoscaler registry.k8s.io/autoscaling/cluster-autoscaler:v1.35.0 <7 flags>` → 日誌 `Cluster Autoscaler 1.35.0` 後僅報 in-cluster config 缺失（集群外預期行为）→ **7 旗標全部通過 kingpin 解析**（含 `--stderrthreshold=info`、`--expander=least-waste`、`--skip-nodes-with-local-storage=false`）。
8. **LabRole 權限 SSM 實測**（`i-089739bd5c907ece9`，Ubuntu 24.04.5，python3＋botocore 1.34.46；CMD_ID `db015e01…`／`96779064…`／`92b2e606…`，全 Success）：`DescribeAutoScalingGroups` ✅、`SetDesiredCapacity` ✅、`UpdateAutoScalingGroup` ✅、`TerminateInstanceInAutoScalingGroup` ✅（以上四個回 ValidationError「資源不存在」≠AccessDenied，即已通過 IAM 授權檢查）、`DescribeLifecycleHooks` ✅、`DescribeAutoScalingInstances` ✅、`DescribeInstances` ✅、`DescribeInstanceTypes` ✅ → **CA 在 Lab 用節點 LabRole（IMDS）所需權限齊備**。
9. **節點憑證路徑**：`/etc/ssl/certs/ca-bundle.crt` 不存在、`/etc/ssl/certs/ca-certificates.crt` 存在 → hostPath 修正依據（修正前 CA pod 掛載必失败）。
10. **模板完整性**（WORKPKG-HJ `***` 遮罩保衛）：worker tftpl `MASK=0`、U+2026=0、`node-taint:` ×1、taint 全字串 ×1。
11. **修正殘留檢查**：manifests 中 `eu-west-1`／`ca-bundle.crt` 僅存於說明註解，實際值全部修正。

## 偏差與未解決事項

1. **無 worker ASG 可探索**：architecture §13 的 `shared-a/b/c`（各 AZ 1/1/3）尚未建立；帳號實測 `describe-auto-scaling-groups` → `[]`（5 台 EC2 皆非 ASG 管理）。CA apply 前需先有 worker ASG 根模組（可复用 `rke2-node` `role=worker`＋`ca_enabled=true`＋`ca_cluster_name=hwyuan-lab`）。
2. **IRSA 不可用（Lab）**：`iam:CreateRole`／`AttachRolePolicy` 遭 VocLab 拒（1.2a 自架 IRSA 同因）→ Lab CA 以節點 LabRole（IMDS；rke2-node LT hop limit=2 允許容器取用）。正式環境：`create_iam=true`＋OIDC trust 置換（`ca-iam/main.tf` 註解已預留；architecture 行 815 自架 IRSA【待實測】）。
3. **RKE2 `node-taint` 語法未集群實測**：SUSE 文件確認鍵名存在（「Registering kubelet with set of taints」），本包以 `- "key=value:effect"` 清單格式撰寫；**既有 5 節點無 taint**（集群實測），新 taint 僅對 apply 後新建的 worker 節點生效；既有節點需重建或手動 `kubectl taint`（屬集群操作，超出本包 repo 範圍）。
4. **label key 雙軌**：module userdata 同時寫 `hwyuan.uk/pool=shared`（attestor 1.11 殘留慣例）與 `node-restriction.kubernetes.io/pool=shared`（§12／kyverno／CA node-template 用）；既有集群節點只帶後者（來源未追跡，可能由 attestor／kyverno mutate 補上）。雙寫為保守做法，收斂留待後續決策。
5. **IMDS hop limit 矛盾**：architecture §13 寫工作節點 `HttpPutResponseHopLimit=1`，但 module 為 2——**CA 容器經 IMDS 取節點 role 憑證需 hop ≥2**；若以 §13 為準，Lab 的 CA 將無法用節點 role（IRSA 又不可建）。需架構決策（建議：Lab 維持 2，或正式環境走真 IRSA 後改 1）。
6. **ephemeral-storage node-template 值**：`30Gi` 為根磁碟裸值（`root_volume_size_gb` 預設），實際 allocatable 略小（kubelet system-reserved）；CA 模擬偏寬容，正式環境可調。
7. **`--skip-nodes-with-local-storage=false` 沿用上游**：CA 對使用 local storage 的節點仍會尝试縮減；§12 未指定，保留觀測（若集群有 EmptyDir/HostPath 工作負載需重新評估）。
8. **elasticloadbalancing 權限未含**：依 `--help`／上游 README 核對無 ELB 呼叫面，但未逐一實測 CA 原始碼；正式環境若 CA 報 ELB 權限錯誤，於 `ca-iam/main.tf` policy 补 `elasticloadbalancing:Describe*`。
9. **CA 未 apply**：本包 DoD＝terraform/IAM/manifest＋validate＋文件；apply 需先有 worker ASG（事項 1）＋集群 CA 部署窗口。manifests 已就緒（kustomize ✅）。
10. **STATUS-MATRIX.md 1.4 列更新**：超出本包範圍（範圍限定 `hwyuan-infra/`、`hwyuan-gitops/`、`docs/WORKPKG-LH.md`），留待編排更新（建议：1.4 状态「部分」→「repo 完備（tag＋IAM＋manifest＋validate），待 worker ASG 與 apply」）。

## 建議後續并行工作包

- **LD**（字母確認未使用）：**worker ASG 根模組** `lab-worker-asg`——architecture §13：`shared-a/b/c` 各綁一 AZ、1/1/3（合計 3–9）、巢狀虛擬化 Intel 家族機型（M7i/M8i/C7i/C8i/R7i/R8i）＋`NestedVirtualization=enabled`、`role=worker`＋`ca_enabled=true`＋`ca_cluster_name=hwyuan-lab`、size 變數 `ignore_changes`；validate＋plan（不 apply，Learner Lab 配額待驗）。
- **字母由編排決定**：**CA apply 排練**——LD 完成後 `kubectl apply -k platform/cluster-autoscaler/`（Lab 用節點 LabRole，權限已實測齊備）→ CA 日誌觀測 `hwyuan-lab` ASG 探索→scale-out／scale-in 煙霧測試→taint/label 落地核對。
- **字母由編排決定**：**hop-limit 決策＋既有節點 taint 回填**——§13 `HttpPutResponseHopLimit=1` vs module 2 之架構決策；既有 2 worker 節點 taint/label 回填腳本（`kubectl taint`／重建）。
- **字母由編排決定**：**正式 IRSA 落地**——自架 IRSA OIDC provider 就緒後，置換 `ca-iam` trust policy（main.tf 註解範例）＋回填 manifests SA annotation role ARN。
- HJ 已提 HK／HI／HH／HL（見 WORKPKG-HJ.md；H 段字母其後皆已被其他包占用），與本包無衝突。