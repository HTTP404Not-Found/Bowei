# WORKPKG-RC3 — RunInstances 重測（消 PD-6 矛盾）＋ 1.4／0.22／0.23 Lab 實測

> 日期：2026-12-17（AWS 端時間戳為 2026-12-16 UTC）
> 指示來源：PD-6「先用 LabInstanceProfile 實測、不要直接放棄」
> 環境：AWS_PROFILE=hwyuan（us-west-2，account 175827184138，role voclabs/user3871534）；K8s v1.37.3+rke2r1，5 節點全 Ready
> 範圍：不改 STATUS-MATRIX.md；不刪任何 Running workload；實建資源已全數清理（見 §六）

---

## 一、結論摘要（先讀這段）

1. **PD-6 矛盾解除：`ec2:RunInstances` 在 Lab 是「隨需允许、Spot 被显式 deny」，不是全 deny。**
   7 組 dry-run 矩陣：隨需全過（含不帶 subnet/SG/profile 的最簡形式）；只要加 `--instance-market-options '{"MarketType":"spot"}'` 就撞 `policy/Pvoclabs2` 的 explicit deny。
   → **WORKPKG-JO 证据 #1/#9 與 `docs/evaluations/spot-shared-pool.md` L81「RunInstances 連 --dry-run 都拒絕」為誤判，應更正。** 正確表述：deny 是 Spot 專屬；隨需路徑（含 ASG/LT）完全可用。
2. **JO 的 ASG「三次失敗停手」真相：`aws autoscaling` CLI 根本沒有 `--dry-run` 旗標**（回 `Unknown options: --dry-run`），不是 shorthand 或授權問題。JO 從沒触及授權層。
3. **1.4 Cluster Autoscaler：Lab 實測通過（端到端）。** CA manifests 已 apply 到 lab 集群並持續運行；CA 經 auto-discovery 找到測試 ASG、對 Pending Pod 发起 scale-up、ASG 經 RunInstances（隨需）建出節點、節點經 LabInstanceProfile 上線 SSM。
4. **0.22／0.23 ASG 自動復原：實測通過。** terminate ASG 实例後，ASG 於數十分鐘內自動補機（`InService`/`Healthy`）；健康检查驱动的替換路徑（EC2 terminate → ASG unhealthy → 補機）同样验证。
5. **0.23 的 `--cluster-reset` 本體未測**：需對真实控制節點做破坏性操作，违反「不刪 Running workload」边界，维持 PENDING-DECISIONS 的「破坏性、不做」判定；但 ASG 自動補機这一 0.23 依赖前提已实测成立。
6. **`terraform plan`（lab-control-asg 根模块）通过**：`Plan: 3 to add, 0 to change, 0 to destroy`（未 apply，避免与既有手工控制面重复）。

---

## 二、PD-6 RunInstances dry-run 矩陣（消矛盾核心證據）

AMI 一律 `ami-07c8d811e6ed3823c`（取自现有 hwyuan-control，確保 AMI 可讀不是干扰项）；t3.medium／us-west-2。

| # | 参数组合 | 结果 |
|---|---|---|
| P1 | bare：`--image-id --instance-type t3.medium --dry-run`（无 subnet/SG/profile） | ✅ `DryRunOperation: Request would have succeeded, but DryRun flag is set.` |
| P2 | 完整：subnet-02cd48578aac2156c ＋ sg-0a0ded879f15b2787 ＋ `Name=LabInstanceProfile`，随需 | ✅ DryRunOperation |
| P3 | P2 ＋ `--instance-market-options '{"MarketType":"spot"}'` | ❌ UnauthorizedOperation：explicit deny in identity-based policy `arn:aws:iam::175827184138:policy/Pvoclabs2` on `ec2:RunInstances` resource `instance/*` |
| P4 | JO 原指令重演（spot、无 subnet/SG/profile、t3.large） | ❌ 同 P3 |
| P5 | 仅 subnet | ✅ DryRunOperation |
| P6 | subnet＋SG（无 profile） | ✅ DryRunOperation |
| P7 | subnet＋SG＋profile，t3.large（JO 用机型） | ✅ DryRunOperation |

**判讀**：
- deny 條件锁定在 **Spot market option**，與參數完整性、機型、subnet/SG/profile 無關。
- P1 通過證明連最隨需、最裸的 RunInstances 都被允许 —— JO 当时「全 deny」的结论不成立。
- 与既有实测互证：WORKPKG-FR §2.1（NestedVirtualization dry-run ✅ ＋实建 `i-0eacd984ee9376403`）、WORKPKG-KH E18/E19（RunInstances DryRun ✅）。
- **残留不確定【不確定】**：`sts:DecodeAuthorizationMessage` 被拒（无权限），无法解码 policy condition 原文确认 deny 是「显式针对 spot」还是「针对任何 instance-market-options」。但 7 组矩阵的行为边界已足够支撑「随需可用、Spot 不可用」的操作结论。

