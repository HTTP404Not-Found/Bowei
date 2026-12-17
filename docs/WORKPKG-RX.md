# WORKPKG-RX：修 RC1 副作用 — IMDS 依賴元件遷到控制節點

> 日期：2026-12-17（Asia/Taipei）｜執行者：sub-agent（Hermes，工作包 RX）
> 依據：`docs/WORKPKG-RC1.md`「遷移方案」（方案 A：改调度到控制節點、保留 pod-network）
> KUBECONFIG：`~/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1、5 節點 AWS us-west-2）
> 範圍紅線：**未改 `STATUS-MATRIX.md`**；**未改 worker hop=1 與租戶 IMDS deny GNP**（安全底線不动）；未寫入任何金鑰/憑證值。

## 結論（全部通過 ✅）

RC1 造成的 3 個平台元件 IMDS 中斷已修复，且租戶 IMDS 封鎖不倒退：

| 項目 | 迁移前 | 迁移後 | 判定 |
|------|--------|--------|------|
| ESO 主控制器（Deployment `external-secrets`） | worker（hop=1）→ SecretStore `InvalidProviderConfig` | **控制節點 ip-172-31-8-178**（hop=2）、pod-network、Running 0 restarts | ✅ |
| `ClusterSecretStore/aws-secretsmanager` | Ready=False | **Ready=True** | ✅ |
| `SecretStore/ebs-iy-test/aws-secretsmanager-iy` | Ready=False | **Ready=True** | ✅ |
| `ExternalSecret/ebs-iy-test/eso-iy-test` | SecretSyncedError | **SecretSynced、Ready=True** | ✅ |
| `velero-cred-refresh` CronJob | 3 個 job Error | 手动触發 job `velero-cred-refresh-rx-test` 於控制節點 **Complete**（http 200、role LabRole） | ✅ |
| `ecr-secret-refresh` CronJob | job Failed | 手动触發 job `ecr-secret-refresh-rx-test` 於控制節點 **Complete**（http 200） | ✅ |
| **TEST A 租戶→IMDS**（`t-ll-test/ll-probe`，worker-kvm hop=1） | BLOCKED | **仍 BLOCKED**（`wget: download timed out`、exit=1、elapsed 6s） | ✅ 不倒退 |
| RC1 GNP | 存在 | `rc1-deny-tenant-imds`＋`rc1-tenant-egress-baseline` 仍存在生效 | ✅ |

## 做法

### 调度手法（三元件一致，WORKPKG-RC1 方案 A）
- `tolerations`：容忍 `node-role.kubernetes.io/control-plane:NoSchedule`（控制節點实测有此 taint）。
- `affinity.nodeAffinity`：`requiredDuringScheduling...` 以 label `node-role.kubernetes.io/control-plane Exists` 指定控制節點（單台 ip-172-31-8-178，比寫死 hostname 稳）。
- **保留 pod-network（不用 hostNetwork）**：ESO 主控制器 bind `--metrics-addr=:8080`、webhook 亦用 8080；pod-network 下三者各用自有 pod IP，**無埠衝突**（RC1 文件方案 A 的重點）。CronJob 為一次性、無埠绑定，同理保留 pod-network。
- 未動：ESO cert-controller／webhook（不碰 AWS，RC1 盤點列观察，仍 Running 於 worker）、velero 主 Deployment（用静态 cloud-credentials）。

### GitOps 落地路徑（走 git，避免 selfHeal 回滚）
3 個元件**全部由 Argo 管理**（`platform-external-secrets`／`platform-velero`／`platform-ecr-secret-refresh`，均 automated+prune+selfHeal）——注意 RC1 文件誤記 ecr-secret-refresh 非 Argo 管理，實測有 Application，故它也走 git 流程。

1. `lab/rc4-git/work` 修改（见下表）。
2. **發現历史分叉**：pod 內 git repo（Argo 實際消費端，PVC）HEAD=`1f857ad`（含 RH1 兩筆 commit），本地 work repo HEAD=`1f5171b`（RC1）——两边自 `369b68a` 分叉。處理：`kubectl cp` 取回 pod bare repo → 本地 `git fetch`＋`git rebase`（RC1 commit 重排到 RH1 之上，無衝突，新 sha `19e1989`）→ RX commit `b7b9066`。
3. `git push --force origin main`（本地 bare `lab/rc4-git/hwyuan-gitops.git` 為 mirror，force 因 rebase 改寫 RC1 commit sha；pod repo 历史未丢）。
4. 整个 bare repo tar 进 git-daemon pod：`/git/hwyuan-gitops.git`（舊的留档 `/git/hwyuan-gitops.git.old-rx`）。**期间 git-daemon pod 被重建過一次**（PVC 保留，swap 未丢）。
5. Argo 同步：repo-server 有快取，初始 6 分鐘仍看旧 rev；其後 application-controller 自動 refresh 並 sync（`platform-external-secrets`／`platform-velero` 至 `f89fed1`，其間 RZ 工作包在 RX 之上推了一筆 portal commit，历史線性無衝突）。`platform-ecr-secret-refresh` 起初 `ComparisonError: timeout exceeded`、rev=`<none>`，稍後自動恢复比對→OutSync→**Synced**，tolerations 落地。
   - 補充：argocd-server REST API（port-forward＋`lab/admin-token.txt`）refresh/sync 均回 404（token 疑過期），未影响結果——controller 週期性 reconciliation 自己完成了同步。

### 验证（实測指令與結果）
```
kubectl get clustersecretstore aws-secretsmanager -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}'   → True
kubectl get secretstore -n ebs-iy-test aws-secretsmanager-iy -o jsonpath=...                                      → True
kubectl get externalsecrets -A                                                                                     → eso-iy-test SecretSynced True
kubectl create job -n velero velero-cred-refresh-rx-test --from=cronjob/velero-cred-refresh                       → Complete（node=ip-172-31-8-178）
  log: OK: velero/cloud-credentials secret refreshed (http 200) for role LabRole
