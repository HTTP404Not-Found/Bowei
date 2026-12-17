# UA5 EDGE-CHANGES｜console ALB／WAF／SG 變更手冊（WORKPKG-UA5）

建立：2026-12-17（Asia/Taipei）。對應 `platform/traefik-admin/traefik-admin-hostnetwork.yaml` 註解所引用。
狀態：**W1 已執行完畢（2026-12-17）**。2026-12-17 凌晨 Learner Lab 会话被撤销（IAM policy `voc-cancel-cred` 顯式拒絕 ec2/elbv2/cognito-idp/wafv2/ssm/iam 全部操作）；Lab 重開後由 WORKPKG-W1 完成 TG targets 注册、ALB 規則（Pri3/4/100＋Pri1 改道）、WAF `console-admin-path-deny`、traefik-admin automount 修复、登入 E2E（PASS）。唯一待處理：WAF KnownBadInputs 規則組（Lab 環境拒绝引用，詳 `docs/WORKPKG-W1.md` §四）。原指令手冊保留於下方作為記錄。

環境常數：
- ALB `hwyuan-console-alb`＝`arn:aws:elasticloadbalancing:us-west-2:175827184138:loadbalancer/app/hwyuan-console-alb/30dcb6fcdf226d95`
- Listener 443＝`…/listener/app/hwyuan-console-alb/30dcb6fcdf226d95/af181349baa8cc0f`
- ALB SG＝`sg-0d7c2b4c59efd967d`；節點 SG `hwyuan-lab-sg`＝`sg-0a0ded879f15b2787`；VPC＝`vpc-054b65e2735f9464e`
- WAF ACL＝`hwyuan-console-waf`（`…:regional/webacl/hwyuan-console-waf/25c70cec-add0-4f5d-8841-40ed4291a19a`）
- 節點 IP（2026-12-16/17 現況，**lab 重建後須重查**）：worker `172.31.0.41`／`172.31.30.184`／`172.31.38.199`／`172.31.6.23`；control `172.31.8.178`（`i-089739bd5c907ece9`）

## 一、已完成（凭据撤销前，2026-12-17 ~05:00 CST 實測成功）

### 1. 節點 SG 放行 ALB → 8443（traefik-admin hostNetwork）
```bash
aws ec2 authorize-security-group-ingress --group-id sg-0a0ded879f15b2787 \
  --protocol tcp --port 8443 --source-group sg-0d7c2b4c59efd967d
```
✅ 已套用（DoD 1.6a「SG 只允許 ALB」）。驗證：`aws ec2 describe-security-groups --group-ids sg-0a0ded879f15b2787 --query 'SecurityGroups[0].IpPermissions[?FromPort==`8443`]'`

### 2. 兩個新 Target Group（已建立、**空的**，target-type ip）
| TG | 協定/埠 | 用途 | ARN |
|---|---|---|---|
| `hwyuan-console-traefik-tg` | HTTPS:30091 | console → traefik websecure（NodePort） | `…:targetgroup/hwyuan-console-traefik-tg/7aa48d377e614c62` |
| `hwyuan-admin-traefik-tg` | HTTPS:8443 | admin → traefik-admin hostNetwork（control node） | `…:targetgroup/hwyuan-admin-traefik-tg/7cc361960fb834ff` |

兩者 health check：HTTPS、path `/`、matcher `200,404`（traefik 無 Host 時回 404 PageNotFound，屬預期healthy）、間隔 30s。
⚠️ **不要重建**（已存在）；重建時注意下方踩坑。ALB 對 target 不做憑證驗證，self-signed 沒問題（既有 `hwyuan-admin-tg` HTTPS:30091 同模式已实证）。

## 二、待處理（凭据恢复后执行；每步失敗 3 次即標記並停）

### 0. 前置：確認節點 IP 與 kube 可達
```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
bash lab/ssm-k8s-tunnel.sh start        # SSM tunnel（若 lab 重建，instance id 可能變）
kubectl get nodes -o wide               # 更新上方 worker/control IP
```