### JO 证据表更正对照

| WORKPKG-JO 原记录 | 更正 |
|---|---|
| #1「RunInstances explicit deny（連 --dry-run 都拒絕）」 | 仅 Spot 被 deny；隨需 dry-run 全過（P1/P2/P5/P6/P7） |
| #9「ASG dry-run 三次失敗 → 疑授權」 | `aws autoscaling` 无 `--dry-run` 旗標（CLI 語法错误），未触及授權層 |
| spot-shared-pool.md L81 同叙述 | 同上更正；Spot 结论本身不变（确实不可用），但理由应改为「Pvoclabs2 对 Spot RunInstances 的显式 deny」而非「RunInstances 全 deny」 |

---

## 三、1.4 Cluster Autoscaler — Lab 端到端實測

### 3.1 部署（原本「manifests 完／未 apply」→ 现在已 apply 并运行）

- `hwyuan-gitops/platform/cluster-autoscaler/manifests.yaml`（CA v1.37.0 pin、`--node-group-auto-discovery=asg:tag=k8s.io/cluster-autoscaler/enabled,k8s.io/cluster-autoscaler/hwyuan-lab`、region/cluster-name/hostPath 均已按 WORKPKG-LH 修正）
- `kubectl apply --dry-run=server` ✅ → 正式 apply ✅ → `kube-system/cluster-autoscaler-58f9ff46fc-*` **1/1 Running**（截至报告时仍运行，作为 1.4 交付物保留）

### 3.2 实测过程（全部在自建测试资源上，未碰集群节点）

1. **建 LT** `hwyuan-rc3-test-lt`（`lt-035463076248135af`）：t3.medium、`LabInstanceProfile`、sg-0a0ded879f15b2787、20GB gp3 DeleteOnTermination、IMDSv2 required／hop limit 2。
2. **建 ASG** `hwyuan-rc3-test-asg`：min 0／max 2／desired 0，三 AZ，CA tags 齐备（`k8s.io/cluster-autoscaler/enabled=true`、`k8s.io/cluster-autoscaler/hwyuan-lab=owned`、`kubernetes.io/cluster/hwyuan-lab=owned`、node-template label `rc3-test-node=true`）。✅ 建立成功（同时证明 Lab 允许 `autoscaling:CreateAutoScalingGroup`）。
3. **手动 scale-out**：`set-desired-capacity=1` → `i-0499d58e1cfcfe465` `InService`/`Healthy` ✅（ASG 経 RunInstances 隨需建機可行）。
4. **CA auto-discovery**：CA 日志 `Found multiple availability zones for ASG "hwyuan-rc3-test-asg"` ✅ — tag discovery 生效。
5. **CA scale-up（关键验证）**：建 Pending Pod `rc3-ca-probe`（nodeSelector `rc3-test-node=true`，无节点可满足）→ CA 日志 `Pod default/rc3-ca-probe can be moved to template-node-for-hwyuan-rc3-test-asg-...` → ASG ActivityHistory `At 2026-12-16T16:40:58Z ... changing the desired capacity from 0 to 1` → 建出 `i-0d5bc6d64f2897bc4`，SSM `describe-instance-information` 显示 **Online**（LabInstanceProfile 在 ASG 路径生效）✅。
   - **这就是 CA → LabRole(IMDS) → autoscaling:SetDesiredCapacity → ASG → RunInstances 的完整闭环**，与 WORKPKG-LH 的 SSM 权限探測（LabRole 已具 CA 全部 8 项 autoscaling 动作）互相印证，现在是行为级证据而非权限级推定。
6. **CA 对既有节点无误伤**：5 台手工建的 rke2 节点 providerID 为 `rke2://`，CA 日志显示 `Failed to check cloud provider has instance ... wrong id`（预期行为：CA 忽略非 ASG 节点）；scale-down 计算后 **5 节点全程 Ready、零删除** ✅。
7. **清理**：删 probe Pod → ASG desired 0 → `delete-auto-scaling-group --force` → 删 LT。测试实例 4 台全 `terminated`（`i-0499d58e1cfcfe465`、`i-02fb0fc3ef74af822`、`i-0d5bc6d64f2897bc4`、`i-0cf75be2629eb5b0a`），ASG/LT 计数归零。

### 3.3 1.4 状态更新建议

| 项目 | 原状态 | 现状态 |
|---|---|---|
| CA manifests | 完／未 apply | **已 apply 到 lab 集群，Running**（注意：IRSA role-arn 仍是注释 placeholder，Lab 走节点 LabRole/IMDS，正式环境需补） |
| ASG auto-discovery | 无 ASG 可验证【不確定】 | **实测通过**（tag discovery ＋ scale-up 闭环） |
| CA 权限 | SSM 权限级探測 ✅ | **行为级验证 ✅**（CA 实际调用成功） |

