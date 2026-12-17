# WORKPKG-W7c：投遞 Kyverno CRBinding 修復進 git-daemon＋查 `:core` label 覆寫來源

- 日期：2026-12-17（09:21–09:40 CST 執行）。
- 依據：WORKPKG-W7b 後續建議 1、2（投遞 `d9cc6c3`＋查明 label 覆寫根因）。
- 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（SSM tunnel）；git-daemon pod repo＝`/git/hwyuan-gitops.git`（ns `git-source`，唯讀 daemon、外部 push 拒收，更新一律走 bundle→pod 內 fetch，UA4a/X4 流程）。
- 範圍限制：不改 `STATUS-MATRIX.md`；集群端唯讀调查優先。

## ⚠️ 停手聲明（時間敏感，照任務指示執行）

**Lab session 已到期，集群侧全部操作停手。** 實測過程：

1. 09:21 舊 SSM tunnel（05:21 建立）已僵死：`kubectl` 對 `127.0.0.1:16443` TLS handshake timeout。
2. 備援公開端點 `kubeconfig.yaml.bak-public6443-20261217`（`34.209.25.114:6443`）亦 timeout（節點 SG 早已移除公網 6443 inbound，見 RC2）。
3. 砍掉僵死 tunnel、重跑 `ssm-k8s-tunnel.sh start` → **AccessDeniedException**：
   `voclabs/user3871534=... is not authorized to perform: ssm:StartSession ... explicit deny in ... policy/voc-cancel-cred`。
4. `aws sts get-caller-identity` 仍成功（role 本身在），但 `voc-cancel-cred` policy 显式 deny → **session 已被取消，无法重建 tunnel**。

→ 任務 1 的「投遞→Argo 同步→驗證」與任務 2 的集群侧检查（events／managedFields／CronJob）**全部無法執行**。本包改為：完成全部可在本機進行的準備與调查，產出可直接執行的投遞 runbook＋bundle，並把集群侧待辦寫成精確命令清單（見下）。**下一個工作包恢復 creds 後（awslab-sync → tunnel restart）可立即接續。**

## 任務 1：投遞 `d9cc6c3` 進 git-daemon（准备完成、投遞阻塞）

### 本地血緣確認（本機 git，已完成）

| 端 | 狀態 |
|---|---|
| work repo（`lab/rc4-git/work`）main | `3d44867`（merge X1）← `866cd0e`(X1)／`af0fb33`(docs W7b) ← **`d9cc6c3`(CRBinding 修復)** ← `541ccbf`(X4 docs，＝git-daemon 先前 HEAD) ← `5c7fb9e`(X4 VAP) ← `a22e7b8`(W7b)。**`d9cc6c3` 已在 main、且 main 已含 git-daemon 舊 HEAD `541ccbf` → fetch 為 fast-forward，无需 rebase。** |
| 本機裸鏡像（`lab/rc4-git/hwyuan-gitops.git`） | main=`29faeab`（V4：portal rbac `pods/exec` 補 `get` verb），**不是** work main 的祖先（lineage 分歧；work main 的 `platform/portal/rbac.yaml` 仍只有 `create`）。⚠️ 投遞 git-daemon 不受影響（bundle 只增不刪），但裸鏡像的 `29faeab` 內容尚未回到 work main——下個包應 cherry-pick 或確認其已由他途落地，**切勿 force-push 鏡像**（會孤立 `29faeab`）。 |
| git-daemon（pod repo） | 無法連線（session 到期）；W7b 記錄 HEAD=`541ccbf`，X1 宣稱已投遞 `866cd0e` 進 pod repo——兩者皆為 work main 祖先，投遞 `3d44867` 皆為 FF。 |

### 已產出：投遞 bundle（本機）

- `lab/rc4-git/w7c-delivery.bundle`（work repo main 全歷史打包；含 `d9cc6c3`＋本文件 commit）。
- 驗證：`git bundle verify` OK；test-clone 確認 `d9cc6c3` 在 bundle 內（見「驗證」節）。

