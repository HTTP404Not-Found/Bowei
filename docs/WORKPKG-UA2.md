# WORKPKG-UA2｜hwyuan-infra B：0.21／0.25／0.27／2.12 殘項補完

> 日期：2026-12-17｜範圍：`hwyuan-infra/**`（STATUS-MATRIX.md 未改）
> 環境：AWS_PROFILE=hwyuan（account 175827184138，STS 實測可用）；
> KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
> 前次阻礙「STS 憑證已撤銷（voc-cancel-cred）」已失效——本包全部 plan/apply/實測均以真實憑證執行。

## 一、做了什麼

### 0.21 內部 NLB 與 LIVE 矛盾（✅ 已消除）
- 現況確認：LIVE 原僅 `hwyuan-apps-nlb`＋`hwyuan-console-alb`，無 `hwyuan-rke2-reg`；
  `lab-cluster/terraform.tfstate` 為空 state（serial 12，備份 serial 6 曾含 NLB）→ NLB 確已 Destroy，矛盾屬實。
- **targeted apply**（`terraform/lab-cluster`，僅 0.21 相關資源，不含 EC2/ASG 以控成本）：
  7 資源建立成功——`aws_lb.rke2_internal`、`aws_lb_target_group.rke2_supervisor/rke2_api`、
  `aws_lb_listener.supervisor/api`（9345＋6443）、`aws_route53_zone.private`、`aws_route53_record.rke2_reg`。
- 集群內私有 DNS 解析實測：`nslookup rke2-reg.internal.hwyuan.uk` → 172.31.5.177（NLB 內部 IP）。
- target 註冊：NLB TG attachment 於碼中綁 ASG（未 apply），故以 CLI 將既有控制節點
  `i-089739bd5c907ece9` 註冊進兩個 TG → 雙 TG **healthy**。
- SG 放行：節點 SG `sg-0a0ded879f15b2787` 原僅放行 9345 自 bastion IP；以 CLI 新增
  9345／6443 自 VPC CIDR `172.31.0.0/16`（rule `sgr-0087107b4537dc722`／`sgr-06078bf375e49a7b2`，
  Description 前綴 `UA2 0.21 NLB health`）。
- E2E 實測（集群內 pod 經 NLB DNS）：
  - `curl -sk https://rke2-reg.internal.hwyuan.uk:6443/version` → K8s 標準 `{"code":401,"reason":"Unauthorized"}`（未用 token， proves 轉發通）
  - `curl -sk https://rke2-reg.internal.hwyuan.uk:9345/cacerts` → `-----BEGIN CERTIFICATE-----`（CN `rke2-server-ca@1797362265`）
- 測試 pod（ua2-dnstest／ua2-e2e／ua2-curl）全數清除。

### 0.25 Calico 驗證（✅ canal 環境可驗子項全數實測；純 Calico 子項標「待處理」）
SSM 直查控制節點 `i-089739bd5c907ece9`＋集群側實測：
- CNI 現況：`rke2-canal` DaemonSet 5 pods 全 Running；節點 OS 層同時跑
  `calico component felix`（pid 3346）＋`calico component node`（pid 3350）→ canal＝flannel 資料面＋calico felix 政策面（印證 WORKPKG-BX「Felix enforcement 生效」結論）。
- **vxlan 模式實測**：`flannel.1`＝vxlan id 1、local 172.31.8.178、dev ens5、**dstport 8472**、**MTU 8951**。
- **MTU 8951 實測**（矩陣原標「未實測」）：底層 `ens5` MTU **9001**（jumbo）；overlay flannel.1 8951；pod veth（cali*）與 pod 內 eth0 均 **1450**。
- **跨節點 path-MTU 邊界實測**（alpine pod，跨節點 10.42.4.x→10.42.3.x）：
  - DF、payload 1422B（總 1450B）：**3/3 通過，0% loss**（rtt ~1ms）
  - DF、payload 1430B（總 1458B＞1450）：失敗（exit 1）→ pod 路徑 MTU 恰為 1450，與预期一致。
