# WORKPKG-EG — 1.6a 收尾：ALB admin rule → authenticate-cognito（完成）

日期：2026-12-16（15:25–15:30 CST）。帳號 175827184138、Profile `hwyuan`、region us-west-2。
承接：`docs/WORKPKG-CA.md`（1.6a 前置全備、modify-rule 遭憑證撤銷中斷）、
完接手冊：`lab/ALB-AUTH-TEST2.md`（本包依其 Step 0–3 執行）。
背景三包：`docs/WORKPKG-BH.md`（ALB 403 佔位）、`docs/WORKPKG-BY.md`（Cognito preflight）、
`docs/WORKPKG-BV.md`（Cognito 池/client/secret）。

## 結論

**WORKPKG-CA 中斷的 1.6a 收尾已全部完成**：`admin.hwyuan.uk` 的 ALB rule 已自
fixed-response 403 佔位切為 **authenticate-cognito → forward `hwyuan-admin-tg`**，實測 302
導向 Cognito 登入頁，驗收標準（「登入頁 302」）達成。

1. **憑證已恢復**（CA 中斷原因解除）：`aws sts get-caller-identity` 正常回應；
   elbv2/cognito-idp 寫入操作均可執行（CA -era 的 `voc-cancel-cred` explicit deny 已消失）。
2. **Cognito hosted-UI domain 建成**：`create-user-pool-domain --domain hwyuan-operators`
   成功（CA 時期被 SCP `o-j299z53bua/p-pxy0frpr` deny；重測已放行，屬憑證撤銷期一環，非账号永久限制）。
   `describe-user-pool` → `Domain: "hwyuan-operators"`。
3. **ALB rule 已切換**（rule `…/1075301fa2b1c4ee`，priority 1、條件 host `admin.hwyuan.uk` 保留）：
   - Order 1：`authenticate-cognito`（pool `us-west-2_zc4kk53iw`、client
     `78pnhqbog7fsfcla5aqpkcou9p`、domain `hwyuan-operators`、`OnUnauthenticatedRequest=authenticate`、
     SessionTimeout 86400、Scope `openid email profile`；依 CA 認知修正 1，**不含 ClientSecret**）。
   - Order 2：`forward` → TG `hwyuan-admin-tg/3a54ed97d8c68fdc`。
   - 第一次 `modify-rule` 報 `InvalidLoadBalancerAction`（多 action 须有 Order）；補 `Order` 欄位
     後第二次成功（未達 3 次停手門檻）。
4. **驗測**：`https://admin.hwyuan.uk` → **302**，Location 為
   `https://hwyuan-operators.auth.us-west-2.amazoncognito.com/oauth2/authorize?client_id=78pnhqbog7fsfcla5aqpkcou9p&redirect_uri=https://admin.hwyuan.uk/oauth2/idpresponse&…`；
   該 authorize URL 再 302 至 Cognito `/login`（登入頁可達）。
   `https://console.hwyuan.uk` → **200**（CA 時期 504 已隨環境恢復，本包未動 console 資源）。

## 證據

- `aws elbv2 describe-rules`（切换前）：priority 1 action 僅 `fixed-response` 403
  （message「admin host: Cognito auth + Traefik-admin pending (WORKPKG-BH)」）→ 確認 CA 的
  modify-rule 確實未曾生效。
- `aws cognito-idp create-user-pool-domain --user-pool-id us-west-2_zc4kk53iw --domain hwyuan-operators`
  → 成功回 `{"ManagedLoginVersion": 1}`；`describe-user-pool` → `Domain: "hwyuan-operators"`。
- `aws elbv2 modify-rule --cli-input-json`（payload：authenticate-cognito Order 1 + forward Order 2，
  模板同 ALB-AUTH-TEST2.md Step 2，僅補 `Order`）→ 成功；`describe-rules` 複驗 actions 順序正確。
- `curl -sI https://admin.hwyuan.uk`（15:27）→ `HTTP/2 302`，`server: awselb/2.0`，
  `location: https://hwyuan-operators.auth.us-west-2.amazoncognito.com/oauth2/authorize?client_id=78pnh…cou9p&…`。
- `curl -sI` Cognito authorize URL（15:28）→ 302 → `…/login?client_id=78pnh…`（登入頁正常回應）。
- `curl -sI https://console.hwyuan.uk` → 200（Next.js prerender 页面）。
- TG targets（切换後約 60s）：3 節點 :30091 全 `unhealthy / Target.Timeout`
  （見未解決事項 1；注意 302 由 ALB 認證層發出，與 TG 健康與否無關）。
- 集群侧資源（CA 已建，本包未動）：middleware×3、ingress admin、secret `admin-basic-auth`。

## 未解決事項（交接）

1. **ALB → node:30091 健康檢查不通（Target.Timeout）**：node SG `sg-0a0ded879f15b2787` 之 30091
   inbound 僅允許 `sg-07589cb0e4e7ee14b`（NLB SG），**未含 ALB SG `sg-0d7c2b4c59efd967d`**。
   修法（超出本包「可改 ALB listener rule」範圍，未執行）：
   `aws ec2 authorize-security-group-ingress --group-id sg-0a0ded879f15b2787 --protocol tcp --port 30091 --source-group sg-0d7c2b4c59efd967d`。
   未修前：登入成功後 forward 會因無健康 target 回 503；「登入頁 302」驗收不受影響。
2. **登入端到端未測**：需真實瀏覽器＋有效 Cognito 帳號（CA 事項 4 沿用）。已知鏈路终点：
   Cognito → ALB → traefik basicAuth 401（secret `hwyuan/traefik-admin-basic-auth`，明文僅存 Secrets
   Manager）→ backend `traefik-admin:8443` placeholder 未部署 → 404/502，屬預期。
3. **confidential client 無 secret 之 code exchange**【不確定】：CA 事項 3 沿用；若登入回調失敗，
   備選為改 client 為 public 或另案。
4. **回退方法**（如需）：`aws elbv2 modify-rule --rule-arn …/1075301fa2b1c4ee --actions
   Type=fixed-response,FixedResponseConfig={StatusCode=403,ContentType=text/plain,Message=Forbidden}`
   （注意多 action 时需 Order；單一 action 則免）。

## 修改檔案／資源

- 新增 `docs/WORKPKG-EG.md`（本檔）。未刪除／搬移任何檔案；未做 teardown。
- AWS 變更：Cognito domain `hwyuan-operators`（新增，保留）；ALB rule `…/1075301fa2b1c4ee`
  actions 403 佔位 → authenticate-cognito + forward（保留）。
- scratch（24h 自動清除，內容已寫入本檔與既有手冊）：`eg-admin-rule.json`（modify-rule payload）。
