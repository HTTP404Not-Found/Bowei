# WORKPKG-RP：限定 email 註冊（域名白名單）

日期：2026-12-17
範圍：Cognito PreSignUp Lambda 域名白名單、後端 admin 邀請端點（补充管道）、前端文案。
依據：問卷 A13「只用 email、不開放陌生人註冊」＋ **2026-12-17 需求更新**：
仍然允許自助註冊，但**限定電郵域名 `@asia.edu.tw` 與 `@live.asia.edu.tw`，其他一律阻止**。

## 0. 需求演變（重要）

原做法（关自助註冊＋admin 邀请）执行到一半收到方向更改：

1. 先把池改为 `AllowAdminCreateUserOnly=true`（已完成并验证）；
2. 需求更新后**已回滚**：池恢复 `AllowAdminCreateUserOnly=false`（自助註冊开放），
   改用 **PreSignUp Lambda 域名白名單** 限制注册邮箱域名。

最终池状态（describe-user-pool 实测）：`AllowAdminCreateUserOnly=false`、
`AutoVerifiedAttributes=['email']`、MFA OFF、`LambdaConfig.PreSignUp=arn:aws:lambda:us-west-2:175827184138:function:hwyuan-rp-presignup`、6 个既有使用者完好。

## 1. 首選方案：PreSignUp Lambda（已实施）

### 1.1 Lambda 函數

- 原始碼：`hwyuan-portal/lambda/presignup-domain-allowlist/lambda_function.py`
  （env `ALLOWED_EMAIL_DOMAINS`，預設 `@asia.edu.tw,@live.asia.edu.tw`；
  域名比對小写、去 `@` 前綴；不在白名單 → `raise Exception`，Cognito 會把
  訊息回給使用者（Hosted UI 错误頁顯示）；`ALLOW_AUTOCONFIRM=false` 維持
  池原 auto-verify email 行為）。
- 部署：`hwyuan-rp-presignup`（python3.12、Timeout 10、us-west-2），
  執行角色用**既有 LabRole**——本 lab 账号 `iam:CreateRole` 被 explicit deny
  （policy/Pvoclabs1），无法新建角色；LabRole 信任策略同时含
  `lambda.amazonaws.com` 与 `cognito-idp.amazonaws.com`，实测可直接当
  Lambda 执行角色（invoke 200）。
- 资源策略：`lambda:AddPermission`（StatementId `cognito-presignup-invoke`，
  Principal `cognito-idp.amazonaws.com`，SourceArn 限本池）——**必要**，
  没加时 Cognito invoke 回 AccessDeniedException。
- 挂接：`update-user-pool LambdaConfig={'PreSignUp': arn}`。

### 1.2 活線驗證（SignUp API，client `43imsqu445q9202lagpnidgnu1`）

| 測試邮箱 | 結果 |
|---|---|
| `rp-probe-fake@gmail.com` | ✅ 拒：`NotAuthorizedException … 此註冊邮箱域名不在允许范围；仅接受 asia.edu.tw, live.asia.edu.tw` |
| `rp-probe-look@evil-asia.edu.tw`（仿域名） | ✅ 拒（同上） |
| `rp-probe-allow@asia.edu.tw` | ✅ 接受（建号成功，测后 `admin_delete_user` 删除） |
| `rp-probe-live@live.asia.edu.tw` | ✅ 接受（同上删除） |
| 池内使用者总数 | 测后仍 6 人（probe 全清） |

既有 6 个账号登入不受影响（`AllowAdminCreateUserOnly` 已回 false；PreSignUp
只拦新注册；SRP/password 登入路径不经 PreSignUp）。

### 1.3 退路方案（未采用，记录备用）

若未来 Lambda 不可用：关 Hosted UI 自助註冊＋自建 `/signup` 页
（email＋密码）→ 後端 `POST /v1/auth/signup` 验域名白名單 →
`cognito-idp AdminCreateUser` → 明文登入。目前 Lambda 路径可行，未做。

## 2. Admin 邀请端点（保留，作为營運者补充管道）

原 RP 的邀请端点已完成，需求更新后**保留**（不影响自助註冊白名單）：

- `backend/app/services/cognito_admin.py`：可插拔后端（沿用 `route53.py`／
  `sns_boto.py` 模式）。`InMemoryCognitoAdminClient`（预设，离线）＋
  `BotoCognitoAdminClient`（真 `cognito-idp:AdminCreateUser`，
  `Username=email`、`MessageAction=SUPPRESS`；`UsernameExistsException`→400）。
  `COGNITO_ADMIN_BACKEND=boto3` 时注入（`apply_cognito_admin_backend()`，
  `main.py` lifespan 已接线）。
- `POST /v1/admin/invites`（`require_operator` 守卫下）：成功 201
  （`InviteOut`，不回传临时密码明文）；无效 email／重复 → 400；
  每次邀请写 `AuditLog`（action=`admin.invite_user`）。
- 活線：新 pod 上 `POST /v1/admin/invites` 无 token → **401「缺少bearer token」**
  （旧映像是 404，证明路由已挂载且受守卫保护；production 不暴露
  /openapi.json，JG-02，故无法从 openapi 列路径）。