- **deny-all NetworkPolicy 實測**（ns `ua2-netpol`）：baseline REACHABLE → 套用 deny-all → **BLOCKED** → 刪除 → **REACHABLE**（felix sync ~20s）。測試 ns/pod 全數清除。
- **待處理**：純 Calico 專屬子項（Calico IPAM `vxlanMode`、WireGuard 資料面加密）在 canal 環境不適用，無法驗證——維持矩陣偏差註記，留待正式環境換純 Calico 時補測。
- 失敗紀錄：busybox ping 不支援 `-M do`（2 次）→ 改 alpine＋iputils 成功；未達「失敗 3 次」門檻。

### 0.27 CCM（✅ plan 級驗證通過；apply 依決策保留）
- `terraform/rke2-ccm`：`init`＋`validate` 通過。
- **plan 級實測**（STS 已恢復，前阻礙解除）：以 Lab 實際參數
  （4 個 default VPC 子網 `subnet-02cd48578aac2156c`／`097dcbac56a9ec860`／`0a098f23ce96bc55c`／`04c583c24f871f616`、`node_role_name=LabRole`、`cluster_name=hwyuan`）
  → **`Plan: 10 to add, 0 to change, 0 to destroy`**（IAM policy×1＋LabRole attachment×1＋4 子網×2 discovery tags）。
  plan 檔：`~/.hermes/profiles/mian/cache/scratch/ua2-ccm-plan.tfplan`（scratch，未入 repo）。
- **未 apply**：Lab 不启用 CCM 為既定決策（避免 Lab 成本／濫用；NodePort 維持）。
  但旧註記「無 ELB 權限」已不成立——0.21 實測 ELBv2 建立權限可用；README 已更正，
  apply 留待正式環境（須填正式 subnet_ids／node role）。
- 現況確認：`LabInstanceProfile` 僅掛 `LabRole`（無自建 node role）；4 子網 Tags 全空（discovery tags 確未存在，與 plan 一致）。

### 2.12 staging 變數化（✅ 補上 state 隔離實測；MI 變數化成果複驗）
- 前提確認：`hwyuan-tfstate-175827184138` bucket **存在**（us-west-2、versioning Enabled）；
  `versions.tf` backend 已由 WORKPKG-UA1 正式啟用（非註解）。
- **state 隔離實測**（scratch 副本 `ua2-staging-test/`，不干擾 UA1 在用的 `lab/` 目錄）：
  `terraform init -backend-config="key=hwyuan/staging/terraform.tfstate"` →
  該 key 下 state 為空（`No state file was found`）→ **與 lab state 隔離正確**；
  且未污染既有 `hwyuan/lab/terraform.tfstate`（bucket 內僅 lab／verify keys，無 staging key 物件殘留）。
- **staging plan 複驗**：`terraform plan -var-file=envs/staging.tfvars` → **37 to add（全 create、0 change/destroy）**，
  含 S3／ECR／SNS／Cognito（`cognito_tenant`）／dedicated-node launch template／EventBridge 等，
  命名全帶 `hwyuan-staging` 前綴（`local.effective_name_prefix` 生效，MI 設計驗證）。
  plan 檔：scratch `ua2-staging-test/staging-plan.tfplan`。
- **未 apply**：apply 級留待正式帳號套件（WORKPKG-IG §2.3、§六 IG-3 既定）；
  staging-env.md §3 節點規模／域名差異不在本根模組範圍（Lab 節點為 CLI 建立）。
- 计費標籤（`Environment`／`env=staging`）：grep `lab/ modules/ rke2-ccm/` 仍 **0 筆** →
  標「待處理」（需各模組加 tags 介面，超出本包「只補殘項＋不動碼結構」範圍，留待正式套件）。

## 二、改了哪些檔（全部在 hwyuan-infra/**；未刪未搬；STATUS-MATRIX.md 未碰）

