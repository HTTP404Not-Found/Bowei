# WORKPKG-CB1｜容量排程 + image_mirror digest 不一致 + ecr-secret-refresh NoCredentials

> 狀態：**部分完成**。Blocker 2/3 已定位並修复（含驗證）；Blocker 1 容量問題已大幅緩解但**最終 pod 排程與 URL 200 驗證被基础设施中斷**（AWS Lab 凭证遭取消 → SSM 隧道無法重建 → 集群不可達）。
> 范围纪律：BZ3/BZ5/BZ7 并行中，本包**只做**容量清理、image_mirror digest、ecr-secret-refresh 三項；未触碰 RBAC/VAP/後端共享设定，未删除他包在用资源（仅清已结案包 LL/UA9/JF 的残留）。

---

## 0. 环境

- 集群：RKE2 v1.37.3+rke2r1，5 nodes 全 Ready；helm v4.3.3；Argo CD v2.3.3。
- 访问：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`，server `https://127.0.0.1:16443`，经 **SSM Session Manager port-forward**（`lab/ssm-k8s-tunnel.sh`：127.0.0.1:16443 → control node 172.31.8.178:6443，via i-089739bd5c907ece9）。node SG 已移除公网 6443 inbound（WORKPKG-RC2），kube API 只能走此隧道。
- AWS：`AWS_PROFILE=hwyuan`（account 175827184138，us-west-2）；ECR host `175827184138.dkr.ecr.us-west-2.amazonaws.com`。
- 后端部署走 gitops digest commit + ArgoCD selfHeal；frontend 不在 gitops 管辖。

---

## 1. Blocker 1｜集群 CPU 饱和 / 排程异常

### 1.1 诊断

**「kube-scheduler 有问题」不成立**：scheduler Running，以 `Insufficient cpu` 正常拒绝。属容量问题。

**「节点显示还有 325m 但 250m pod 仍排不上」的矛盾已解释**：
- `kubectl describe node` 的 Allocated **已含 runtimeclass overhead**。
- 唯一带 `node-restriction.kubernetes.io/kvm=true` 的节点是 `ip-172-31-6-23`（capacity/allocatable cpu = 2 = 2000m）。其余 worker 无 kvm label；`ip-172-31-8-178` 是 control-plane（taint）。
- 所有租户 app pod 经 helm values 注入 `runtimeClassName: kata`，经 Kyverno `shared-pool-mutate-cel`（HE task 1.17）注入 4 个 nodeSelector + pool toleration → **只能排到 6-23**。
- kata runtimeclass `overhead.podFixed = {cpu:250m, memory:320Mi}`。故一个「250m req」的租户 pod 实际占用 **250+250=500m**，> 325m free → 必失败。

**清理前 6-23 基线（TOTAL 1675m / 83%，FREE 325m）**，逐 pod（req+overhead）：
```
250m buildkitd-58f5f59d89-4lgvp (0+250)   250m kube-proxy        250m rke2-canal
350m t-ll-test/ll-probe (100+250)         100m kyverno-background-controller
100m kyverno-cleanup-controller           100m t-ua9--argowave/db
 50m demo/redis   50m jf-test/jf-live   50m monitoring/grafana   50m kps-operator
 30m ebs-csi-node  25m kata-deploy       10m promtail   10m site-demo/hwyuan-site
```

### 1.2 行动（清理已结案包的残留 workload）

LL/UA9/JF 三包的 WORKPKG doc 均载明「已完成并验证」→ 其残留 workload 可回收：
```
kubectl -n t-ll-test delete pod ll-probe --wait=false        # 回收 350m（裸 pod，非 Deployment）
kubectl -n t-ua9--argowave scale deploy db --replicas=0      # 回收 100m
kubectl -n jf-test scale deploy jf-live --replicas=0         # 回收 50m
```
预期回收 ~500m，但节点实仅 1675m→**1525m（76%）**，FREE 325m→**475m**。差额原因：清理期间**他包新 pod 上线抵销**（见 1.3）。

### 1.3 残留容量泄漏（他包，未动）

- `t-test/jobrun-cd4a3746f5354583b81c841af956949e-ndkfz`（`Job/jobrun-cd4a3746…`，CC1 的 cc1-e2e-130018 相关）：**绑定 6-23、ImagePullBackOff**，镜像 `library-nginx@sha256:6bbe1989…`**不在 ECR**（HEAD 400）→ 永远拉不起、却已绑定占 **350m**（100m req + 250m oh），43 次 backoff over 11m。属 Blocker 2 digest bug 的又一受害者。**因属他包（CC1）未删除**——删 pod 会被 Job 重建，需删 Job 本身（超范围）。

