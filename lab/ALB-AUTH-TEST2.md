# ALB-AUTH-TEST2 — admin.hwyuan.uk rule 切換 authenticate-cognito 完接手冊

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

建立：2026-12-16（WORKPKG-CA）。承接 `lab/ALB-AUTH-TEST.md`（WORKPKG-BY）。
**背景**：CA 包已把切換所需的前置全部備妥（TG、secret、traefik 側 middleware/ingress），
但實際 `modify-rule` 與驗證被 **Learner Lab 憑證過期撤銷**（`voc-cancel-cred` explicit deny、
憑證 expires 2026-12-16T15:03+08:00）＋**集群 API 同時不可達**中斷。本手冊＝憑證恢復後的完接步驟。

## 目前狀態（CA 完成時，2026-12-16 15:05 CST 實測）

| 項目 | 狀態 |
|---|---|
| ALB `hwyuan-console-alb` | 存在（HTTPS 請求仍由 awselb/2.0 回應） |
| admin rule `…/1075301fa2b1c4ee` | **仍為 fixed-response 403 佔位**（未改，modify-rule 未執行成功） |
| TG `hwyuan-admin-tg` | **已建**：`arn:aws:elasticloadbalancing:us-west-2:175827184138:targetgroup/hwyuan-admin-tg/3a54ed97d8c68fdc`（HTTPS:30091、target-type ip、健康檢查 HTTPS `/` 30s、matcher `200,404`） |
| TG targets | 已註冊 3 工作節點 :30091（172.31.0.41、172.31.30.184、172.31.38.199）；狀態 `unused/Target.NotInUse`＝TG 尚未被任何 rule 的 forward 引用，換 rule 後才會開始健康檢查 |
| traefik 側 | `platform/traefik-admin/` 已 apply（middleware×3＋ingress＋CRD）；basicAuth Secret 已建並被 traefik 識別 |
| Cognito pool domain | **尚無**（`describe-user-pool` → Domain: null）——authenticate-cognito 必要 |
| https://admin.hwyuan.uk | 403（佔位 rule 仍生效） |
| https://console.hwyuan.uk | 15:08 實測 504（集群/節點網路同時不可達所致，非本包改動；憑證恢復後需複驗） |

## 與 ALB-AUTH-TEST.md 的兩處認知修正（CA 實測發現）

1. **ELBv2 API 的 `AuthenticateCognitoConfig` 沒有 ClientSecret 欄位**。
   現行 API 欄位僅：`UserPoolArn`、`UserPoolClientId`、`UserPoolDomain`、`SessionCookieName`、
   `Scope`、`SessionTimeout`、`AuthenticationRequestExtraParams`、`OnUnauthenticatedRequest`。
   BY 手冊中 `AuthenticationRequestConfig={ClientId,ClientSecret,…}` 為舊式 shorthand 寫法，
   新式 CLI 會報 Unknown parameter。
   → client secret（SM `hwyuan/cognito-ops-admin-client`）**不传入 rule**。
   【不確定】不帶 secret 的 code exchange 是否可完成登入（client 為 confidential）；
   若實測登入失敗，備選：把 client 改為無 secret（public），或改走 OIDC/其他方案。
2. **pool 尚無 hosted-UI domain**（`UserPoolDomain` 為必填）→ 需先
   `create-user-pool-domain`。CA 首次嘗試即遇 SCP explicit deny
   （`o-j299z53bua/p-pxy0frpr`）【不確定】該 SCP 是否為 lab 回收程序一環；憑證恢復後先重測。

## 完接步驟（憑證恢復後依序執行）

### Step 0 — 恢復憑證與確認資源仍在

```bash
awslab-sync   # 若 creds.json 仍過期，需先經 AWS Academy 入口重新開啟 Lab session
export AWS_PROFILE=hwyuan
aws sts get-caller-identity
# 確認 ALB/rule/TG 仍在（若 Lab 已重置，依 ALB-AUTH-TEST.md 重建 ALB 侧資源）：
LISTENER=arn:aws:elasticloadbalancing:us-west-2:175827184138:listener/app/hwyuan-console-alb/30dcb6fcdf226d95/af181349baa8cc0f
aws elbv2 describe-rules --region us-west-2 --listener-arn "$LISTENER"
aws elbv2 describe-target-health --region us-west-2 \
  --target-group-arn arn:aws:elasticloadbalancing:us-west-2:175827184138:targetgroup/hwyuan-admin-tg/3a54ed97d8c68fdc
```

集群侧確認（KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）：

```bash
kubectl get middleware,ingress,secret -n traefik   # 應見 admin-basic-auth/admin-rate-limit/admin-chain＋ingress admin
```

### Step 1 — 建 Cognito hosted-UI domain（若 SCP 已解除）