### 投遞 runbook（下個包直接執行；替換 `$POD` 為實際 pod 名）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml   # tunnel 已修復後
POD=$(kubectl -n git-source get pod -l app=git-daemon -o jsonpath='{.items[0].metadata.name}')
# 1. bundle 進 pod（W7b 時 pod 名 git-daemon-54f7444497-lgn2z，重建後須重取）
kubectl -n git-source cp /home/ubuntu/hwyuan/lab/rc4-git/w7c-delivery.bundle "$POD":/tmp/w7c.bundle
# 2. pod 內對裸 repo fetch（daemon 唯讀、外部 push 拒收；直接寫 repo，root 執行無 dubious-ownership 問題）
kubectl -n git-source exec "$POD" -- git --git-dir=/git/hwyuan-gitops.git fetch --force /tmp/w7c.bundle main:refs/heads/main
# 3. 確認 daemon 對外服務新 HEAD（應＝bundle head，含 d9cc6c3）
kubectl -n git-source exec "$POD" -- git ls-remote git://127.0.0.1:9418/hwyuan-gitops.git refs/heads/main
kubectl -n git-source exec "$POD" -- git --git-dir=/git/hwyuan-gitops.git symbolic-ref HEAD
# 4. Argo repo-server 快取約 6 分鐘吸收（UA4a 實測）→ 等 platform-kyverno 跑到新 revision
kubectl -n argocd get app platform-kyverno -o jsonpath='{.status.sync.revision}{"\n"}{.status.health.status}{"\n"}'
# 5. CRBinding 轉由 Argo 管理：sync 後 tracking-id 應不再為空（W7b 建的 ad-hoc 版會被收編）
for b in kyverno:admission-controller:core kyverno:background-controller:core; do
  kubectl get clusterrolebinding "$b" -o jsonpath='{.metadata.annotations.argocd\.argoproj\.io/tracking-id}{"\n"}'; done
# 6. 全 app 健康確認
kubectl -n argocd get apps | grep -v Synced
```

注意：step 5 收編時 Argo 可能對「無 tracking-id 的既有同名資源」報 warning（ownership 提示），但 sync 會成功並補上 tracking-id；若 platform-kyverno 轉 OutOfSync，先 `kubectl -n argocd get app platform-kyverno` 看 diff 再決策。

## 任務 2：`:core` label 覆寫來源调查（本機部分完成；集群侧待查）

### 已排除（本機證據＋W7b 實測）

| 嫌疑 | 結論 | 證據 |
|---|---|---|
| ArgoCD／git 來源 | **排除** | git `platform/kyverno/manifests.yaml` 93 處 `app.kubernetes.io/instance: kyverno`、0 處 `platform-kyverno`（本機 grep 實測）；ApplicationSet source 為 kustomize 目錄（非 helm）→ Argo 不可能渲染出 `platform-kyverno` 值。W7b 亦已排除。 |
| Helm release | **排除**（W7b 實測） | `helm list -A` 無 kyverno release；kyverno ns 無 helm-owned secret。若曾以 `helm install platform-kyverno` 安裝（label 值＝release name 的特徵），release secret 必然存在——不存在，故**当前**无 helm 活动覆寫。 |
| portal backend（`direct_deploy`／`app_reconciler`） | **排除** | `hwyuan-portal/backend/app/`、`scripts/` 全無 kyverno 引用；reconciler 只處理租戶 app／Argo Application，不碰平台 ClusterRole。 |
| hwyuan-operators（含 app-reconciler、billing-worker 等） | **排除** | 全 tree 無 kyverno label 邏輯（僅測試 fixture／文檔提及）。 |
| 本機排程（crontab、hermes cron、`scripts/`） | **排除** | crontab 僅 website monitor／win_drive_sync／ebs-snapshot；hermes cron jobs 無 kyverno 相關；`scripts/` 無 clusterrole 操作。 |
| git repo 内 CronJob/Job | **排除** | repo 内 3 個 CronJob（retention-purge、velero cred-refresh、ecr-secret-refresh）皆 0 處 kyverno 引用。 |
| WORKPKG-BF／BG（曾手動修 kyverno 叢集） | **排除** | 只改 `kyverno` ns 的 Deployment（scale／nodeSelector／pods 清理），未碰 ClusterRole label；且時間在 12-16（漂移觀測於 12-17 W7b 期間）。 |
| WORKPKG-X4（曾修 label） | **排除（方向相反）** | X4 是把 label 改回 `instance=kyverno`（正確方向），不會产生 `platform-kyverno` 覆寫。 |

### 残留嫌疑（需集群侧證據才能定論）

`platform-kyverno` 這個值＝Argo CD Application 名稱（ApplicationSet `platform-{{.path.basename}}`），也＝helm release name 的合法取值。在 Argo/Helm 均排除後，最可能来源：

1. **集群内某個平行 worker／agent session 在跑修復迴圈**（W7b 觀測覆寫在数十秒～数分鐘内持续发生、四個 `:core` 全数被改——像脚本化循环而非单次操作；本機看不到的其他主機 session 无法排除）。
2. **集群内 CronJob/Job**（不在 git repo 内的、手動建的一次性或週期性 job）。
3. **K8s audit log 未启用或未被检查**——这是唯一能直接指认来源（UserAgent／sourceIP／user）的证据。

### 集群侧待查清單（恢复 session 後照序執行，唯讀）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
# a. 事件搜索（kyverno/clusterrole/label 相關 warning 或 recent 操作）
kubectl get events -A --sort-by=.lastTimestamp | grep -iE "kyverno|clusterrole" | tail -30
# b. 全部 CronJob/Job（找 repo 外的手動建立者）
kubectl get cronjobs -A
kubectl get jobs -A --sort-by=.metadata.creationTimestamp | tail -20
# c. managedFields 重驗（W7b 报 0 条——若覆寫后仍 0 条，指向整物件 replace/PUT 而非 patch）
kubectl get clusterrole kyverno:admission-controller:core -o jsonpath='{.metadata.managedFields}' | jq 'length'
kubectl get clusterrole kyverno:admission-controller:core -o jsonpath='{.metadata.annotations["kubectl.kubernetes.io/last-applied-configuration"]}' | head -c 600
# d. 决定性证据：control node 上 RKE2 audit log（需 SSM shell 到 i-089739bd5c907ece9）
#    grep 'clusterroles' + 'kyverno:*:core' 的 PATCH/PUT/UPDATE，看 user.username／userAgent／sourceIP／objectRef.resource
sudo grep -h '"kyverno:admission-controller:core"' /var/lib/rancher/rke2/server/logs/audit.log* | grep -E '"verb":"(patch|update|put|replace)"' | tail -5
# e. 复现观测（若 a–d 无果）：kubectl label 改回 kyverno → 每 5s watch label 变化时间戳，对照 audit log 时间轴锁定写入者
```

