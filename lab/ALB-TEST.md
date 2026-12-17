# ALB-TEST — console/admin ALB 建置與驗證記錄（WORKPKG-BH，2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

環境：AWS_PROFILE=hwyuan、us-west-2、default VPC `vpc-054b65e2735f9464e`。
KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml（4 節點 RKE2）。

## 1. 權限 preflight（實測）

| 動作 | 結果 |
|---|---|
| `elbv2 describe-load-balancers`（讀） | OK（空列表） |
| `ec2 create-security-group` | OK → sg-0d7c2b4c59efd967d |
| `ec2 authorize-security-group-ingress` | OK（80、443） |
| `elbv2 create-load-balancer` | OK（未被告知 denied；create 未dry-run 支援，直接實建驗證） |
| `elbv2 create-target-group`／`register-targets`／`create-listener`／`create-rule`／`set-subnets`／`delete-target-group` | OK |
| `wafv2 create-web-acl`／`associate-web-acl`／`get-web-acl-for-resource` | OK |
| `acm request-certificate`（us-west-2） | OK |
| `cognito-idp list/describe`（讀） | OK |
| `iam simulate-principal-policy` | ✗ NoSuchEntity（role 名稱含 `=`／`@`，CLI 無法解析；不影響上述實測） |

注意：本 CLI 為 aws-cli 1.46.1，`wafv2 create-web-acl` 無 `--capabilities` 參數（新版才有）；
rules 內每条 rule 需自带 `VisibilityConfig`。

## 2. 建置步驟（可重現）

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2
VPC=vpc-054b65e2735f9464e

# SG
aws ec2 create-security-group --group-name hwyuan-console-alb-sg \
  --description "console/admin ALB: 80/443 inbound" --vpc-id $VPC
aws ec2 authorize-security-group-ingress --group-id sg-0d7c2b4c59efd967d \
  --ip-permissions '[{"IpProtocol":"tcp","FromPort":443,"ToPort":443,"IpRanges":[{"CidrIp":"0.0.0.0/0"}]},{"IpProtocol":"tcp","FromPort":80,"ToPort":80,"IpRanges":[{"CidrIp":"0.0.0.0/0"}]}]'

# ALB（3 AZ：2a/2b/2c； initially 只建 2b/2c，後以 set-subnets 補 2a）
aws elbv2 create-load-balancer --name hwyuan-console-alb --type application \
  --scheme internet-facing --ip-address-type ipv4 \
  --subnets subnet-02cd48578aac2156c subnet-097dcbac56a9ec860 subnet-0a098f23ce96bc55c \
  --security-groups sg-0d7c2b4c59efd967d

# TG（HTTP:30090，ip type；注意 HTTPS listener 不能接 TCP TG，會報 IncompatibleProtocols）
aws elbv2 create-target-group --name hwyuan-console-tg-http --protocol HTTP --port 30090 \
  --target-type ip --vpc-id $VPC --health-check-protocol HTTP --health-check-path / \
  --matcher HttpCode=200-399
aws elbv2 register-targets --target-group-arn <TG2_ARN> \
  --targets Id=172.31.0.41,Port=30090 Id=172.31.30.184,Port=30090 Id=172.31.38.199,Port=30090

# ACM（us-west-2；BB 的 us-east-1 憑證不能跨區域挂 ALB）
aws acm request-certificate --region us-west-2 --domain-name console.hwyuan.uk \
  --subject-alternative-names admin.hwyuan.uk --validation-method DNS
# → 需先在 Cloudflare 補 2 筆驗證 CNAME（見 WORKPKG-BH.md），約 2 分鐘 ISSUED

# Listeners
aws elbv2 create-listener --load-balancer-arn <ALB_ARN> --protocol HTTP --port 80 \
  --default-actions Type=redirect,RedirectConfig="{Protocol=HTTPS,Port=443,StatusCode=HTTP_301}"
aws elbv2 create-listener --load-balancer-arn <ALB_ARN> --protocol HTTPS --port 443 \
  --certificates CertificateArn=<CERT_ARN> \
  --ssl-policy ELBSecurityPolicy-TLS13-1-2-2021-06 \
  --default-actions Type=forward,TargetGroupArn=<TG2_ARN>

