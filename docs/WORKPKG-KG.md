# WORKPKG-KG — 1.25 專屬節點 Launch Template 模組 validate／plan 實測

日期：2026-12-16　位置：`hwyuan-infra/terraform/modules/dedicated-node/`、`hwyuan-infra/terraform/lab/`
性質：**repo 層驗證（validate＋plan），未 apply**；另以 AWS CLI DryRun 實測 Learner Lab 憑證是否有權限起專屬節點。
環境：Terraform v1.17.3（linux_arm64）、`AWS_PROFILE=hwyuan`（voclabs STS，帳號 175827184138，us-west-2）。

---

## 1. 結論（TL;DR）

- `modules/dedicated-node` 與 `lab` 根模組 **`terraform validate` 全數通過**（exit 0）。
- 以臨時 harness 填入三池 AMI 後 **`terraform plan` 通過**：`Plan: 3 to add, 0 to change, 0 to destroy`（x86／gpu／graviton 三份 `aws_launch_template`）。
- `lab` 根模組以 `-target=module.dedicated_nodes` 也能 plan 通過（3 to add），但 **AMI 預設 `null` → plan 中 `image_id=None`，apply 時會失敗**（`image_id` 為必填）。這是 apply 前必須回填的唯一硬缺口。
- **AWS DryRun 實測通過**：`create-launch-template --dry-run` 與 `run-instances --dry-run`（m6i.large＋AL2023 AMI＋default VPC subnet）皆回 `DryRunOperation`（request would have succeeded），證明 Learner Lab STS 憑證**有權限實際建立 LT 並起一台專屬節點**；本工作包依範圍限制**未實際 apply／未實際開機**。
- DoD 補強項（WORKPKG-AA）已生效並經 plan 輸出驗證：user_data 走內建模板、GPU 池 `INSTALL_NVIDIA="true"`、x86／graviton 池 `"false"`、startup taint 寫入 `NODE_TAINTS`、模板無任何 token／憑證、`bash -n` 語法檢查通過。

## 2. 驗證證據

### 2.1 validate（repo 內原始碼，未改动）

```
$ cd terraform/modules/dedicated-node
$ terraform fmt -check -recursive   # FMT_EXIT=0
$ terraform init -backend=false     # INIT=0
$ terraform validate                # Success! → VALIDATE=0

$ cd terraform/lab
$ terraform init -backend=false     # INIT=0
$ terraform validate                # Success! → VALIDATE=0
```

### 2.2 plan（臨時 harness，`~/.hermes/profiles/mian/cache/scratch/kg-plan/`，不在 repo）

回填三池 AMI（皆為 us-west-2 實際存在、SSM／AWS 官方擁有者解析）：

| 池 | instance type | AMI | 來源 |
|---|---|---|---|
| x86 | m6i.large | `ami-09233953b3b64def8` | SSM `/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-6.1-x86_64` |
| graviton | m7g.large | `ami-05b19aba6981d0340` | SSM `…/al2023-ami-kernel-6.1-arm64` |
| gpu | g5.xlarge | `ami-0c98a24564c63f2fa` | AWS DL Base OSS Nvidia Driver GPU AMI（Ubuntu 22.04，owners=amazon） |

```
$ terraform plan -input=false -no-color
Plan: 3 to add, 0 to change, 0 to destroy.   # PLAN=0，無 error／warning
```

plan 輸出抽查（`module.dedicated.aws_launch_template.dedicated["gpu"]`）：

- `image_id = "ami-0c98a24564c63f2fa"`、`instance_type = "g5.xlarge"` ✔
- `user_data` 含 `INSTALL_NVIDIA="true"`、`RKE2_VERSION="v1.31.5+rke2r1"`、`NODE_TAINTS="node-restriction.kubernetes.io/pool=dedicated:NoSchedule"` ✔
- x86 池同段為 `INSTALL_NVIDIA="false"` ✔
- `network_interfaces.associate_public_ip_address = false`、IMDSv2 `http_tokens="required"`、EBS gp3 encrypted ✔（DoD）

### 2.3 lab 根模組 plan（`-target`）

```
$ cd terraform/lab
$ terraform plan -target=module.dedicated_nodes \
    -var 'subnet_ids=["subnet-02cd48578aac2156c"]' \
    -var 'dedicated_node_sg_ids=["sg-098781e21f287de6b"]'
Plan: 3 to add, 0 to change, 0 to destroy.   # PLAN=0
```

但 `terraform show -json` 確認三池 `image_id = None`（模組 AMI 變數預設 null）→ **此状态下 apply 必失敗**。subnet／SG 採 default VPC 實查值（`vpc-054b65e2735f9464e`、`sg-098781e21f287de6b`）。

### 2.4 實際開機可行性（DryRun，未建立任何資源）

```
$ aws ec2 create-launch-template --dry-run --launch-template-name hwyuan-dryrun-test \
    --launch-template-data '{"ImageId":"ami-09233953b3b64def8","InstanceType":"m6i.large"}'
→ DryRunOperation: Request would have succeeded   ✔ 有權限建 LT

$ aws ec2 run-instances --dry-run --image-id ami-09233953b3b64def8 \
    --instance-type m6i.large --subnet-id subnet-02cd48578aac2156c
→ DryRunOperation: Request would have succeeded   ✔ 有權限起一台專屬節點
```

### 2.5 user_data 模板安全檢查

```
$ grep -in "token|secret|password|key" templates/dedicated-userdata.sh.tftpl
→ 僅註解與 NVIDIA keyring 路徑，無實際凭證 ✔
$ bash -n templates/dedicated-userdata.sh.tftpl   # BASHN=0 ✔
```

## 3. 未解決事項

1. **AMI 回填**：apply 前必須在 `terraform/lab`（或 harness tfvars）帶入三池 `*_ami_id`；建議改为 `data.aws_ssm_parameter`／`data.aws_ami` 解析，避免寫死 AMI ID（AL2023 SSM 參數已驗證可讀）。
2. **未實際 apply／開機**：範圍限制為 validate/plan；DryRun 已證明權限充足，若要真正起一台測試節點，需一次 `terraform apply -target=module.dedicated_nodes` ＋ 由 LT `run-instances`（或另建 minimal ASG）。注意 Learner Lab 配額與 GPU（g5.xlarge）可用性需另外確認。
3. **SG 待建**：plan 用 default SG 代跑；DoD 要求專屬節點 SG（egress 限 443/53、不开 10250 入站），尚未以 terraform 交付。
4. **state backend 未啟用**：`lab/versions.tf` backend 區塊仍註解（TFSTATE.md 指引待有權限環境執行），正式 plan/apply 前需先建 state bucket。
5. 租戶 taint（`tenant=<租戶>`）仍屬 1.27a attestor 职责，LT 層不預寫（設計如此，非缺口）。

## 4. 變更檔案清單

- 新增：`docs/WORKPKG-KG.md`（本檔）
- 未修改、未刪除、未搬移任何 repo 檔案；plan harness 僅置於 agent scratch 目錄。
