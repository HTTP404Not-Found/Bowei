# WORKPKG-BH — 1.6／1.6a／1.6b：console ALB＋WAF 權限 preflight 與建置

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16。帳號 175827184138、Profile `hwyuan`、region us-west-2。
關聯文件：`docs/WORKPKG-BB.md`（ACM／Cloudflare 委派）、`docs/WORKPKG-X.md`（alb-controller manifests）、
`plan/docs/architecture.md`（1.6 DoD：console.hwyuan.uk → ALB＋WAF → Traefik console entrypoint）。

## 結論摘要

**Preflight 通過**：voclabs role 具备 ec2（CreateSecurityGroup／AuthorizeSecurityGroupIngress）、
elbv2（CreateLoadBalancer／CreateTargetGroup／CreateListener／CreateRule／SetSubnets）、
wafv2（CreateWebAcl／AssociateWebAcl）、acm（RequestCertificate）、cognito-idp（讀）之實測写權限。
`iam simulate-principal-policy` 因 role 名稱含特殊字元（`=`、`@`）回 NoSuchEntity，改用實際 create 驗證。

已建置（全部為本包新資源，未改動任何既有資源）：

| 資源 | 值 |
|---|---|
| SG | `sg-0d7c2b4c59efd967d`（hwyuan-console-alb-sg，default VPC vpc-054b65e2735f9464e；inbound 80、443自 0.0.0.0/0） |
| ALB | `hwyuan-console-alb`（internet-facing、ipv4、3 AZ：us-west-2a/b/c；DNS `hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com`；ARN `…:loadbalancer/app/hwyuan-console-alb/30dcb6fcdf226d95`） |
| Target Group | `hwyuan-console-tg-http`（HTTP:30090、target-type ip；ARN `…:targetgroup/hwyuan-console-tg-http/572a98f6aaaf425c`）；targets＝3 工作節點 172.31.0.41／172.31.30.184／172.31.38.199 :30090，**全部 healthy** |
| Listener 80 | HTTP → 301 redirect HTTPS:443（`…/listener/…/eb5ae547ec15e859`） |
| Listener 443 | HTTPS、TLS policy `ELBSecurityPolicy-TLS13-1-2-2021-06`、憑證 us-west-2 ACM、default forward → TG（`…/listener/…/af181349baa8cc0f`） |
| ACM 憑證（us-west-2） | `arn:aws:acm:us-west-2:175827184138:certificate/54809079-db45-416d-809a-f188e07d23db`（console.hwyuan.uk＋SAN admin.hwyuan.uk，DNS 驗證，**ISSUED**，自動續約） |
| WAF WebACL | `hwyuan-console-waf`（REGIONAL；`arn:aws:wafv2:us-west-2:175827184138:regional/webacl/hwyuan-console-waf/25c70cec-add0-4f5d-8841-40ed4291a19a`；AWSManagedRulesCommonRuleSet＋rate-based 2000/5min per IP block；已 associate 至 ALB） |
| admin listener rule | Priority 1：host `admin.hwyuan.uk` → fixed-response 403 佔位（`…/listener-rule/…/1075301fa2b1c4ee`） |
| Cloudflare DNS（新增，proxied=false） | `console` CNAME → ALB DNS；`admin` CNAME → ALB DNS；另補回 2 筆 ACM 驗證 CNAME（見下） |

## 驗證證據

- `curl -sI https://console.hwyuan.uk` → **HTTP/2 200**（Next.js 前端，經 ALB→NodePort 30090）。
- `curl -sI http://console.hwyuan.uk` → 301 → `https://console.hwyuan.uk:443/`。
- `curl -sI https://admin.hwyuan.uk` → **403**（佔位 rule 生效；rule 建立後約 30–60 秒 propagating）。
- WAF 攔截實測：`curl "https://console.hwyuan.uk/?x=<script>alert(1)</script>"` → **403**（CommonRuleSet XSS 規則命中）。
- `dig +short console.hwyuan.uk CNAME` → ALB DNS。
- Target health：3/3 healthy（172.31.38.199  initially `Target.NotInUse`＝ALB 未启用 us-west-2a；以 `set-subnets` 補上 subnet-0a098f23ce96bc55c 後轉 healthy）。

