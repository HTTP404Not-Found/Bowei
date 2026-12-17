# 安全控制基線（Security Baseline）

- 日期：2026-12-16
- 範圍：整理目前**實際做了什麼**的安全控制；只描述已落地／已驗証的事實，設計意圖見各原始文件。
- 資料來源：`hwyuan-gitops/policies/{vap,kyverno}`、`lab/VAP-TEST.md`、`hwyuan-gitops/VAP-FIX.md`、`lab/COGNITO-TEST.md`、`lab/AWS_RESOURCES.md`、`lab/APPLY_STATE.md`、`docs/abuse-baseline.md`、`hwyuan-portal/backend/app/cognito_jwt.py`、`hwyuan-charts/charts/tenant/templates/*.yaml`。

## 1. 控制總表

| # | 控制 | 狀態 | 證據 | 缺口 |
|---|------|------|------|------|
| 1 | VAP：tenant-runtimeclass-and-nodes（共享池必須 kata runtimeClass、tenant nodeSelector、禁 nodeName） | ✅ 已實作＋已驗証 | `policies/vap/tenant-runtimeclass-and-nodes.yaml`；`lab/VAP-TEST.md`（RKE2 v1.37.3 實機拒絕 2 條違規、合法 Pod 通過） | 無（apply 時 CEL 編譯成功的唯一原始 VAP） |
| 2 | VAP：tenant-host-isolation（共享池拒絕 hostNetwork/hostPID/hostIPC/hostPath/hostPort） | ✅ 已實作＋已驗証 | `policies/vap/tenant-host-isolation.yaml`（含 `has(c.ports)` 守衛修正版）；`hwyuan-gitops/VAP-FIX.md`（修正 CEL 後 apply 成功、實機拒絕測試通過） | 原檔曾 CEL 編譯失敗（`flatMap` 不存在、欄位位置錯誤），已由 VAP-FIX 修正 |
| 3 | VAP：tenant-image-source（租戶鏡像必須來自指定 ECR registry） | ✅ 已實作＋已驗証 | `policies/vap/tenant-image-source.yaml`（`\.`→`[.]` 修正、含 Binding）；`VAP-FIX.md` apply＋實機拒絕通過 | 正則含 `REPLACE_ACCOUNT`/`REPLACE_REGION` 佔位符，部署前需替換為實際帳號／區域 |
| 4 | VAP：tenant-kata-annotations-and-svc（租戶 Service/annotations 約束） | ✅ 已實作＋已驗証 | `policies/vap/tenant-kata-annotations-and-svc.yaml`（三元運算子 overload 修正版）；`VAP-FIX.md` apply＋實機拒絕通過 | 同上：佔位符替換 |
| 5 | Kyverno：dedicated-mutate（專屬節點注入 tenant affinity／taint-tolerations） | ✅ 已實作 | `policies/kyverno/dedicated-mutate.yaml`；`tests/dedicated-mutate/`（kyverno-test.yaml pass/deny 案例） | 未見集群級 apply 驗証記錄（有 unit test） |
| 6 | Kyverno：dedicated-validate（專屬池：nodeSelector 限本租户、禁 nodeName） | ✅ 已實作 | `policies/kyverno/dedicated-validate.yaml`；`tests/dedicated-validate/` deny/pass 案例 | 同上 |
| 7 | Kyverno：shared-pool-mutate（共享池注入 runtimeClassName/kata nodeSelector 等） | ✅ 已實作 | `policies/kyverno/shared-pool-mutate.yaml`；`tests/shared-pool-mutate/`（含 mutated 後期望輸出） | 同上 |
| 8 | Kyverno：shared-pool-validate（共享池五規則：runtime-class-must-be-kata、node-selector-controlled、deny-nodename、deny-host-namespaces、deny-hostpath） | ✅ 已實作 | `policies/kyverno/shared-pool-validate.yaml`（170 行）；`tests/shared-pool-validate/` deny/pass 案例 | 同上 |
| 9 | Kyverno：tenant-images（租戶鏡像來源限制，mirrorRe/tenantRe） | ✅ 已實作 | `policies/kyverno/tenant-images.yaml`；`tests/tenant-images/` | 同上；與 VAP #3 功能重疊（雙層防護） |
| 10 | Kyverno：windows-validate（Windows 工作負載：deny-hostprocess、deny-privileged-windows、deny-linux-windows-runtimeclass 混用） | ✅ 已實作 | `policies/kyverno/windows-validate.yaml`（比對 `spec.os.name: windows` 或 `runtimeClassName: windows-2022`） | 未見集群級 apply 驗証記錄 |
| 11 | NetworkPolicy：tenant-baseline（租戶命名空間 ingress/egress 基線，含 ipBlock 限制） | ✅ 已實作 | `hwyuan-charts/charts/tenant/templates/networkpolicy.yaml`；`charts/tenant/tests/tenant_test.yaml` | IMDS／CIDR 往返封鎖改由 Calico 層處理，此 NP 本身不含 |
| 12 | Calico GlobalNetworkPolicy：租戶 deny（拒 169.254.0.0/16 含 IMDS 169.254.169.254；依信任等級拒 TCP 25/465/587 與 UDP 放大埠） | ✅ 已實作（chart 模板） | `hwyuan-charts/charts/tenant/templates/globalnetworkpolicy.yaml`；`docs/abuse-baseline.md` §1.4 | `docs/ISOLATION-TEST.md` 記錄「IMDS 被擋」實機**未測**；GNP 是否已部署到集群未見記錄 |
| 13 | Cognito SRP 認證（無 client secret；僅 ALLOW_USER_SRP_AUTH + ALLOW_REFRESH_TOKEN_AUTH） | ✅ 已實作＋已驗証 | `lab/COGNITO-TEST.md` §4.2：pycognito 完整 SRP 流程取到 AccessToken/IdToken ✅；`lab/AWS_RESOURCES.md`：`describe-user-pool-client` AuthFlows 實際輸出 | USER_PASSWORD_AUTH 未啟用（已验証被拒，屬設計选择） |
| 14 | Cognito JWT 驗証（RS256 + kid 挑 JWKS key、驗 exp/iss；AccessToken 無 aud → verify_aud=False） | ✅ 已實作 | `hwyuan-portal/backend/app/cognito_jwt.py`（`CognitoJwtVerifier.verify_token`）；`lab/COGNITO-TEST.md` §5 JWKS/OIDC discovery endpoint | 缺 kid 或 JWKS 無對應 key 即拒（fail-closed，設計正確） |
| 15 | GuardDuty detector（CloudTrail、VPC Flow Logs、DNS Logs、S3 Data Events、EKS Audit、Malware Protection、RDS Login、Lambda Network Logs） | ✅ 已實作＋已驗証 | `docs/abuse-baseline.md` §3.1：`aws guardduty create-detector --enable`、`get-detector` Status、`list-findings` 實際執行（detector 88d13dd6…）；`hwyuan-infra/terraform/modules/guardduty/` | 多帳號鋪設范围見 abuse-baseline §4 缺口 |
| 16 | EventBridge → SNS 告警串接（`hwyuan-guardduty-to-sns` rule，target `hwyuan-platform-alerts` topic） | ✅ 已實作＋已驗証 | `docs/abuse-baseline.md` §3.2：規則實際建立；SNS topic 預設 policy（SourceOwner 條件） | 下游 abuse-worker consumer **未實作**，告警目前僅停在 SNS/EventBridge，無訂閱者 |
| 17 | Route 53 Resolver DNS Firewall（惡意／釣魚網域阻斷＋查詢日誌） | ❌ 未實作 | `docs/abuse-baseline.md` §1.3 設計、§3.3 | Learner Lab 權限不足被拒（`AccessDenied`）；未落地 |
| 18 | IMDSv2（節點 metadata hop limit 收緊） | ⚠️ 部分／未驗証 | `docs/ISOLATION-TEST.md` 列為待測項；`docs/phase1-coverage.md` 1.11 記錄「IMDSv2 hop limit …未做」 | EC2 metadata_options 未在 Terraform 固化；集群內 IMDS 阻擋依賴 #12 GNP（未部署／未測） |
| 19 | SG 最小暴露（僅放行必要連接埠） | ⚠️ 部分 | `lab/APPLY_STATE.md`：sg-0a0ded879f15b2787 僅新增 ingress tcp 30081、30090（NodePort） | 該兩條規則 cidr 為 **0.0.0.0/0**——NodePort 對全网開放，非封鎖式；缺預設 deny-all＋白名單收緊 |
| 20 | 無公開 IP（工作節點不配 EIP／public IP） | ⚠️ 待確認 | `lab/AWS_RESOURCES.md` 資源總表未列 EIP；節點經 SSM 操作（`lab/DEPLOY_STATE.md` 提及 SSM 修复） | 未見明確「無 EIP／private-only subnet」的验証輸出；需在 Terraform/CLI 層补驗証 |
| 21 | Host 隔離（host namespaces/hostPath/hostPort/privileged 限制） | ✅ 已實作＋已驗証 | 雙層：VAP #2（`tenant-host-isolation`，實機拒絕通過）＋ Kyverno #8（deny-host-namespaces/deny-hostpath）；DoD 標注「共享池 host namespaces/hostPath/hostPort 拒絕」 | privileged 限 kata 或專屬節點——受限路徑（kata 內 privileged）未見独立测试 |
| 22 | S3 公開存取封鎖 | ✅ 已實作＋已驗証 | `lab/AWS_RESOURCES.md`：`aws s3api get-public-access-block --bucket hwyuan-lab-artifacts-…` 實際執行輸出 | — |

