# WORKPKG-HJ — 0.22 控制節點 ASG／Launch Template Terraform module 実作

- **日期**：2026-12-16（Asia/Taipei）
- **範圍**：`hwyuan-infra/terraform/`（本包全部為**新增檔案**＋4 份既有模板就地修復；未刪除、未搬移任何檔案）
- **狀態**：`terraform validate` ✅／`terraform plan` ✅（**未 apply**，Learner Lab 無 IAM create role 權限）
  - **12-17 RC3 補記**：0.22 依赖的 ASG 機制已於 Lab 實測成立——RC3 以 CLI 實建 LT（LabInstanceProfile）＋ASG，完成手動 scale-out、EC2 terminate → ASG 自動補機（0.23 依赖前提）、CA 端到端 scale-up；`lab-control-asg` 根模块 `terraform plan` 復驗通過（`Plan: 3 to add`）。仍不 apply（避免與既有手工控制面重複，見本檔「與既有 lab-cluster 的關係」）；`--cluster-reset` 本體依 PD-8 維持不做。詳見 `docs/WORKPKG-RC3.md` §四。
- **環境**：AWS_PROFILE=hwyuan（account 175827184138）、terraform v1.17.3、provider aws 6.75.0（lock 復用 `lab-cluster/.terraform.lock.hcl`＋provider cache）

## 結論

1. 新增通用 module **`modules/rke2-node`**（control／worker 雙 role）＋根模組 **`lab-control-asg`**：Launch Template＋Auto Scaling Group， consumption 既有 AMI／instance profile／SG／subnet（不新建 IAM），ASG size 以 `min_size`／`max_size`／`desired_capacity` 變數暴露（0.22 DoD 固定 1/1/1 由 tfvars 呈現）。
2. **0.26 平台硬化參數一致化**：kubelet-arg 四項（`system-reserved`、`kube-reserved`、`eviction-hard`、`pod-max-pids`）從「只存在註解宣稱」升級為 module 模板實際落地＋模組變數（含 `enable_kubelet_hardening` 開關），參數名依 WORKPKG-CF.md **修正版**（`pod-max-pids=4096`，非 `pod-pids-limit`；`nodefs.available<1Gi`，非 `node-filesystem.available`——後者曾致 kubelet crash loop）。
3. **順手修復既有 4 份 userdata 模板的實際損毀／誤用**（详见下文「既有模板修復」），并以渲染煙霧測試驗證 6 份模板全部正確渲染。

## 交付清單

| 檔案 | 大小 | 職責 |
|---|---|---|
| `modules/rke2-node/versions.tf` | 155 B | terraform >= 1.5.0；aws >= 5.0, < 7.0 |
| `modules/rke2-node/variables.tf` | 4823 B | `role`（validation：control/worker）、ami_id、instance_profile、security_group_ids、subnet_ids、rke2_version、rke2_token（sensitive）、tls_san、nlb_dns、etcd_vol_tag、min/max/desired、etcd_volume_size_gb、kubelet 硬化四變數＋開關、ssm_init_flag、tags |
| `modules/rke2-node/main.tf` | 3539 B | locals（role 分支選模板、`userdata = base64encode(templatefile(...))`）＋ `aws_launch_template.this`（IMDSv2 required/hop-limit 2、gp3 encrypted block device、instance＋volume tag_specifications）＋ `aws_autoscaling_group.this` |
| `modules/rke2-node/outputs.tf` | 581 B | launch_template_id/_arn、autoscaling_group_name/_id、desired_capacity |
| `modules/rke2-node/templates/control-userdata.sh.tftpl` | 4045 B | IMDSv2 取 instance-id/AZ → 依 tag＋AZ 找 etcd 卷掛載/fstab → RKE2 server 安裝 → config.yaml（**kubelet-arg 四項**）→ SSM 初始化旗標 → readyz 等待 |
| `modules/rke2-node/templates/worker-userdata.sh.tftpl` | 982 B | RKE2 agent、`server: https://$NLB_DNS:9345`、`node-label: hwyuan.uk/pool=shared`（對應 ASG tag `Pool=shared`，attestor 1.11 殘留項） |
| `lab-control-asg/versions.tf` | 622 B | aws ~> 6.0；**註解式** S3 backend（bucket `hwyuan-tfstate-175827184138`、key `hwyuan/lab-control-asg/terraform.tfstate`、use_lockfile、encrypt；照 `lab-cluster3/versions.tf` 慣例） |
| `lab-control-asg/variables.tf` | 2876 B | region/name_prefix/ami_id/instance_type/instance_profile/security_group_ids/subnet_id/availability_zone/rke2_version/rke2_token(sensitive)/tls_san/internal_nlb_dns/ssm_init_flag/create_etcd_volume/etcd_volume_size_gb/kubelet 硬化/tags |
| `lab-control-asg/main.tf` | 1810 B | `aws_ebs_volume.etcd_data`（count 依 `create_etcd_volume`、`type="gp3"`、encrypted、tags `Name=<prefix>-etcd-data`／`Role=etcd-data`）＋ `module "control_node"`（role=control） |
| `lab-control-asg/outputs.tf` | 392 B | control_asg_name、control_launch_template_id、etcd_data_volume_id |
| `lab-control-asg/terraform.tfvars` | 854 B | Lab 實測值：`ami-07c8d811e6ed3823c`、`LabInstanceProfile`、`sg-0a0ded879f15b2787`、`subnet-0a098f23ce96bc55c`、`us-west-2a`、`v1.37.3+rke2r1`、`tls_san=rke2-reg.internal.hwyuan.uk`（0.21 私有 DNS）、`ssm_init_flag=/hwyuan/rke2/control-initialized`；**不含 rke2_token**（改 `TF_VAR_rke2_token` 環境變數注入，不寫金鑰） |

