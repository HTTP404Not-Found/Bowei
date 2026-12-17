# WORKPKG-NW — hwyuan-infra 17 項未完對照＋補缺口（2026-12-16）

- **範圍**：STATUS-MATRIX v11 之 0.11、0.12、0.13、0.14、0.14a、0.15、0.16、0.18、0.19a、0.20a、0.21、0.22、0.23、0.25、0.27、2.12、2.29（17 項，現況全部「部分」）。
- **限制**：⚠️ Lab 已於 19:26 中斷（AWS explicit deny `voc-cancel-cred`、kube API 不可達）→ 本包**純本機檔案核對＋程式碼補缺口**，未使用任何叢集／AWS API；**未改 STATUS-MATRIX.md**；修改僅限 `hwyuan-infra/**`。
- **升等紀律**：沿用 v11（WORKPKG-NV）——未 apply／未收編的骨架不算完成。

## §1 方法

DoD 原文（`plan/docs/tasks.md` L58–80、L324、L364）× 矩陣 v17 列 × 最新 WORKPKG（NV 20:45 及 GW／MI／C／DD／FF／EM／BV／JH／KJ／LG 等 predecessor）三方比對；每項判定「已覆蓋→建議升完成」或「仍缺→寫出缺口」。

## §2 逐項判定與缺口（17 項）

**結論：17 項全部維持「部分」；本包建議升完成＝0 項。** 所有殘餘缺口都集中在 apply／runtime／state 收編層（Lab 中斷致無法執行）；**程式碼層缺口共 6 處已於本包補齊（§3）**。

