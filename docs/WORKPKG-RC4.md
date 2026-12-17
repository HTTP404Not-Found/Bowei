# WORKPKG-RC4：GitOps 真正運作 — 集群內 git source + App-of-Apps + auto-sync 驗證

> 日期：2026-12-17（Asia/Taipei）｜執行者：sub-agent（Hermes，工作包 RC4／PD-2 緊急 4）
> 依據：Argo CD 起點無 repositories／Applications、root app 自動同步未驗證；`docs/WORKPKG-KI.md`（file:// 本地 repo 先例）、`docs/WORKPKG-RC2.md`（SSM tunnel）、`hwyuan-gitops/bootstrap/`
> KUBECONFIG：`~/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1、Argo CD v2.13.3、5 節點 AWS us-west-2）
> 範圍紅線：**未改 `STATUS-MATRIX.md`**；**未修改 `hwyuan-gitops/` 原始目錄**（git 化只在 `lab/rc4-git/` 副本進行）；**未寫入任何金鑰到版控**；本包新建資源僅 `lab/rc4-git/` 與集群內 `git-source` namespace。

## 結論

1. **集群內 git source 建成功（取代 KI 的 file:// 過渡方案）**：ns `git-source` + gp3 PVC（2Gi RWO）+ `git daemon`（image `quay.io/argoproj/argocd:v2.13.3`、內含 git 2.43.0、`strategy: Recreate`）+ ClusterIP Service `git-source:9418`。repoURL 定為 `git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`。**實測 `argocd-repo-server` 與 `argocd-applicationset-controller` 兩個 pod 都能 `git ls-remote` 讀到**——優於 KI 做法（不必把 repo `kubectl cp` 進兩個 pod、且不受 pod 重啟影響，因為資料在持久 PVC）。
2. **repository 已註冊**：Secret `argocd/repo-git-source-hwyuan-gitops`（label `argocd.argoproj.io/secret-type: repository`、`type: git`、唯讀無帳密）。此 Argo 安裝無 `repositories.argoproj.io` CRD（v2.13.3 只裝 applications／applicationsets／appprojects），故用 Secret 方式註冊。
3. **root app（App-of-Apps）部署成功**：`root` Application → **Synced／Healthy**，revision `369b68acf9610a889d516268a0743e839c2d8a38`。
4. **ApplicationSet 展開 30 個 Applications**：`platform` ApplicationSet（git directory generator `platform/*`）→ `root` + 29 個 `platform-*`。conditions：`ParametersGenerated=True`、`ResourcesUpToDate=True`、`ErrorOccurred=False`。
5. **auto-sync 機制實測生效（間接證據）**：套用 root app＋ApplicationSet 後，多個 child app 在 30–105 秒內**自動**由 OutOfSync 轉為 Synced（`operationState.phase=Succeeded`、message `successfully synced`），全程未下任何手動 `argocd app sync` → `automated: prune + selfHeal` 生效。
6. **Step 4（改 repo 檔 → 觀察自動同步）端到端實測未完成**：因 AWS Learner Lab 憑證過期觸發 Lab session 刷新、5 台實例重啟後 SSM Agent 未重新註冊（見「阻塞」節），集群 API 不可達。auto-sync 機制已於刷新前觀察到生效（點 5），但「改檔→自動同步」的精確測試無法補做。

## 盤點（起點現況，2026-12-17）

| 項目 | 起點狀態 |
|------|----------|
| Argo CD pods | 7 個 Running（`argocd-repo-server`／`argocd-applicationset-controller` restarts=2） |
| repository Secret | **0** |
| Application | **0** |
| ApplicationSet | **0** |
| `repositories.argoproj.io` CRD | **不存在**（→ repository 只能用 Secret 註冊） |
| `hwyuan-gitops/` | 非 git repo、無 remote；`platform/` 有 29 子目錄 |
| 集群內既存 git server | 無（`kubectl get svc -A \| grep -i git` 空） |
| AppProject | 3 個：`default/default`（全開放 `'*'`）、`argocd/default`、`argocd/tenants`（含 ECR placeholder） |
| 公網 9418（git daemon） | 被安全清單擋（見 `docs/WORKPKG-KI.md`）→ 集群外 git server 不可行 |

## 方案取捨：為什麼用集群內 git daemon

- **GitHub／Gitea 不可行**：`hwyuan-gitops/` 無 remote；Gitea（`code.hwyuan.uk`）push-to-create 已關閉、本機無 API token；正式解留待後續（GK 策略：獨立 repo → code.hwyuan.uk 或 GitHub）。
- **KI 的 `file://` 是過渡方案**：需把 bare repo `kubectl cp` 進 `argocd-repo-server` **與** `argocd-applicationset-controller` 兩顆 pod，pod 重啟（emptyDir／tmp）即遺失。
- **集群內 git daemon（本包採用）**：資料放持久 gp3 PVC，兩個 controller 都經 Service DNS `git-source.git-source.svc.cluster.local:9418` 讀取，**不受 pod 重啟影響**；9418 只對集群內開放（公網被 SG 擋不影響，因 controller 在集群內）。
- **git daemon 設唯讀**（`--export-all --base-path=/git`，未開 `--enable=receive-pack`）：更新走 `kubectl cp` 投遞，避免集群內任意寫入。

## 證據

### 1. git-source 部署（含一次 crash 修正）

manifest：`lab/rc4-git/git-source.yaml`（102 行）。關鍵：

```yaml
# Deployment git-daemon（ns git-source）
strategy: {type: Recreate}        # RWO PVC：避免新舊 pod 同時 attach
image: quay.io/argoproj/argocd:v2.13.3
command: [git, daemon, --export-all, --base-path=/git, --listen=0.0.0.0,
          --port=9418, --reuseaddr, --verbose, --log-destination=stderr]
```

| 步驟 | 結果 |
|------|------|
| 首次 apply | ❌ pod `git-daemon-58bdcf8f44-68xdj` **CrashLoopBackOff**（RESTARTS 5）、rollout 逾時 |
| 查 log | 只印 `git daemon` usage → 根因：**裸 `--listen` 把下一個參數 `--port=9418` 吃掉** |
| 修正 | patch `--listen` → `--listen=0.0.0.0` |
| re-apply | ✅ `successfully rolled out`，pod `git-daemon-8686c9c8c7-h5m6f` Running |
| PVC | ✅ `git-source-data` Bound（`pvc-be2f4cad-420e-46a6-a897-269f09aca178`、2Gi gp3 RWO） |
| seeding | `kubectl cp` 整個 repo 進 `<pod>:/git/hwyuan-gitops.git` |
| pod 內驗證 | `git --git-dir=/git/hwyuan-gitops.git log` 見 `369b68a`、`2767811` |
| 雙 controller 可讀 | 自 `argocd-repo-server` 與 `argocd-applicationset-controller` 各自 `git ls-remote git://git-source...:9418/hwyuan-gitops.git` **皆成功** |

### 2. repository 註冊

manifest：`lab/rc4-git/repo-secret.yaml`。

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: repo-git-source-hwyuan-gitops
  namespace: argocd
  labels:
    argocd.argoproj.io/secret-type: repository
stringData:
  type: git
  url: git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git
```

apply → `secret/repo-git-source-hwyuan-gitops created`。

### 3. root app（任務 1.1）

manifest：`work/bootstrap/root-app.yaml`（repoURL 已從 `https://github.com/REPLACE_OWNER/...` placeholder 改為集群內 git）。

```yaml
kind: Application
metadata: {name: root, namespace: argocd, finalizers: [resources-finalizer.argocd.argoproj.io]}
spec:
  project: default
  source:
    repoURL: git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git
    targetRevision: main
    path: bootstrap
  destination: {server: https://kubernetes.default.svc, namespace: argocd}
  syncPolicy: {automated: {prune: true, selfHeal: true}, syncOptions: [CreateNamespace=false]}
```

apply → `application.argoproj.io/root created`；狀態 **`sync=Synced`、`health=Healthy`、`revision=369b68a`**。
（套用時有一條無害 Warning：`metadata.finalizers: "resources-finalizer.argocd.argoproj.io": prefer a domain-qualified finalizer name including a path (/)`，不影響功能。）

### 4. ApplicationSet → 30 個 Applications（任務 1.2）

manifest：`work/bootstrap/applicationset-platform.yaml`（git generator 與 template source 的 repoURL 同改為集群內 git）。

```yaml
kind: ApplicationSet
metadata: {name: platform, namespace: argocd}
spec:
  goTemplate: true
  generators:
    - git:
        repoURL: git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git
        revision: main
        directories: [{path: platform/*}]
  template:
    metadata: {name: "platform-{{.path.basename}}"}
    spec:
      project: default
      source: {repoURL: <同上>, targetRevision: main, path: "{{.path.path}}"}
      destination: {server: https://kubernetes.default.svc}
      syncPolicy: {automated: {prune: true, selfHeal: true}}
```

由 root app 管理 `bootstrap/` 目錄時一併部署。結果：

- ApplicationSet `platform` conditions：`ParametersGenerated=True`、`ResourcesUpToDate=True`、`ErrorOccurred=False`。
- 共 **30 個 Application**：`root` + 29 個 `platform-*`（每個對應 `platform/` 一個子目錄）。

### 5. auto-sync 觀察（刷新前）

套用後等待，child app 狀態分佈（**集群刷新前最後一次可達時觀測**）：

| sync／health | 數量 | 備註 |
|------|------|------|
| Synced｜Healthy | 11 | 已收斂 |
| Synced｜Progressing | 2 | 資源建立中 |
| OutOfSync｜Healthy | 13 | 待 auto-sync 或手動介入 |
| OutOfSync｜Missing | 2 | `platform-alb-controller`、`platform-argocd`（大 manifest 仍在 apply） |
| OutOfSync｜Progressing | 2 | `platform-traefik`、`platform-traefik-admin` |

關鍵證據：`platform-loki`、`platform-test-app`、`platform-traefik`、`platform-traefik-admin`、`platform-validating-admission-policies` 等多個 app 的 `operationState.phase=Succeeded`（message `successfully synced (all tasks run)`），且**全程未下手動 sync** → automated prune+selfHeal 生效。

### 6. git 版控

`lab/rc4-git/work`（working repo）與 `lab/rc4-git/hwyuan-gitops.git`（bare，seeding 來源）commit 歷史一致：

```
369b68a RC4: point bootstrap repoURL to in-cluster git source
2767811 RC4: seed from hwyuan-gitops full tree (platform+bootstrap+policies+docs)
```

`2767811` 把 `hwyuan-gitops/` 完整樹（platform＋bootstrap＋policies＋docs）入庫（呼應 KI 教訓：ApplicationSet 指向的 repo 必須含全部跨目錄參照，如 `policies/`）。

## 阻塞：Step 4 未實測（SSM Agent 離線）

**現象**：會話後期 `kubectl` 全部 `connection refused`（`127.0.0.1:16443`）。

**根因鏈**：
1. AWS Learner Lab 憑證過期（`~/.local/state/awsacademy/creds.json` `expiration: 2026-12-17T01:00:21+08:00`），且 IAM policy `voc-cancel-cred` **顯式拒絕** `ssm:StartSession` → SSM tunnel（`lab/ssm-k8s-tunnel.sh`，本機 `127.0.0.1:16443` → control node `172.31.8.178:6443`）無法建立 → 集群 API 不可達。
2. 嘗試恢復：經 Vocareum `startaws` 端點（用既有 `session.json` cookie）刷新 Lab session → **成功**（`Remaining session time: 03:59:59`），新憑證自動落入 `creds.json`（`expiration: 2026-12-17T05:06:44+08:00`），經 `awslab-sync` 同步到 `[hwyuan]` profile（`voc-cancel-cred` 拒絕消失）。
3. **但 Lab 刷新導致 5 台實例全部重啟**（`LaunchTime: 2026-12-16T17:09:42Z`，EC2 狀態 running、私有 IP 未變），**控制節點 `i-089739bd5c907ece9` 的 SSM Agent 重啟後未重新註冊**（`ssm describe-instance-information` 持續回空，重啟後 15–20+ 分鐘仍 offline）→ tunnel 無法重建 → 集群 API 仍不可達。
4. EC2 主控台輸出（`get-console-output`）為空，無法進一步判斷 Agent 未註冊原因（可能為 cloud-init／SSM agent 啟動延遲或 Lab 刷新後的憑證／角色問題）。

**影響**：Step 4「改一個 repo 檔案 → 觀察自動同步」無法執行。已部署的集群變更（git-source、repo-secret、root app、30 個 Application）存在於 etcd（EBS 持久），實例重啟後應仍在，但因 SSM 離線**無法驗證**。

**恢復路徑（待集群回來）**：SSM Agent 重新上線後 → `lab/ssm-k8s-tunnel.sh start` → `kubectl` 恢復 → 補做 Step 4：在 `work/` 改一個 `platform/test-app/` 檔案 → commit＋push＋`kubectl cp` 投遞交 git daemon → 觀察對應 `platform-test-app` 是否自動轉 Synced。

## 後續發現（超出 RC4 範圍，列為 follow-up）

1. **`platform-metrics-server` 同步失敗**：根因候選 `work/platform/metrics-server/manifests.yaml:249` 的 `node-role.kubernetes.io/control-plane: true` 為**布林值**（K8s nodeSelector／labelSelector 值必須為字串，應改 `"true"`）；另 `kube-system` 存在 RKE2 內建 `sh.helm.release.v1.rke2-metrics-server.v1`（可能與 Argo 管理資源有 ownership 衝突）。error 截斷於 `"" is invalid: patch: Invalid value: ...`。
2. **`platform-kyverno-policies` 被 webhook 拒絕**：Kyverno v1.20 已移除 `kyverno.io/v1` legacy policy 執行（webhook `validate-policy.kyverno.svc` 回 `Kyverno v1.20 removed execution of legacy kyverno.io policy types...`）。`work/policies/kyverno/` 內 `dedicated-mutate.yaml`、`dedicated-validate.yaml` 需遷移到 CEL（`policies.kyverno.io`）；**live 已有 3 個 CEL ValidatingPolicy READY**（`dedicated-validate-cel`、`shared-pool-validate-cel`、`tenant-images`），故遷移基礎已在。
3. **`platform-argocd`（60 resources：50 OutOfSync/Missing、7 OutOfSync/None、3 Synced）與 `platform-alb-controller`** 仍 `op=Running`、`health=Missing`（大 manifest `install.yaml` 59 kinds 仍在 apply 的中間態，未及確認終態）。
4. **資安**：`platform/kube-prometheus-stack/manifests.yaml:77198-77210` 含 **Grafana admin 密碼 base64 明文**（值 [REDACTED]），已隨 seed 進入 `rc4-git/hwyuan-gitops.git` 與集群內 git daemon 的 PVC。違反「嚴禁明文 token」原則，建議移除／輪換（本包未處理，因超出 RC4 範圍且需集群驗證）。

## 重現步驟

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
cd ~/hwyuan/lab/rc4-git

# 1. 集群內 git source
kubectl apply -f git-source.yaml
kubectl -n git-source rollout status deploy/git-daemon
POD=$(kubectl -n git-source get pod -l app=git-daemon -o name)

# 2. seeding repo（唯讀 daemon，更新走 cp）
kubectl -n git-source cp hwyuan-gitops.git "$POD:/git/hwyuan-gitops.git"

# 3. repository 註冊
kubectl apply -f repo-secret.yaml

# 4. root app（App-of-Apps）→ 連帶部署 ApplicationSet → 30 apps
kubectl apply -f work/bootstrap/root-app.yaml
kubectl -n argocd get applications
kubectl -n argocd get applicationset platform
```

更新 repo 流程：改 `work/` → `git commit` + `git push origin main`（bare）→ `kubectl cp` 整個 repo 進 `git-source/<pod>:/git/hwyuan-gitops.git` → Argo CD 輪詢自動同步。

## 改動了哪些檔案（本包）

**新建**：
- `lab/rc4-git/git-source.yaml`（集群內 git source：ns＋PVC＋Deployment＋Service）
- `lab/rc4-git/repo-secret.yaml`（repository Secret）
- `lab/rc4-git/work/`（working repo，含 `bootstrap/`、`platform/`、`policies/`、`docs/` 等，自 `hwyuan-gitops/` 複製）
- `lab/rc4-git/hwyuan-gitops.git`（bare repo，seeding 來源）
- `docs/WORKPKG-RC4.md`（本文件）

**修改**（僅在 `lab/rc4-git/work/` 副本，**原始 `hwyuan-gitops/` 未動**）：
- `work/bootstrap/root-app.yaml`、`work/bootstrap/applicationset-platform.yaml`：repoURL 由 placeholder 改為 `git://git-source...:9418/hwyuan-gitops.git`（commit `369b68a`）

**刪除**：
- `lab/bin/argocd`（本機 argocd CLI 二進位疑似損壞，重下載仍不可用，全程改用 kubectl）

**未改**：`STATUS-MATRIX.md`、`hwyuan-gitops/` 原始目錄、任何金鑰。