**LabRole／pod 凭證限制（写清楚）**：backend pod 无 AWS 凭證
（无 IRSA——集群为 RKE2 非 EKS；IMDS 401）→ 集群内 invite 端点默认走
**in-memory 后端**（记 audit log，不真建 Cognito 账号，回传
`backend:"in-memory"`）。真 boto3 路径以本机 lab 凭證验证过
（`admin_create_user`／`admin_delete_user` 成功）。若要让 pod 直接建账号：
需 IRSA（迁 EKS）或受管金鑰 Secret＋`COGNITO_ADMIN_BACKEND=boto3`；
在此之前，营运者可用本机 `aws cognito-idp admin-create-user --user-pool-id
us-west-2_XAPWZNwj1 --username <email>` 预建。

## 3. 前端

- `app/login/page.tsx`：文案改为「注册仅限 @asia.edu.tw／@live.asia.edu.tw
  邮箱（其他域名会被拒）」。前端无 `/signup` 页（注册在 Cognito Hosted UI，
  域名拒绝错误由 Hosted UI 错误页显示 Lambda raise 的讯息）。
- `app/admin/page.tsx`：保留「邀請／預建使用者（补充管道）」section
  （email 输入＋发送邀请按钮，显示结果／错误）。
- `lib/api.ts`：`inviteUser(email)` → `POST /v1/admin/invites`。

## 4. 測試

- `backend/tests/test_workpkg_rp.py`：11 条（invites 端点：403 guard、201＋
  audit、400 无效／重复、boto3 fake 委派）。
- `backend/tests/test_workpkg_rp_lambda.py`：5 条（**新增**，离线载
  lambda_function.py：白名单域名通过、gmail 拒、仿域名 `evil-asia.edu.tw`／
  `asia.edu.tw.evil.com` 拒、无 email 拒、自定义 env 白名单）。
- 全套：`pytest tests/ -q --ignore=tests/test_docker_run.py` → **632 passed**。
- 前端：`npx tsc --noEmit` → 0 错误。

## 5. 部署

- backend 映像 `hwyuan-portal-backend:lab-amd64-v9`
  （digest `sha256:93f3227dff154d873d13501e5b023b3ae94c414106aec6d9533fa5aeefaf2403`）。
- **注意：本集群 portal 由 ArgoCD 管理（`platform-portal`，selfHeal=true，
  source `git://git-source…/hwyuan-gitops.git` path `platform/portal`）**——
  `kubectl set image` 会被 selfHeal 回滚。正确做法：改
  `hwyuan-gitops/platform/portal/backend.yaml` 的 image digest → commit →
  push 到 git-daemon 的 bare repo（`/git/hwyuan-gitops.git`，在 git-source
  pod 内操作）→ ArgoCD hard refresh。已照此办理（commit `64a0bfd`），
  rollout 成功、烟雾测试通过。
- frontend 映像 `hwyuan-portal-frontend:rp2-20261217`（build-arg
  `NEXT_PUBLIC_COGNITO_DOMAIN=https://hwyuan-console.auth.us-west-2.amazoncognito.com`
  ＋CLIENT_ID＋SCOPES）→ rollout（frontend deploy 不在 ArgoCD platform-portal
  path 内，可直接 set image；若被回滚同样改 gitops）。
- 烟霧測試：`/health` 200；`POST /v1/admin/invites` 无 token → 401（路由在）。

## 6. 教訓／注意

- `aws cognito-idp update-user-pool`（CLI 1.46.1）对未指定字段有重置行为：
  只带部分参数会把其他字段清掉（实测 `--admin-create-user-config` 单带会把
  `AutoVerifiedAttributes` 清成 null）；用 boto3 单一呼叫带齐所有要保留的字段。
- CLI 1.46.1 `--password-policy` shorthand 不被接受（Unknown options）。
- `UsernameAttributes` 为唯读（schema 决定），update 不接受。
- Cognito trigger 挂上后**还要** `lambda:AddPermission`（SourceArn 限池），
  否则 invoke AccessDenied；IAM 传播需 ~10-15 秒。
- 白名单比对要统一去 `@` 前缀＋小写（首版 bug：env 带 `@` 但比对值不带，
  导致合法域名也被拒——已修并有测试覆盖）。
- Lab 账号 `iam:CreateRole` 被 explicit deny，但**既有 LabRole 可当 Lambda
  执行角色**（信任策略含 lambda + cognito-idp）——遇到「不能建角色」时先
  检查既有角色的信任策略。
- Hosted UI domain 正确网域 `*.auth.us-west-2.amazoncognito.com`（不是
  `*.amazon.com`）。
- ArgoCD selfHeal：portal 部署变更必须走 gitops repo，`kubectl set image`
  会被回滚（本次实测踩到）。
- 本集群无 IRSA／pod 无 AWS 凭證——任何「后端直接打 AWS API」的包都要先
  解决凭證供应，否则 in-memory 骨架＋外部脚本双轨。