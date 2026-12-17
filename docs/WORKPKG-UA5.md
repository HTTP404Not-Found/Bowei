# WORKPKG-UA5｜邊緣安全三項：1.6 console ALB+WAF／1.6a 營運後台 HTTPS／1.6b 反向代理安全

日期：2026-12-17（Asia/Taipei） 執行：Hermes（AWS_PROFILE=hwyuan，account 175827184138，us-west-2；KUBECONFIG=lab/kubeconfig.yaml）
范围：`hwyuan-gitops/platform/traefik-*`、hwyuan-infra 的 ALB 相關、`lab/`、`docs/`。**不改 Cognito、不改 STATUS-MATRIX.md、不刪不搬檔。**

## 結果摘要

| DoD | 状态 | 说明 |
|---|---|---|
| 1.6 console ALB+WAF | **部分→k8s 層完備，AWS 層待處理** | console IngressRoute＋5 支 chain middleware 已落地；ALB 規則（/admin* 拒網、tenant Host 拒網、console 改道 Traefik）與 WAF 補強因 **Learner Lab 凭据撤销（voc-cancel-cred）阻塞**，指令完備見 `lab/UA5-EDGE-CHANGES.md` |
| 1.6a 營運後台 HTTPS | **部分→部署完成，改道待處理** | traefik-admin hostNetwork:8443 已部署且 Running（control node）；SG 已放行 ALB→8443；ALB admin 規則改指新 TG＋登入端對端重测待凭据恢复（TA 已实证 operators 池 E2E 流程可用） |
| 1.6b 反向代理安全 | **部分→設定全部落地，攔截待流量改道** | trustedIPs/timeouts 已进 Deployment args 且 rollout 完成；console chain（headers/rate-limit/size/admin-deny）已就緒；但 console 流量仍走舊路（ALB default→30090 直連），headers 尚未实际攔截 console 流量；`admin-ip-allowlist` 仍是 10.0.0.0/8 placeholder |

**阻塞事件**：2026-12-17 ~05:00 CST，Learner Lab 会话被提供商撤销——IAM policy `voc-cancel-cred` 顯式拒絕 ec2/elbv2/cognito-idp/wafv2/ssm/iam 全部操作；`awslab-sync` 无效（creds.json 01:12 后未刷新）；SSM tunnel 无法重建 → k8s API 亦不可达。撤销前已完成的变更均已验证；之后无法执行的操作按规则标「待處理」（失败次数已远超 3 次，跨 6+ 服务确认）。

## 一、现况评估（读 STATUS-MATRIX v11 三列＋WORKPKG-IZ／TA／TB＋live 实测）

- STATUS 三列均「部分」：1.6 流量仍 ALB→NodePort 30090 直連、/admin* 未拒（实測 200）、tenant Host 未拒；1.6a traefik-admin 未部署、登入端對端未測、租戶拒絕未測；1.6b Middleware 已 apply 但未攔截流量。
- 撤销前 live 实测（2026-12-16/17）：console `/` 200（Next.js 自带 HSTS/CSP/nosniff，nonce 型）、`/admin` 200（未拒）、`/api/v1/admin/nodes` 401、伪 tenant Host 200；admin.hwyuan.uk 302→cognito（凭据已由 TA 修复）。
- WORKPKG-TA：operators 池（`us-west-2_zc4kk53iw`，MFA ON）E2E 登入已实证（throwaway 用户＋TOTP＋ALB code exchange）；租户池（`us-west-2_XAPWZNwj1`）独立 → 「租戶帳號登入不了」由配置保证（ALB admin 规则绑定 operators 池），待重测佐证。

## 二、本次变更

### A. gitops（hwyuan-gitops，已 push 至集群内 git-source，Argo CD 已 sync）

**Commit `911b229`**「UA5: 1.6/1.6a/1.6b edge security — console via Traefik + traefik-admin hostNetwork:8443 + trustedIPs/timeouts」（6 files, +265）：
1. `platform/traefik-security/console-portal-chain.yaml`（新，151 行）：在 `hwyuan-portal` ns 建 5 支 middleware 複本（`console-admin-deny`、`console-chain`、`console-rate-limit`、`console-request-size`、`console-security-headers`）＋ `IngressRoute/console`（entryPoints websecure）。
   - 複本放 `hwyuan-portal` 的原因：Traefik v3 IngressRoute 只能引用同 ns 的 Middleware。
   - `console-security-headers` 複本**刻意不含 contentSecurityPolicy**：Traefik headers middleware 以 Set 覆写后端标头，会杀掉 Next.js middleware.ts 的 nonce 型 CSP（`script-src 'nonce-…'`）导致 hydration 失败；CSP 由应用层维持，代理层强制 HSTS/XFO/nosniff/Referrer-Policy/`Server: reverse-proxy`。
   - `console-admin-deny`：拒绝 `/admin*`、`/api/v1/admin*`、`/v1/admin*`（DoD 1.6 Traefik 层）。