### 1. 注册 TG targets
```bash
CTG="arn:aws:elasticloadbalancing:us-west-2:175827184138:targetgroup/hwyuan-console-traefik-tg/7aa48d377e614c62"
ATG="arn:aws:elasticloadbalancing:us-west-2:175827184138:targetgroup/hwyuan-admin-traefik-tg/7cc361960fb834ff"
aws elbv2 register-targets --target-group-arn "$CTG" \
  --targets Id=<worker1> Id=<worker2> Id=<worker3> Id=<worker4>
aws elbv2 register-targets --target-group-arn "$ATG" --targets Id=<control>
# 等 ~60s 後查健康；若 DescribeTargetHealth 被拒，用第 4 節 curl 實测代替
aws elbv2 describe-target-health --target-group-arn "$CTG" --query 'TargetHealthDescriptions[*].[Target.Id,TargetHealth.State]' --output text
aws elbv2 describe-target-health --target-group-arn "$ATG" --query 'TargetHealthDescriptions[*].[Target.Id,TargetHealth.State]' --output text
```

### 2. ALB listener 規則（DoD 1.6：`/admin*` 拒網＋tenant Host 拒網＋console 走 Traefik）
現況規則：Pri1 `host=admin.hwyuan.uk`→authenticate-cognito→fwd `hwyuan-admin-tg`；Pri2 `host=grafana.hwyuan.uk`→fwd `hwyuan-admin-tg`（無 cognito，已知缺口）；default→fwd `hwyuan-console-tg-http`（HTTP:30090 直連 frontend，未經 Traefik）。

```bash
L="arn:aws:elasticloadbalancing:us-west-2:175827184138:listener/app/hwyuan-console-alb/30dcb6fcdf226d95/af181349baa8cc0f"

# 2a. console host 的 admin 路徑 → 403（先於 2b；host 條件互斥，不影響 admin/grafana 規則）
aws elbv2 create-rule --listener-arn "$L" --priority 3 \
  --conditions '[{"Field":"host-header","HostHeaderConfig":{"Values":["console.hwyuan.uk"]}},{"Field":"path-pattern","PathPatternConfig":{"Values":["/admin*","/api/v1/admin*","/v1/admin*"]}}]' \
  --actions '[{"Type":"fixed-response","FixedResponseConfig":{"ContentType":"text/plain","Message":"403 Forbidden","StatusCode":"403"}}]'

# 2b. console host → 新 TG（traefik websecure NodePort 30091）
aws elbv2 create-rule --listener-arn "$L" --priority 4 \
  --conditions '[{"Field":"host-header","HostHeaderConfig":{"Values":["console.hwyuan.uk"]}}]' \
  --actions '[{"Type":"forward","ForwardConfig":{"TargetGroups":[{"TargetGroupArn":"'"$CTG"'"}]}}]'

# 2c. default → 403（tenant/未知 Host 拒網；先取 default rule ARN）
DR=$(aws elbv2 describe-rules --listener-arn "$L" --query 'Rules[?IsDefault==`true`].RuleArn' --output text)
aws elbv2 modify-rule --rule-arn "$DR" \
  --actions '[{"Type":"fixed-response","FixedResponseConfig":{"ContentType":"text/plain","Message":"403 Forbidden","StatusCode":"403"}}]'

# 2d. admin 規則（Pri1）改 forward 到 traefik-admin TG——**必须完整重述 authenticate-cognito action**
#     先 describe-rules 取現行 cognito 參數（pool us-west-2_zc4kk53iw、client 78pnhqbog7fsfcla5aqpkcou9p、
#     SessionTimeout 86400、OnUnauthenticatedRequest authenticate、cookie AWSELBAuthSessionCookie），
#     再 modify-rule --rule-arn <Pri1 ARN> --actions '[{authenticate-cognito …原參數…},{forward → ATG}]'
```
⚠️ 2c 会让「直連 ALB DNS／任意 Host」全部 403——这是刻意拒網（DoD「租戶子網域無法經 ALB 存取 console」）。若有其他合法 Host 需先加規則。

### 3. WAF 規則（DoD 1.6「WAF 管理規則與速率規則啟用」已達成基础兩條；此為補強）
現況：CommonRuleSet＋rate-limit-2000 已掛 ALB。補兩條（`update-web-acl` 需带完整 rules 集合，先 `get-web-acl --scope REGIONAL --name hwyuan-console-waf` 取現行 JSON）：
```bash
# 3a. console host 的 admin 路徑封鎖（與 2a 雙層defense）：And[ Host regex ^console\.hwyuan\.uk$ , UriPath regex ^/(admin|api/v1/admin|v1/admin)([/?].*)?$ ] → Block，priority 3
# 3b. KnownBadInputs 管理規則群組（SQLi/XSS）→ Block，priority 4
#     ARN 用：aws wafv2 list-available-managed-rule-groups --scope REGIONAL --query 'ManagedRuleGroups[?contains(Name,`KnownBad`)].Arn' --output text
aws wafv2 get-web-acl --scope REGIONAL --name hwyuan-console-waf   # 取现有 Rules+DefaultAction
# 3c. update-web-acl --scope REGIONAL --name hwyuan-console-waf --rules '<原有兩條＋新增兩條完整 JSON>' --default-action '<原样>'
```
備註：tenant Host 拒網改在 ALB default rule（2c）実做——WAFv2 無「Host 不在清單」的 negation 原語，不適用。