| 項 | 判定 | 本包補齊 | 殘餘缺口（apply／runtime 層） |
|---|---|---|---|
| 0.11 | 維持部分 | ✅ F1：LT 显式关闭公開 IP | 未 apply；「destroy 後可重建」未實測（network 模組為正式環境 as-code，Lab 用 default VPC） |
| 0.12 | 維持部分 | —（程式碼已覆盖 DoD：S3 gateway＋interface endpoints 含 DoD 六項＋ssmmessages／logs） | 未 apply；費用【待估】 |
| 0.13 | 維持部分 | —（程式碼已覆盖：節點 SG 無網際網路入站、不开 22、專屬 SG 獨立、ICMP 3/4） | 未 apply；etcd 2379–2381 以 VPC 內流量收斂（非 control SG source，code comment 已記載偏差）；NLB（network 型）本體不挂 SG，DoD「NLB SG 建立時掛上」以 TG＋執行個體 SG 收斂达成（解讀已註記） |
| 0.14 | 維持部分 | —（`dns/import.sh` dry-run EXIT=0；state serial 5 已含 3 zone＋2 ACM） | 14 條 Cloudflare 記錄未 import（需 `CLOUDFLARE_API_TOKEN`＋live CF API）；execute 路徑未在 Lab 實跑；DNSSEC 委派【待實測】 |
| 0.14a | 維持部分 | —（憑證已 ISSUED，BB 實測；ACM 自動續約由 AWS 管理） | console／admin CNAME→ALB 依賴 1.6a ALB（未建）；CF 記錄收編未做；模組重複記錄瑕疵（#5，allow_overwrite）未解 |
| 0.15 | 維持部分 | ✅ F3：creation template prefix 預設扩至 DoD 六前綴 | Lab 實建僅 2 repo；8 條 pull-through rules 與 creation template 未建（`enable_*` 預設 false 對齊 Lab 現況）；第 8 條 Azure CR 需自訂 host（`azure_cr_registry_host`） |
| 0.16 | 維持部分 | —（程式碼完整覆盖：六類 bucket、版本控制／加密／生命週期、OIDC discovery 只公開 2 objects） | Lab 三 bucket（etcd-snapshot／loki／irsa-oidc）由 JH CLI 補建，**Terraform state 收編未做**；`hwyuan-lab-logs` 未建；需 AWS API（Lab 中斷） |
| 0.18 | 維持部分 | ✅ F4：cognito 模組支援營運者池參數＋`module.cognito_operators` 接線 | Lab `hwyuan-operators` 由 BV CLI 建（MFA ON、DeletionProtection ACTIVE、ops-admin），未收編 TF；`enable_operator_pool` 預設 false，啟用前需 import＋属性核对；Google 联合登入【待確認】；callback 依賴 1.6a ALB 路徑 |
| 0.19a | 維持部分 | ✅ F6：`sns_alert_emails` 变數接線两颗 topic | 兩 topic 已存在（EM 建 abuse-alerts，訂閱 PendingConfirmation）；**訂閱確認＋測試送達未完成**（runtime，需真實邮箱） |
| 0.20a | 維持部分 | —（程式碼完整覆盖：三 component、recipe、image_pipeline 漏洞掃描、LT 以 `ami_id` 參數選 AMI） | 完整管線未跑（正式環境任務，WORKPKG-P）；Lab AMI 為 CLI 手工建 |
| 0.21 | 維持部分 | ✅ F2：私有 DNS `internal.hwyuan.uk` zone＋`rke2-reg` A alias→NLB（`create_private_dns` 預設 true）＋2 outputs | NLB＋私有 zone 未 apply（`lab-cluster` state serial 12 空、NLB 曾 Destroy）；工作節點經私有位址連線未實測 |
| 0.22 | 維持部分 | ✅ F5：`target_group_arns`／`health_check_type` 变數暴露並透傳 module | 程式碼層完成但**未 apply**（C 包註記）；DoD 實測项（1 台控制節點、etcd 健康、SSM 旗標）属 Lab 既有集群而非本 TF ASG；0.21 NLB 建立後需填入 TG ARN＋設 `health_check_type="ELB"` |
| 0.23 | 維持部分 | —（支援已备：userdata 冪等挂卷、`aws_autoscaling_attachment`、`control_recovery` policy、`lab/CONTROL-RECOVERY.md` runbook） | **終止演練 BLOCKED**：需 0.21／0.22 實際 apply＋Lab 恢復；`--cluster-reset` 為 runbook 手動步骤；RTO 未記錄 |
| 0.25 | 維持部分 | —（infra 端無可修項；chart 属 hwyuan-charts，不在本包範圍） | Lab 實測用 rke2-canal 非 Calico（決策 C，owner 已接受偏差）；vxlanMode／MTU 8951／deny-all／WireGuard 為正式環境復測項【待實測】 |
| 0.27 | 維持部分 | —（`rke2-ccm` 模組＋config 三鍵＋policy＋subnet tags 已备，LG validate 通過） | Lab 不启用 CCM（決策，NodePort 替代）；DoD 三項（providerID、uninitialized taint 移除、Node 自動刪除）均為 runtime 驗證，未做；「确认内建 CCM 未執行」需正式環境實測 |
| 2.12 | 維持部分 | —（`lab/env.tf`＋`envs/staging.tfvars`＋validation 已备；MI plan exit 0、28 to add、`hwyuan-staging-*` 命名） | **TF apply 級 staging 生成＋state 收編未做**（Lab 中斷）；staging 已由 CK 以 `kubectl apply -k` 實際生成（偏差已記載）；依 MI 建議維持部分 |
| 2.29 | 維持部分 | —（`lab-cluster3` 骨架完整：3 AZ 控制節點、etcd 卷×3 每 AZ 一顆、2379–2380 仅控制節點、NLB 9345／6443、worker ASG 条件式） | 【待實測】選做 P2，未 apply；私有 DNS 复用 0.21（F2）——cluster3 刻意**不自建** zone，避免同 VPC 名稱冲突 |

## §3 本包修改檔案（6 項修復，全部於 `hwyuan-infra/terraform/**`）