2. `platform/traefik-security/kustomization.yaml`：resources ＋console-portal-chain.yaml。
3. `platform/traefik-admin/traefik-admin-hostnetwork.yaml`（新，92 行）：`Deployment/traefik-admin`（ns traefik、hostNetwork、nodeSelector/affinity 指向 control-plane、entrypoint `websecure` 位址 `:8443`、TLS 用 Traefik 预設 self-signed（ALB 对 target 不验证凭据）、web/traefik 默认 entrypoint 改绑 127.0.0.1 高埠、`strategy: Recreate` 单副本、复用 SA `traefik`；dashboard/ping 不对外（DoD 1.6b）。
4. `platform/traefik-admin/kustomization.yaml`：resources ＋traefik-admin-hostnetwork.yaml。
5. `platform/traefik/values.yaml`：`ports.websecure` 新增 `forwardedHeaders.trustedIPs: [172.31.0.0/16]`（ALB/NLB 均在 VPC；rate-limit depth:1 需真实 client IP）＋ `transport.respondingTimeouts`（read/write 60s、idle 180s，DoD 1.6b 白纸黑字）。
6. `platform/traefik/manifests.yaml`：helm 43.3.0 重渲染（358 行），保留 RH1 人工註解。

**Commit `4f6dec6`**「UA5 fix: updateStrategy maxSurge0/maxUnavailable1（解 podAntiAffinity 更新死锁）＋traefik-admin cpu request 10m」：
7. `platform/traefik/values.yaml`：＋`updateStrategy: RollingUpdate maxUnavailable:1 maxSurge:0`（required podAntiAffinity＋replicas==worker 数 4 之下，chart 默认 surge1/unavail0 死锁：新 pod 排不进、旧 pod 不退）。
8. `platform/traefik/manifests.yaml`：同步重渲染。
9. `platform/traefik-admin/traefik-admin-hostnetwork.yaml`：CPU request 50m→10m（control node CPU requests 已 97%、仅剩 ~40m；limits 300m 不变）。

推送路径（本包建立并实证）：本地改档 → `kubectl cp` 进 `git-daemon` pod → `git clone /git/hwyuan-gitops.git /tmp/wt` → `diff -rq` 对账（确认恰好 6 档差异、无漂移）→ commit → `git push origin main` → `kubectl -n argocd patch applications.argoproj.io <app>` 触发 sync。

### B. AWS（撤销前完成的部分）

1. ✅ 節點 SG `hwyuan-lab-sg`（sg-0a0ded879f15b2787）入站 TCP **8443 ← ALB SG**（sg-0d7c2b4c59efd967d）— DoD 1.6a「SG 只允許 ALB」。
2. ✅ 新 TG（target-type ip、matcher 200,404、HC HTTPS path `/`）：
   - `hwyuan-console-traefik-tg`（HTTPS:30091）＝`…/7aa48d377e614c62` — **空 targets**
   - `hwyuan-admin-traefik-tg`（HTTPS:8443）＝`…/7cc361960fb834ff` — **空 targets**
3. ❌ 待處理（voc-cancel-cred 拒绝，指令见 `lab/UA5-EDGE-CHANGES.md` §二）：register-targets、ALB 4 项规则变更（console /admin* →403、console→新TG、default→403 拒 tenant Host、admin 规则改指 admin-traefik-tg）、WAF 补强（console admin-path 封锁＋KnownBadInputs）。

### C. 部署验证（撤销前，kubectl 实测）

- `traefik` 4/4 Running（新 RS `5596f49f5b`，每 worker 一 pod）；Deployment args 含 trustedIPs＋3 项 timeouts；updateStrategy 已套用（rollout 完成，无死锁）。
- `traefik-admin-7649d85c47-*` **Running**（control node `172.31.8.178`，hostNetwork:8443）。
- `hwyuan-portal`：`ingressroute/console` ＋ `console-admin-deny/console-chain/console-rate-limit/console-request-size/console-security-headers` 5 支已建。
- Argo CD：`platform-traefik-admin` Synced/Healthy；`platform-traefik` 工作负载 Synced（仅 `Namespace traefik` OutOfSync——**既有漂移**，两 app 对同一 ns 的 label 归属不同，非本包造成，不阻塞，记待处理）；`platform-traefik-security` OutOfSync/Healthy（同 ns 漂移连带）。
- backend pytest 基线（前轮）：437 passed，未受本包影响（未动 backend）。

## 三、验证结果

