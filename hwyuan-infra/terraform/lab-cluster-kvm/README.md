# lab-cluster-kvm — hwyuan-worker-kvm（Kata/KVM 節點）Terraform 化

WORKPKG-BZ8 交付：把 2026-12-16 手動 launch 的第 5 台節點
`hwyuan-worker-kvm`（`m8i.large`、Nested Virtualization enabled、
RKE2 worker、us-west-2c）寫進 Terraform，補上「叢集外管理缺口」
（見 `../../lab` 上层 `docs/WORKPKG-GV.md` §5、`docs/WORKPKG-GG.md` §2.1）。

## ⚠️ 不變更 live

- `create_kvm_worker` 預設 **false** → `count=0`，不建立任何資源。
- 本目錄目前**未 init、未 apply、無 tfstate**；不要對 live 直接 apply。
- live 節點（`i-0eacd984ee9376403`）根碟為 40GB **未加密**，與本模組
  目標值（50GB gp3 encrypted）不同；收編時用 `ignore_changes`＋import，
  或另行排期重建。

## 收編现有 live 節點（之後要執行時）

```bash
cd hwyuan-infra/terraform/lab-cluster-kvm
terraform init
# 1. 填 tfvars（subnet_id、ami_id、instance_profile、rke2_version、
#    rke2_token、internal_nlb_dns、security_group_ids）
# 2. import 现有 instance（不要先 apply 建第二台）：
terraform import aws_instance.kvm_worker[0] i-0eacd984ee9376403
terraform plan   # 應只剩 ignore_changes 範圍外的差異（ami/user_data 已忽略）
```

`rke2_token` 為機密：用 tfvars（已列入 .gitignore 慣例）或環境變數注入，
不寫入任何程式碼／文件。

## 變數摘要

| 變數 | 預設 | 說明 |
|---|---|---|
| `create_kvm_worker` | `false` | 開關；false＝不建立資源 |
| `instance_type` | `m8i.large` | NV 機型（Kata `accel=kvm` 需 `/dev/kvm`） |
| `root_volume_size_gb` | `50` | CX 建議 ≥50GB encrypted |
| `ami_id`／`subnet_id`／`instance_profile` 等 | — | 必填（無預設） |

## 验证

- `terraform fmt`／`terraform validate`：見 `docs/WORKPKG-BZ8.md`
  （validate 需 provider download；Lab 環境以 `terraform fmt -check` ＋
  HCL 語法检查为准）。