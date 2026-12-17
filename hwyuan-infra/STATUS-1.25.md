# STATUS-1.25 — 專屬節點 Launch Templates（Linux）

日期：2026-12-16　任務：STATUS-MATRIX 1.25　位置：`hwyuan-infra/terraform`

## 結論

新增 `terraform/modules/dedicated-node/` 模組，以 `aws_launch_template`（for_each）
產出 x86／GPU／Graviton 三份 launch template，並接入 `terraform/lab` 根模組。
`terraform fmt`、`init -backend=false`、`validate` 全部通過（validate 退出碼 0）。

## 交付內容

- `terraform/modules/dedicated-node/`
  - `main.tf`：`aws_launch_template.dedicated`（for_each 三池：x86 / gpu / graviton）
  - `variables.tf`：instance type、AMI、subnet、SG、key_name、user_data、tags 全變數化
  - `versions.tf`：terraform >= 1.5.0、aws ~> 5.0
  - `README.md`：設計假設與使用方式
- `terraform/lab/main.tf`：新增 `module "dedicated_nodes"`
- `terraform/lab/variables.tf`：新增 `dedicated_node_sg_ids`

## 安全要點（DoD）

- 不指定 public IP：`associate_public_ip_address = false`，NIC 掛私有 subnet。
- user_data 無 token：變數說明明禁止任何 token／憑證；註冊憑證由 node-attestor（1.27a）
  執行期取得。預設 null。
- 強制 IMDSv2（`http_tokens = "required"`、hop limit 2）、EBS 加密（gp3）。
- instance 與 volume 均掛 `Name`／`NodePool` tag；`create_before_destroy`。
- 模組內無任何 IAM 資源（Learner Lab 限制）。

## 驗證證據

```
$ terraform fmt -recursive .        # 無輸出（已格式化）
$ terraform fmt -check -recursive   # FMT_EXIT=0
$ cd terraform/lab
$ terraform init -backend=false     # 成功（沿用既有 aws 5.100.0 provider）
$ terraform validate
Success! The configuration is valid.
VALIDATE_EXIT=0
```

環境：Terraform v1.17.3（linux_arm64），PATH=$HOME/.local/bin。

## 未解決事項

- AMI 變數預設 `null`：validate 通過，但 **apply 前必須填入**各池 AMI
  （或改接 SSM Parameter / `data.aws_ami`）。
- `dedicated_node_sg_ids` 預設空清單：正式環境需帶入專屬節點 SG（egress 限 443/53）。
- 本機目錄非 git repo，變更尚未 commit/push 至 Gitea。
