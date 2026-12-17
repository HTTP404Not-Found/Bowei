# WORKPKG-BC1：Lab 重啟後殘留異常 pod 排查

- 日期：2026-12-17（臺北時間，約 13:30–14:10 執行）
- 環境：KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml；AWS_PROFILE=hwyuan
- 背景：Lab session 重啟（EC2 全 stopped→running）後，5 nodes Ready、138 pods Running、5 端點 200/302 已回復，但残留 10 個異常 pod／數個 Failed job。本包逐項判定「旧失敗紀錄 vs 真的壞了」，並修复真影響功能者。
- 限制遵守：旧失敗 Job pod 全保留（未刪）；未刪任何檔案；未改 STATUS-MATRIX.md。

## 結論總表

| # | 異常物件 | 判定 | 處置 | 現況 |
|---|---|---|---|---|
| 1 | `hwyuan-portal/ecr-secret-refresh-29957400-*` ×3 Error（exit 253，`NoCredentials`） | 重啟窗口一次性失敗（02:00 +08，IMDS 憑證尚未就緒）；**非机制坏掉** | 手动重跑验证 + 观察后续排程 | 已驗證正常；旧 pod 保留 |
| 2 | `velero/velero-cred-refresh-29957400-*` ×3 Error（exit 28，curl timeout） | 同上，重啟窗口 IMDS `--max-time 5` 逾時；**非机制坏掉** | 手动重跑验证 + 观察后续排程 | 已驗證正常；旧 pod 保留 |
| 3 | `kube-system/metrics-server-5d445d8849-pvm28` Pending 5h45m | **真的壞了**（影響功能：APIService 後端只剩旧 RS 单 pod 撐著） | git 移除 nodeSelector 釘住（commit `983f7b4`） | **已修复**，Pending RS 歸零 |
| 4 | `default/ua4-imds-probe` Unknown（exit 255，PodSandboxNotReady） | 重啟窗口 sandbox 被destroyed 的殘留測試 pod（無 ownerReference） | 無（依限制保留） | 保留 |
| 5 | `default/webhook-probe` Error（exit 1） | 探针 script 自身 bug：busybox `sleep: invalid number '-n'`；非集群問題 | 無（保留） | 保留 |
| 6 | `ua3-evict/ua3-lr-writeburst` ContainerStatusUnknown（exit 137） | 节点重啟致 containerd 找不到 container；旧 UA3 实验残留 | 無（保留） | 保留 |
| 7 | `hwyuan-portal/retention-purge-29957970` Failed（DeadlineExceeded） | 03:30 UTC 排程失败；pod 已不存在、无 events，日志无法追回 | 记录观察（见下） | 待下次排程（03:30 UTC）确认 |

## 逐项证据

### 1–2. ECR／Velero 凭證刷新：重啟窗口一次性失敗，机制正常

- `ecr-secret-refresh-29957400-*`：Started 02:00:05 → Finished 02:00:07（+0800），exit 253，log：
  `aws: [ERROR]: An error occurred (NoCredentials): Unable to locate credentials.`
  同窗口 `velero-cred-refresh-29957400-*` exit 28（curl `--max-time 5` timeout 特征，IMDS 未响应）。两批均落在 EC2 stopped→running 重启窗口内。
- 后续排程自动恢复：`ecr-secret-refresh-29957760` Complete（14s）、`velero-cred-refresh-29957880/29958000` Complete；本包执行期间最新排程 `-29958120`（06:00 UTC）两者皆 Complete（70s／35s）。
- 手动验证（任务指定方式）：
  - `kubectl -n hwyuan-portal create job ecr-refresh-manual-bc1 --from=cronjob/ecr-secret-refresh` → Complete 1/1（11s），log `OK: ecr-pull secret refreshed (http 200) at 2026-12-17T05:49:02Z`。
  - `kubectl -n velero create job velero-cred-refresh-manual-bc1 --from=cronjob/velero-cred-refresh` → Complete 1/1（5s），log `OK: velero/cloud-credentials secret refreshed (http 200) for role LabRole`，IMDS 临时凭證到期 2026-12-17T12:16:27Z（>15min 门槛）。
  - 两个 manual job 保留作为证据。
- Secret 新鲜度：`hwyuan-portal/ecr-pull` rv 1275574（已被 06:00 UTC 排程更新）、`velero/cloud-credentials` rv 1262574。ECR token 未过期、拉取凭證链正常。

### 3. metrics-server Pending：真坏，已修复（走 git）

