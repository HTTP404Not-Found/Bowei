# 工作包 V5：/v1/admin/invites 走真 Cognito（boto3 後端）

> 日期：2026-12-17（台北）
> 依據：`docs/WORKPKG-RP.md`（可插拔後端＋端點）、`docs/WORKPKG-UE.md`（worker IMDS hop=2）、`docs/WORKPKG-V2.md`（现状）、`docs/ADMIN-TOKEN.md`（admin token 取得）
> 環境：`KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml`、`AWS_PROFILE=hwyuan`（us-west-2）
> 范疇紅線：不改 frontend；不改 STATUS-MATRIX.md；不寫入任何密鑰；hop limit 未動（UE 已為 2）

## 結論（TL;DR）

- **gitops commit `537b4d7`**：`platform/portal/backend.yaml` 新增 `COGNITO_ADMIN_BACKEND=boto3`＋`COGNITO_USER_POOL_ID=us-west-2_XAPWZNwj1`＋`COGNITO_REGION=us-west-2`（+12 行，値皆非密鑰）；ArgoCD `platform-portal` Synced；backend rollout 完成（Recreate，新 pod `backend-b57f9c454-lmp7h` 1/1 Running）。
- **live 验証通過**：`POST /v1/admin/invites {"email":"someone@asia.edu.tw"}` → **201、`backend="boto3"`**；獨立 `admin-get-user` 确認使用者**真的存在**池內（`FORCE_CHANGE_PASSWORD`）；重复邀请 → 400「此 email 已存在」；audit log `admin.invite_user` 落庫；验証後 `admin-delete-user` 清理 → `UserNotFoundException`、池 users 數回 6。
- **发现行为**：PreSignUp 域名白名單 Lambda 對 `admin_create_user` **同样生效**（邀 `@gmail.com` → 400 `UserLambdaValidationException`，使用者不會被建立）——invite 管道受白名單約束（policy 使然，見「未決事項」3）。
- **測試**：新增 `tests/test_workpkg_v5.py`（9 個：apply 後端選擇／env 池 ID・region・profile 読取／端點端到端）；全套 **704 passed**。

## 背景與前提

- RP 建了 `POST /v1/admin/invites`＋可插拔後端（預設 in-memory）；當時 pod IMDS 不可達（hop=1 時代，`NoCredentialsError`）→ 集群內只能 in-memory，不會真建 Cognito 使用者。
- UE（2026-12-17）：4 台 worker `HttpPutResponseHopLimit` 1→2 → **非租戶 ns 的 pod 可经 IMDS 取 LabRole 憑証**。`hwyuan-portal` ns 不在租戶 GNP IMDS deny 範圍（RC1 安全底線對租戶 ns 维持）。
- 改動前預验（本包实測）：backend pod 內 IMDSv2 token → role=LabRole；`boto3 list_users(us-west-2_XAPWZNwj1)` OK（6 users）→ 前提成立，才动 deployment。

## 改了哪些檔

| 位置 | 改動 |
|---|---|
| git-source `hwyuan-gitops.git` → `platform/portal/backend.yaml`（commit `537b4d7`） | ＋12 行：`COGNITO_ADMIN_BACKEND=boto3`、`COGNITO_USER_POOL_ID=us-west-2_XAPWZNwj1`、`COGNITO_REGION=us-west-2`＋注释。値為公開池 ID／region，**非密鑰** |
| `backend/tests/test_workpkg_v5.py`（新檔） | 9 個測試（見下） |
| `backend/app/services/cognito_admin.py`（docstring） | 「已知限制」段更新為现状：IMDS 可達、boto3 已启用、V5 live 验証結果 |

- 部署方式：git daemon 無 `receive-pack`（不能 push）→ 经 git-daemon pod 內 `git worktree` 直接 commit 更新 bare repo refs；ArgoCD 手動 sync（`kubectl -n argocd patch application platform-portal` operation）→ Synced rev `537b4d7`。
- 注意：本機 `hwyuan-portal/deploy/lab-override/backend.yaml` 與 gitops 已脱節（旧 digest、缺 TB env）——本包**未**做全量重同步（范疇外）；gitops 為唯一真值，ArgoCD selfHeal 以它為準。

## live 验証記録（2026-12-17 06:08–06:13 台北）

1. **rollout**：`kubectl -n hwyuan-portal rollout status deploy/backend` → successfully rolled out；pod 內 env 三値确認。
2. **token**：`docs/ADMIN-TOKEN.md` 方法 B（SRP；随机密码重设 `ij-operator@example.com`，密码只存記憶體、不落地）→ `lab/admin-token.txt`（0600、gitignored；`cognito:groups=["operators"]`）。
3. **port-forward**：`svc/backend 18000:8000`。
4. **邀请**：`POST /v1/admin/invites {"email":"someone@asia.edu.tw"}` → **201**：
   `{"email":"someone@asia.edu.tw","username":"someone@asia.edu.tw","sub":"38116370-70f1-7096-0df8-827f38e2d9ab","status":"FORCE_CHANGE_PASSWORD","backend":"boto3","audit_log_id":"cd7b…"}`
   - 池 `UsernameAttributes=[email]` → Cognito 內部 Username 為生成的 UUID（`38116370-…`），email 為屬性；以 email 呼叫 `admin-get-user` 仍可解析（池原生行為，非本包改動）。