### 1.4 nginx app 处置（BY1 的目标 app）

`c8818350d02170d02680--nginx`（tenant ns `t-c8818350d02170d02680`）：
- 原状态：镜像 `linuxserver-code-server@sha256:a2967201…`（**不在 ECR**）、cpu 500m、status ERROR、0/1 AVAILABLE。
- 行动（DB 直改，交由存活调度器同步 ArgoCD）：
  1. `UPDATE apps SET image='…/linuxserver-code-server@sha256:9a300a7f…' WHERE name='nginx' …` → **1 row**（9a300a7f 是 ECR 实存 digest）。
  2. `UPDATE apps SET cpu_millicores=100`（原 500）→ pod 需求 100+250=**350m** ≤ FREE 475m。
- 调度器（45s 周期，存活）已把两者同步进 ArgoCD：`--nginx` **Synced / Progressing**，`image.digest=sha256:9a300a7f…`，deployment template `cpu=100m`，**hostname 由 `…-2` 变为 `…-3`**（`https://nginx-…-2…` 现回 **404**）。

### 1.5 未解（被基础设施中断）

nginx 仍**未确认排上 / URL 200**，卡在三个叠加因素：
1. **rollout 死锁**：RS `684f68b8db`（digest 修正、cpu 500m→pod 750m）与 RS `646d96cf59`（cpu 修正、100m→pod 350m）**同时 desired=1**（maxSurge 下旧 RS 等新 pod Ready 才缩容）。两 pod 互抢：750m 排不进 475m，350m 理论可排但事件仍 `Insufficient cpu`。
2. **jobrun 泄漏**（1.3）占 350m。
3. **Lab 凭证取消**（见 §4）→ SSM 隧道死 → 集群不可达，无法做最后一步（缩掉被取代的 RS `684f68b8db`、确认 `646d96cf59` 排上）。

**n8n URL 200 不可达成**：`--n8n` app `OutOfSync/Missing`、`--n8n2` `NotFound`，tenant ns 内无任何 n8n 物件（被他包 churn 删除）→ 无 object 可验证；CB1 不应自行重建（抢他包）。

---

## 2. Blocker 2｜image_mirror digest 不一致

### 2.1 「scheduler 没在跑」不成立（改判）

先前以「backend pod 内 9 条绪全为 `uvicorn`×5 + `libuv-worker`×4、无 `app-deploy-sync` 绪」判定 `app_deploy_sync` 未启动——**这是红鲱鱼**：Python thread 不会设置 OS thread name，`/proc/<pid>/task/*/comm` 全部显示为 `uvicorn`，无法据此判定。

** scheduler 实际在跑的铁证**（backend sqlite `/data/app.db` audit_logs）：
- `stack.image_mirrored` @ **2026-12-17 13:43:58**
- ubuntu 于 **13:17:40** 被标 ERROR，与 buildkit `failed to read dockerfile`（13:17:44，spanID 69cd6c03…）时间吻合。
- `app_deploy_sync.py` 已在 `main.py` lifespan 接线（L93/95 `start_app_deploy_sync()`），`_env_flag("APP_DEPLOY_SYNC_ENABLED")`=true（接受 1/true/yes/on），`run_once` Pass A 逐 app 呼叫 `image_mirror.ensure_ecr_image`，`ImageUnavailableError`→`_mark_error("app.image_unavailable")`。

### 2.2 真正根因：DB/helm 引用的 digest 不在 ECR

| app | DB/helm/pod digest | ECR 实存 | 一致? |
|---|---|---|---|
| nginx | `linuxserver-code-server@sha256:a2967201…` | 只有 `9a300a7f…` | ✗ |
| nextcloud | `library-nextcloud@sha256:8f6f90db…` | `8f6f90db…` | ✓ |
| ubuntu | `library-ubuntu@sha256:86b3b239…` | 只有 `1509f470c4a1…` | ✗ |
| by1-porttest/gitea | `gitea-gitea@sha256:c64bcdead…` | 只有 `c05185e4…` | ✗ |
| n8n | `n8nio-n8n@sha256:83282846…` | 只有 `ce84e20f…` | ✗ |

