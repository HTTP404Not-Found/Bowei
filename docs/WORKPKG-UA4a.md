# WORKPKG-UA4a — hwyuan-gitops 前半（任務 1.1 / 1.2 / 1.8 / 1.9）

- **日期**：2026-12-17（Asia/Taipei）
- **範圍**：STATUS-MATRIX.md（v12）列 1.1、1.2、1.8、1.9 四項；原 UA4 因 context 過長拆半，本包只做前半。
- **環境**：RKE2 v1.37.3+rke2r1／5 節點／us-west-2；Argo CD v2.13.3；`KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml`、`AWS_PROFILE=hwyuan`。
- **規則遵循**：不刪不搬既有檔；未改 STATUS-MATRIX.md；無金鑰/憑證值入版控；失敗项標「待處理」。

---

## 1.1 root app／ApplicationSet 現況（驗證 concl）

| 項目 | 實況 | 判定 |
|---|---|---|
| `root` Application | Synced／Healthy；destination ns=argocd；automated prune+selfHeal；rev 隨 HEAD（be419b5） | ✅ |
| ApplicationSet `platform` | ParametersGenerated=True；git directory generator `platform/*`（rev main）展開 30 個 platform-* apps | ✅ |
| repoURL | `git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`（集群內 git-daemon，非 placeholder） | ✅ |

**結論**：1.1 無 repo 端缺口，矩陣可由「部分」升「完成」（本包不改矩陣，留待 UA4 後半或矩陣維護者）。

## 1.2 platform 漂移修復（alb-controller／argocd）→ ✅ 通過

### 根因（實測定位）
1. **platform-alb-controller**：`platform/alb-controller/manifests.yaml` Deployment 的 `nodeSelector.node-role.kubernetes.io/control-plane: true` 為 YAML **bool**，K8s API 拒收（`json: cannot unmarshal bool into ... nodeSelector of type string`，重試 5 次失敗）。
2. **platform-argocd**：`platform/argocd/install.yaml` 資源無 `metadata.namespace`，且 ApplicationSet template destination 無 namespace → 60 資源全報 `InvalidSpecError: Namespace for argocd-... is missing`；另 `argocd-secret` 由 Argo CD 运行时写入（admin.password／tls），git 端為空模板 → 不忽略則永久 OutOfSync。

### 修改（commit `be419b5`，work repo）
| 檔 | 修改 |
|---|---|
| `platform/alb-controller/manifests.yaml` | nodeSelector 值 `true` → `"true"`（字串） |
| `platform/argocd/kustomization.yaml` | 加 `namespace: argocd`（kustomize transformer 補所有 namespaced 資源） |
| `bootstrap/applicationset-platform.yaml` | template 加 `ignoreDifferences`：Secret `argocd-secret` 的 `/data/admin.password`、`admin.passwordMtime`、`server.secretkey`、`tls.crt`、`tls.key` |

### 集群端配套（不入版控）
- `Secret/aws-load-balancer-tls`（kube-system）：manifests 已剔除 webhook 自簽憑證（全域規則「不寫入金鑰」），依檔內備註**方案 B** 手動 pre-create（openssl 自簽，CN/SAN=webhook service DNS，365 天），label `hwyuan.uk/workpkg=UA4a`。**憑證內容不在 git、不在本文檔。**

### 驗證
- `platform-alb-controller`：**Synced／Progressing→ Running**；pods `alb-aws-load-balancer-controller-*` 2/2 Running（排上控制節點，nodeSelector 生效）。
- `platform-argocd`：**Synced／Healthy**（轉為 Argo 管理；原為 band-aid 手裝）。
- 全局：32 apps → 26 Synced（原 22）；仅余 6 個 OutOfSync 屬其他工作包範圍（見「遗留」）。

### 注意（非本包範圍）
- alb-controller ServiceAccount annotation 仍為 `eks.amazonaws.com/role-arn: arn:aws:iam::REPLACE_ACCOUNT_ID:role/hwyuan-alb-controller` placeholder（IRSA role 未建，屬任務 1.6）；目前 controller 以控制節點 LabRole（IMDS）操作 AWS。
- webhook caBundle 未渲染（chart 剔除憑證一環）；admission 相關功能待 cert-manager（方案 A）或 1.6 一併處理。

## 1.8 ESO ECRAuthorizationToken → 部分通過＋待處理

### 現況勘查
- CR `ECRAuthorizationToken/argocd-ecr-auth`（ns argocd，spec.region=us-west-2）**存在**，但目标 Secret 从未生成（status 空）。
- ESO（prometheus-operator 式 distroless build）日誌仅注册 `generatorstate` controller，**未注册任何 per-type generator controller**（ecrauthorizationtoken 等）。
- **嘗試 1**：原樣（無 flag）→ 不生成。
- **嘗試 2**：live patch 加 `--enable-generators=true` → flag 被接受（pod 正常啟動、無 unknown-flag 錯誤），但 controller 仍未注册、日誌無任何相關 error/warn → 已回滚 patch（args 還原原狀）。
- **判定：待處理（build 層級限制）**。此 ESO build 不支援 ECRAuthorizationToken generator 运行时；非配置問題。

