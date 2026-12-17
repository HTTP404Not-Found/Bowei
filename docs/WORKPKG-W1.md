# WORKPKG-W1｜UA5 續：ALB 邊緣規則／WAF／TG targets／登入 E2E

建立：2026-12-17（Asia/Taipei）。接續 `lab/UA5-EDGE-CHANGES.md`（UA5 因 Lab session 撤销中斷的待處理項）。
狀態：**完成**（1 項子任務標「待處理」：WAF KnownBadInputs，见下）。
環境：`AWS_PROFILE=hwyuan`（憑據有效）、`KUBECONFIG=lab/kubeconfig.yaml`、Lab 5 nodes Ready。

## 一、完成了什麼

### 1. TG targets 注册（UA5 §二.1）
- `hwyuan-console-traefik-tg`（HTTPS:30091）← 4 workers：`172.31.0.41`／`172.31.30.184`／`172.31.38.199`／`172.31.6.23` → **全 healthy**
- `hwyuan-admin-traefik-tg`（HTTPS:8443）← control `172.31.8.178` → **healthy**
- 踩坑：TG 为 `target-type ip`，注册 instance ID 会被拒（`not a valid IPv4 address`）→ 必须注册 IP（与 UA5 §三 记录一致，方向相反：UA5 记的是「注册 IP 报 Instance ID not valid」，本次实测是 TG 已按 ip 类型建好、注册须用 IP）。
- 节点 IP/instance 对映（lab 重建后重查）：
  | IP | Instance | 角色 |
  |---|---|---|
  | 172.31.0.41 | i-0e7dea754142475b3 | worker |
  | 172.31.30.184 | i-09ea8faaf36422b4e | worker |
  | 172.31.38.199 | i-0be8fe69d3ce5fab2 | worker |
  | 172.31.6.23 | i-0eacd984ee9376403 | worker |
  | 172.31.8.178 | i-089739bd5c907ece9 | control（traefik-admin hostNetwork:8443） |

### 2. ALB listener 規則（UA5 §二.2，DoD 1.6）
Listener 443（`af181349baa8cc0f`）最終規則表：
| Pri | 條件 | 動作 |
|---|---|---|
| 1 | Host=admin.hwyuan.uk | authenticate-cognito（operators 池原參數完整重述）→ forward **hwyuan-admin-traefik-tg**（8443，改道完成） |
| 2 | Host=grafana.hwyuan.uk | forward hwyuan-admin-tg（**未动**，已知缺口另包处理） |
| 3 | Host=console.hwyuan.uk ＋ Path /admin*、/api/v1/admin*、/v1/admin* | fixed-response **403** |
| 4 | Host=console.hwyuan.uk | forward **hwyuan-console-traefik-tg**（30091，经 Traefik） |
| 100 | PathPattern `*`（catch-all） | fixed-response **403** |
| default | — | forward hwyuan-console-tg-http（保留，但永不可达：catch-all Pri100 先命中） |

- **2c 实做方式变更**：ALB default rule 无法 modify/delete（`OperationNotPermitted`）→ 改建 **Pri 100 path-pattern `*` catch-all → 403**，效果等同「未知 Host／直连 ALB DNS 全部拒网」，且不动 default rule 本体。
- 2d 踩坑：`modify-rule` 多 action 须带 `Order`；`AuthenticateCognitoConfig` 必须含 `UserPoolDomain`（`hwyuan-operators`）；`describe-rules --query 'Rules[?Priority==`1`]'` 在本 CLI 回空 → 直接用 ARN。
- 既有 TG（`hwyuan-admin-tg`、`hwyuan-console-tg-http` 等）全保留未删（规则：不删）。

### 3. WAF 補強（UA5 §二.3）
- ✅ **3a `console-admin-path-deny`**（Pri 3，Block）：`And[ host EXACTLY console.hwyuan.uk, UriPath regex ^/(admin|api/v1/admin|v1/admin)([/?].*)?$ ]` — 与 ALB Pri3 双层防御，已生效。
- ⚠️ **3b KnownBadInputs（SQLi/XSS）→ 待處理**：Lab 環境的 WAFv2 拒绝一切「新增 managed rule group 引用」——`AWSManagedRulesKnownBadInputsRuleSet`、`AWSManagedRulesSQLiRuleSet`、`AWSManagedRulesAdminProtectionRuleSet` 三种均回 `WAFInvalidParameterException: A reference in your rule statement is not valid`（≥3 次尝试，依规则标记）。既有 `AWSManagedRulesCommonRuleSet`（Pri1）＋`rate-limit-2000`（Pri2）保留正常。
  - 影响：验证项「`?q=' OR 1=1--` → 403」实测回 **200**（CommonRuleSet 未拦此探针）。SQLi 防线暂缺 WAF 层；ALB/Traefik 层不受影响。
  - 恢复路径：凭据/环境允许时重送 `update-web-acl`（payload 已备：本目录 scratch `waf-rules-array.json` 加回 KBI 条即可；注意 update-web-acl 是**全量替换** semantics）。
- ⚠️ 过程教训：`update-web-acl` 为全量替换——测试单条规则时曾把 ACL 覆盖成只剩该条，随即以完整 3 条恢复（终态已 verify）。