## 變更清單

| 檔案 | 變更 |
|---|---|
| `lab/rc4-git/work/docs/WORKPKG-W7c.md` | 新增（本文件），commit 进 work repo main |
| `lab/rc4-git/w7c-delivery.bundle` | 新增（repo 外产物）：work main 之 git bundle，供下包投递 git-daemon |

**未动：** `STATUS-MATRIX.md`（本包禁止）；任何集群物件（无连线）；`platform/kyverno/*`（`d9cc6c3` 内容不变）。

## 驗證

- ✅ `git bundle verify w7c-delivery.bundle`：OK（head＝work main tip，即本包 docs commit；refs/heads/main）。
- ✅ test-clone bundle → `git merge-base --is-ancestor d9cc6c3 <head>`：true（`d9cc6c3` 确定在 bundle 内）。
- ✅ work main 含 git-daemon 旧 HEAD `541ccbf`（FF 前提成立）。
- ⛔ 集群侧验证（git 来源出现 CRBinding、app Synced、tracking-id 收编、label 覆写来源）**全部未执行**——session 到期（`voc-cancel-cred`），按任务指示停手，runbook 已备好。

## 交接（下個包）

1. 恢复 creds（awslab-sync）→ tunnel restart → 先跑任务 2 的 a–d（**先查再投**：若覆写来源仍在活动，投递后 Argo selfHeal 会与覆写者振荡；但 CRBinding 修复不依赖 label，投递本身仍安全、且能让修复 durable）。
2. 按 runbook 投递 bundle → 验证 step 3–6。
3. 裸镜像 `29faeab` 分歧：cherry-pick 进 work main（或确认 V4 已另途落地）后再 push 镜像，勿 force。
4. 查明覆写来源前，聚合型 RBAC 不可靠——以 `rbac-controller-bindings.yaml`（CRBinding 直绑）为准（W7b 结论不变）。