| 檔案 | 變更 |
|---|---|
| `terraform/lab-cluster/main.tf` | 檔頭註解更新：STS 已恢復、0.21 NLB 已 targeted apply 常驻＋E2E 通過（原「憑證失效、未在 Lab apply」過時敘述） |
| `terraform/rke2-ccm/README.md` | 狀態節更新：plan 級驗證通過（10 to add）、未 apply 理由改為純決策、更正「無 ELB 權限」旧註記 |
| `terraform/lab/envs/staging.tfvars` | 註解更新：state 隔離已實測（獨立 key 指令＋37 to add 結果） |
| `terraform/lab/TFSTATE.md` | 檔头狀態行更新：bucket 已建立（§7）、backend 已啟用（UA1）、staging 隔離已實測 |
| `docs/WORKPKG-UA2.md` | 本檔（新增，依 repo 惯例置於 `docs/`，與 UA3／UA10／UA13 同層） |

非檔案層變更（CLI／apply，已於上文記錄）：lab-cluster state 0→7 資源；NLB／TG／listener／私有 zone 建立；
控制節點 SG 新增 2 條入站規則；target CLI 註冊（**drift 註記**：target 註冊與 SG 規則不在 Terraform state，
全量 `terraform plan` 時 TG attachment 仍以 ASG 為準，屬已知偏差，留待正式環境碼化）。

## 三、是否通過驗證

| 項 | 結果 | 證據 |
|---|---|---|
| 0.21 NLB apply | ✅ 通過 | 7 resources applied；NLB active/internal；listeners 9345＋6443；state list 7 資源 |
| 0.21 私有 DNS | ✅ 通過 | zone Z0677168J6F96A9EKASL 關聯 VPC；集群內 nslookup → 172.31.5.177 |
| 0.21 E2E | ✅ 通過 | 6443→K8s 401 JSON（無 token 预期）；9345→CA cert PEM；雙 TG healthy |
| 0.25 vxlan/MTU | ✅ 通過 | flannel.1 vxlan id 1 dstport 8472 MTU 8951；ens5 9001；pod 1450 |
| 0.25 path-MTU | ✅ 通過 | DF 1450B 通過／1458B 失敗（邊界精確） |
| 0.25 deny-all | ✅ 通過 | REACHABLE→BLOCKED→REACHABLE |
| 0.25 純 Calico 子項 | ⏸ 待處理 | canal 環境不適用（vxlanMode Calico IPAM／WireGuard），留正式環境 |
| 0.27 plan | ✅ 通過 | 10 to add（validate Success；plan 檔留存 scratch） |
| 0.27 apply | ⏸ 依決策保留 | Lab 不启用 CCM；正式環境再 apply |
| 2.12 state 隔離 | ✅ 通過 | staging key 下 state 空、未污染 lab state |
| 2.12 staging plan | ✅ 通過 | 37 to add 全 create、hwyuan-staging 前綴生效 |
| 2.12 apply／計費標籤 | ⏸ 待處理 | apply 留 IG-3 正式套件；Environment tags 需模組改造 |

矩陣升等建議（供_parent_ 參考，本包未改 STATUS-MATRIX.md）：
- 0.21：部分 → **完成**（NLB 常驻 LIVE、E2E 通過、矛盾消除；target/SG drift 已註記）
- 0.25：部分 → **完成（canal 範圍）**＋偏差註記（純 Calico 子項待處理）
- 0.27：維持**部分**（plan 級通過但 Lab 不 apply，符合矩陣「Lab 不启用→維持部分」慣例）
- 2.12：部分 → 可升**完成（plan＋state 隔離級）**或維持部分（若要求 apply 級）；計費標籤待處理

## 四、規則遵循
- 不刪不搬檔 ✅（僅新增 WORKPKG-UA2.md＋內容更新）
- 不改 STATUS-MATRIX.md ✅
- 只動 hwyuan-infra/**（code）＋docs/WORKPKG-UA2.md（交付文件，依慣例位置）✅
- 失敗 3 次標待處理 ✅（busybox ping 2 次失敗後改 alpine 成功，未觸發；純 Calico／apply 級為範圍外，標待處理）
- 測試資源全數清除 ✅（ua2-dnstest／ua2-e2e／ua2-curl／ua2-mtu×2／ua2-p1／ua2-p2／ns ua2-netpol）
- 敏感值：全程未使用真實 rke2 token（E2E 以 401/CA cert 驗證轉發層）✅