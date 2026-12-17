# terraform/rke2-ccm — 0.27 aws-cloud-controller-manager（正式環境 enable 準備）

工作包 LG 交付（2026-12-16）。對應 `docs/WORKPKG-LG.md`、matrix 0.27、
`docs/WORKPKG-C.md` §10（決策定案）、`hwyuan-infra/terraform/lab-cluster/`（正式化架構，未 apply）。

## 狀態

- ✅ `terraform init`＋`terraform validate` 通過（無 backend、無 credentials，与 lab-cluster 同級別驗證）。
- ✅【WORKPKG-UA2 2026-12-17】**plan 級驗證通過**（STS 憑證已恢復）：以 Lab 實際參數
  （4 個 default VPC 子網、`node_role_name=LabRole`）plan 成功，**10 to add**
  （IAM policy×1＋role attachment×1＋子網 discovery tags×8）。plan 檔留存於
  scratch（`ua2-ccm-plan.tfplan`），**未 apply**——Lab 不启用 CCM 的決議不变，
  apply 留待正式環境（須填正式 subnet_ids／node role）。
- Lab：**不启用** CCM（維持 NodePort；service type LoadBalancer 不可用）。
  注：ELBv2 建立權限已於 0.21（WORKPKG-UA2）實測可用，旧註記「無 ELB 權限」
  不再是 Lab 不启用 CCM 的理由；理由僅為決策（避免 Lab 成本／濫用）。

## 內容

| 檔案 | 用途 |
|---|---|
| `main.tf` | CCM IAM policy＋node role attachment（條件式）＋子網 ELB discovery tags |
| `ccm-policy.json` | policy 文件：EC2 describe（discovery）＋elasticloadbalancing NLB 管理＋ELB service-linked role（限條件） |
| `config/ccm-config.yaml` | RKE2 config.yaml enable 片段：`disable-cloud-controller: false`、`enable-servicelb: true`、`cloud-provider-name: aws` |
| `variables.tf` / `outputs.tf` / `versions.tf` | 標準模組骨架（aws provider >= 5.0） |

## 設計要点（避免踩坑）

1. **CCM 用 instance profile，不是 IRSA**：RKE2 內建 CCM 以 static pod 跑在控制節點，
   憑證来自節點 IMDSv2。IRSA 是給叢集內工作負載 Pod 用的，此处不適用。
2. **`enable-servicelb: true` 是必要的**：RKE2 預設 false；不开启则 CCM 的 service
   controller 不会跑，type=LoadBalancer service 永遠 pending（不會建 NLB）。
3. **`disable-cloud-controller` 是 Critical Configuration Value**：所有 server 节点必须同值。
4. **子網 tags 是前置條件**：CCM 靠 `kubernetes.io/cluster/<name>`＋`kubernetes.io/role/internal-elb=1`
   揀子網；未打 tag 時 CreateLoadBalancer 會失敗或挑錯子網。
5. **Resource "*" 未收緊**：ELB actions 的 Resource 留 `*`（無 credentials 状态下拿不到
   account id 来拼 ARN）；policy 只挂 node role，靠 principal 侧收限。正式環境如需
   resource-level 收緊，可引入 `data "aws_caller_identity"` 后改 ARN 模板（plan 阶段才需要憑證）。
6. **ALB 未含**：本 policy 為 NLB/TCP 范围（WORKPKG-C §10 定案对接 NLB）。若将来要
   ALB（自动建 SG），需补 `ec2:CreateSecurityGroup`／`AuthorizeSecurityGroupIngress` 等。

## 驗證指令（重現）

```bash
cd hwyuan-infra/terraform/rke2-ccm
terraform init
terraform validate
# 预期：Success! The configuration is valid.
```
