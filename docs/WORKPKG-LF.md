# WORKPKG-LF：0.21 內部 NLB terraform validate／plan／apply 實測

> 日期：2026-12-16｜執行者：sub-agent LF｜環境：AWS_PROFILE=hwyuan（account 175827184138，voclabs role）
> 目錄：`hwyuan-infra/terraform/lab-cluster/`（0.20/0.21/0.22/0.23 正式化模組，含內部 NLB）

## 1. 結論（一句話）

**ELBv2 建立權限在 Lab 可用**：0.21 內部 NLB 以 targeted apply 實際建立成功（active、listeners 9345/6443 就緒），驗證後已 destroy 還原。STATUS-MATRIX 0.21「apply 層 BLOCKED（憑證撤銷）」的前提**已過時**——STS 憑證現在有效，且 NLB apply 實測通過。

## 2. 執行了什麼

| 步驟 | 指令 | 結果 |
|---|---|---|
| init | `terraform init`（Terraform v1.17.3，aws provider v6.75.0 既有 lock 檔） | ✅ 成功 |
| validate | `terraform validate` | ✅ `Success! The configuration is valid.` |
| plan | `terraform plan`（Lab 實際參數 tfvars：default VPC `vpc-054b65e2735f9464e`、subnet `subnet-02cd48578aac2156c`、AMI `ami-07c8d811e6ed3823c`、`LabInstanceProfile`、SG `sg-0a0ded879f15b2787`；rke2_token 為佔位 dummy） | ✅ **Plan: 13 to add, 0 to change, 0 to destroy**（plan 檔存於 scratch `lb-plan.out`） |
| apply（0.21 NLB 資源，targeted） | `terraform apply -target=aws_lb.rke2_internal -target=aws_lb_target_group.rke2_supervisor -target=aws_lb_target_group.rke2_api -target=aws_lb_listener.supervisor -target=aws_lb_listener.api` | ✅ **Apply complete! 5 added** |
| apply 後驗證 | `aws elbv2 describe-load-balancers / describe-listeners` | ✅ `network / internal / active`，DNS `hwyuan-rke2-reg-3e2149055c66964e.elb.us-west-2.amazonaws.com`，listeners 9345(TCP)＋6443(TCP)，VPC `vpc-054b65e2735f9464e` |
| destroy（還原） | `terraform destroy -target=...`（同 5 項資源） | ✅ **Destroy complete! 5 destroyed**；`terraform state list` 為空，Lab 無殘留資源 |

## 3. Plan 明細（13 項，全新增）

- 0.21 NLB：`aws_lb.rke2_internal`（internal network LB）、`aws_lb_target_group.rke2_supervisor`(9345)、`aws_lb_target_group.rke2_api`(6443)、`aws_lb_listener.supervisor`、`aws_lb_listener.api`
- 0.23：`aws_autoscaling_attachment.supervisor/api`
- 0.20：`aws_launch_template.control`、`aws_ebs_volume.etcd_data`
- 0.22：`aws_autoscaling_group.control`、`aws_autoscaling_policy.control_recovery`
- 1.11：`aws_launch_template.worker`、`aws_autoscaling_group.worker`

outputs 定義完整：`internal_nlb_dns_name`／`internal_nlb_zone_id`（apply 實測分別為上述 DNS 與 `Z18D5FSROUN65G`）、`control_asg_name`、`worker_asg_name`、`etcd_data_volume_id`。

## 4. 對 matrix／文件的影响（建議回填）

- **STATUS-MATRIX 0.21**：「ELBv2 建立權限未實測且憑證已撤銷，apply 層 BLOCKED」→ 應更新為：**ELBv2 建立權限已實測可用（2026-12-16，targeted apply 成功後 destroy）**；0.21 可自「部分（apply 層 BLOCKED）」升為「程式碼完成＋apply 實測通過（未常驻部署）」。
- **0.23（自動復原驗證）**：BLOCKED 理由之一「NLB 未建／憑證撤銷」已解除；剩餘阻因是 ASG 尚未實際 apply（完整 stack apply 未在 Lab 執行，見未解事項）。
- main.tf 檔頭註解「Learner Lab STS 憑證已失效（voc-cancel-cred explicit deny），無法 apply/驗證」**已不成立**，可修注（本包未改檔，遵守不刪除/不搬移規則下仅新增文件）。

## 5. 未解事項

1. **完整 stack（13 資源）未一次性 apply**：本次僅 targeted apply NLB 5 資源（費用最小、風險最低）。control/worker ASG apply 會實際啟動 EC2 实例（t3.large×4），涉及 Lab 配额与运行成本，未執行；若要驗證 0.22/0.23/1.11，需另外授權。
2. **State backend**：本次用 local state（`terraform.tfstate`，已在 `.gitignore`）；S3 backend（`hwyuan-tfstate-175827184138`）依 TFSTATE.md 仍未建立成功，正式化前需處理。
3. **rke2_token 為佔位值**：plan/apply 用的 tfvars 中 token 是 dummy（`PLAN-ONLY-DUMMY`），未寫入任何金鑰；正式 apply 前需改由 Secrets Manager/SSM 注入（main.tf 註解已有此設計）。
4. destroy 後未跑 `terraform plan` 確認「無 pending changes」以外的資源（state 已空，等效確認）；`terraform.tfstate.backup` 留存為空白 state，無敏感資料。

## 6. 證據指紋

- AWS 驗證輸出：`network internal active hwyuan-rke2-reg-3e2149055c66964e.elb.us-west-2.amazonaws.com vpc-054b65e2735f9464e`；listeners `6443 TCP`／`9345 TCP`。
- plan 檔：`~/.hermes/profiles/mian/cache/scratch/lb-plan.out`（13 resources）。
- tfvars：`~/.hermes/profiles/mian/cache/scratch/lb-tfvars.auto.tfvars`（僅 Lab 公開 ID 與 dummy token，無金鑰）。
- 模型呼叫次數：本包 <15 次（符合 ≤60 限制）。