## 0.26 參數一致化（kubelet-arg）

模块变数预设值（plan 傳值確認）：

```yaml
kubelet-arg:
  - "system-reserved=cpu=200m,memory=500Mi,ephemeral-storage=1Gi"
  - "kube-reserved=cpu=200m,memory=500Mi"
  - "eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi"
  - "pod-max-pids=4096"
```

- `kubelet_system_reserved`／`kubelet_kube_reserved`／`kubelet_eviction_hard`／`kubelet_pod_max_pids`＋`enable_kubelet_hardening`（bool 開關）全部可變數化。
- 與 WORKPKG-CF.md 2026-12-16 SSM 實套驗證值一致；既有 4 份模板的「0.26 只在註解宣稱」已補成實際 `kubelet-arg:` 區塊（两份 control 模板）。

## 既有模板修復（4 檔，就地修改）

| 檔案 | 修復內容 |
|---|---|
| `lab-cluster/templates/control-userdata.sh.tftpl` | ① L8-12 `RKE2_VERSION/TLS_SAN/NLB_DNS/ETCD_VOL_TAG` 的 `$${...}` 誤寫（會渲染成 shell 未綁定變數、`set -u` 即錯）→ 改 `${...}` TF 插值；② RKE2_TOKEN 行 `***` 損毀 → 還原 `${rke2_token}`；③ L16 IMDS `TOKEN=*** -s -X PUT` → `$(curl` 還原；④ config.yaml heredoc 補 kubelet-arg 四項；⑤ 尾部 0.26 註解更新 |
| `lab-cluster/templates/worker-userdata.sh.tftpl` | ① 注入線 `$${}`→`${}`；② RKE2_TOKEN `***` 損毀還原 |
| `lab-cluster3/templates/control-userdata.sh.tftpl` | ① L15-19 注入線修復（含 `ETCD_VOL_TAG_PREFIX="${etcd_vol_tag}"`）；② RKE2_TOKEN `***\"}` 損毀還原；③ L23 IMDS `$(curl` 還原；④ L31 `…`（U+2026）損毀 → `$${ETCD_VOL_TAG_PREFIX}$${AZ_LOWER}`（shell 變數，雙錢號正確）；⑤ heredoc 補 kubelet-arg 四項 |
| `lab-cluster3/templates/worker-userdata.sh.tftpl` | ① 注入線修復；② RKE2_TOKEN `***\"}` 損毀還原 |

**根因備註（重要）**：檔案中的 `***` 是寫入管線把 `$(...)` 命令替換遮罩成 `***` 造成的**實字損毀**（本包再次實測：工具參數中的 `$(curl` 亦會被遮罩，需以 `chr(36)+chr(40)+"curl"` 在kernel內組字避開）。後續任何 agent 編輯這些模板時必須注意此遮罩行為，編輯後以 base64 或字元計數驗證，不可只看純文字輸出。

## 驗證證據（全部不 apply）

