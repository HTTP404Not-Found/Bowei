# WORKPKG-LE — 0.20a EC2 Image Builder module validate＋Learner Lab 可行性評估

日期：2026-12-16｜狀態：完成（validate＋fmt 通過；修正 2 處實測發現的錯誤；**未執行任何 apply／plan／AWS 寫入**，僅唯讀 API 查詢）

## 結論

1. **`terraform/modules/image-builder/` validate＋fmt 通過**（Terraform v1.17.3、aws provider 5.100.0、lock 檔 `~> 5.0`）。
2. **實測抓到並修正 2 個会让建置失敗的錯誤**：
   - `var.parent_image_ssm_parameter` 預設指向 `ebs-gp2` 路徑 → us-west-2 實測 `ParameterNotFound`；Canonical 24.04 current 只發布 `ebs-gp3`（實測值 `ami-07c8d811e6ed3823c`）。已改預設為 gp3 路徑。
   - airgap component 下載檔名 `rke2-images-amd64.tar.zst` → 實測 GitHub release（v1.31.5+rke2r1、v1.37.3+rke2r1）均 404；正式檔名為 `rke2-images.linux-amd64.tar.zst`（含 `.linux-`）。已修正 main.tf 與 README。
3. **Learner Lab 可行性判定：不可行（不能 apply），只能停在 validate**。理由（全部實測）：
   - 目前身份 `voclabs/…@live.asia.edu.tw`（帳號 175827184138）**沒有 imagebuilder:* 任何權限**：`ListImagePipelines`／`ListImageRecipes` 均回 `AccessDeniedException`（no identity-based policy allows）。連讀取都不允許，建置不可能。
   - Lab **不能建 IAM role**（`Pvoclabs1` explicit deny，實測 iam:GetPolicy 亦被拒；DECISIONS-LOG #四 已記載）→ Image Builder 所需 service role（信任 imagebuilder.amazonaws.com＋AmazonImageBuilderLoggingPolicy）與任何新 instance profile 都建不了。
   - 帳號內僅有 `LabInstanceProfile`（→`LabRole`）與 EMR 預設 profile；`LabRole` 掛的是 SSM/EKS/ECR-read-only＋3 張 VocLab policy，**不含** Image Builder 相關權限，且無法 attach 新 policy（IAM 寫入被 explicit deny）。
   - 無任何 ImageBuilder／Inspector 相关 role（list-roles 30 個中無 `imagebuilder`／`inspector` 字样）。
   - 結論與 tasks.md／WORKPKG-P 標記一致：0.20a 完整管線需正式環境；Lab 內模組定位＝**程式碼完成＋validate 通過，未 apply**，矩陣狀態維持「部分」。
4. **正式環境 apply 前提清單**（見下「未解決事項」）：imagebuilder 權限身份、Image Builder service role、具 SSM＋ECR pull 的 build instance profile、scanning 所需 Inspector 授权、`ecr_provider_download_url` 來源拍板。
5. 模块本体设计仍符合 0.20a DoD（Ubuntu 24.04＋鎖定版 RKE2＋airgap tarball＋ecr-credential-provider＋每次建置漏洞掃描＋版本號＋SSM 參數供 Launch Template 選 AMI）；修正不影響 DoD 對照。

## 證據

### validate／fmt（修正後重跑）

```
$ cd terraform/modules/image-builder
$ terraform validate
Success! The configuration is valid.
$ terraform fmt -check
（無輸出＝OK）
```

### Lab IAM／API 實測（2026-12-16，us-west-2，全部唯讀）

