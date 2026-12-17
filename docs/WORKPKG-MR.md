# WORKPKG-MR：hwyuan-infra 未完 20 項對照最新證據＋補缺口

- **日期**：2026-12-16（第九版審核後、MO/MM/MH/MI/MP 之後）
- **範圍**：0.8、0.11、0.12、0.13、0.14、0.14a、0.15、0.16、0.17、0.18、0.19a、0.20a、0.21、0.22、0.23、0.24、0.25、0.27、2.12、2.29
- **做法**：讀 STATUS-MATRIX 對應列＋最新 WORKPKG（GW/GQ/HG/JB/JC/JH/JY/LF/LJ/LQ/MI/MO/MP/IG/CE/FF/HJ/BX/C）＋本包 LIVE 實測（AWS CLI，2026-12-16）→ 已覆蓋者註「建議升完成」；缺口以檔案修正（只動 `hwyuan-infra/**`）；**未改 STATUS-MATRIX.md**。
- **驗證**：全部 terraform 目錄 `validate` 通過、`fmt -check -recursive` 通過（見下）。

---

## 一、本包程式碼修正（只動 hwyuan-infra/**）

### 1. 0.8 backend 佔位桶名補實（3 檔）
`lab/versions.tf`、`dns/versions.tf`、`lab-cluster3/versions.tf` 之註解 backend 區塊原為
`bucket = "<tf-state-bucket>"`，現補為 WORKPKG-JB 已建立並 e2e 驗證之實際桶名
**`hwyuan-tfstate-175827184138`**（versioning＋加密＋封鎖公開存取＋lock table；
`use_lockfile = true`；並發 apply 鎖實測通過）。`lab-control-asg/`、`ca-iam/` 原先已是實名，
五個根模組現在一致。backend 仍維持註解（Learner Lab 不 apply），正式環境取消註解即可啟用（BL-088 收斂為「啟用動作」而非「缺配置」）。

### 2. 0.16 補 Flow Logs bucket（DoD 明列、原 code 缺口）
0.16 DoD 要求「etcd 快照、Loki、**Flow Logs**、IRSA OIDC discovery」四類桶；`lab/` 根模組原有
前兩者＋irsa（變數控制）與 lab-logs，唯 **Flow Logs bucket 无任何程式碼**。本包新增：
- `lab/variables.tf`：`enable_flow_logs_bucket`（default true）、`flow_logs_retention_days`（default 30）
- `lab/main.tf`：`module "s3_flow_logs"`（沿用 `modules/s3`，purpose=flow-logs，lifecycle 過期 30d）

plan 實測：lab 預設 `hwyuan-flow-logs`、staging `hwyuan-staging-flow-logs` 均正確生成
（lab 預設 plan 33 to add；MI 之 staging 28-add 基線 +1 即本模組）。

### 3. 驗證結果
```
VALIDATE-OK：lab、dns、lab-cluster、lab-cluster3、lab-control-asg、rke2-ccm、ca-iam、
            modules/{cognito,dedicated-node,ecr,eventbridge,guardduty,image-builder,
                     network,rds,rke2-node,s3,sns}（共 18 個目錄）
FMT-OK：terraform fmt -check -recursive（無差異）
```
（lab 因新增 module 實例需重跑 `init -backend=false` 後 validate 通過。）

---

## 二、LIVE 實測摘要（本包，AWS CLI，2026-12-16，profile hwyuan／175827184138）

| 量測 | 結果 |
|---|---|
| RDS `hwyuan-portal-db` | **MultiAZ=true**、available、PG 18.3、db.t3.micro、20GB、BackupRetention=1、PubliclyAccessible=false、subnet group `hwyuan-lab-db`（私有） |
| ELBv2 | 僅 `hwyuan-apps-nlb`＋`hwyuan-console-alb`；**無 rke2 內部 NLB** |
| Auto Scaling | **空列表**（無任何 ASG） |
| SNS | `hwyuan-platform-alerts`、`hwyuan-abuse-alerts` 兩 topic 存在；SQS 訂閱皆已確認；**Email 訂閱兩顆皆 PendingConfirmation** |
| Cognito | 租戶池 `hwyuan-tenants`（MFA OFF；client `hwyuan-portal-client` 純 SRP、無 OAuth callback）；營運者池 `hwyuan-operators`（**MFA ON**；client `hwyuan-admin-client` **有 client secret**）；hosted UI domain `hwyuan-operators` 存在 |
| dns state | serial 5：3 個 Route 53 zone＋2 張 ACM 憑證已入 state；Cloudflare 14 筆記錄＋`aws_acm_certificate_validation` 未入 state |
| lab-cluster state | serial 12 resources **空**（backup serial 6 曾含 `aws_lb.rke2_internal`）→ 內部 NLB 已被銷毀 |
| `CLOUDFLARE_API_TOKEN` | 本 session 環境變數**未設定** → `import.sh --execute` 無法跑 CF 段 |

---

## 三、逐項裁決（20 項）

