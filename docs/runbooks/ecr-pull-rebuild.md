# Runbook：ECR pull secret 重建與 frontend 映像重新部署（ecr-pull-rebuild）

> 版本：v1.1（2026-12-16，工作包 JJ 驗證修正——節點數 4→5；前版 v1.0 工作包 GJ 產出，依 WORKPKG-DZ、WORKPKG-CP、`lab/FRONTEND-REDEPLOY.md` 整理）
> 摘要：`hwyuan-portal` 的 `ecr-pull` imagePullSecret 內嵌 ECR token 會隨 Learner Lab（voclabs）憑證輪替而失效，造成 ErrImagePull／ImagePullBackOff（403 explicit deny `voc-cancel-cred`）。本手冊提供診斷、以即時憑證重建 secret、檢查／手動觸發 `ecr-secret-refresh` CronJob，以及 frontend 映像重建→推送 ECR→更新 deployment→外部驗證的完整流程。
> 適用：Lab 環境（account `175827184138`、region `us-west-2`、namespace `hwyuan-portal`、RKE2 5 節點——WORKPKG-JJ 複驗 2026-12-16：1 控制＋4 工作）。
> 全域規則：繁體中文臺灣用字；不寫入任何金鑰、密碼或 token；不刪除或搬移檔案；同一步驟失敗 3 次即停手並回報。
> 關聯文件：`docs/WORKPKG-DZ.md`、`docs/WORKPKG-CP.md`、`lab/FRONTEND-REDEPLOY.md`、`lab/BACKEND-REDEPLOY.md`（backend 共用同一 secret）、`hwyuan-gitops/platform/ecr-secret-refresh/cronjob.yaml`、`docs/runbooks/image-import-failure.md`（PTC／映像匯入路徑）。

## 情境

1. **`hwyuan-portal` 的 frontend／backend pod 出現 `ErrImagePull`／`ImagePullBackOff`**，或 rollout 後新 pod 持續拉不到 ECR 映像。
   - `kubectl describe pod` 事件出現 `403 Forbidden`／`denied: User: ...assumed-role/voclabs/... is not authorized to perform: ecr:BatchGetImage ... with an explicit deny in an identity-based policy: ...:policy/voc-cancel-cred` → secret 內嵌的 STS 憑證已被 voclabs 輪替撤銷（不是單純 12 小時過期）。
   - `401 Unauthorized`／`authentication required` → token 已過期。
   - `ImagePullBackOff` 只是結果，須以 `describe pod` 的 Events 判斷根因。
2. **frontend 程式碼更新後要重新建置映像、推送 ECR、更新 deployment**，並確認對外 console 路由生效。

## 影響

- frontend／backend 新 pod 無法啟動、rollout 停滯；既有 Running pod 不受影響（未被重排時）。
- 同一 `ecr-pull` secret 由 frontend 與 backend 共用（`hwyuan-portal/deploy/lab-override/{frontend,backend}.yaml` 的 `imagePullSecrets`）：secret 失效時兩者新 pod 都會拉取失敗。
- rollout 失敗期間 console.hwyuan.uk 仍可能由舊 pod 服務，但新頁面／新映像不會生效。

## 前置條件

