# WORKPKG-LG.md — 0.27 CCM 正式環境 enable 配置準備＋validate（2026-12-16）

工作包 LG：matrix 0.27（aws-cloud-controller-manager，大包）。前置狀態：WORKPKG-C §10 已做**決策定案**
（Lab 不启用 CCM——無 ELB 權限／憑證撤銷，维持 NodePort；正式環境 RKE2 內建 CCM enable 方案已記錄），
本包把「正式環境 enable 方案」從文字記錄落成 **terraform/config 程式碼層**並完成 validate。

- 範圍：`hwyuan-infra/`（新增 `terraform/rke2-ccm/` 模組＋修訂 `lab-cluster` 控制節點模板）＋本檔。
- 合規：未刪除、未搬移任何檔案（僅新增＋對既有模板做內容追加）；全部交付物**不含任何金鑰／憑證／token 內容**。
- 狀態：**程式碼層完成、validate 通過、未 apply**（與 lab-cluster 0.20–0.23 同層級；Lab STS 憑證已撤銷 voc-cancel-cred）。

## 1. 交付物

### 1.1 新模組 `hwyuan-infra/terraform/rke2-ccm/`

| 檔案 | 內容 |
|---|---|
| `versions.tf` | terraform >= 1.5、aws provider >= 5.0；檔頭声明「仅 validate、未 plan/apply」 |
| `variables.tf` | `region`（us-west-2）、`name_prefix`、`cluster_name`、`subnet_ids`、`internal_elb`、`node_role_name`（空＝只建 policy 不掛）、`tags` |
| `main.tf` | ① `aws_iam_policy.ccm`（讀 `ccm-policy.json`）② `aws_iam_role_policy_attachment.ccm_node`（`node_role_name != ""` 時才建）③ 子網 ELB discovery tags：`kubernetes.io/cluster/<name>=shared`＋`kubernetes.io/role/internal-elb=1`（或公网 `role/elb`） |
| `ccm-policy.json` | 三段：EC2 describe（AccountAttributes/AvailabilityZones/Instances/Subnets/Vpcs/VpcAttribute/SecurityGroups/RouteTables，discovery 用）；elasticloadbalancing NLB 全生命週期（Create/Modify/Register/Describe/Delete LoadBalancer、TargetGroup、Listener＋AddTags）；`iam:CreateServiceLinkedRole` 限 `iam:AWSServiceName=elasticloadbalancing.amazonaws.com` |
| `config/ccm-config.yaml` | RKE2 config.yaml enable 片段（三鍵，附官方依據註解） |
| `outputs.tf` | `ccm_policy_arn`／`ccm_policy_name`／`ccm_policy_attached_to`／`subnet_elb_discovery_tags` |
| `README.md` | 狀態、設計要点（6 條）、重現驗證指令 |

### 1.2 RKE2 config enable 片段（核心三鍵）

```yaml
disable-cloud-controller: false   # RKE2 預設即 false；显式写出防误改（Critical Configuration Value：所有 server 必须同值）
enable-servicelb: true            # 預設 false！不开启则 CCM service controller 不跑，type=LoadBalancer 永远 pending
cloud-provider-name: aws          # cloud-enable；官方 advanced 文件：Public AWS regions 设此即 CCM 可自动 provision 云资源
```

依據（2026-12-16 查證官方文件）：
- `docs.rke2.io/reference/server_config`：`disable-cloud-controller`（default false，列於 Critical Configuration Values）、`enable-servicelb`（default false，「Enable rke2 default cloud controller manager's service controller」）、`cloud-provider-name`／`cloud-provider-config`。
- `docs.rke2.io/advanced`（Public AWS regions）：`cloud-provider-name: aws` 即 cloud-enabled；`cloud-provider-config` 僅 classified regions（C2S/SC2S）或 PrivateLink 自定义 endpoint 需要——**正式環境 us-west-2 標準 region 不需**。
- 不需要 `node-external-ip`（RKE2-FINAL-DECISION §5 教訓 2：任何環境不设）。

