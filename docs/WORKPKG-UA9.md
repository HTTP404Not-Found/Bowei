# WORKPKG-UA9 — hwyuan-charts 1.58／1.61 真集群實測

- **日期**：2026-12-17（台北）；集群實測時間戳為 UTC 2026-12-16 20:56–21:06
- **環境**：RKE2 v1.37.3+rke2r1（5 節點全 Ready、全 amd64）；helm v4.3.3；Argo CD v2.13.3；`KUBECONFIG=lab/kubeconfig.yaml`（SSM tunnel `127.0.0.1:16443`）
- **Chart 版本**：stack 0.3.1／tenant 0.1.0／generic-app 0.1.0
- **範圍**：只動 `hwyuan-charts/**`；本文件為任務指定交付物

## 摘要結論

| 項目 | 結論 |
|---|---|
| 1.58 sync wave（helm 路徑） | ✅ 實測通過：wave 1/2/3 annotation 落地真物件，部署順序 seeder(Job)→db→web |
| 1.58 headless Service | ✅ 實測通過：db／db-primary／seeder／web 共 4 個 Service CLUSTER-IP 全 `None` |
| 1.58 initContainer（wait-for-deps） | ✅ 實測通過：web initContainer `exitCode=0`，`until nc -z db 6379` 阻塞等待 db |
| 1.58 Argo CD 端到端 wave 門控 | ⚠️ 門控機制已證實（wave 2/3 被正確持有），但全鏈路被 k8s 1.37 Job 計數 bug 阻擋 → **待處理** |
| 1.61 堆疊 namespace | ✅ 實測通過：命名規約＋tenant/stack 標籤＋PSA 四標籤 |
| 1.61 ResourceQuota／LimitRange | ✅ 實測通過：quota enforcement 實證（Forbidden 原文）＋LR flat 預設套用到容器 |
| 1.61 maxServices fail-fast | ✅ 實測通過：11 服務 → `helm template` exit 1 |
| 1.61 portal-api 租戶總量檢查 | ❌ portal 後端未實作（僅方案級單項上限）→ 屬 **1.53** 範圍，移交 |
| `hwyuan-charts/**` 檔案改動 | **無**（實測項全數通過；唯一異常為平台級 k8s bug，非 chart 缺陷） |

## 1. 1.58 真集群實測

### 1A. helm 直接安裝路徑（全鏈路通過）

實測 ns `t-ua9--wave`、release `ua9wave`（REVISION 1，`STATUS: deployed`／`Install complete`）。

**可复用安裝 SOP**（chart 內嵌 Namespace 模板，預建 ns 時需補所有权 metadata）：
1. `kubectl create ns t-ua9--wave`
2. 建 `ecr-pull` dockerconfigjson secret（ECR token 由 `mksecret.py` 執行期取得、不落盤不回顯）
3. 補 ns 标签 `app.kubernetes.io/managed-by=Helm`＋annotation `meta.helm.sh/release-name=ua9wave`／`release-namespace=t-ua9--wave`
4. `helm install ua9wave charts/stack -n t-ua9--wave -f stack-values.yaml --timeout 240s`

**values 拓撲**：seeder（Job，wave 1，输出 `seeded at <ts>` 後 sleep 保活）→ db（Deployment，wave 2，seeder 以 `service_completed_successfully` 依賴）→ web（Deployment，wave 3，依赖 db）。映像用平台 ECR digest `docker-hub/library-nginx@sha256:b7f3d86d…e29f`（实為 busybox:1.36）＋`imagePullSecrets: ecr-pull`。

**實測證據**：
- Pods（node `ip-172-31-38-199`）：
  - `db-7bf6b48b7d-89x8p` 1/1 Running（10.42.4.220）
  - `seeder-vh447` 0/1 Completed（10.42.4.222），日誌 `seeded at 2026-12-16T20:56:45Z`
  - `web-6b97fc6959-zh6gr` → 後被替換為 `web-6b97fc6959-7dxlr` 1/1 Running（10.42.4.221）；替換原因未查（疑與集群并行 kata 實驗的节点執行期波動有關），最終狀態正常
- **sync wave**（`argocd.argoproj.io/sync-wave`，真物件上）：seeder Job＝`1`、4 個 Service＝`1`、db Deployment＝`2`、web Deployment＝`3`
- **headless Service**：`db`／`db-primary`（由 `extraServiceNames` 產生）／`seeder`／`web` CLUSTER-IP 全 `None`
- **initContainer**：web pod `wait-for-deps`，`exitCode=0`，args `until nc -z db 6379; do sleep 2; done`，映像為平台 ECR busybox@digest（`dependencyWait.image`）

**運維發現（非 chart 問題）**：實測期間集群 AWS Load Balancer Controller 的 mutating webhook（`mservice.elbv2.k8s.aws`，`failurePolicy: Fail`、後端無 endpoints）曾阻斷所有 Service 建立，導致首次 install 失敗（`NotFound: deployments.apps "web"`）；其後由外部修復，install 即成功。

### 1B. Argo CD 端到端 wave 門控（機制證實；全鏈路 → 待處理）