kubectl create job -n hwyuan-portal ecr-secret-refresh-rx-test --from=cronjob/ecr-secret-refresh                  → Complete（node=ip-172-31-8-178）
  log: OK: ecr-pull secret refreshed (http 200)
kubectl exec -n t-ll-test ll-probe -- wget -T 6 http://169.254.169.254/...                                        → download timed out（BLOCKED，與 RC1 TEST A 一致）
```
ESO controller 日誌僅一條過渡期 `SecretStore "aws-secretsmanager-iy" is not ready`（切换瞬间、ExternalSecret 尚未 ready 時），此後無 IMDS 錯誤。兩個 rx-test job 保留集群內作為证据（受 successfulJobsHistoryLimit=3 自然回收）。

## 改了哪些檔

| 檔案 | 动作 | 说明 |
|------|------|------|
| `lab/rc4-git/work/platform/external-secrets/patches/controller-placement.yaml` | **新增** | kustomize strategic-merge patch：ESO 主控制器 tolerations＋nodeAffinity（控制節點） |
| `lab/rc4-git/work/platform/external-secrets/kustomization.yaml` | **修改** | 加 `patches:` 引用上述 patch（不改 34k 行 manifests.yaml 本体） |
| `lab/rc4-git/work/platform/velero/cred-refresh-cronjob.yaml` | **修改** | jobTemplate 加 tolerations＋nodeAffinity＋RX 註解 |
| `lab/rc4-git/work/platform/ecr-secret-refresh/cronjob.yaml` | **修改** | 同上 |
| `hwyuan-gitops/platform/external-secrets/{patches/,kustomization.yaml}`、`platform/velero/cred-refresh-cronjob.yaml`、`platform/ecr-secret-refresh/cronjob.yaml` | **镜像** | 與 work repo 同步（diff 確認一致） |
| `docs/WORKPKG-RX.md` | **新增** | 本文件 |

Git：work repo commits `19e1989`（RC1 rebase 後）＋`b7b9066`（RX）；本地 bare 與 pod repo 均已更新（pod repo 其上另有 RZ 的 `f89fed1`）。

**集群實際变更**：ESO 主控制器新 RS rollout（pod 迁至控制節點）；velero／ecr 兩個 CronJob 的 jobTemplate 更新。無其他变更。

## 阻塞／後續建議

1. **git-daemon repo 同步流程脆**：本次遇到「pod repo 與本地分叉」「pod 重建」「repo-server 快取延迟」「Argo API token 404」四件事。建议后续工作包：要嘛統一以 pod repo 為唯一 source of truth（改前先 `kubectl cp` 取回），要嘛修復 `admin-token.txt` 讓 API refresh/sync 可用。
2. **CSI controller 仍观察**（承 RC1）：ebs/efs-csi-controller 在 worker、無 IRSA；若后续出現 AWS API 呼叫失敗需一併遷移。
3. **IRSA 為根本解**（承 RC1）：挂 IRSA 後 hop limit 不影響元件，可遷回 worker。
4. **控制節點承載量**：ESO 主控制器＋未来可能的 CSI 迁移都壓在單台控制節點；lab 規模無虞，正式集群不建議。
5. RC1 文件兩处与実況不符已於本包修正記錄：ecr-secret-refresh 實為 Argo 管理；GNP `AGE` 显示較新（疑经他包重建），但內容與生效狀態正常。

## 未验证／假设（诚实标记）

- 【未实测】velero 主 Deployment 用新刷新的 cloud-credentials 做实际备份（本次只验证 secret 刷新成功；备份路径承 RC1 前既有状态）。
- 【未实测】ESO 对 Secrets Manager 的实际读写 beyond ExternalSecret sync（SecretSynced=True 已间接证明 API 呼叫成功）。
- 【推定】`platform-ecr-secret-refresh` 的 ComparisonError 為 repo-server 瞬时超时，非配置错误（其後自動恢复 Synced 佐证）。
- 【未跑】terraform（本包未涉及 infra 变更）。