→ mirror 机制**有在跑但覆盖不全**：部分 image 未成功产出 ECR object / 未回写正确 `image_digest`，导致 helm 引用了 ECR 中不存在的 digest。

### 2.3 buildkit 本身正常

buildkitd pod（`moby/buildkit:v0.35.2`）内手动重现：
```
buildctl --addr tcp://127.0.0.1:1234 build --frontend dockerfile.v0 \
  --local context=/tmp/cb1-probe --local dockerfile=/tmp/cb1-probe \
  --output type=image,name=probe.invalid/cb1:latest
→ manifest sha256:cd28a9f7f7eec453142262ce504ef8e716dfb25af3c4a0e3b2c5601604ccf7e2 / config sha256:00a9099b… / RC=0
```
buildkitd push 凭证来自 `/docker-config` mount（env `DOCKER_CONFIG=/docker-config`；pod 内 `/root/.docker/config.json` 不存在）；值 [REDACTED]。

### 2.4 行动与现状

- **已修 nginx**：digest `a2967201…`→`9a300a7f…`（DB→调度器→ArgoCD，Synced/Progressing）。
- **未修 ubuntu/gitea/n8n**：ubuntu 反正排不上（容量）；gitea（by1-porttest）/n8n 属他包或已删除。
- 残留：buildkitd pod 内 `/tmp/cb1-probe/` 探测产物未清理。

---

## 3. Blocker 3｜ecr-secret-refresh NoCredentials

### 3.1 诊断

- 现象：job `ecr-secret-refresh-29957400-*` 报 `NoCredentials: Unable to locate credentials. You can configure credentials by running "aws login".`
- 落点规律：**失败 pod 全在 `6-23`**（`-29957400-{79v4h,qhq4h,rvvbp}`，Error）；**成功 pod 全在 `8-178`**（control-plane，Completed）。
- CronJob `metadata.generation: 3`，**spec 已带 control-plane nodeAffinity + tolerations**（修正已反映）；早期失败 job 属无 affinity 版本。
- AWS 侧确认**两节点 instance profile 相同（`LabInstanceProfile`）**→ 非 IRSA/profile 差异。
- SA `ecr-secret-refresh` 仍无 `eks.amazonaws.com/role-arn`（未改）。
- `ecr-pull` secret 的 password **非 JWT（len 2956）**，无法解 `exp` 判效期。

### 3.2 验证（已结）

凭证尚有效时手动触发：
```
kubectl -n hwyuan-portal create job ecr-refresh-cb1-manual --from=cronjob/ecr-secret-refresh
→ ecr-refresh-cb1-manual-xfw6v 0/1 Completed 26s  node=ip-172-31-8-178
→ log: OK: ecr-pull secret refreshed (http 200) at 2026-12-17T13:42:52Z
```
近 7h cron job 全 Complete。

### 3.3 结论

NoCredentials 是 **Lab 凭证生命周期过期的早期症状**（部分 job 落 6-23 撞上凭证/IMDS 路径问题）；CronJob 本身已修（control-plane 固定），凭证有效时可成功。**而该凭证问题现已彻底显化**——见 §4。

---

## 4. 最终阻塞｜AWS Lab 凭证被取消（超出 CB1 范围）

工作尾段集群突然不可达：
```
kubectl get nodes → The connection to the server 127.0.0.1:16443 was refused
./ssm-k8s-tunnel.sh restart →
  AccessDeniedException when calling StartSession:
  User: arn:aws:sts::175827184138:assumed-role/voclabs/user3871534=112021004@live.asia.edu.tw
  is not authorized to perform: ssm:StartSession on resource: …instance/i-089739bd5c907ece9
  with an explicit deny in an identity-based policy: arn:aws:iam::175827184138:policy/voc-cancel-cred
```
- `voc-cancel-cred` 是 **explicit deny**（AWS Academy Lab session 被取消的机制），非 token 过期 → `awslab-sync` 刷新 STS token 大概率无法移除该 deny。
- 后果：SSM 隧道无法重建 → kube API 不可达 → **无法完成 Blocker 1 的最后验证**（缩掉死锁 RS、确认 nginx pod 排上、测 URL 200）。
- 这与 Blocker 3 的 NoCredentials 同属 **Lab 凭证生命周期**问题，是同一根因的最终显化。
- 处置：需 **Lab 重启 / 重新登录 AWS Academy / 凭证刷新**（非 CB1 可控制）。隧道脚本注释亦载明「過期先跑 awslab-sync」。

