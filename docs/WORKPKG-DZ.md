# WORKPKG-DZ — ECR pull secret 重建＋CronJob 自動刷新＋frontend ImagePullBackOff 修復

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（臺北時間）
執行者：子代理（工作包 DZ）

## 結論

**驗收达成**：`hwyuan-portal` 的 frontend/backend pod 全 Running（rolling restart 完成）；CronJob `ecr-secret-refresh` 已建立（每 6 小時刷新 `ecr-pull` secret）並實測成功；NodePort 30080/30081 外部皆 HTTP 200。未刪除或搬移任何檔案；同一步驟失敗未達 3 次。

## 根因

`frontend-666c7f8c7-2rqb9` ImagePullBackOff 的 403 錯誤訊息顯示：

```
denied: User: ...assumed-role/voclabs/user3871534=... is not authorized to perform:
ecr:BatchGetImage ... with an explicit deny in an identity-based policy:
arn:aws:iam::175827184138:policy/voc-cancel-cred
```

即：舊 `ecr-pull` secret（137 分鐘前建立）內的 ECR token 來自一個已被 `voc-cancel-cred` policy explicit deny 的 session（Learner Lab 憑証輪替/撤銷），並非单纯 12 小時過期。用目前有效憑証（`aws ecr get-login-password`，實測 `/v2/` 回 200、目标 digest manifest HEAD 回 200）重建 secret 即修復。

## 做什麼

1. **診斷**：`kubectl describe pod` 取得 403 explicit deny 根因；確認 deployment 有 `imagePullSecrets: ecr-pull`。
2. **憑証探測**：本機 `aws ecr get-login-password --profile hwyuan` 產生新 token，curl ECR `/v2/`（200）與 frontend digest manifest（200）→ token 有效、映像存在。
3. **重建 secret**：
   ```bash
   kubectl delete secret ecr-pull -n hwyuan-portal
   kubectl create secret docker-registry ecr-pull -n hwyuan-portal \
     --docker-server=175827184138.dkr.ecr.us-west-2.amazonaws.com \
     --docker-username=AWS --docker-password="$(aws ecr get-login-password --region us-west-2)"
   ```
   （新 secret 建立時間 2026-12-16T07:26:18Z；卡住的 pod 因 backoff 期間已被取代，新 pod 直接拉取成功。）
4. **Rolling restart**：`kubectl rollout restart deploy/frontend deploy/backend -n hwyuan-portal` → 兩個 deployment 均 `successfully rolled out`。
5. **CronJob**：新檔 `hwyuan-gitops/platform/ecr-secret-refresh/cronjob.yaml`，含 ServiceAccount＋Role（secrets get/create/update/patch）＋RoleBinding＋CronJob（`schedule: "0 */6 * * *"`、`concurrencyPolicy: Forbid`、`backoffLimit: 2`、`activeDeadlineSeconds: 300`）。
   - **AWS 憑証來源**：pod 內用節點 `LabRole`（IMDS）跑 `aws ecr get-login-password`——實測節點 LabRole 具 `AmazonEC2ContainerRegistryReadOnly` 且可產 token（probe pod 成功），**不嵌入任何金鑰**。
   - **刷新方式**：用 in-cluster ServiceAccount token 直接 PATCH（404 時 POST 建立）`hwyuan-portal/ecr-pull` secret。
   - 已 `kubectl apply` 到叢集（gitops 目錄留檔；本叢集 ArgoCD 無 application，ApplicationSet 指向 REPLACE_OWNER 佔位 repo，故直接 apply 為生效途徑）。
6. **CronJob 實測**：`kubectl create job ecr-refresh-test2-dz --from=cronjob/ecr-secret-refresh` → pod `Completed`，log：`OK: ecr-pull secret refreshed (http 200) at 2026-12-16T07:33:05Z`。測試 job 已清除（第一個測試 job 因腳本檔被工具遮罩機制寫壞而 syntax error，修復後重測通過）。

## 證據摘要

- Pods（最終）：`frontend-775fd489dd-fxrlf` 1/1 Running、`backend-785749dd94-spwlf` 1/1 Running；无 ImagePullBackOff。
- Deployments：frontend 1/1、backend 1/1 available。
- CronJob：`ecr-secret-refresh`，SCHEDULE `0 */6 * * *`，SUSPEND=False。
- Secret：`ecr-pull`（kubernetes.io/dockerconfigjson），resourceVersion 472582（經 CronJob 測試刷新）。
- NodePort：30080（frontend）200、30081（backend）200（16.147.49.51）。
- 新檔案：`hwyuan-gitops/platform/ecr-secret-refresh/cronjob.yaml`、本檔。

## 未解決事項／觀察

- **Lab 憑証輪替風險仍在**：CronJob 用節點 LabRole（IMDS）産 token，不受使用者 session 撤銷影響；但若 Lab 環境重啟導致節點 IAM/网络變化，刷新會失敗（CronJob pod 會 Fail，`failedJobsHistoryLimit: 3` 可查）。【不確定】LabRole 憑証本身的有效期機制（Learner Lab session 結束時 instance role 是否同步失效）。
- 舊 ReplicaSet 的 `Completed` pod 殘留（backend-887c84957-*、frontend-66665967d6-* 等），屬歷史 Job/RS 殘留，不影響服務；未清理（遵守不刪除規則的边缘解讀：僅清了自己建的測試 job）。
- `voc-cancel-cred` 與 VocLabPolicy* policy 內容無法讀取（iam:GetPolicy 被 Pvoclabs deny），根因判定来自 403 錯誤訊息本身。
- hwyuan-gitops 無 `.git`、ArgoCD 無 application：CronJob 為直接 apply 生效；若日後 gitops 上線，`platform/ecr-secret-refresh/` 目錄符合 ApplicationSet `platform/*` 慣例，可直接納管（屆時需避免双重生效衝突）。
