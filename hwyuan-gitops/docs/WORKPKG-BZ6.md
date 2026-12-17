# WORKPKG-BZ6｜P2：GitOps 單一來源＋backend env 對齊＋Argo repo 指向 GitHub

日期：2026-12-17。執行：Hermes sub-agent（包 BZ6）。
環境：KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml；AWS_PROFILE=hwyuan；gh CLI（HTTP404Not-Found）。

## 0. 背景（委托時三个問題）

1. 三份 gitops 樹互相分歧：`hwyuan-gitops/`（226 檔，**非 git repo**）、`lab/rc4-git/work/`（git repo，remote 指向本機 `../hwyuan-gitops.git`）、`lab/ki-git-local/ki-work/`（git repo，最老子集）。
2. WORKPKG-BO1 宣稱加入的 env「找不到」。
3. Argo CD 讀集群內 `git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`，不是 GitHub。

## 1. 調查結論（真值判定）

- **真正最新的來源是集群內 git-daemon 裸 repo**（`/git/hwyuan-gitops.git`，PVC `git-source-data`）：
  HEAD `3b655af`（BR1），含 BO1/BP1/BG1/BD1/BC1/X1/W7b/W7c/X4/AA1/AA6… 完整 commit history，
  且 image digest 與 live Deployment 完全一致（36/37 個 Application 指向它，全部 Synced/Healthy）。
- 本機三棵樹都落後或分歧：
  - `lab/rc4-git/work` 與 HEAD 僅差 2 檔（`platform/portal/backend.yaml`、`platform/traefik-security/console-portal-chain.yaml`，均为 HEAD 較新）。
  - `hwyuan-gitops/` 差 22 檔；**独有**未進 Git 的資產：`platform/buildkit/`（live buildkitd 的實際來源）、`tests/isolation/`、`.github/workflows/isolation-daily.yml`、WORKPKG-W1 的 `automountServiceAccountToken: true` 修正（live pod 已為 true，repo 从未 commit）。
  - `ki-work` 差 63 檔，為最老子集。
- **BO1 env「找不到」根因**：BO1 的 env（`5cb83ed`）只存在於 git-source HEAD；委托方看的是本機樹
  （`hwyuan-gitops/` 僅 18 env；`lab/rc4-git/work` 有 BUILD_*/ARGOCD_* 但缺 BO1 後加的
  `ARGOCD_CHART_PATH`/`ARGOCD_AUTO_SYNC`/`APP_DEPLOY_SYNC_ENABLED`/`APP_IMAGE_MIRROR_ENABLED`/`AWS_REGION`）。
  Live Deployment 實有 31 env。

## 2. 動作

### 2.1 單一來源建立（GitHub）

- 新建 private repo：`github.com/HTTP404Not-Found/hwyuan-gitops`。
- 基底＝git-source HEAD（经 `git bundle`＋`kubectl cp` 取回，含完整 history），**不是**任何本機樹
  （避免把落後的 backend.yaml 推上去造成集群回退）。
- 合并回本機树独有資產（commit `59092cf`）：
  - `platform/buildkit/buildkitd.yaml`（與 live 逐欄核對：kata、`moby/buildkit:v0.35.2`、nodeSelector
    `kubernetes.io/hostname: ip-172-31-6-23`、`ecr-push-auth` secret、buildkit-state volume → 無 drift，
    收編後 Argo 新增 `platform-buildkit` app，Synced/Healthy）。
  - `tests/isolation/`、`.github/workflows/isolation-daily.yml`。
  - WORKPKG-W1 修正：`platform/traefik-admin/traefik-admin-hostnetwork.yaml` 显式
    `automountServiceAccountToken: true`（與 live 對齊；live 该欄位无 managedFields manager 声明，
    疑为 admission webhook 注入，显式化后消除潜在 drift）。
- 期间另一 agent（hermes-bz2）向 git-source 推送 `85750e03`（BZ2 backend image），已 cherry-pick 為 `8ea944a`，無冲突。

### 2.2 backend env 對齊 live

- 导出 live Deployment（31 env）与 repo `platform/portal/backend.yaml` 逐名逐值比對：
  **missing=0、extra=0、value diff=0、image digest 一致**（`sha256:f56729…`，BZ2 後 live 已同步）。
- BO1 全部 key 在 repo 与 live 同时存在：`ARGOCD_BACKEND`、`ARGOCD_CHART_PATH`、`ARGOCD_AUTO_SYNC`、
  `APP_DEPLOY_SYNC_ENABLED`、`BUILD_RUNNER_BACKEND`、`APP_IMAGE_MIRROR_ENABLED`、`AWS_REGION` 等。
- 无需補 env——git-source HEAD 本就與 live 對齊；对齐工作实质是「把正确基底带进单一来源」。

### 2.3 Argo repo → GitHub（唯讀 deploy key）