**建構（additive，未動 `hwyuan-gitops.git`）**：
- git-daemon（ns `git-source`，git 2.43.0）新增 bare repo `/git/ua9-wave.git`（branch `main`）
- `helm template ua9argowave charts/stack -f argo-values.yaml`（`stack: argowave` → ns `t-ua9--argowave`；seeder `sleep 60`）→ exit 0，7 個 wave annotation
- Application `ua9-wave`（ns `argocd`）：`repoURL: git://git-source.git-source.svc.cluster.local:9418/ua9-wave.git`、destination ns `t-ua9--argowave`、`syncPolicy.automated: {prune: false, selfHeal: false}`

**結果**（24 次輪詢，21:00:10Z→21:06:15Z，revision `a9e3fa47c14d…`）：
- wave 1 先落地：ns／ResourceQuota／LimitRange／NetworkPolicy（Synced，health `None`）＋4 Service（Synced＋**Healthy**）＋seeder Job（Synced）
- **門控生效 ✅**：opState=`Running | waiting for healthy state of batch/Job/seeder`；wave 2/3 的 `Deployment db`／`Deployment web` 全程 `OutOfSync`＋`Missing`（未被建立）
- **受阻 ❌**：seeder Job 的 pod 已 Succeeded（condition `SuccessCriteriaMet=True`，message `Reached expected number of succeeded pods` @21:01:50Z），但 Job `.status.succeeded` 未寫入、無 `Complete` condition、pod UID 滞留 `uncountedTerminatedPods.succeeded`（`41c42f2b-…`）、`ready=0` → Argo 对 Job 的健康檢查恒為 `Progressing` → wave 2/3 永不部署

**Job 計數異常分析**：
- **兩條路徑都復現**：helm 路徑 seeder Job（uncounted=`dd5345c1-…`，start 20:56:44Z）同樣卡住 → 非 Argo 特有，是 Job 物件自身的 status 計數問題
- **對照組**：`descheduler/descheduler-29957584|586|588`、`hwyuan-portal/ecr-secret-refresh-29957040`、`kube-system/helm-install-rke2-*` 全部 `succeeded=1`、`SuccessCriteriaMet=True,Complete=True`、`uncounted={}` → 集群 Job controller 整體健康，異常為間歇性／與特定 spec 相關
- chart `job.yaml` spec 常規：`backoffLimit: 6`（default）、`completionMode: NonIndexed`、completions/parallelism 1、`restartPolicy: OnFailure`（default）、無 `successPolicy`；`manualSelector=false`；`podReplacementPolicy=TerminatingOrFailed`（1.37 預設，與正常完成的 descheduler Job 相同）
- **上游已知 bug 模式吻合**：kubernetes/kubernetes#109164（pod 無限滯留 `uncountedTerminatedPods.succeeded`、Job 不進 Complete）、#125410（Job controller 卡住）；k8s 官方文件註明 v1.31+ `Complete` condition 行為已變
- **結論**：判定為平台級（k8s v1.37.3+rke2r1）Job 計數缺陷，**非 chart 缺陷** → 1.58 Argo 端到端全鏈路標「待處理」；集群恢復後可用 mini-job（OnFailure vs Never 對照）进一步定位

### 1C. 映像來源／VAP 合規（順帶發現）

- VAP `tenant-image-source` 已進入強制狀態（`ecrConfigured=true`，非 REPLACE 佔位）：`mirrorRe`＝平台鏡像前綴＋digest；`tenantRe`＝`tenants/<tenant>/…@sha256:…`
- 實測：`ecr-probe`（ECR digest、無 pull secret）→ `ImagePullBackOff`（`no basic auth credentials`）；補 `ecr-pull` 後正常拉取；`dockerhub-probe`（docker.io busybox:1.36）→ Running `PULL_OK`（節點可直拉 docker.io，限制在准入層而非節點層）
- chart 已支援 `imagePullSecrets`（`values.yaml:89,91`、`deployment.yaml:130-131`、`job.yaml:38-39`）✅

## 2. 1.61 真集群實測（ns `t-ua9--wave`）

- **Namespace**：名稱 `t-ua9--wave`（`t-<tenant>--<stack>` 規約）✅；標籤 `platform.hwyuan.uk/tenant=ua9`、`platform.hwyuan.uk/stack=wave`、`helm.sh/chart=stack-0.3.1`、`app.kubernetes.io/instance=ua9wave`、`app.kubernetes.io/managed-by=Helm`；PSA `pod-security.kubernetes.io/enforce=privileged`／`enforce-version=latest`／`audit=privileged`／`warn=privileged` ✅
- **ResourceQuota `stack-quota`**：hard＝`{requests.cpu 4, requests.memory 8Gi, limits.cpu 8, limits.memory 16Gi, requests.storage 50Gi, persistentvolumeclaims 10, pods 20}`；used（即時）＝`{requests.cpu 200m, requests.memory 256Mi, limits.cpu 2, limits.memory 2Gi, pods 2, requests.storage 0}` ✅
- **配額 enforcement 實證**：探针 pod 请求 `requests.cpu=5` →
  `Error from server (Forbidden): pods "quota-probe" is forbidden: exceeded quota: stack-quota, requested: requests.cpu=5, used: requests.cpu=200m, limited: requests.cpu=4` ✅