### 4. 驗證清單（全部通過才算 1.6/1.6a 完成）
```bash
curl -sk -o /dev/null -w "%{http_code}\n" https://console.hwyuan.uk/                      # 200（经 Traefik）
curl -sk -D - -o /dev/null https://console.hwyuan.uk/ | grep -iE "strict-transport|x-content-type|^server"
#   expect：HSTS、nosniff、server: reverse-proxy（chain 生效证据；Next.js 自带 CSP 不动）
curl -sk -o /dev/null -w "%{http_code}\n" https://console.hwyuan.uk/admin                  # 403（ALB 2a）
curl -sk -o /dev/null -w "%{http_code}\n" https://console.hwyuan.uk/api/v1/admin/nodes     # 403
curl -sk -o /dev/null -w "%{http_code}\n" -H "Host: tenant999.apps.hwyuan.uk" https://<ALB-DNS>/   # 403（2c）
curl -sk -o /dev/null -w "%{http_code} %{redirect_url}\n" https://admin.hwyuan.uk/         # 302 → cognito（operators 池）
# 登入端對端：参照 docs/WORKPKG-TA.md §3.4 流程（throwaway 用户＋TOTP）重测一次（因 2d 改道 traefik-admin）
# WAF：curl -sk "https://console.hwyuan.uk/?q=%27%20OR%201=1--" → 403（KnownBadInputs）
```
k8s 層驗證（tunnel 恢復後）：
```bash
kubectl run ua5-probe --rm -i --restart=Never --image=curlimages/curl:latest --command -- sh -c '
curl -sk -D - -o /dev/null -H "Host: console.hwyuan.uk" https://<worker>:30091/ | grep -iE "strict-transport|x-content-type|^server"
curl -sk -o /dev/null -w "%{http_code}\n" -H "Host: console.hwyuan.uk" https://<worker>:30091/admin   # 403（console-admin-deny）
curl -sk -o /dev/null -w "%{http_code}\n" -H "Host: admin.hwyuan.uk" https://172.31.8.178:8443/       # traefik-admin 应答 frontend 内容
curl -sk -o /dev/null -w "%{http_code}\n" -H "Host: tenant999.console.hwyuan.uk" https://<worker>:30091/  # 404'
```

## 三、踩坑記錄（2026-12-17 実測）
- `--matcher HttpCode=200,404` 會被 CLI 切成 list 報错 → 用 JSON：`--matcher '{"HttpCode":"200,404"}'`。
- TG 預設 `target-type instance`，注册 IP 报「Instance ID not valid」→ 必須 `--target-type ip`（target_type 不可变，建错只能刪除重建）。
- `authorize-security-group-ingress` 不支援 `--description`（本 CLI 版本报 Unknown options）。
- `voc-cancel-cred` 撤销时间线：~04:5x create/delete TG、SG authorize 仍成功 → ~05:0x 起 RegisterTargets/DescribeRules/DescribeTargetHealth/DescribeListeners/DescribeLoadBalancers/DescribeInstances/cognito-idp/wafv2/ssm/iam 全部顯式拒絕；`awslab-sync`（creds.json 01:12 後未再刷新）无法恢复。**lab 重啟前 AWS 側一律待處理**。
- 撤销同时段公網実測：console 504/502（target 不可達，推論 instance 正在回收）、admin 302→cognito 仍正常（ALB 边缘动作，不需 target）。

## 四、未动（本包范围外／规则禁止）
- Cognito 任何资源（池、client、用户、MFA）— 仅读取文档证据。
- `STATUS-MATRIX.md` — 未改（规则）；三列新判定见 `docs/WORKPKG-UA5.md`。
- 既有 TG（`hwyuan-admin-tg`、`hwyuan-console-tg-http` 等 6 個）— 保留不删（2d 改道后 console-tg-http 无规则引用但资源保留；admin-tg 仍被 grafana 规则引用）。
- `grafana.hwyuan.uk` 规则（Pri2，无 cognito）— 已知安全缺口，另包处理。