> 判準：以 `plan/docs/tasks.md` DoD 原文＋LIVE 實測為準，不以 WORKPKG 自述為準（GW 前例）。

| # | 項目 | 裁決 | 依據／缺口 |
|---|---|---|---|
| 0.8 | Terraform state bootstrap | **建議升完成** | JB：桶＋lock table＋`use_lockfile` e2e＋並發鎖實測全過；本包補齊 3 檔 backend 實名。剩「正式環境取消註解啟用」（BL-088，環境動作非缺口） |
| 0.11 | VPC 模組 | 保持部分 | `modules/network` 程式碼完（3 AZ、NAT×3、Flow Logs、dedicated subnet＋独立 NACL）、validate/fmt 過；未 apply（Lab 預設 VPC 已存在）、DoD「destroy 後可完整重建」未實測 |
| 0.12 | VPC endpoints | 保持部分 | 程式碼完；費用待估、未 apply |
| 0.13 | 安全群組與 NACL | 保持部分 | 程式碼完；未 apply，「無 SG 直接對網際網路放行」未實測 |
| 0.14 | DNS Cloudflare 委派 | 保持部分 | 功能面 BB 實測通過（3 zone、`dig NS` NOERROR、既有紀錄不受影響）；但 DoD 明列「**Terraform 以 Cloudflare provider** 加入 NS 紀錄」→ CF 14 筆未入 state。GW BL-066/067 已由 GQ/HG 修好（21 條指令、dry-run 14/14 ID 核對、`run_one` 容忍重複失敗）；**執行卡 `CLOUDFLARE_API_TOKEN` 未設定** → 留 owner 跑 `bash import.sh --execute` |
| 0.14a | ACM 憑證 | 保持部分 | BB 實測：2 張憑證 ISSUED、驗證 CNAME 已寫入、自動續約 configured；但 DoD 明列「驗證 CNAME **由 Terraform** 寫入 Cloudflare」→ 未入 state（同上卡 token）；`aws_acm_certificate_validation` 不支援 import（BL-067，已排除於腳本，屬建模限制） |
| 0.15 | ECR | 保持部分 | `modules/ecr` 已有 8 條 pull-through（7 固定＋azurecr 條件式）＋creation template 程式碼；JC 實建 3 條免凭證規則（quay/ecr-public/k8s），5 條卡 BL-087（上游需 Secrets Manager 凭證、Lab STS 拒）；DoD 列之 repo 前綴（charts/、platform-helpers/、rke2-system/、mirror-public/、tenants/）code 僅 backend/frontend 兩 repo，其餘「需要的才建」留執行期 |
| 0.16 | S3 buckets | 保持部分 | **本包補 Flow Logs bucket 程式碼缺口**；JH 實建 etcd-snapshot(30d)/loki(90d)/irsa-oidc（TF 外）；lab-logs/flow-logs 未建（apply 待）；etcd/loki/irsa 三桶未收編進 state；版本控制/加密/lifecycle 由 `modules/s3` 覆蓋 |
| 0.17 | RDS PostgreSQL | **建議升完成** | LIVE：MultiAZ=**true**（GW「未啟用」理由已過時，JY 觀察＋本包實測）、私有 subnet group `hwyuan-lab-db`＋PubliclyAccessible=false、自動備份 retention=1、密码存 Secrets Manager（GW BL-005 實測取用＋alembic 通過）→ DoD 四項全覆蓋 |
| 0.18 | Cognito | 保持部分 | 營運者池 READY：MFA ON、client secret、hosted UI domain（BV/EG）；租戶池 client 純 SRP、**無 console.hwyuan.uk callback**；Google 聯合登入 `[待確認]`（DoD 自標待定；CW 決策營運者不开放）→ 租戶池 callback／聯合登入待補 |
| 0.19a | SNS 告警主題 | 保持部分 | 兩 topic ✅、SQS 訂閱已確認 ✅；DoD「Email 訂閱確認」→ 兩顆 Email 订阅皆 **PendingConfirmation**（BL-032/033，需 owner 點確認連結）；「測試訊息送達」未驗 → 卡 owner 動作 |
| 0.20a | Image Builder AMI | 保持部分 | `modules/image-builder` 管線程式碼完（LE validate＋fmt 過、修 3 問題）；AMI 未建（完整 pipeline 需正式環境）；不在 STATUS-MATRIX 20 列內（以 WORKPKG-LJ 追蹤） |
| 0.21 | 內部 NLB | 保持部分（**不升**） | **與 WORKPKG-LJ「0.21 完成、建議升完成」矛盾**：LIVE 無 `hwyuan-rke2-reg` 內部 NLB（僅 apps-nlb＋console-alb）、lab-cluster state serial 12 空（backup serial 6 曾含 NLB）→ NLB 已遭銷毀（LF 證明 ELBv2 apply 可行後銷毀）。DoD「workers 經內部 NLB 連控制面」現況不成立，需重新 apply（BL :new） |
| 0.22 | 控制節點 ASG | 保持部分 | `lab-control-asg/` 程式碼完（HJ validate＋plan 過）、未 apply；LIVE ASG 空；現有 5 節點為手工建（MP 實測）。DoD「kubectl 見控制節點＋etcd 健康＋SSM 旗標」叢集面满足但非經 ASG |
| 0.23 | 控制節點自動帶回 | 保持部分（blocked） | FF 部分驗證：SSM `rke2-server` enabled、`Restart=always` 實測；完整「實際 kill→ASG 帶回」演練 blocked on 0.22 apply＋0.21 NLB |
| 0.24 | etcd 快照 S3 上傳 | **建議升完成（附偏差註記）** | IO：每小時 etcd-s3 上傳實測在跑（config.yaml 經 SSM 修改、18:00 實測、retention 24、首份自動快照）；MO：每日 EBS 快照 `snap-0e6e64f88142eb96b` completed（DLM AccessDenied 之替代方案）；MO 自身建議標記完成。偏差：server token 跨區複寫 blocked（Lab `s3:CreateBucket`/`iam:CreateRole` explicit deny）、還原僅 dry-run（LQ NO-GO：Lab 無法建 newData 卷）。矩陣原 BLOCKED 理由「控制節點 unreachable」已過時 |
| 0.25 | Calico 驗證 | 保持部分（偏差定案） | BX 裁決：rke2-canal 偏差定案（C 決策不重裝 Calico）、GNP enforcement 實測有效；DoD 之 Calico 專項（vxlanMode Always、MTU 8951、WireGuard）在 canal 環境不可驗 |
| 0.27 | CCM | 保持部分（決策定案） | C 決策：Lab 不启用 CCM、維持 NodePort；`terraform/rke2-ccm/` 程式碼在位（LG validate）供正式環境；DoD 字面項（providerID/zone 標籤/taint 移除/自動删 Node）未在 Lab 實測 |
| 2.12 | staging 環境 | 保持部分 | MI：env 變數化完成、staging plan 28 add（`hwyuan-staging-*` 命名）驗收；IG 復验 staging ns 實際在跑；DoD「同一套 Terraform 以變數產生 staging」plan 級已證；apply 待正式賬號（本包 flow-logs 模組計入後 +1） |
| 2.29 | 3 台控制節點（選做） | 保持部分 | CE：`lab-cluster3/` 骨架 validate 過（本包复验）、R 設計＋驗證 plan 完；未 apply；且依賴 0.21（內部 NLB 現況缺失）與 0.22（ASG 未 apply） |