## 2. 分層摘要

### 2.1 准入控制（Admission）
- **4 組 VAP**（tenant-runtimeclass-and-nodes、tenant-host-isolation、tenant-image-source、tenant-kata-annotations-and-svc）全部已 apply 到 RKE2 並通過實機拒絕測試（`lab/VAP-TEST.md`、`VAP-FIX.md`）。
- **Kyverno 6 檔**（dedicated-mutate/validate、shared-pool-mutate/validate、tenant-images、windows-validate）附完整 kyverno-test unit test；共享池 validate 含 5 條規則。

### 2.2 網路隔離
- 租戶 namespace 有 NetworkPolicy（tenant-baseline）＋ Calico GlobalNetworkPolicy 模板（IMDS、郵件埠、放大埠 deny）。
- 缺口：GNP 實機部署與「跨 ns 不通、IMDS 不可達」的端到端測試未做（ISOLATION-TEST.md 已標記）。

### 2.3 身分與憑証
- Cognito：SRP-only（無 client secret）、JWT RS256 验章（kid/JWKS、exp、iss）已実作並實機验証（COGNITO-TEST.md）。
- 本文件與任何提交物**不含任何金鑰／密鑰／token 值**。

### 2.4 偵測與告警
- GuardDuty detector 已建立启用；EventBridge→SNS 規則已建立（含實際 CLI 輸出）。
- 缺口：SNS 無訂閱者（abuse-worker 未做）；DNS Firewall 權限不足未落地。

