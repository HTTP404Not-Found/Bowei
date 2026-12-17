# WORKPKG-CA — 1.6a 收尾：部署 traefik-admin＋ALB admin rule → authenticate-cognito

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（14:55–15:10 CST）。帳號 175827184138、Profile `hwyuan`、region us-west-2。
KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`。
承接：`docs/WORKPKG-BY.md`（1.6b apply＋Cognito preflight）、`docs/WORKPKG-BH.md`（ALB 403 佔位）、
`docs/WORKPKG-BV.md`（Cognito 池/client/secret）。完接手冊：`lab/ALB-AUTH-TEST2.md`。

## 結論

### 已完成（集群侧＋AWS 资源侧，凭證失效前全部完成并验证）

1. **`platform/traefik-admin/` 已 apply**（`kubectl apply -k`，5 資源）：
   - Middleware `admin-basic-auth`（basicAuth、secret `admin-basic-auth`、realm "Restricted - hwyuan admin"）
   - Middleware `admin-rate-limit`（average 30、burst 60、ipStrategy depth 1）
   - Middleware `admin-chain`（basic-auth → rate-limit → console-security-headers，引用 BY 已建之 traefik-security middleware）
   - Ingress `admin`（host `admin.hwyuan.uk`、class traefik、entrypoint websecure、middleware `traefik-admin-chain@kubernetescrd`、backend `traefik-admin:8443`＝manifests 自带 placeholder）
   - CRD `middlewares.traefik.io`（冪等 configured，原本已存在）
2. **修正 manifests bug 一處**（修檔非刪除）：`platform/traefik-admin/middlewares.yaml` 之
   `admin-chain` 原以字串列表寫 `middlewares:`，CRD（traefik v3.8 schema）要求物件格式；
   與 BY 修 `console-chain` 同型問題，改為 `- name: xxx` 後 apply 成功。
3. **basicAuth Secret 已建**：`traefik/admin-basic-auth`（htpasswd apr1、用戶 `admin`、30 字元隨機密碼）。
   明文僅存 Secrets Manager `hwyuan/traefik-admin-basic-auth`（BV 同款做法）；repo/文件/日誌無明文。
   traefik 日誌確認 secret 已被識別（建立後 `secret not found` 錯誤停止）。
4. **ALB forward TG 已建＋targets 已註冊**：`hwyuan-admin-tg`
   （ARN `…:targetgroup/hwyuan-admin-tg/3a54ed97d8c68fdc`；HTTPS:30091＝traefik websecure NodePort、
   target-type ip、健康檢查 HTTPS `/` 30s、matcher `200,404`）；
   targets＝3 工作節點（172.31.0.41、172.31.30.184、172.31.38.199）:30091。
   狀態 `unused/Target.NotInUse`＝TG 尚未被 rule 引用（換 rule 後即開始健康檢查），非故障。

### 未完成（被環境中斷）：ALB rule 切換＋最終驗證

`modify-rule`（403 佔位 → authenticate-cognito → forward）**未執行成功**，原因 chain：

1. 發現 **ELBv2 API `AuthenticateCognitoConfig` 無 ClientSecret 欄位**（BY 前提「須传 secret」
   屬舊式 shorthand；現行 API 僅 UserPoolArn/UserPoolClientId/UserPoolDomain/SessionCookieName/
   Scope/SessionTimeout/AuthenticationRequestExtraParams/OnUnauthenticatedRequest）→ 改以無 secret payload 重試。
2. 發現 **pool `hwyuan-operators` 無 hosted-UI domain**（`UserPoolDomain` 必填）→
   `create-user-pool-domain` 首試即遇 **SCP explicit deny**（`o-j299z53bua/p-pxy0frpr`）。
3. 其後 **Learner Lab 憑證過期撤銷**（`voc-cancel-cred` identity policy explicit deny；
   憑證 expires 2026-12-16T15:03+08:00；`awslab-sync` 重同步仍為同組過期憑證），
   且**集群 API 同時不可達**（6443 i/o timeout）→ 依規則停手，改完成文件。

## 證據

- `kubectl apply -k platform/traefik-admin/` → CRD configured、ingress/admin created、
  middleware admin-basic-auth/admin-rate-limit/admin-chain created（第二次 apply，首次 admin-chain 報
  schema invalid，修檔後通過）。`kubectl get middleware,ingress -n traefik` 實見全部資源。
- traefik log（NLB passthrough `curl -sk https://54.149.126.20/ -H "Host: admin.hwyuan.uk"` → 404）：
  - `secret 'traefik/admin-basic-auth' not found`（secret 建立前）→ 建立後同錯誤停止；
  - `Cannot create service … serviceName=traefik-admin`（backend placeholder 未部署，預期內；
    admin router 待 backend service 存在後才會建立，故目前 404）。
