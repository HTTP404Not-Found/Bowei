# ALB-AUTH-TEST — admin.hwyuan.uk Cognito 驗證測試手冊

建立：2026-12-16（WORKPKG-BY）。前置資源：

| 項目 | 值 |
|---|---|
| ALB | `hwyuan-console-alb`（us-west-2，ARN `…:loadbalancer/app/hwyuan-console-alb/30dcb6fcdf226d95`） |
| Listener 443 | `…/listener/app/hwyuan-console-alb/30dcb6fcdf226d95/af181349baa8cc0f` |
| admin rule（現況） | Priority 1、host `admin.hwyuan.uk` → fixed-response 403（rule `…/1075301fa2b1c4ee`） |
| Cognito pool | `hwyuan-operators`（`us-west-2_zc4kk53iw`，MFA=ON） |
| App client | `hwyuan-admin-client`（ClientId `78pnhqbog7fsfcla5aqpkcou9p`，**有 secret**、code flow、callback `https://admin.hwyuan.uk/oauth2/idpresponse`） |

## 目前狀態（2026-12-16 實測）

```
$ curl -sI https://admin.hwyuan.uk
HTTP/2 403
server: awselb/2.0

$ curl -sI https://console.hwyuan.uk
HTTP/2 200
```

admin 為 403 佔位（正確，因為 Traefik-admin 尚未部署、無轉送目標）。

## 何时切换为 authenticate-cognito（BN 交付 Traefik-admin 後）

### Step 1 — 建 forward target

```bash
# 依 Traefik-admin 實際入口調整（NodePort 或 IP）
aws elbv2 create-target-group --name hwyuan-admin-tg \
  --protocol HTTP --port <ADMIN_PORT> --target-type ip \
  --vpc-id vpc-054b65e2735f9464e --profile hwyuan --region us-west-2
aws elbv2 register-targets --target-group-arn <TG_ARN> \
  --targets Id=<NODE_IP>,Port=<ADMIN_PORT> --profile hwyuan --region us-west-2
# 等 targets healthy：
aws elbv2 describe-target-health --target-group-arn <TG_ARN> --profile hwyuan --region us-west-2
```

### Step 2 — 換 rule（先删 403 佔位，再建 auth rule）

```bash
LISTENER=arn:aws:elasticloadbalancing:us-west-2:175827184138:listener/app/hwyuan-console-alb/30dcb6fcdf226d95/af181349baa8cc0f
aws elbv2 delete-rule --rule-arn arn:aws:elasticloadbalancing:us-west-2:175827184138:listener-rule/app/hwyuan-console-alb/30dcb6fcdf226d95/af181349baa8cc0f/1075301fa2b1c4ee --profile hwyuan --region us-west-2

# ⚠️ ClientSecret 於互動時填入（不要寫進 script/文件）；如已遺失：
# aws cognito-idp update-user-pool-client ... --generate-secret 不行——
# 只能 describe 取出既有 secret（若當時有留存）或重建 client。
aws elbv2 create-rule --listener-arn "$LISTENER" --priority 1 \
  --conditions Field=host-header,Values=admin.hwyuan.uk \
  --actions Type=authenticate-cognito,\
UserPoolArn=arn:aws:cognito-idp:us-west-2:175827184138:userpool/us-west-2_zc4kk53iw,\
AuthenticationRequestConfig={ClientId=78pnhqbog7fsfcla5aqpkcou9p,ClientSecret=<於此交互填入>,SessionTimeoutSeconds=86400},\
OnUnauthenticatedRequest=authenticate \
  --actions Type=forward,TargetGroupArn=<STEP1_TG_ARN> \
  --profile hwyuan --region us-west-2
```

【注意】create-rule 的 `--actions` 多組写法：用 shell array 或 `Actions=`  shorthand 可能踩格式坑；
建議用 `--cli-input-json` 或逐項驗證 CLI 錯誤訊息。rule 生效 propagation 約 30–60 秒。

### Step 3 — 驗證

```bash
# 未驗證請求應 302 到 cognito（不再是 403）：
curl -sI https://admin.hwyuan.uk
# 預期：HTTP/2 302、location 含 oauth2/authorize 或 /login?client=78pnhqbog7fsfcla5aqpkcou9p

# console 不受影響：
curl -sI https://console.hwyuan.uk   # 預期仍 200

# 完成 Cognito 登入（含 MFA）後瀏覽器應 lands 到 Traefik-admin 入口。
```

### 回退（如需要）

```bash
# 重新建 403 佔位 rule（與原 rule 同條件）：
aws elbv2 create-rule --listener-arn "$LISTENER" --priority 1 \
  --conditions Field=host-header,Values=admin.hwyuan.uk \
  --actions Type=fixed-response,FixedResponseConfig={StatusCode=403,ContentType=text/plain,Message=Forbidden} \
  --profile hwyuan --region us-west-2
```

## 已知坑

- ALB authenticate-cognito **必須用有 client secret 的 app client**（`78pnhqbog7fsfcla5aqpkcou9p` 已符合）。
- Callback URL 必須是 `https://admin.hwyuan.uk/oauth2/idpresponse`（ALB 慣用路徑），client 已設定。
- Pool 開啟 MFA：登入流程會多一頁 MFA，屬預期行為。
- WAF（hwyuan-console-waf）挂在 ALB 前，OAuth 導向流量不會被 CommonRuleSet 攔（【不確定】若 query 參數含特殊字元可能命中，實測為準）。
- Traefik 層另有 `admin-ip-allowlist` middleware（placeholder 10.0.0.0/8）：若 ALB 回源 IP 不在該 range，
  驗證通過後仍會被 Traefik 403——切換後如遇到，先核對 allowlist CIDR 與 ALB 來源 IP。