### 2.5 雲端基礎設施
- SG 只開 NodePort 30081/30090，但 cidr 0.0.0.0/0；缺封鎖式收緊。
- 無公開 IP：未見明确验証；Terraform 未固化 IMDSv2 metadata_options。

## 3. 缺口清單（依優先序）

1. **SG 0.0.0.0/0 NodePort**：改為封鎖式（封鎖来源或經 ALB/白名單），否则租戶 NodePort 對全网開放。
2. **Calico GNP 未部署＋未測**：IMDS/跨 ns 阻擋只有模板，無集群验証（ISOLATION-TEST「IMDS 被擋：未測」）。
3. **IMDSv2 hop limit**：Terraform 未固化、未验証（phase1-coverage 1.11 明示「未做」）。
4. **DNS Firewall**：Learner Lab 權限不足，需有权限帳號或改由其他方式（如自建 resolver 過濾）。
5. **告警下游**：SNS 無訂閱者，GuardDuty finding 不會觸發自動處理。
6. **VAP 佔位符**：tenant-image-source 的 `REPLACE_ACCOUNT`/`REPLACE_REGION` 需在正式部署前替換。
7. **無公開 IP 驗証**：補 `aws ec2 describe-addresses`／describe-instances PublicIp 為空的實際輸出。
8. **Kyverno 集群级 apply 验証**：现有证据多為 unit test，缺 apply 後集群實測記錄（VAP 已有，Kyverno 未見）。

## 4. 重現方式

```bash
# VAP/Kyverno 政策檔
ls hwyuan-gitops/policies/vap/ hwyuan-gitops/policies/kyverno/
# 集群验証記錄
cat lab/VAP-TEST.md hwyuan-gitops/VAP-FIX.md
# Cognito
cat lab/COGNITO-TEST.md
# 偵測層
grep -A5 'GuardDuty' docs/abuse-baseline.md
```

> 注意：本檔僅整理「已做＋已验証」的控制；未落地項目一律列於 §3 缺口，不計入基線。