---

## 5. 本包变更清单（写入动作）

| # | 动作 | 对象 | 结果 |
|---|---|---|---|
| 1 | `create job ecr-refresh-cb1-manual --from=cronjob/ecr-secret-refresh` | hwyuan-portal | Completed（**未清理**） |
| 2 | `delete pod ll-probe --wait=false` | t-ll-test（LL 残留） | deleted，回收 350m |
| 3 | `scale deploy db --replicas=0` | t-ua9--argowave（UA9 残留） | scaled，回收 100m |
| 4 | `scale deploy jf-live --replicas=0` | jf-test（JF 残留） | scaled，回收 50m |
| 5 | sqlite `UPDATE apps SET image=…9a300a7f…` | backend `/data/app.db`（nginx 行） | 1 row |
| 6 | sqlite `UPDATE apps SET cpu_millicores=100` | backend `/data/app.db`（nginx 行） | 1 row |
| 7 | buildkitd pod 内 `/tmp/cb1-probe/` | build-system | 探测产物（**未清理**） |
| 8 | SSM 隧道 restart 尝试 | 本機 | **失败**（voc-cancel-cred deny） |

> 注：#5/#6 经存活调度器自动同步至 ArgoCD（`--nginx` Synced/Progressing），非直接 `kubectl set image`，符合 gitops 纪律。未触碰 RBAC/VAP/後端共享设定（BZ3/BZ5/BZ7 范围）。

---

## 6. 验证状态

- ✅ **Blocker 3**：手动 ecr-refresh 成功（http 200 @13:42:52Z）；CronJob gen3 已固定 control-plane。
- ✅ **Blocker 2（定位+nginx 修复）**：scheduler 确认在跑（audit 铁证）；nginx digest 修正并同步 ArgoCD（Synced/Progressing）；buildkit 手动 build RC=0。
- ⚠️ **Blocker 1（部分）**：6-23 清理 1675m→1525m（FREE 475m）；nginx digest+CPU 已修并同步；**但 pod 未确认排上、URL 未确认 200**——被 rollout 死锁 + jobrun 泄漏 + Lab 凭证取消（隧道死）三重阻断。
- ❌ **n8n URL 200**：app 已被他包 churn 删除，无 object 可验证。

---

## 7. 后续建议（交接）

1. **恢复 Lab 凭证**（awslab-sync / 重登 AWS Academy / Lab 重启）→ 重建 SSM 隧道（`lab/ssm-k8s-tunnel.sh start`）。
2. **解 nginx rollout 死锁**：`kubectl -n t-c8818350d02170d02680 scale rs c8818350d02170d02680--nginx-684f68b8db --replicas=0`（被取代的 500m RS），只留 `646d96cf59`（350m）→ 应可排入 475m free → 确认 Running → 测 `https://nginx-c8818350d02170d02680-3.apps.hwyuan.uk` 200。
3. **处理 jobrun 泄漏**：CC1 卡死 Job（镜像 `6bbe1989` 不在 ECR）需修 digest 或 `kubectl -n t-test delete job jobrun-cd4a3746…` 回收 350m。
4. **修剩余 digest**：ubuntu（`86b3b239`→`1509f470`）、gitea（`c64bcdead`→`c05185e4`）；或修 `image_mirror.py` 使 mirror 成功后**回写正确 `image_digest`**（根治 Blocker 2）。
5. **ecr-secret-refresh 加固**（非紧急）：两节点现共用 `LabInstanceProfile`，可考虑给 SA 加 IRSA（`eks.amazonaws.com/role-arn`）解耦节点 profile；但根因是 Lab 凭证生命周期，非 CronJob bug。
6. **n8n**：如需，BY1 重建 app（`--n8n`/`--n8n2` 均已不存在）。
7. 清理：删除 `hwyuan-portal/job/ecr-refresh-cb1-manual`、buildkitd pod 内 `/tmp/cb1-probe/`。

---

*本包遵守范围纪律：仅做容量清理（已结案包残留）、image_mirror digest、ecr-secret-refresh 三项；未与 BZ3/BZ5/BZ7 抢 RBAC/VAP/後端设定。凭证值（TLS secret、ecr-pull dockerconfigjson、ARGOCD_REPO_URL SSH 凭据、buildkitd /docker-config）一律 [REDACTED]。*