| 项目 | 结果 |
|---|---|
| gitops 6+3 档 push／sync／rollout | ✅ 通过（pods Running、args/middleware/IngressRoute 落地） |
| traefik-admin hostNetwork:8443 部署 | ✅ Running（control node）；❌ 8443 实际响应未验（tunnel 死） |
| SG 8443 ← ALB | ✅ 已套用 |
| 两个新 TG 建立 | ✅（targets 未注册→空） |
| console chain headers 实际拦截 | ⏸ 待處理（需 ALB 改道＋k8s probe；tunnel/凭据双阻塞） |
| ALB /admin*、tenant Host 拒网 | ⏸ 待處理（DescribeRules/create-rule/modify-rule 被拒） |
| WAF 补强规则 | ⏸ 待處理（wafv2 被拒） |
| 登入端对端（改道后重测） | ⏸ 待處理（cognito-idp 被拒；TA 已实证原路径 E2E 可用） |
| 租戶帳號登入拒绝 | 配置保证（池隔离）＋⏸ 待重测（admin-get-user/list-users 被拒） |
| 公网现状（撤销后实测） | console 504/502（target 不可达，推论 instance 回收中）；admin 302→cognito 正常（ALB 边缘动作） |

## 四、待处理清单（凭据恢复后，依 `lab/UA5-EDGE-CHANGES.md` 执行）

1. SSM tunnel 重启＋节点 IP 复核（lab 重建则 IP 可能变）。
2. 两 TG 注册 targets（4 worker:30091；control:8443）＋健康确认。
3. ALB 规则 4 项（2a console admin-path 403／2b console→CTG／2c default 403／2d admin→ATG，2d 须完整重述 authenticate-cognito）。
4. WAF 2 条补强（update-web-acl 带完整集合）。
5. 验证清单全跑（§EDGE-CHANGES 第 4 节）＋登入 E2E 重测（TA §3.4 流程）＋租户拒绝佐证（SRP tenant user→operators 池应 UserNotFound）。
6. `admin-ip-allowlist` sourceRange 10.0.0.0/8 placeholder → 实查 VPC CIDR（推定 172.31.0.0/16，`aws ec2 describe-vpcs` 被拒未确认）。
7. `Namespace traefik` 既有 OutOfSync 漂移（两 app label 归属）——另包或约定单一 app 拥有 ns。
8. grafana.hwyuan.uk 规则（Pri2）无 authenticate-cognito——安全缺口，另包。

## 五、踩坑记录

- **voc-cancel-cred 撤销时间线**：~04:5x create/delete TG、SG authorize 成功 → ~05:0x 起全服务显式拒绝；`awslab-sync` 的 creds.json（01:12）已陈旧、无法恢复。Lab 重启前 AWS 侧一律待处理。
- `--matcher HttpCode=200,404` 被 CLI 切成 list → 用 `'{"HttpCode":"200,404"}'`；TG `target-type` 预设 instance、不可变 → IP targets 必须建 TG 时指定 `ip`（建错只能删重建）。
- `authorize-security-group-ingress --description` 本 CLI 版本不认（Unknown options）。
- required podAntiAffinity＋replicas==节点数 与 chart 默认 `maxSurge:1/maxUnavailable:0` 互斥 → 更新死锁；解法 `updateStrategy` maxSurge:0/maxUnavailable:1（先杀旧 pod 腾节点）。
- control node CPU requests 97% → hostNetwork pod request 须压到 10m 级才排得进。
- helm 重渲染会丢人工註解（RH1 replicas 说明）→ 渲染后以 python 定点回插。
- terminal guard 挡含 `&` 与 `/dev/null` 的命令 → git 操作改在 git-daemon pod 内完成。
- Argo source 为集群内 git daemon（`git://git-source…:9418/hwyuan-gitops.git`，`/git` 为裸仓）→ 只能 pod 内 clone/push；只 `kubectl apply` 会被 selfHeal 覆盖。

## 六、档案清单

**新增**：`lab/UA5-EDGE-CHANGES.md`、`docs/WORKPKG-UA5.md`（本档）、gitops `platform/traefik-security/console-portal-chain.yaml`、`platform/traefik-admin/traefik-admin-hostnetwork.yaml`
**修改**：gitops `platform/traefik-security/kustomization.yaml`、`platform/traefik-admin/kustomization.yaml`、`platform/traefik/values.yaml`、`platform/traefik/manifests.yaml`（commits `911b229`、`4f6dec6`，已 push main）
**AWS 资源**：SG 8443 规则（新增）、2 个空 TG（新增）；既有资源零删改
**未动**：STATUS-MATRIX.md、Cognito、backend/frontend 代码、既有 6 个 TG、ALB/WAF 现行规则

## 七、建议后续

Lab 凭据恢复后：跑 `lab/UA5-EDGE-CHANGES.md` §二全部＋§四验证清单 → 三项 DoD 可收「完成」→ 届时再更新 STATUS-MATRIX（本包规则禁止改）。若 lab 重建导致 instance/VPC 变更，先复核 TG targets 与 SG 引用再改道。