### 4. traefik-admin 404 修复（范围外但阻塞验证，做了最小修复）
- 症状：control:8443 对 `Host: admin.hwyuan.uk` 全回 `404 page not found`。
- 根因：SA `traefik` 的 `automountServiceAccountToken=false` → traefik-admin Pod 无 serviceaccount token → `kubernetescrd` provider 启动失败（log：`failed to create in-cluster configuration`）→ 所有 IngressRoute 未加载。
- 修复：Deployment Pod spec 加 `automountServiceAccountToken: true`（live patch ＋ gitops 档同步）。修复后 8443 根路径 → frontend **200**（HTML）。
- 注：`lab/rc4-git/work/…` 与 `lab/ki-git-local/ki-work/…` 下的同名副本未动（历史工作副本；规则「不搬档」）。

### 5. 登入 E2E（UA5 §二.4 末项）
throwaway 用户 `w1-e2e-probe@hwyuan.uk`（permanent 密码，**测后已删除**），requests 脚本走完整流程：
1. `GET https://admin.hwyuan.uk/` → 302 → Hosted UI login（200）✅
2. POST 帐密（含 `_csrf`）→ MFA 绑定页（池 MfaConfiguration=ON，首次强制 TOTP）✅
3. 取 `id="secretKey"` base32 secret → 本地算 TOTP → POST `/mfa/register/verifyTOTP`（`userCode`＋`_csrf`）✅
4. Cognito 302 → `admin.hwyuan.uk/oauth2/idpresponse` → ALB 处理 callback → 导回 `/` → **200，frontend HTML（10,246 bytes），未再导向登入页** ✅
- 结论：2d 改道 traefik-admin TG 后，`authenticate-cognito` authorization code exchange 全链路可用（confidential client 有 secret 亦实证）。
- 脚本：`~/.hermes/profiles/mian/cache/scratch/w1-e2e.py`（scratch，24h 后清；逻辑已录于本档）。

## 二、验证结果（UA5 §二.4 清单）

| # | 测试 | 期望 | 实测 | 判定 |
|---|---|---|---|---|
| 1 | `https://console.hwyuan.uk/`（经 ALB→Traefik） | 200 | 200 | ✅ |
| 2 | 响应头 HSTS／nosniff／server: reverse-proxy | 3 项 | 3 项全中 | ✅ |
| 3 | `console.hwyuan.uk/admin` | 403 | 403 | ✅ |
| 4 | `console.hwyuan.uk/api/v1/admin/nodes` | 403 | 403 | ✅ |
| 5 | `Host: tenant999.apps.hwyuan.uk` 直连 ALB | 403 | 403 | ✅（Pri100 catch-all） |
| 6 | `https://admin.hwyuan.uk/` 未登入 | 302→cognito | 302→`hwyuan-operators.auth…` | ✅ |
| 7 | 登入 E2E（帐密＋TOTP→后端） | 到达后端 | 200 frontend HTML | ✅ |
| 8 | WAF SQLi 探针 `?q=' OR 1=1--` | 403 | **200** | ⚠️ 待處理（3b） |
| 9 | k8s：worker:30091 `Host: console…` | 200＋安全头 | 200＋3 头 | ✅ |
| 10 | k8s：worker:30091 `Host: console…/admin` | 403（console-admin-deny） | 403 | ✅ |
| 11 | k8s：control:8443 `Host: admin…` | frontend 内容 | 200（修复后） | ✅ |
| 12 | k8s：worker:30091 `Host: tenant999.console…` | 404 | 404 | ✅ |
| — | TG 健康（describe-target-health） | healthy | 5/5 healthy | ✅ |

注：验证用 ALB DNS `hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com`（54.188.96.136）；curl 用 `--resolve` 模拟 Host（`--resolve host:443:域名` 会报 illegal，须用 IP）。

## 三、改了哪些档／资源

**AWS（新增／修改，无删除）**
- TG targets：console-traefik-tg ＋4 IP、admin-traefik-tg ＋1 IP（register-targets）
- ALB listener 443：新增规则 Pri3（403 admin 路径）、Pri4（console→新 TG）、Pri100（catch-all 403）；修改 Pri1（forward 改道 admin-traefik-tg）
- WAF ACL `hwyuan-console-waf`：新增规则 Pri3 `console-admin-path-deny`（Block）
- Cognito：throwaway 用户建立→**已删除**（无残留）

**档案**
- `hwyuan-gitops/platform/traefik-admin/traefik-admin-hostnetwork.yaml`：＋`automountServiceAccountToken: true`（含注释）
- `lab/UA5-EDGE-CHANGES.md`：状态行更新为「W1 已执行完毕」（指向本档）
- `docs/WORKPKG-W1.md`：本档

**未动**：`STATUS-MATRIX.md`（规则）、grafana 规则（Pri2 已知缺口）、既有 TG、Cognito 池/client/正式用户、任何档案删除或搬移。

## 四、待處理
1. **WAF KnownBadInputs/SQLi 规则组**：Lab WAFv2 拒绝新增 managed rule group 引用（3 种组名均试失败）→ 标待處理；恢复条件＝环境允许引用 AWS managed rule groups（或改用自建 regex 规则模拟 SQLi/XSS 特征，可另包评估）。
2. grafana.hwyuan.uk 规则无 cognito（Pri2）— 维持 UA5 记录，另包处理。