| 查詢 | 結果 |
|---|---|
| `aws sts get-caller-identity` | `assumed-role/voclabs/user3871534=112021004@live.asia.edu.tw`，Account 175827184138 |
| `imagebuilder:ListImagePipelines` | **AccessDeniedException**（no identity-based policy allows，resource `arn:aws:imagebuilder:us-west-2:…:image-pipeline/*`） |
| `imagebuilder:ListImageRecipes` | **AccessDeniedException**（同上） |
| `iam:list-instance-profiles` | 僅 `EMR_EC2_DefaultRole`、`LabInstanceProfile`（→`LabRole`） |
| `LabRole` attached policies | AmazonSSMManagedInstanceCore、AmazonEKSClusterPolicy、AmazonEC2ContainerRegistryReadOnly、AmazonEKSWorkerNodePolicy＋3 張 VocLab managed policy（**無** Image Builder／Inspector 相關） |
| `iam:GetPolicy`（VocLab managed policy） | **AccessDenied**（explicit deny in `Pvoclabs1`）→ IAM 寫入（建 role／attach policy）不可行 |
| `iam:list-roles`（30 個） | 無任何 `imagebuilder`／`inspector` 相关 role |
| SSM `…/24.04/stable/current/amd64/hvm/ebs-gp2/ami-id` | **ParameterNotFound** |
| SSM `…/ebs-gp3/ami-id`（同路徑） | `ami-07c8d811e6ed3823c`（存在） |
| GitHub release `v1.31.5%2Brke2r1/rke2-images-amd64.tar.zst` | **404** |
| GitHub release `v1.31.5%2Brke2r1/rke2-images.linux-amd64.tar.zst` | **200**（v1.37.3+rke2r1 同） |
| GitHub release `v1.31.5%2Brke2r1/rke2.linux-amd64.tar.gz` | 200（install-rke2 component 的 URL 正確；`+` 與 `%2B` 兩種寫法均可解析） |
| 預設 VPC／subnet／SG | vpc-054b65e2735f9464e、4 個 public subnet（a–d）、`hwyuan-lab-sg` 等存在 → Lab 若可跑，`subnet_id`／`security_group_ids` 有現成值可填 |

### 修正內容（本次改動檔案）

| 檔案 | 改動 |
|---|---|
| `terraform/modules/image-builder/variables.tf` | `parent_image_ssm_parameter` 預設 `ebs-gp2` → `ebs-gp3`（實測 gp2 路徑不存在） |
| `terraform/modules/image-builder/main.tf` | airgap component 下載檔名 `rke2-images-amd64.tar.zst` → `rke2-images.linux-amd64.tar.zst`（實測 404→200） |
| `terraform/modules/image-builder/README.md` | 資源表同步 airgap 檔名＋實測註記 |

未刪除、未搬移任何檔案；未改其他模块。

## 未解決事項

1. **正式環境 IAM 三件套**（apply 前必须，Lab 做不了）：
   - Image Builder **service role**（信任 policy `imagebuilder.amazonaws.com`＋`AmazonImageBuilderLoggingPolicy`）；
   - build **instance profile**（SSM core＋ECR pull＋EC2 注册所需权限）；
   - 执行身份需 `imagebuilder:*`＋`iam:PassRole`（PassRole 给上述两个 role）。
2. **漏洞掃描（DoD 要求）**：`image_scanning_configuration` 依赖 Inspector；正式账号需确认 Inspector 已启用＋service-linked role 可建。若不可行，依 README 降級 `enable_image_scanning = false` 並记录差异（Lab 目前连 API 都不给，此项无法实测）。
3. **`ecr_provider_download_url` 来源未拍板**【不確定】（承 WORKPKG-AP #3）：awslabs 無公版獨立二進位；社群 fork dntosas/ecr-credential-provider 有 Linux amd64 產物；正式採用前需確認来源＋在 component 內加 `sha256sum -c`。
4. **`distribution_region`**：預設 us-west-2；依 0.2 Region 決策（DECISIONS-LOG #1：Lab 唯一 us-west-2，正式另議）。
5. **Lab 內 wiring**：即使正式環境建好 AMI，Lab 端消費方式＝`lab-cluster` `var.ami_id` 改接 `data.aws_ssm_parameter`（`/hwyuan/rke2-ami/latest-ami-id`）；本包未動 `lab-cluster/`（範圍外）。
6. **Lab 若未來開放 imagebuilder 權限**：可直接用現有 `vpc-054b65e2735f9464e` 的 public subnet（如 subnet-0a098f23ce96bc55c，us-west-2a）＋`hwyuan-lab-sg` 填模块必填变数；但 instance profile 仍需含 Image Builder 权限的既有 role（目前不存在）。
7. **matrix 更新**：STATUS-MATRIX 0.20a 列可补记「LE：validate 通過＋修正 parent image gp3／airgap 檔名 2 處；Lab IAM 实测不可行」——本包范围只写 WORKPKG-LE.md，矩阵行留给母工作包统一更新。