- `export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
- `export AWS_PROFILE=hwyuan`（Learner Lab STS 憑證須有效；若 `aws sts get-caller-identity` 失敗，先重新取得 Lab 憑證）
- ECR repository：`175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend`、`.../hwyuan-portal-backend`
- 本機為 aarch64、叢集節點為 amd64 → 建置須用 `docker buildx --platform linux/amd64`
- 確認 deployment 的 `imagePullSecrets` 指向 `ecr-pull`：

  ```bash
  kubectl -n hwyuan-portal get deploy frontend backend \
    -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.template.spec.imagePullSecrets[*].name}{"\n"}{end}'
  ```

## 處理步驟 A：診斷 pull 失敗與重建 `ecr-pull`

1. **確認 pod 狀態與事件**：

   ```bash
   kubectl -n hwyuan-portal get pods -o wide
   kubectl -n hwyuan-portal describe pod <pod> | grep -A15 Events
   ```

   預期：Events 出現 403 explicit deny `voc-cancel-cred` 或 401；並確認 deployment 有引用 `ecr-pull`。

2. **探測目前 AWS 憑證與 ECR 是否有效**（不落地任何密碼）：

   ```bash
   aws sts get-caller-identity
   TOKEN=$(aws ecr get-login-password --region us-west-2)
   curl -s -o /dev/null -w '%{http_code}\n' -u "AWS:$TOKEN" \
     https://175827184138.dkr.ecr.us-west-2.amazonaws.com/v2/
   ```

   預期：`200`（代表目前憑證可取得有效 token；若為 403，表示 Lab 憑證本身被撤銷／過期，需先重新取得 Lab 憑證，單靠重建 secret 無法解決）。

3. **重建 secret**（以 `--dry-run=client -o yaml | kubectl apply` 原地更新，避免先刪除造成拉取空窗）：

   ```bash
   kubectl create secret docker-registry ecr-pull -n hwyuan-portal \
     --docker-server=175827184138.dkr.ecr.us-west-2.amazonaws.com \
     --docker-username=AWS \
     --docker-password="$(aws ecr get-login-password --region us-west-2)" \
     --dry-run=client -o yaml | kubectl apply -f -
   ```

   注意：密碼僅存在命令替換與 secret 內，勿寫入檔案或 log。
   若 apply 失敗且確認要重建，才使用 `kubectl delete secret ecr-pull -n hwyuan-portal` 後再 `kubectl create secret ...`（WORKPKG-DZ 當時作法；刪除期間新 pod 會拉取失敗，非必要不建議）。

4. **觸發重拉／rolling restart**（讓卡住的 pod 被取代）：

   ```bash
   kubectl rollout restart deploy/frontend deploy/backend -n hwyuan-portal
   kubectl rollout status deploy/frontend -n hwyuan-portal --timeout=180s
   kubectl rollout status deploy/backend -n hwyuan-portal --timeout=180s
   ```

   預期：`deployment "frontend" successfully rolled out`、`deployment "backend" successfully rolled out`。

5. **驗證 secret 與 pod**：

   ```bash
   kubectl -n hwyuan-portal get secret ecr-pull -o jsonpath='{.type}{"\n"}'
   kubectl -n hwyuan-portal get pods -l 'app in (frontend,backend)' -o wide
   ```

   預期：secret 類型為 `kubernetes.io/dockerconfigjson`；pod 1/1 Running、無 ImagePullBackOff。

## 處理步驟 B：`ecr-secret-refresh` CronJob（每 6 小時自動刷新）

- 清單：`hwyuan-gitops/platform/ecr-secret-refresh/cronjob.yaml`（ServiceAccount＋Role `secrets` get/create/update/patch＋RoleBinding＋CronJob）。
- 設定：`schedule: "0 */6 * * *"`、`concurrencyPolicy: Forbid`、`backoffLimit: 2`、`activeDeadlineSeconds: 300`、successful／failed jobs history 各 3。
- 憑證來源：pod 內以節點 `LabRole`（IMDS）執行 `aws ecr get-login-password`，**未嵌入任何金鑰**；以 in-cluster ServiceAccount token PATCH `hwyuan-portal/ecr-pull`（404 時 POST 建立）。
- 套用與確認：

  ```bash
  kubectl apply -f /home/ubuntu/hwyuan/hwyuan-gitops/platform/ecr-secret-refresh/cronjob.yaml
  kubectl -n hwyuan-portal get cronjob ecr-secret-refresh
  ```

  預期：SCHEDULE `0 */6 * * *`、SUSPEND `False`。

- 手動測試（不影響原排程）：

  ```bash
  kubectl -n hwyuan-portal create job ecr-refresh-test-$(date +%s) --from=cronjob/ecr-secret-refresh
  kubectl -n hwyuan-portal get jobs --sort-by=.metadata.creationTimestamp | tail -3
  kubectl -n hwyuan-portal logs job/<job-name>
  ```

  預期 log：`OK: ecr-pull secret refreshed (http 200) at <UTC 時間>`（或 201）；job pod `Completed`。測試完成後可刪除該測試 job（`kubectl -n hwyuan-portal delete job <job-name>`），避免殘留。

- CronJob pod Failed 時：查 `kubectl -n hwyuan-portal get jobs`（保留最近 3 次失敗）、`describe job` 與 `logs`。常見原因：節點 IMDS／LabRole 失效、拉不到 `amazon/aws-cli:latest`、K8s API 權限。
- 限制：CronJob 每 6 小時刷新可降低 12 小時過期風險，但節點 LabRole 若因 Lab session 結束而失效，刷新仍會失敗【不確定：Learner Lab session 結束時 instance role 是否同步失效】。

## 處理步驟 C：frontend 映像重建、推送 ECR、部署與驗證

```bash
export AWS_PROFILE=hwyuan KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
REG=175827184138.dkr.ecr.us-west-2.amazonaws.com
TAG=lab-amd64-v4   # 每次遞增（歷史：lab-amd64、lab-slim、lab-amd64-v3…）；非 git repo，以 tag 序追蹤

# 0) 確認原始碼已靜止（近 20 分鐘內無檔案改動）
find /home/ubuntu/hwyuan/hwyuan-portal/frontend \
  \( -path '*node_modules*' -o -path '*.next*' \) -prune -o -type f -newermt '-20 minutes' -print

# 1) ECR login（即時取得憑證，不落地密碼）
aws ecr get-login-password --region us-west-2 \
  | docker login --username AWS --password-stdin $REG

# 2) 建置 linux/amd64（約 10–12 分鐘）
cd /home/ubuntu/hwyuan/hwyuan-portal/frontend
docker buildx build --platform linux/amd64 \
  -t $REG/hwyuan-portal-frontend:$TAG --load .