### 1.3 既有模板修訂（內容追加，未動其他行）

`hwyuan-infra/terraform/lab-cluster/templates/control-userdata.sh.tftpl`：config.yaml heredoc 尾端
（kubelet-arg 之後、EOF 之前）追加上述三鍵＋註解。Worker 模板**未動**（CCM 只跑控制節點；
`disable-cloud-controller` 的同值要求针对所有 server，本架構控制節點 min=max=1）。

## 2. 設計决策記録

1. **CCM 凭證走 instance profile／node role，不是 IRSA**：RKE2 內建 CCM 為控制節點上的 static pod，
   凭證来自節點 IMDSv2（lab-cluster Launch Template 已定案 IMDSv2 required＋hop limit 2）。
   WORKPKG-C §10 原文「instance profile/IRSA」中，IRSA 部分对 CCM 本體不適用（IRSA 給叢集內
   工作負載 Pod，另案）；本模組照 instance profile 路線实作。
2. **Policy Resource 留 `*`**：無 credentials 状态下拿不到 account id 拼 ARN；policy 只挂 node role，
   靠 principal 侧收限。正式環境如需 resource-level 收緊，plan 阶段引入 `aws_caller_identity` data source 再改。
3. **NLB/TCP 范围**：对齊 WORKPKG-C §10「0.21 同款 internal NLB 或公网 NLB（E 包 1.5 Traefik 用）」；
   ALB 自動建 SG 的权限（`ec2:CreateSecurityGroup` 等）未含，将来要 ALB 再补。
4. **子網 tags 列為前置條件**：cloud-provider-aws 靠 tags 揀子網；模組直接以 `aws_ec2_tag` 实作，
   避免正式環境 apply 後 CreateLoadBalancer 挑錯子網或失败。

## 3. 驗證證據（2026-12-16 実跑）

```
$ cd hwyuan-infra/terraform/rke2-ccm && terraform init -backend=false && terraform validate
→ Success! The configuration is valid.

$ cd hwyuan-infra/terraform/lab-cluster && terraform validate      # 模板修訂後回归
→ Success! The configuration is valid.

$ python3（lint）
→ config/ccm-config.yaml 解析 == {disable-cloud-controller: False, enable-servicelb: True, cloud-provider-name: aws} ✅
→ control-userdata.sh.tftpl heredoc 替換變數後 yaml.safe_load 通過，含三新鍵 ✅
→ ccm-policy.json 為合法 JSON（Version 2012-10-17）✅
```

未做（無憑證，同 lab-cluster 声明）：`terraform plan`／`apply`、CCM 端到端实測
（建一個 type=LoadBalancer service 看 NLB 是否出現）。

## 4. 未解決 / 移交

1. **正式環境 apply 前置**（沿袭 WORKPKG-C §11）：填 `var.subnet_ids`、`var.node_role_name`；
   lab-cluster 侧填 vpc/subnet/ami/security_group＋token 改 Secrets Manager。
2. **端到端未实測**：enable 後需验证 ① `kubectl get nodes --show-labels` 出现 AWS topology labels
   ② type=LoadBalancer service 成功 provision NLB（internal 或公网）③ CCM pod 在控制節點 Running
   且无凭證错误（`kubectl -n kube-system logs` 找 cloud-controller-manager）。
3. **E 包 1.5 Traefik 对接**：Traefik 的 Service type=LoadBalancer 将经此 CCM 建 NLB；
   若 Traefik 要复用 0.21 的既有 internal NLB（手动建、annotation 指定），需另定
   `service.beta.kubernetes.io/aws-load-balancer-name` 等 annotation 策略（超出本包范围）。
4. **多控制節點扩展時**：三鍵須同步到每一台 server 的 config.yaml（Critical Configuration Value）。
5. STATUS-MATRIX 0.27 状态建议：維持「部分」→ 可改注「正式環境 enable 配置已落地（rke2-ccm 模組＋模板），
   validate 通過、未 apply」；Lab 侧维持不启用。