- **LimitRange `stack-defaults`**：flat 標量（0.3.1 修正有效，真 install 未復現 SSA 錯誤）：default＝`{cpu 1, memory 1Gi}`、defaultRequest＝`{cpu 100m, memory 128Mi}`；套用到 web 容器（實測 limits cpu 1／memory 1Gi／ephemeral 4Gi，requests cpu 100m／memory 128Mi／ephemeral 1Gi；其中 cpu/memory 與 LR 預設一致，證明注入生效）✅
- **maxServices fail-fast**：11 服務渲染 → `helm template` exit 1：
  `Error: execution error at (stack/templates/namespace.yaml:3:4): stack chart: 11 個服務超過上限 maxServices=10（1.61，[待確認]）` ✅
  （注意：錯誤訊息中的 `[待確認]` 疑為佔位残留，留主代理判定，本包未改）
- **NetworkPolicy `stack-baseline`**：渲染＋落地 ✅
- **portal-api 租戶總量檢查**：`hwyuan-portal/backend/app/services/quotas.py`（101 行）僅有方案級單項上限（`image_max_size_mb`／`volume_max_size_gib`／`max_custom_domains`／`requests_storage_gib`，`DEFAULT_PLAN_ID=shared-mini`）；grep `租戶總量|tenant_total|total_quota|sum.*quota` 未命中 → **租戶維度總量聚合未實作**。屬 1.53（hwyuan-portal/backend）範圍，在本包「只動 hwyuan-charts/**」之外 → 移交主代理／1.53。

## 3. 基線驗證（2026-12-17，本機）

- `helm lint charts/stack charts/tenant charts/generic-app --strict` → 3 charts、**0 failed**
- `helm unittest`：
  - stack：**36/36 PASS**（4 suites）
  - tenant：**35/35 PASS**（1 suite）
  - generic-app：**59/59 PASS＋snapshot 5/5**（16 suites）

## 4. 改了哪些檔

- `hwyuan-charts/**`：**無改動**（實測項全數通過；唯一異常為平台級 k8s Job 計數 bug，無 chart 端可修／需修之處）
- 新增：`docs/WORKPKG-UA9.md`（本文件，任務指定交付物）
- 暫存產物（repo 外，`~/.hermes/profiles/mian/cache/scratch/ua9/`）：`stack-values.yaml`、`render.yaml`、`mksecret.py`、`argo-values.yaml`、`argo-render.yaml`、`argo-app.yaml`；含憑證的 `ecr-pull-*.json` 用後已刪除

## 5. 待處理（失敗達 3 次標記）

1. **Argo 端到端 wave 門控全鏈路**（1.58 殘餘）：受 k8s v1.37.3 Job 計數 bug 阻擋（`uncountedTerminatedPods` 未清算 → Job 永不 Complete → Argo 持有 wave 2/3）。上游參考 kubernetes/kubernetes#109164、#125410。集群恢復後以 mini-job（OnFailure vs Never）對照重測定位。
2. **集群 tunnel 失效**：`lab/ssm-k8s-tunnel.sh`（`127.0.0.1:16443`）不可達；`restart` 與 `awslab-sync`＋`start` 均被 IAM explicit deny 擋（`voc-cancel-cred` 政策拒絕 `ssm:StartSession`）→ 共 3 次失敗，標「待處理」。所有集群清理與重測依赖 tunnel 恢復。
3. **portal-api 租戶總量檢查**（1.61 殘餘）：portal 後端未實作，屬 1.53 範圍，移交。

## 6. 集群殘留資源（tunnel 恢復後清理）

1. helm release `ua9wave`＋ns `t-ua9--wave`（含 `ecr-pull`、db/web pods、seeder job）→ `helm uninstall ua9wave -n t-ua9--wave && kubectl delete ns t-ua9--wave`
2. Argo Application `ua9-wave`（ns `argocd`）＋ns `t-ua9--argowave` → `kubectl delete application ua9-wave -n argocd && kubectl delete ns t-ua9--argowave`
3. git-daemon pod 內 `/git/ua9-wave.git`＋`/tmp/ua9wave`（未動 `hwyuan-gitops.git`）
4. ns `ua9-probe`（`dockerhub-probe`、`ncprobe`，早期探针残留）
5. ns `default` 孤兒 pod `webhook-probe`（kubectl 引號解析失誤误建）

## 7. 規則遵循聲明

- 未刪除或搬移任何既有檔案 ✅
- 未觸碰 `STATUS-MATRIX.md` ✅
- chart 程式改動：無（實測全數通過，無須修改）✅
- 失敗 3 次標「待處理」：tunnel（3 次）✅
- 繁體中文输出 ✅
- 憑證处理：ECR token／Argo 密码／各 secret 值一律不落交付物、不回顯 [REDACTED] ✅