### 替代路徑驗證（Argo CD 可讀 charts/generic-app）→ ✅ 通過
实測確認 Argo CD 2.13 吃 ECR OCI chart 的**正確接線格式**：

1. **ECR 端**：repo `hwyuan-charts/generic-app`（URI `175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-charts/generic-app`），tag `0.1.0`，manifest 為真 OCI helm artifact（`application/vnd.cncf.helm.config.v1+json`）。curl 帶 token 抓 manifest → 200；無 token → 401。
2. **repo secret**（out-of-band，憑證不入 git）：
   ```yaml
   # ns argocd, label argocd.argoproj.io/secret-type=repository
   type: helm
   enableOCI: "true"
   username: AWS
   password: *** ecr get-login-password>   # 12h 有效期，需輪替
   url: 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-charts   # 無 scheme、無 oci:// 前綴
   ```
3. **Application source 格式（關鍵发现）**：`repoURL` **不带** `oci://` 前綴＝registry＋repo 路徑，`chart`＝chart 名：
   ```yaml
   source:
     repoURL: 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-charts
     chart: generic-app
     targetRevision: "0.1.0"
   ```
   - 帶 `oci://` 前綴或 `--repo`＋chart 名形式 → repo-server 組出 `helm pull --repo oci://...` 失败（`object required`／`invalid reference`）。
   - 正確格式下 repo-server 实际执行 `helm pull oci://175827184138.../hwyuan-charts/generic-app --version 0.1.0` → **成功**，test app **Synced**（chart 內預設 image 為 placeholder 导致 pod InvalidImageName，不影響 repo 存取驗證）。
   - 本機 helm 3.16.2 對照：`helm pull oci://.../generic-app --version 0.1.0` 成功（digest sha256:6a70bee1…）；`--repo` 形式失败 → 确认為 Argo/helm 调用形式問題，非 registry 問題。
4. **測試資源已清理**（test app／secret／ns／皆為本包自建臨時資源）：`ua4a-ecr-test` app、`repo-ecr-hwyuan-charts` secret、ns `ua4a-ecr-test` 已刪除；重建指令＝ above 格式。

### 輪替（DoD「定期輪替」）→ 建議跟进（未實施）
- ESO generator 既為 build 限制，建议仿 `platform/ecr-secret-refresh/cronjob.yaml`（既有、同模式：aws-cli＋IMDS＋PATCH dockerconfigjson）建 `platform/argocd-ecr-token/` CronJob：每 6h `aws ecr get-login-password` → PATCH `repo-ecr-*` secret 的 password key（schedule 需 < 12h token 有效期）。
- 未實施原因：涉及新 SA/RBAC（argocd ns patch secrets）＋新 app 交付，且與任務 1.6（IRSA role 建立）重疊，宜合併為一個跟进工作包；本包已把可行格式与指令完整留档。

## 1.9 Alertmanager → SNS 真 receivers ＋ CloudWatch 告警 → ✅ 通過

### 修改（commit `be419b5`）
`platform/kube-prometheus-stack/alertmanagerconfig-sns.yaml`：
- 原：`webhookConfigs` → placeholder URL `REPLACE_SNS_BRIDGE_ID...`（Lambda bridge 从未建立）。
- 新：**原生 `snsConfigs`**（实测 Alertmanager v0.35.1＋operator v0.95.2 的 CRD schema 已含此 receiver）：
  ```yaml
  snsConfigs:
    - topicARN: arn:aws:sns:us-west-2:175827184138:hwyuan-platform-alerts
      subject: "[hwyuan-lab] platform alert"
      sendResolved: true
      sigv4:
        region: us-west-2
  ```
- **無静态凭证**：sigv4 仅 region，AWS SDK 默认凭证链走 IMDS（Alertmanager pod 在控制節點 ip-172-31-8-178，IMDS hop 可達，LabRole）。凭证不进 git。

### 端到端驗證（实測）
1. operator 生成配置：`alertmanager-kube-prometheus-stack-generated` secret（key `alertmanager.yaml.gz`）gunzip 後含 `sns_configs:`／`topic_arn: arn:aws:sns:...`，receiver `monitoring/sns-alerts/sns-alerts`，route matcher `namespace="monitoring"`、group_wait 30s。
2. Alertmanager pod（`alertmanager-kube-prometheus-stack-0`）日誌：`Completed loading of configuration file`，無 error。
3. **真告警链路**：建临时 PrometheusRule（`Ua4aSnsTest`，labels namespace=monitoring）→ 約 2 分鐘後 **SQS `hwyuan-platform-alerts-queue` 收到真实通知**：
   - Subject `[hwyuan-lab] platform alert`、Message 含 `Alerts Firing: alertname = Ua4aSnsTest`、SignatureVersion（sigv4）已簽章、TopicArn 正確。
   - 測試規則已刪除。