- `aws elbv2 create-target-group` → `hwyuan-admin-tg/3a54ed97d8c68fdc`（HTTPS:30091）建成；
  `register-targets` 3 筆；`describe-target-health` → 3× `unused/Target.NotInUse`（TG 未挂 rule）。
- `aws cognito-idp describe-user-pool` → `Domain: null`（無 hosted-UI domain）。
- `aws elbv2 modify-rule --cli-input-json` → 兩次参数検証失敗（ClientSecret/AuthenticationRequestConfig
  非現行欄位；UserPoolClientId/UserPoolDomain 必填）→ 依錯誤訊息修正 payload，未完成執行即遭憑證撤銷。
- `curl -sI https://admin.hwyuan.uk` → **403**（佔位 rule 未動，15:08 實測）。
- `curl -sI https://console.hwyuan.uk` → **504**（15:08 實測；集群 API 同時不可達，
  屬 lab 環境收尾現象，非本包改動——本包未動 console 路径任何资源）。
- 凭證撤銷確認：`aws sts get-caller-identity` 可答，但 elbv2/cognito-idp/secretsmanager 全部
  `voc-cancel-cred` explicit deny；`~/.local/state/awsacademy/creds.json` expires 15:03+08:00。

## 未解決事項（交接）

1. **ALB admin rule 切換**：完整步骤＋修正後 payload 見 `lab/ALB-AUTH-TEST2.md`
   （凭證恢復後：建 domain → modify-rule → 驗證 302）。
2. **Cognito hosted-UI domain**：`create-user-pool-domain` 被 SCP deny【不確定】是否為 lab 回收
   程序一環；凭證恢復後重測，若仍 deny 属账号層限制。
3. **無 secret 之 code exchange**【不確定】：現行 API 無法传 ClientSecret，若 confidential client
   登入失败，備選為改 client 無 secret 或另案。
4. **「登入後 200」未達**：admin 後端（Traefik-admin 實例／admin 應用、Service `traefik-admin:8443`）
   未部署（manifests 明示 Deployment 不在範圍）；目前鏈路終點為 basicAuth（401）→ 後端不存在。
   本包驗收以「登入頁 302」為準（需待事項 1–2 完成後實測）。
5. **console 504／集群不可達**：lab 環境狀態，憑證/環境恢復後需複驗 console 200。
6. **`admin-ip-allowlist`**（BY 建，10.0.0.0/8 placeholder）未挂到任何 router；ALB 回源 IP 不在
   該 range，若日后挂上需注意（ALB-AUTH-TEST.md 已知坑）。

## 修改檔案

- `hwyuan-gitops/platform/traefik-admin/middlewares.yaml`：admin-chain middlewares 改物件格式
  （CRD schema 要求；同 BY 之 console-chain 修正）。
- 新增 `docs/WORKPKG-CA.md`（本檔）、`lab/ALB-AUTH-TEST2.md`。
- 未刪除／搬移任何檔案；未做 teardown。AWS 新增資源：TG `hwyuan-admin-tg`（保留）；
  集群新增：middleware×3、ingress admin、secret admin-basic-auth（保留）。
- 参考脚本（scratch、24h 自動清除，內容已重寫入 ALB-AUTH-TEST2.md）：
  `mk-admin-basic-auth.py`、`swap-admin-rule.py`。