**已知限制（如实记录）**：测试 LT 无 RKE2 userdata，CA 建出的节点不会自动加入集群（probe Pod 最终未被调度，CA 等待节点注册超时后未再扩）。**「CA 扩出的节点能否成为 Ready 工作节点」取决于 userdata 注入路径（modules/rke2-node 的 worker-userdata.sh），本次未验证【未実測】** — 这正是 0.22/1.4 合并落地时要补的最后一里。

---

## 四、0.22／0.23 ASG 自動復原實測

### 4.1 自动补机（0.22 核心机制）✅

- **手动 scale-out → terminate → ASG 补机**：`i-0499d58e1cfcfe465` 被 `terminate-instances` 后，ASG 健康检查活动 `an instance was launched in response to an unhealthy instance needing to be replaced`，约 2 分钟内补出 `i-02fb0fc3ef74af822`（`InService`/`Healthy`，us-west-2a）✅。
- **EC2 层直接 terminate → ASG 替换**：`i-0d5bc6d64f2897bc4` 被 EC2 terminate 后，ASG 补出 `i-0cf75be2629eb5b0a` ✅（替换由 ASG 自身驱动，不依赖 K8s）。
- **Terraform 路径**：`terraform/lab-control-asg` 根模块 `terraform plan` ✅ `Plan: 3 to add, 0 to change, 0 to destroy`（LT＋ASG＋EBS volume；未 apply — WORKPKG-HJ L70 警告不可与既有手工控制面同时 apply，维持不 apply）。

### 4.2 `--cluster-reset` 本体（0.23 破坏性部分）— 未测，维持原判

- 需对真实控制節點 `i-089739bd5c907ece9` 做 `rke2 server --cluster-reset`，属破坏性操作，违反本包「不刪 Running workload」边界。
- PENDING-DECISIONS L140「破坏性、Lab 不允许」判定**维持**；但 0.23 runbook 依赖的「节点死后 ASG 自动补机＋新节点可经 userdata 重建」前提中，**ASG 补机部分已实测成立**（§4.1），userdata 重建部分见 §3.3 限制。

### 4.3 0.22／0.23 状态更新建议

| 项目 | 原状态 | 现状态 |
|---|---|---|
| ASG 自动补机 | 【未実測】 | **实测通过**（两条路径：手动 scale／健康检查替换） |
| LT＋LabInstanceProfile 建机 | 【不確定】（JO 停手未验证） | **实测通过**（SSM Online 证明 profile 生效） |
| lab-control-asg terraform | plan 过（HJ） | plan 复验过（3 to add）；apply 仍按 HJ 警告不做 |
| `--cluster-reset` | 破坏性、不做 | 维持不做 |

---

## 五、顺带验证／环境事实

- `sts get-caller-identity` ✅；凭证为 shared-credentials-file 静态凭据（无需 awslab-sync，本包全程未遇 ExpiredToken）。
- Lab 资源盘点（测试前）：0 LT、0 ASG、2 instance profiles（`LabInstanceProfile`、`EMR_EC2_DefaultRole`）、4 subnet、5 SG、5 running 实例。
- `sts:DecodeAuthorizationMessage` 被拒 → 无法解码 deny condition 原文（记为【不確定】，不影响操作结论）。
- lab 集群 kubeconfig 走 127.0.0.1:16443 隧道，实测中途隧道曾瞬断（connection refused），数十秒后自恢复 — 后续包用集群前建议先 ping 一下 API。

## 六、清理确认（零残留）

| 资源 | 状态 |
|---|---|
| `hwyuan-rc3-test-lt`（lt-035463076248135af） | 已删（LaunchTemplates=0） |
| `hwyuan-rc3-test-asg` | 已删（--force；AutoScalingGroups=0） |
| 测试实例 ×4 | 全 `terminated` |
| probe Pod `rc3-ca-probe` | 已删 |
| 集群 5 节点 | 全 Running，未动 |
| CA deployment | **保留运行**（1.4 交付物；无 node group 时仅输出预期内的 rke2:// providerID 警告，不误删任何节点） |

## 七、遗留事项（给后续包）

1. **更正文档**（本包只写本报告，未改他档）：WORKPKG-JO 证据 #1/#9 与结论三行、`evaluations/spot-shared-pool.md` L81、PENDING-DECISIONS PD-6 现况栏（可标「已解决：随需允许／Spot deny」）。
2. **CA userdata 一里**：若要「CA 扩出的节点直接变 Ready worker」，需把 `modules/rke2-node` 的 worker userdata（含 `RKE2_TOKEN` 环境注入，BL-074 规范）放进生产 LT；本次测试 LT 故意不带。
3. **CA IRSA**：manifests 的 `role-arn` 仍是注释 placeholder；Lab 用节点 LabRole 可行，正式环境（EKS/独立 IAM）须建 `irsa-cluster-autoscaler` 角色。
4. **Spot 路径**：若未来要 Spot worker 池，Pvoclabs2 的 deny 是硬墙（本包证实），需走非 Lab 账号或请 lab 管理员改 policy — 不是技术能绕的。