# 3) 推送並取得 digest
docker push $REG/hwyuan-portal-frontend:$TAG
DIGEST=$(aws ecr describe-images --repository-name hwyuan-portal-frontend \
  --image-ids imageTag=$TAG --query 'imageDetails[0].imageDigest' --output text)

# 4) 以 digest 釘選更新 deployment + rollout
kubectl set image deploy/frontend frontend=$REG/hwyuan-portal-frontend@$DIGEST -n hwyuan-portal
kubectl rollout status deploy/frontend -n hwyuan-portal --timeout=180s

# 5) 驗證 pod 與對外路由
kubectl -n hwyuan-portal get pods -l app=frontend -o wide
for p in / /compose /billing /login /apps /admin; do
  echo "$p $(curl -s -o /dev/null -w '%{http_code}' https://console.hwyuan.uk$p)"
done
```

驗證預期：新 pod 1/1 Running、`imageID` 與推送 digest 一致；外部路徑全部 HTTP 200（`/compose`、`/login` 在舊映像為 404，新映像上線後轉 200）。

## 已知坑與處理

1. **`docker push` 首次 403**：STS 憑證過期 → 重跑步驟 1 的 ECR login 再 push（同一步驟失敗最多 3 次）。
2. **`kubectl set image` 被 Kyverno webhook 擋**（`vpol.validate.kyverno.svc-fail … no endpoints available for service "kyverno-svc"`）：多為 admission-controller 重啟瞬間的暫時現象。先 `kubectl get endpoints kyverno-svc -n kyverno` 確認有 endpoints 再重試；累計 3 次失敗即停手回報。
3. **新 pod ErrImagePull／403 `voc-cancel-cred`**：回到處理步驟 A 重建 `ecr-pull`，再觸發 rollout。backend 共用同一 secret，亦會受影響。
4. **舊 pod 以 `Completed` 殘留**：屬舊 ReplicaSet／先前實驗殘留，不影響 rollout 收斂（舊 RS desired=0）；依「不刪除檔案」原則不主動清理。
5. **build 失敗或平台不符**：Dockerfile 已內建 `rm -rf node_modules && npm ci`；仍須確認使用 `--platform linux/amd64`（本機 aarch64、節點 amd64）。frontend 目錄非 git repo，無法以 commit SHA 追溯，僅能以 tag 序＋時間追蹤。
6. **CronJob 映像 `amazon/aws-cli:latest` 未釘版**：為 Docker Hub 公開 tag，理論上有 tag 漂移或限流風險【推定】，本次未變更該檔（不在工作包範圍）。

## 回滾

- 映像回滾：查看歷史並還原舊版本，再確認 rollout：

  ```bash
  kubectl -n hwyuan-portal rollout history deploy/frontend
  kubectl -n hwyuan-portal rollout undo deploy/frontend   # 或 --to-revision=<n>
  kubectl -n hwyuan-portal rollout status deploy/frontend --timeout=180s
  ```

- `ecr-pull` secret 重建本身不需回滾（只是更新為目前有效憑證；舊 token 已失效，還原無意義）。
- 回滾後仍需驗證 console.hwyuan.uk 各路由狀態碼，並確認 pod 1/1 Running。

## 失敗處理

- 重建 secret 後仍 ErrImagePull：檢查 `aws ecr get-login-password` 是否成功、`/v2/` 是否 200；若 ECR 仍回 403 explicit deny 且目前憑證有效，確認 IAM policy 是否變動（Lab 不可讀 policy 內容）；必要時重新取得 Lab session 憑證。
- 同一操作累計失敗 3 次：停止，保存 `describe pod/deploy/job`、`get events`、logs，回報主代理。
- 大範圍失敗（所有新 pod 同時拉不到）：先檢查 CronJob 最近 job 與節點 LabRole／IMDS，其次檢查 ECR 服務與節點網路可達性。
- 改 IRSA／長效憑證屬 BL-073 另一改善選項，本 runbook 不涵蓋。

## 附錄：2026-12-16 Lab 實測紀錄

- **DZ**：`frontend-666c7f8c7-2rqb9` ImagePullBackOff，403 explicit deny `voc-cancel-cred`；重建 `ecr-pull` 並 `rollout restart` 後 frontend／backend 皆 1/1 Running；CronJob `ecr-secret-refresh` 建立並以 job `ecr-refresh-test2-dz` 實測，log：`OK: ecr-pull secret refreshed (http 200) at 2026-12-16T07:33:05Z`；NodePort 30080／30081 回 200。
- **CP**：`hwyuan-portal-frontend:lab-amd64-v3` digest `sha256:3ce528d5…8e75d5`；console.hwyuan.uk `/`、`/compose`、`/billing`、`/login`、`/apps`、`/admin` 全 200（`/compose`、`/login` 由 404→200）。
- 詳細證據見 `docs/WORKPKG-DZ.md`、`docs/WORKPKG-CP.md`、`lab/FRONTEND-REDEPLOY.md`。