# admin 主機 403 佔位（Cognito auth 待 app client secret＋Traefik-admin）
aws elbv2 create-rule --listener-arn <L443_ARN> --priority 1 \
  --conditions Field=host-header,Values=admin.hwyuan.uk \
  --actions Type=fixed-response,FixedResponseConfig="{StatusCode=403,ContentType=text/plain,MessageBody=admin host: pending}"

# WAF
aws wafv2 create-web-acl --name hwyuan-console-waf --scope REGIONAL \
  --default-action Allow={} --rules file:///tmp/waf-rules.json \
  --visibility-config SampledRequestsEnabled=true,CloudWatchMetricsEnabled=true,MetricName=hwyuan-console-waf
aws wafv2 associate-web-acl --web-acl-arn <WAF_ARN> --resource-arn <ALB_ARN>
```

waf-rules.json（每 rule 需 VisibilityConfig）：

```json
[
 {"Name":"AWSManagedRulesCommonRuleSet","Priority":1,"OverrideAction":{"None":{}},
  "Statement":{"ManagedRuleGroupStatement":{"VendorName":"AWS","Name":"AWSManagedRulesCommonRuleSet"}},
  "VisibilityConfig":{"SampledRequestsEnabled":true,"CloudWatchMetricsEnabled":true,"MetricName":"waf-common"}},
 {"Name":"rate-limit-2000","Priority":2,"Action":{"Block":{}},
  "Statement":{"RateBasedStatement":{"Limit":2000,"AggregateKeyType":"IP"}},
  "VisibilityConfig":{"SampledRequestsEnabled":true,"CloudWatchMetricsEnabled":true,"MetricName":"waf-rate"}}
]
```

Cloudflare（zone 9e29dba065c1687ac5da88dca57c0ff2，token 在 ~/.config/hwyuan/cloudflare.env，不輸出）：
新增 4 筆 CNAME、全部 proxied=false、TTL 60：console→ALB DNS、admin→ALB DNS、2 筆 ACM 驗證。

## 3. 驗證結果

```
$ curl -sI https://console.hwyuan.uk        → HTTP/2 200（Next.js 前端）
$ curl -sI http://console.hwyuan.uk         → 301 → https://console.hwyuan.uk:443/
$ curl -sI https://admin.hwyuan.uk          → 403（佔位 rule；建立後 ~30–60s 生效）
$ curl -s "https://console.hwyuan.uk/?x=<script>alert(1)</script>" → 403（WAF CommonRuleSet）
$ dig +short console.hwyuan.uk CNAME        → hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com.
Target health：172.31.0.41 / 172.31.30.184 / 172.31.38.199 全 healthy（:30090）
```

## 4. 踩坑記錄

1. **HTTPS listener ↔ TCP target group 不相容**（IncompatibleProtocols）→ 改建 HTTP:30090 TG。
2. **us-west-2a 節點 target initially unused**：ALB 只建 2b/2c 兩 AZ → `set-subnets` 補 2a 後 healthy。
3. **rule 生效有延遲**：create-rule 成功後 curl 仍打default（~30–60s propagating），重試即 403。
4. **Cloudflare 記錄數與 BB 文件不符**：BB 記final 32 筆，現況 27 筆（ACM 驗證 CNAME 遺失）→ 已補回；【不確定】遺失原因。
5. aws-cli 1.46.1 過舊：無 `elbv2 describe-targets`（用 describe-target-health）、`wafv2 get-sampled-http-requests`、`--capabilities`；必要時用 python boto3（系統 python3 有 boto3 1.43）。
6. `iam simulate-principal-policy` 對含特殊字元 role 名稱無效 → 以實際 create/delete 驗證權限。

## 5. 現存資源清單（本包新建，未 teardown）

- sg-0d7c2b4c59efd967d、hwyuan-console-alb（30dcb6fcdf226d95）、hwyuan-console-tg-http（572a98f6aaaf425c）、
  listener 80（eb5ae547ec15e859）、listener 443（af181349baa8cc0f）、rule admin-403（1075301fa2b1c4ee）、
  ACM us-west-2 54809079-db45-416d-809a-f188e07d23db、WAF 25c70cec-add0-4f5d-8841-40ed4291a19a、
  Cloudflare 4 筆新 CNAME。
- 已刪除：hwyuan-console-tg（TCP，本包數分钟前自建、因 protocol 不相容删除；非既有資源）。