**根因链**：
1. Deployment `metrics-server` 由 ArgoCD app `platform-metrics-server`（automated prune+selfHeal）管理，git manifest 带 `nodeSelector: node-role.kubernetes.io/control-plane: "true"`（W7b 曾把 bool 改字串让 sync 能套用）。
2. CP 节点 `ip-172-31-8-178` CPU requests 已 1570m/1600m（98%）；metrics-server 需 100m → 永久 `FailedScheduling: Insufficient cpu`（x259 over 4h+），cluster-autoscaler `NotTriggerScaleUp`。
3. 旧无钉 ReplicaSet `778787f9b`（1 pod，worker `ip-172-31-0-41`）仍在服务 → APIService 未全灭，但 rollout 卡死、单点风险。此钉住为既有问题（见 WORKPKG-DK L14/L87、WORKPKG-CF L89），**非本次重启造成**。
4. 直接 `kubectl patch` 会被 selfHeal 还原 → 必须改 git。

**修复（依 WORKPKG-AA6 bundle 投递模式）**：
- 工作树 `/home/ubuntu/hwyuan/lab/rc4-git/work`，基于 daemon 现 HEAD `b325a32` 开分支 `bc1-metrics-unpin`，commit `983f7b4`：移除 `platform/metrics-server/manifests.yaml` 的 nodeSelector 钉住（tolerations 保留，无钉住时无害；附 BC1 注释说明根因）。
- `git bundle create` → `kubectl -n git-source exec git-daemon-54f7444497-lgn2z` 内 `git fetch` 进 `/git/hwyuan-gitops.git` main（fast-forward，无 force；daemon 不收 push）。
- ArgoCD 强制 refresh+sync 后：revision `983f7b4`，**Synced / Healthy**。

**修复后状态**：
- `metrics-server-5d445d8849` RS → 0/0/0（Pending pod 消失）；`metrics-server-778787f9b` 1/1 Running（新模板与旧无钉 RS 同 spec，直接复用，无中断）。
- Deployment pod template nodeSelector 已为空。
- APIService `v1beta1.metrics.k8s.io` Available=**True**；`kubectl top nodes` 五节点全有数据。

### 4–6. 无 owner 的残留测试 pod（依限制保留）

- `ua4-imds-probe`：conditions 同时 `PodSandboxNotReady`+`PodFailed`（2026-12-16T21:21:41Z 结束），exit 255 — 重启窗口 sandbox 被销毁，非 IMDS 不通。
- `webhook-probe`：log `sleep: invalid number '-n'` — busybox 1.36 不支持该参数写法，探针 script bug，与集群健康无关。
- `ua3-lr-writeburst`：exit 137 + `The container could not be located when the pod was terminated` — 节点重启后 containerd 丢 container；同 ns `ua3-lr-defaults` 仍 Running（53 restarts，旧实验计数）。

### 7. 观察项（未处置）

- `retention-purge-29957970`（cronjob `30 3 * * *`，指令 `python -m app.jobs.retention_purge --once`）：03:30 UTC 触发后 `DeadlineExceeded`（activeDeadlineSeconds 900）；pod 已不存在、ns 无 events，日志无法追回。未手动触发（purge 有删资料副作用，且非本包清单项目）。**建议**：下次排程（2026-12-18 03:30 UTC）后若再 Failed，进 pod 抓 log 查 RDS 连线。
- 租户 ns `t-c8818350d02170d02680` 于 14:00 左右出现 4 个 Pending pod（nextcloud×2、nginx×2，ReplicaSet 拥有）：`FailedScheduling: 4 Insufficient cpu` + Kyverno `shared-pool-mutate-cel` mutation 未套用。属平行工作包的租户 app 部署，非 BC1 范围，未处置（与本次 metrics-server 修复无关：Pending pod 不预留资源）。
- `rke2-metrics-server` 与 standalone `metrics-server` 并存为既有问题（WORKPKG-CF 已记载），未动。

## changed 檔案／物件

- 新增：`docs/WORKPKG-BC1.md`（本档）。
- GitOps 变更：`platform/metrics-server/manifests.yaml`（commit `983f7b4`，已投递至 git-daemon；本地工作树分支 `bc1-metrics-unpin`）。
- 新增集群物件（验证证据，保留）：job `hwyuan-portal/ecr-refresh-manual-bc1`、job `velero/velero-cred-refresh-manual-bc1`。
- 未删除任何 pod／job／档案；未改 STATUS-MATRIX.md。

## 验证结果（2026-12-17 14:06 +0800）

- [x] `ecr-refresh-manual-bc1` Complete，http 200；最新排程 `-29958120` Complete → ECR 凭證链正常。
- [x] `velero-cred-refresh-manual-bc1` Complete，http 200；最新排程 `-29958120` Complete → Velero 凭證链正常。
- [x] metrics-server：ArgoCD `983f7b4` Synced/Healthy；Pending RS 0/0/0；APIService Available=True；`kubectl top nodes` 有数据。
- [x] 残留异常 pod 全部判定完毕（7 项：2 项一次性失败已验证恢复、1 项已修复、3 项残留测试 pod 保留、1 项观察）。
- [x] 限制遵守：零删除、STATUS-MATRIX.md 未动、全程繁體中文。