**統計**：建議升完成 3（0.8、0.17、0.24〔附偏差〕）；保持部分 17。
其中 0.14/0.14a 與 0.19a 的缺口是「可修但卡外部條件」（token／owner 點確認），
0.21/0.22/0.23 是「現況資源缺失需重新 apply」，0.11/0.12/0.13/0.15/0.16/0.20a/2.12/2.29 是「程式碼完、apply 卡 Lab」。

---

## 四、重要發現（給主流程）

1. **0.17 可升完成**：GW 第九版以「Multi-AZ 未啟用」拒升，但 JY 觀察與本包 LIVE 均為 `MultiAZ=true`，DoD 四項全覆蓋 → 建議主流程覆核升等。
2. **0.21 與 WORKPKG-LJ 結論矛盾**：LJ 標「完成、建議升完成」，但 LIVE 無內部 NLB、lab-cluster state 已清空 → 內部 NLB 遭銷毀未重建。任何升等前應先確認是否重新 apply，或標記「曾完成、現況缺失」。
3. **0.24 矩陣 BLOCKED 理由過時**：「控制節點 unreachable」已由 IO 經 SSM 解決、每小時快照在跑 → 依 MO 建議升完成（CRR／還原兩子項記偏差）。
4. **0.14/0.14a 收編只差一顆 token**：`import.sh` 已修好且容忍 Phase 1 重複失敗（zone/憑證已在 state serial 5），owner 設定 `CLOUDFLARE_API_TOKEN` 後跑 `bash import.sh --execute` 即可完成 14 筆 CF 記錄收編；`aws_acm_certificate_validation` 仍無法 import（BL-067）。
5. **0.19a 只差 owner 點兩次 Email 確認連結**（BL-032/033）＋送一則測試訊息。
6. 本包未改 STATUS-MATRIX.md、未執行任何 apply/import/雲端寫入；所有 LIVE 量測為唯讀。

## 五、改了哪些檔

- `hwyuan-infra/terraform/lab/versions.tf`（backend 桶名補實）
- `hwyuan-infra/terraform/dns/versions.tf`（同上）
- `hwyuan-infra/terraform/lab-cluster3/versions.tf`（同上）
- `hwyuan-infra/terraform/lab/variables.tf`（新增 `enable_flow_logs_bucket`、`flow_logs_retention_days`）
- `hwyuan-infra/terraform/lab/main.tf`（新增 `module "s3_flow_logs"`）
- `docs/WORKPKG-MR.md`（本檔）