- **F1（0.11）**：`modules/rke2-node/main.tf`、`lab-cluster/main.tf`（control＋worker LT）、`lab-cluster3/main.tf`（control＋worker LT）— Launch Template 加 `network_interfaces { associate_public_ip_address = false }`（DoD「Launch Template 关闭 AssociatePublicIpAddress」；子網仍由 ASG、SG 仍由 LT 提供）。
- **F2（0.21）**：`lab-cluster/main.tf` — 新增 `aws_route53_zone.private`（count  gated：`create_private_dns` 預設 true、`private_zone_name` 預設 `internal.hwyuan.uk`、关联 `var.vpc_id`）＋`aws_route53_record.rke2_reg`（A alias→`aws_lb.rke2_internal`）＋outputs `private_zone_id`／`rke2_reg_fqdn`＋2 变數。
- **F3（0.15）**：`lab/variables.tf`＋`modules/ecr/main.tf` — creation template prefix 預設由 `["mirror-public"]` 扩為 DoD 六前綴 `["platform","charts","platform-helpers","rke2-system","mirror-public","tenants"]`（enable 旗標預設 false 不變，不影響現有 plan）。
- **F4（0.18）**：`modules/cognito/main.tf` — 新增 `enable_mfa`／`admin_create_user_only`／`generate_secret` 变數，pool 加 `mfa_configuration`＋dynamic `software_token_mfa_configuration`＋`admin_create_user_config`，client `generate_secret` 参数化；`lab/main.tf` — 新增 `module.cognito_operators`（count gated、MFA/admin-only/secret/code flow 全開）；`lab/variables.tf` — `enable_operator_pool`（預設 false）＋`operator_pool_callback_urls`。租戶池行为不變（新变數預設值＝原硬編碼行為）。
- **F5（0.22）**：`lab-control-asg/variables.tf`＋`main.tf` — 暴露 `target_group_arns`（預設 `[]`）＋`health_check_type`（預設 `"EC2"`，validation EC2|ELB）並透傳 `module.control_node`，取代原「待 0.21 建立後填入」註解 placeholder。
- **F6（0.19a）**：`lab/variables.tf` — `sns_alert_emails`（預設 `[]`）；`lab/main.tf` — 接線至 `sns_alerts`／`sns_abuse` 的 `email_subscriptions`。

## §4 驗證結果

- `terraform fmt -recursive`（lab、lab-cluster、lab-cluster3、lab-control-asg、modules）：exit 0，無檔需重排。
- `terraform validate`：**7 個根目錄全數 OK**（lab、lab-cluster、lab-cluster3、lab-control-asg、dns、ca-iam、rke2-ccm）。lab 因新增 module 实例需先 `terraform init -backend=false`（已執行，exit 0）。
- 未使用任何 AWS API／叢集操作；`dns/import.sh` 僅 dry-run（EXIT=0，無寫入）。

## §5 交接項（Lab 恢復後／owner）

1. `dns/import.sh --execute`（需 `CLOUDFLARE_API_TOKEN`）收編 14 條 CF 記錄（0.14／0.14a）。
2. 0.16 三 bucket＋0.19a `sns_abuse` topic＋0.18 `hwyuan-operators` 池之 TF state 收編（import）。
3. 0.21 apply 後：回填 `lab-control-asg` 的 TG ARN＋`health_check_type="ELB"`（F5 变數已就緒），並以 `rke2_reg_fqdn`（F2 output）作為 tls_san／server 位址。
4. 0.15：owner 决定後設 `enable_ecr_pull_through`／`enable_ecr_creation_template`＝true 並提供 `azure_cr_registry_host`。
5. 0.19a：完成 Email 訂閱確認＋測試送達（runtime）。
6. 0.18：`enable_operator_pool` 啟用前 import＋核对 MFA／密碼政策／client 属性；callback 待 1.6a ALB。
7. 0.23 終止演練、2.12 TF apply 級 staging：BLOCKED on Lab 恢復。

## §6 與 v11 矩陣核對

本包未改 STATUS-MATRIX.md；統計維持 60／101／2／3＝166。17 項判定均「維持部分」，與 v11 一致，無升等／降等；本包贡献為 §3 六处程式碼缺口補齊＋§2 逐項缺口明細，供下一次矩陣更新（v12）直接引用。