```bash
aws cognito-idp create-user-pool-domain --region us-west-2 \
  --user-pool-id us-west-2_zc4kk53iw --domain hwyuan-operators
# domain 前綴需全球唯一；被佔用則換 hwyuan-ops-admin 等
aws cognito-idp describe-user-pool --region us-west-2 \
  --user-pool-id us-west-2_zc4kk53iw --query 'UserPool.Domain'
```

若仍被 SCP deny → 停手回報（此為账号層限制，非本包可解）。

### Step 2 — modify-rule：403 佔位 → authenticate-cognito → forward

用 `--cli-input-json`（避免 shorthand 格式坑）。payload 範本（**不含 secret**）：

```json
{
  "RuleArn": "arn:aws:elasticloadbalancing:us-west-2:175827184138:listener-rule/app/hwyuan-console-alb/30dcb6fcdf226d95/af181349baa8cc0f/1075301fa2b1c4ee",
  "Actions": [
    {"Type": "authenticate-cognito",
     "AuthenticateCognitoConfig": {
       "UserPoolArn": "arn:aws:cognito-idp:us-west-2:175827184138:userpool/us-west-2_zc4kk53iw",
       "UserPoolClientId": "78pnhqbog7fsfcla5aqpkcou9p",
       "UserPoolDomain": "<Step1 建好的 domain>",
       "OnUnauthenticatedRequest": "authenticate",
       "SessionTimeout": 86400,
       "Scope": "openid email profile"
     }},
    {"Type": "forward",
     "TargetGroupArn": "arn:aws:elasticloadbalancing:us-west-2:175827184138:targetgroup/hwyuan-admin-tg/3a54ed97d8c68fdc"}
  ]
}
```

```bash
aws elbv2 modify-rule --region us-west-2 --cli-input-json file:///path/to/payload.json
# modify-rule 只改 actions；conditions（host admin.hwyuan.uk）與 priority 1 保留。
# 若 rule 已不存在（Lab 重置）：改用 create-rule，條件/優先級同 ALB-AUTH-TEST.md。
# propagation 約 30–60 秒。
```

参考脚本：`/home/ubuntu/.hermes/profiles/mian/cache/scratch/swap-admin-rule.py`
（scratch 24h 後清除；本檔 payload 範本即其修正版，**注意**脚本原版含 ClientSecret 欄位，
重使用前先照本手冊認知修正 1 移除）。

### Step 3 — 驗證

```bash
curl -sI https://admin.hwyuan.uk
# 預期：302、location 含 <domain>.auth.us-west-2.amazoncognito.com/…client_id=78pnhqbog7fsfcla5aqpkcou9p
curl -sI https://console.hwyuan.uk    # 預期仍 200
# TG targets 應轉 healthy（matcher 200,404：traefik 對無 Host 匹配的健康檢查回 404 屬預期）
aws elbv2 describe-target-health --region us-west-2 \
  --target-group-arn arn:aws:elasticloadbalancing:us-west-2:175827184138:targetgroup/hwyuan-admin-tg/3a54ed97d8c68fdc
```

登入端到端（真實瀏覽器）：Cognito 登入（含 MFA）→ 回 ALB → traefik websecure：
1. 先遇 **basicAuth 401**（第二層防線）：帳密於 Secrets Manager `hwyuan/traefik-admin-basic-auth`
   （username `admin`；明文僅存此處，repo/文件無）。
2. basicAuth 通過後目前會 **404/502**：ingress backend `traefik-admin:8443` 是 placeholder，
   該 Service/Deployment（Traefik-admin 獨立實例或 admin 應用）尚未部署
   （traefik log：`Cannot create service … serviceName=traefik-admin`）。
   → 「登入後 200」需等 admin 後端上線；本包驗收以「登入頁 302」為準。

### 回退

```bash
aws elbv2 modify-rule --region us-west-2 --rule-arn <上述 RuleArn> \
  --actions Type=fixed-response,FixedResponseConfig={StatusCode=403,ContentType=text/plain,Message=Forbidden}
```

## 已知坑（CA 實測累積）

- `--matcher HttpCode=200,404` 在 CLI 需用 JSON 帶入（`--matcher '{"HttpCode": "***"}'` 之類
  逗號分隔字串會被 shorthand 解析成 list 而報型別錯）。
- `Target.NotInUse/unused`＝TG 尚未被 listener rule 引用；換 rule 後即開始健康檢查，非故障。
- ALB 健康檢查不送 `Host: admin.hwyuan.uk`，traefik 回 404 → matcher 已放寬含 404。
- Lab 憑證過期（`voc-cancel-cred`）時所有 AWS API 同時失效；集群 API 可能一併不可達
  （15:08 實測 6443 timeout）——遇到時先 `awslab-sync`，無效則需重開 Lab session。