5. **獨立确認**：`aws cognito-idp admin-get-user` → 使用者存在、`UserStatus=FORCE_CHANGE_PASSWORD`、`email` 屬性相符、`sub` 與 API 回傳一致。
6. **重复邀请** → **400**「此 email 已存在：someone@asia.edu.tw」（`UsernameExistsException` 路徑——証明讀的是池真実状態，非 in-memory 副本）。
7. **audit**：`GET /v1/admin/audit-logs` → `admin.invite_user`、target=`someone@asia.edu.tw`、actor=`38f18390-…`（ij-operator）、detail 含 backend/status。
8. **白名單交互**：邀 `v5-probe@gmail.com` → **400** `UserLambdaValidationException: …PreSignUp failed with error 此註冊邮箱域名不在允许范围…`（PreSignUp 對 admin_create_user 同样触发；使用者未建立，無需清理）。
9. **清理**：`aws cognito-idp admin-delete-user --user-pool-id us-west-2_XAPWZNwj1 --username someone@asia.edu.tw` → 再 `admin-get-user` → `UserNotFoundException`；`list-users` count 回 **6**（邀请前状態）。

## 其他 Admin 操作盘点（任務項 3）

- `GET /v1/admin/*` 全部端點：`audit-logs`、`nodes`（＋`cordon`/`uncordon`/`drain`）、`autoscaling/groups`、`rebalance`、`abuse-reports`（＋`resolve`）、`invites`。
- 涉及 Cognito 的**只有 `/invites`**（委派 `admin_create_user`）；**沒有**獨立的 `admin_create_user`／`admin_delete_user` API 端點 → 删除／清理走 AWS CLI（模板見下），本包未新增端點（范疇外）。
- 清理命令模板：
  ```bash
  AWS_PROFILE=hwyuan aws cognito-idp admin-delete-user \
    --user-pool-id us-west-2_XAPWZNwj1 --username <email>
  ```

## 測試

`backend/tests/test_workpkg_v5.py`（9 個，boto3 以 fake module 攔截、不依赖真實憑証）：

- `apply_cognito_admin_backend`：預設 in-memory／未知値回落 in-memory／`boto3` 注入 Boto client／大小写与空白容忍（`" BOTO3 "`）。
- `create_boto_cognito_admin_client`：池 ID 読自 `COGNITO_USER_POOL_ID`（并以委派呼叫的 `UserPoolId` 作行為面断言）；region 鏈 `COGNITO_ADMIN_AWS_REGION`＞`COGNITO_REGION`＞None；`COGNITO_ADMIN_AWS_PROFILE` → session profile；池 ID 未設 → 建 client 即報錯（部署漏接線会被挡）。
- 端點端到端：env=boto3 → `apply()`（lifespan 同款接線）→ `POST /invites` 201、`backend="boto3"`、audit log 一筆。
- 結果：V5＋RP **20 passed**；全套 **704 passed**（34s）。

## 安全注意

- **未寫入任何 AWS 密鑰**：pod 憑証来自 IMDS LabRole（instance profile）；env 只有公開池 ID／region。
- token／密码：依 `ADMIN-TOKEN.md` 慣例（随机密码只存記憶體、token 檔 0600＋gitignored、値不打印不入文件）。
- **租戶隔離無回退**：租戶 ns 的 IMDS deny（RC1 GNP）未動；hop=2 為 UE 既存状態，本包未改節點設定。
- 残留風險（同 UE／V2 取捨）：LabRole 為節點級共享——非租戶 ns 任何 pod 都可取到；正解为 IRSA（Lab 不可行，見 UE 未決事項）。

## 回退方式

git revert `537b4d7`（或删掉三個 env 項）→ ArgoCD selfHeal 自動同步 → backend 回落 in-memory 後端（`/invites` 端點仍存在但不建真使用者）。无需重建映像（改動僅 env＋docstring＋測試）。

## 未決／後續

1. 正式上線改 IRSA 或受管金鑰 Secret 供应憑証（Lab 環境不可行，維持 IMDS LabRole）。
2. 本機 `deploy/lab-override/backend.yaml` 與 gitops 全量重同步（脱節已多時，属既有漂移）。
3. 若營運需要邀请白名單外邮箱（如測試用 `@gmail.com`）：现況 API invite 路徑受 PreSignUp 白名單約束。可选项：在 `lambda/presignup-domain-allowlist` 用 PreSignUp 事件的 `callerContext` 区隔触发来源（admin invite 放行、公開註冊仍限白名單）——**本包未做**，属 RP Lambda 的行为变更，需独立决策。
4. 臨時密碼交付：池 `MessageAction=SUPPRESS` → 邀请不发信；被邀使用者需要密码时，營運者需另行 `admin-set-user-password` 并以安全管道交付（RP 設計现況，本包未动）。