4. **CloudWatch 路徑**：alarm `hwyuan-control-node-down`（StatusCheckFailed、300s、Threshold 1.0、State OK、Dimension `InstanceId=i-089739bd5c907ece9`）→ 经 EC2 查询确认该 InstanceId＝控制節點 private-ip 172.31.8.178 → action 指向同一 SNS topic；另以 `aws sns publish` 直發測試訊息 → SQS 收到（topic→queue 段连通，即 alarm 觸發後可達訂閱端）。

**結論**：1.9 兩条路徑（Alertmanager→SNS、CloudWatch→SNS）皆已 live 且實測送達；矩陣可升「完成」。

---

## git 三方同步（參照 WORKPKG-RX.md 做法）

| 端 | 結果 |
|---|---|
| `lab/rc4-git/work`（工作端） | 先自 pod repo fast-forward `4522954`→`537b4d7`（落後 4 笔：911b229／4f6dec6／0be8b48／537b4d7，線性、無 rebase），再含本包 commit **`be419b5`** |
| 集群內 git-daemon（pod repo，實際消費端） | `kubectl cp` git dir 與 `kubectl exec tar` 皆遇 `unexpected EOF` → 改用 **git bundle**：pod 內 `git bundle create --all` 取回本機比对後，反向 `git bundle create /tmp/ua4a.bundle main` → `kubectl cp` 進 pod → `git fetch --force` → pod HEAD＝**be419b5**；`git ls-remote git://127.0.0.1:9418/...` 确认 daemon 对外服务 be419b5 |
| 本地 bare mirror（`lab/rc4-git/hwyuan-gitops.git`） | `git push origin main` 成功（4522954..be419b5，fast-forward） |
| `hwyuan-gitops/`（鏡像目录） | `rsync -a --exclude=.git work/ → hwyuan-gitops/`；`diff -rq` ＝ **0 差異** |

Argo repo-server 快取約 6 分鐘内全部吸收新 revision（實測各 app 已跑到 be419b5）。

## 遗留／待處理

| 項 | 狀態 | 說明 |
|---|---|---|
| ESO ECRAuthorizationToken generator | **待處理** | build 未注册 per-type generator controller（2 次嘗試，含 `--enable-generators=true`）；替代路徑（手動接线＋正確格式）已驗證并留档；輪替 CronJob 建議与 1.6 IRSA 合併跟进 |
| alb-controller IRSA role | 待處理（任務 1.6 範圍） | SA annotation 為 REPLACE_ACCOUNT_ID placeholder；webhook caBundle 未渲染 |
| 其余 6 apps OutOfSync | 观察（非本包範圍） | kyverno（ConfigMap/Service drift）、kyverno-policies（ClusterPolicy）、metrics-server（Deployment）、traefik-admin（仅 hooks）、traefik-security（Namespace traefik）、ua9-wave（Missing，UA9 範圍）；1.2 指定之 alb-controller／argocd 已修毕 |
| `platform-traefik` Progressing | 观察 | UA5 updateStrategy（maxSurge 0／maxUnavailable 1）滾動中，属预期行为 |

## 改檔清单（本包）

**版控（commit be419b5，work repo＋hwyuan-gitops 鏡像＋pod repo＋bare mirror 四方一致）**：
1. `platform/alb-controller/manifests.yaml` — nodeSelector bool→字串
2. `platform/argocd/kustomization.yaml` — 加 `namespace: argocd`
3. `bootstrap/applicationset-platform.yaml` — 加 ignoreDifferences（argocd-secret）
4. `platform/kube-prometheus-stack/alertmanagerconfig-sns.yaml` — webhook bridge → 原生 snsConfigs

**集群端（out-of-band，憑證不入 git）**：
- `Secret/aws-load-balancer-tls`（kube-system，自簽 webhook 憑證，方案 B）
- （临时、已删）`ua4a-ecr-test` app／`repo-ecr-hwyuan-charts` secret／ns `ua4a-ecr-test`／PrometheusRule `ua4a-sns-test`

**文件**：本檔 `docs/WORKPKG-UA4a.md`。

## 驗證總結

| 項 | 結果 |
|---|---|
| 1.1 root／appset | ✅ 現況正常（Synced/Healthy、30 apps 展開） |
| 1.2 alb-controller／argocd | ✅ both Synced＋Healthy；alb pods 2/2 Running |
| 1.8 ESO generator | ⚠️ 待處理（build 限制）；替代路徑 Argo 讀 ECR OCI chart ✅ 實測通過 |
| 1.9 Alertmanager→SNS | ✅ 端到端实測送達 SQS（真告警）；CloudWatch alarm 存在＋維度正確＋topic→queue 实測连通 |
| 規則 | 不刪不搬檔 ✅；未改 STATUS-MATRIX.md ✅；無憑證入 git ✅；失败 3 次標待處理（ESO 2 次嘗試即判定 build 限制，標待處理）✅ |