## 憑證區域問題（BB 遗留）之處理

BB 的兩張憑證建於 us-east-1，ALB 在 us-west-2 無法直接使用（ALB 憑證必須同區域）。
本包依 BB 文件之建議，在 **us-west-2 重新申請**主控台憑證（console＋SAN admin），DNS 驗證。
驗證 CNAME 值與 us-east-1 那張相同（ACM 對同 account＋domain 產生确定性驗證記錄），
但 Cloudflare zone 現況（27 筆）已無 BB 所述之驗證 CNAME（BB 記錄最終 32 筆）——
**【不確定】原因**（可能遭其他操作移除）。本包已將 2 筆驗證 CNAME 補回 Cloudflare：

- `_4adcf37bdce4c2ab20902209b7f62844.console.hwyuan.uk` → `_720c33117be1c308579f91b2024ea4aa.wzccmgtwzk.acm-validations.aws.`
- `_975f8eac055a75ffbc33d9bd01e0b4ed.admin.hwyuan.uk` → `_d35fca4ae156a2ca1c9d582be825eb88.wzccmgtwzk.acm-validations.aws.`

補回後憑證約 2 分鐘內 ISSUED。us-east-1 舊憑證未動（未刪除）。

## 1.6a（admin HTTPS 登入）：部分完成＋阻塞原因

- 已完成：admin.hwyuan.uk DNS→ALB、HTTPS（同一張憑證含 admin SAN）、WAF 保護、403 佔位 rule（避免未驗證流量直達 console 前端）。
- **未完成：ALB `authenticate-cognito`**。原因：
  1. 營運者 Cognito 池 `hwyuan-operators`（us-west-2_zc4kk53iw，MFA=ON）之 app client `hwyuan-admin-client`（ClientId `78pnhqbog7fsfcla5aqpkcou9p`）**無 client secret、無 CallbackURLs**——ALB authenticate-cognito 必須有 secret 的 app client。既有 client 属其他工作包資源，本包不改動（限制：不改既有資源）。
  2. 後端 Traefik-admin（控制節點 8443）**尚未部署**（集群僅見 traefik namespace 之 LoadBalancer pending，属其他工作包），驗證通過後無可轉送目標。
- 建議後續包：新建带 secret 之 app client（callback `https://admin.hwyuan.uk/oauth2/idpresponse`）→ 待 Traefik-admin 上線後，将 admin rule 換为 `authenticate-cognito` → forward HTTPS 至 Traefik-admin。

## 1.6b（反向代理安全）：未動，記錄現況

- `platform/traefik-security/` manifests（middlewares.yaml 等）已存在但**未 apply**（属 gitops platform 目錄，其他子代理进行中，本包不改不套）。
- 目前 ALB 直接指向 NodePort 30090（hwyuan-portal/frontend），**尚未經 Traefik console entrypoint**；architecture.md 之「ALB 與 Traefik 兩層拒絕 `/admin*`、`/api/v1/admin/*`」僅完成 ALB 層（admin 主機 403 佔位）；Traefik 層拒絕規則待 traefik-security apply 後補驗。
- ALB 層安全已具：TLS1.2+（TLS13 policy）、HTTP→HTTPS 301、WAF（CommonRuleSet＋速率限制）、admin 主機隔離。

## 其他備註

- aws-load-balancer-controller（WORKPKG-X manifests）**未安裝**：本包以原生 ELBv2 API 建置，Ingress 範例（console-ingress-example.yaml）之 placeholder ARN 可更新為本包实际值：
  - certificate-arn：`arn:aws:acm:us-west-2:175827184138:certificate/54809079-db45-416d-809a-f188e07d23db`
  - wafv2-acl-arn：`arn:aws:wafv2:us-west-2:175827184138:regional/webacl/hwyuan-console-waf/25c70cec-add0-4f5d-8841-40ed4291a19a`
  - 【注意】若日后改由 ALB Controller 管理，原生建置之 ALB/TG 需先處理歸属（Controller 不會接管手建資源），避免兩套並存。
- WAF 速率限制 rule 目前為 Block action；取樣日誌已開（CloudWatch metrics：waf-common／waf-rate）。
- 本包未做 teardown；所有新建資源保留。