- Deploy key：ed25519，**read-only**，公钥已加至 GitHub repo（title `argocd-readonly`）；
  私钥存入 `argocd` ns Secret `repo-hwyuan-gitops-github`
  （`type=git`、`url=ssh://git@github.com/HTTP404Not-Found/hwyuan-gitops.git`、`sshPrivateKey=***`）。
  **密鑰内容不入 Git**（沿用既有惯例：htpasswd/docker-config 等均不进 repo）。
- 坑：Secret 必須带 label `argocd.argoproj.io/secret-type=repository`，否则 Argo 匹配不到凭据、
  fallback 到 SSH agent 报 `SSH_AUTH_SOCK not specified`（已踩并修复）。
- repoURL 切换（commit `bdcd0fc`）：
  - `bootstrap/root-app.yaml`（root app 自身 spec）
  - `bootstrap/applicationset-platform.yaml`（git generator ＋ template source，两处）
  - `platform/portal/backend.yaml` 的 `ARGOCD_REPO_URL` env（portal 建 tenant Application 的 repoURL 来源）
- 切换顺序：先推 GitHub（含新 bootstrap）→ 再 patch live root app → root self-heal 后稳定在 GitHub
  （root app 管自己，若 git 端未先更新会被 selfHeal 弹回——已验证此行为）。
- 结果：**37/38 个 Application 指向 GitHub**（含 root、34 个 platform/*、3 个 tenant c8818350--*、
  2 个 test--*），全部 Synced @ `bdcd0fc`。唯 `ua9-wave` 仍指 `git://git-source/ua9-wave.git`
  （不同 repo，不在本次迁移范围；故 git-source Secret `repo-git-source-hwyuan-gitops` **保留不删**）。

### 2.4 旧树封存（不删档）

- `lab/rc4-git/work/README.md`、`lab/ki-git-local/ki-work/README.md` 顶部加
  「≡ ARCHIVE（BZ6 標記）真值在 hwyuan-gitops/」横幅。
- 集群内 git-daemon（`git-source` ns）冻结为 archive：git daemon 为 read-only export，无新 commit 进入；
  Deployment/PVC 保留（仍服务 `ua9-wave.git`）。

## 3. 验证（全部通过）

| 项目 | 结果 |
|---|---|
| root app | repoURL=ssh://github，Synced/Healthy @ bdcd0fc |
| ApplicationSet platform | generator＋template repoURL=ssh://github |
| 37 apps repoURL | 全部 ssh://github（仅 ua9-wave 留 git-source） |
| Sync 状态 | 35 Synced/Healthy；`platform-buildkit` 新收编 Synced/Healthy；3 个 tenant app＋2 个 test app Synced 但 Health=Progressing（**既有节点容量问题**：tenant n8n pods `OutOfcpu`/Pending，与 BZ6 无关，切换前即存在） |
| backend env | repo 31 = live 31，零差异；image digest 一致 |
| GitHub SSH 访问 | deploy key 唯讀生效（repo-server 无 SSH agent 依赖） |
| 本機树 | `hwyuan-gitops/` = git repo（origin=GitHub），267 檔；两棵旧树已加 archive 横幅 |

## 4. 回滚方式

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
GS='git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git'
kubectl -n argocd patch app root --type=json -p '[{"op":"replace","path":"/spec/source/repoURL","value":"'$GS'"}]'
kubectl -n argocd patch appset platform --type=json \
  -p '[{"op":"replace","path":"/spec/generators/0/git/repoURL","value":"'$GS'"},
       {"op":"replace","path":"/spec/template/spec/source/repoURL","value":"'$GS'"}]'
# portal env 回滚：backend.yaml ARGOCD_REPO_URL 改回 git:// 后 sync platform-portal
```
（git-source HEAD 冻结于 `85750e03`，回滚后集群状态＝BZ6 前。）

## 5. 遗留／注意事项

1. **并行 agent 冲突**：hermes-bz2 等若继续向 git-source commit，切换后**不会**被集群套用
   （Argo 已读 GitHub）。后续所有变更一律 commit/push 到 GitHub `HTTP404Not-Found/hwyuan-gitops`。
2. `ua9-wave` app 仍依赖 git-source；若未来迁移或废弃 ua9-wave，才可删除
   git-daemon Deployment/PVC 与 `repo-git-source-hwyuan-gitops` Secret。
3. 3 个 tenant app（`c8818350d02170d02680--{n8n,nextcloud,nginx}`）Health=Progressing 为节点 CPU
   容量不足（`OutOfcpu`），属既有问题；建议后续处理（扩容或降 requests）。
4. `test--by1-porttest`、`test--rz-pvc-check` 为测试残留 app（切换前 Sync=Unknown，现随 GitHub 源
   转 Synced/Progressing），可择期删除。
5. Deploy 私钥仅存于 `argocd/repo-hwyuan-gitops-github` Secret 与执行端 scratch
   （`~/.hermes/profiles/mian/cache/scratch/bz6_deploy_key`，24h 会被清理）；GitHub 端为唯讀，
   push 权限仍走 gh CLI（HTTPS token）。
6. `hwyuan-gitops.git.old-rx`（git-source pod 内）为历史备份，未动。