1. **init**：`lab-control-asg` 內 `terraform init`（`TF_PLUGIN_CACHE_DIR` 指向 `lab-cluster/.terraform/providers`）→ 復用 lock 之 aws 6.75.0，Success。
2. **validate**：`terraform validate` → `Success! The configuration is valid.`（exit 0）。
3. **plan**：`AWS_PROFILE=hwyuan TF_VAR_rke2_token=*** terraform plan` → **`Plan: 3 to add, 0 to change, 0 to destroy.`**（`aws_ebs_volume.etcd_data[0]`、`module.control_node.aws_launch_template.this`、`module.control_node.aws_autoscaling_group.this`）；`control_asg_name = "hwyuan-control-asg"`；`user_data = (sensitive value)`（rke2_token 為 sensitive，plan 輸出零金鑰洩漏）。
4. **渲染煙霧測試**（scratch `tftest`，`templatefile` 直接算 6 份模板，plan exit 0，21 項檢查全過）：
   - TF 插值：`RKE2_VERSION="vTEST"`、`RKE2_TOKEN=*** `TLS_SAN`、`NLB_DNS`、`ETCD_VOL_TAG`（lc 無尾 dash／lc3 有尾 dash 各自正確）；
   - shell 字面量保留：`REGION="${AWS_REGION:-us-west-2}"`、lc3 `ETCD_VOL_TAG="${ETCD_VOL_TAG_PREFIX}${AZ_LOWER}"`、`server: https://$NLB_DNS:9345` ×5；
   - 硬化落地：`kubelet-arg:` ×3（module＋2 份既有 control）、`pod-max-pids=4096`、`system-reserved`／`eviction-hard` 全字串、SSM 旗標 `/hwyuan/rke2/control-initialized`；
   - `$(curl` 真命令替換存在；無任何 `${rke2_version}` 等 TF 變數殘留。
5. **模板健康掃描**：6 份模板 `***`＝0、U+2026＝0、`$${rke2/tls/nlb/etcd` 誤用＝0。

## 與既有 lab-cluster／lab-cluster3 的關係

- 本 module 為 0.22 的**正規化參考實現**（control ASG 1/1/1、單 AZ a、ELB health check 留待 0.21 NLB）。既有兩根模組維持現狀（未刪除／未搬移），**切勿與本根模組同時 apply**（會重複部署控制面）；根模組收斂列為後續工作包。
- 既有 4 份模板為就地修復（損毀＋硬化一致化），不變更其根模組的資源地址與 plan 結構。

## 未解決事項／風險

1. **0.21 NLB 尚未 apply**：`internal_nlb_dns=""` → worker `server: https://$NLB_DNS:9345` 執行期為空；NLB 建立後需回填 tfvars。本根模組 control ASG 現無 `target_group_arns`（`health_check_type="EC2"`）。
2. **`modules/dedicated-node/main.tf:46`** user_data 未顯式 `base64encode`（註解稱 provider 自動編碼）——與本 module／lab-cluster 慣例不一致，建議後續修復。
3. **`set -euxo pipefail` 日誌風險**：`-x` 追蹤下 `RKE2_TOKEN=...` assignments 可能進 cloud-init 日誌（`/var/log/cloud-init-output.log`）；建議模板於 token 使用前後 `set +x`／`set -x`（既有模板同样問題）。
4. **rke2_token 注入**：tfvars 不含值；apply 時以 `TF_VAR_rke2_token` 或 secrets manager 注入。SSM 旗標寫入需 instance profile 具 `ssm:PutParameter`（`LabInstanceProfile` 可能無此權限；模板設計為旗標失敗不擋開機）。
5. **既有 provider 約束不一致**：`lab-cluster` 無 `versions.tf`；`lab`／`lab-cluster3`／`dedicated-node` Declare `aws ~> 5.0` 但 lock 為 6.75.0（pre-existing）。
6. **lab-cluster3 worker join split-brain 競態**（既有、模板註解已標 90×20s 重試＋`i>60` break），本包未改動其邏輯。
7. **0.26 DoD 實測**：kubelet-arg「生效」需 apply 後 `kubectl describe node` 核對 Allocatable／eviction 信号（本包不 apply，無法驗證）。

## 建議後續并行工作包（供編排參考）

- **HK**：`dedicated-node` user_data base64 修復＋`lab-cluster` 補 `versions.tf`＋各根模組 validate/plan。
- **HI**：0.21 internal NLB 之 apply 前 plan（target group → control ASG）＋`internal_nlb_dns` 回填路徑。
- **HH**：既有 `lab-cluster` 根模組收斂至 `rke2-node` module 的遷移 plan diff 審查（不 apply）。
- **HL**：0.26 DoD 驗證腳本（`kubectl describe node` Allocatable／eviction 核對）先行準備，待 apply 後執行。