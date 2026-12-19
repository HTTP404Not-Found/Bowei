# account-extras（WAF／CloudTrail／AWS Backup／Budgets）

舊 Lab 帳號這四類資源是手動／`scripts/aws-extras/deploy.py` 建的，沒有 Terraform。
換到新帳號時用本模組一次建好（名稱與舊帳號一致：`hwyuan-console-waf`、`hwyuan-trail`、`hwyuan-lab-vault`/`-dr`、`hwyuan-lab-plan`、`hwyuan-monthly`）。

```bash
cd hwyuan-infra/terraform/account-extras
terraform init -backend-config="bucket=<tfstate bucket>" -backend-config="key=account-extras.tfstate" -backend-config="region=<region>"
terraform apply -var region=<region> -var budget_email=<信箱> [-var alb_arn=<console ALB ARN>]
```

- WAF 的 ALB 關聯：ALB 由 alb-controller 依 Ingress 建立，建好後再帶 `alb_arn` 重跑，或在 Ingress 加 annotation `alb.ingress.kubernetes.io/wafv2-acl-arn: <waf_acl_arn 輸出>`。
- WAF 6 條規則與舊帳號線上完全一致（2026-12-19 `get-web-acl` 匯出）：Common、rate-limit-2000、console 後台路徑封鎖、注入特徵 query／path（`injection.regex`）、KnownBadInputs。
- Learner Lab 不能建 IAM 角色：`-var create_backup_role=false -var backup_role_arn=<LabRole ARN>`。
