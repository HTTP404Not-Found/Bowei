# WORKPKG-NX — hwyuan-gitops 未完 15 項對照＋補缺口

- 日期：2026-12-16（台北）
- 範圍：15 項【1.1, 1.2, 1.4, 1.8, 1.9, 1.10, 1.12, 1.13c, 1.16, 1.29, 1.51, 2.2, 1.6, 1.6a, 1.6b】
- 依據：STATUS-MATRIX v11 對應 15 列＋WORKPKG-NV（第十一版）＋hwyuan-gitops repo 實際檔案，三方交叉逐項判定
- ⚠️ 環境限制：Lab 已於 19:26 中斷（AWS explicit deny、kube API 不可達）→ 本包只做 **repo 端**修正與離線驗證（kubectl kustomize／bash／YAML parse），零集群依賴步驟
- 邊界：只修改 hwyuan-gitops/**（＋本報告）；STATUS-MATRIX.md 未動

## 一、逐項判定

### 1.1 Argo CD bootstrap — 維持「部分」（repo 端無可修缺口）
- repo：`bootstrap/root-app.yaml` 完備，但 repoURL 為 `https://github.com/REPLACE_OWNER/hwyuan-gitops.git` placeholder（L17）。
- 缺口：hwyuan-gitops 目前**不是 git repo**（無 .git），真實 remote URL 未知 → 不能回填（回填即捏造）。
- 待辦：建/推送實際 Git remote → 替換 REPLACE_OWNER → Argo CD apply。【集群端】

### 1.2 ApplicationSet — 維持「部分」（同 1.1）
- repo：`bootstrap/applicationset-platform.yaml`（git directory generator）完備，repoURL placeholder ×2（L14、L26）。
- KI 已證 file:// 本地 git 實建（27 apps、0 ComparisonError）；教訓：ApplicationSet repo 必須含 policies/（跨目錄參照）— repo 已有 policies/，條件成立。
- 待辦：同 1.1（真實 remote URL）。

### 1.4 Cluster Autoscaler — ✅ repo 端缺口已修
- 發現缺口：image `registry.k8s.io/autoscaling/cluster-autoscaler:v1.35.0` 與集群 K8s minor 不一致（RKE2 v1.37.3+rke2r1 → K8s 1.37）；DoD 要求「版本與 K8s minor 相同」。
- 修正：`platform/cluster-autoscaler/manifests.yaml` image → `v1.37.0`（registry.k8s.io 确有该 tag，2026-12-16 curl 查證）。
- 注意：WORKPKG-LH 的旗標實測（--balance-similar-node-groups 等 7 支）做於 v1.35.0 docker；集群恢復後需以 v1.37.0 複驗旗標仍有效【待實測】。CA 實際 apply 屬【集群端】。

### 1.6 Console 流量入口（ALB→Traefik）— 維持「部分」（repo 端產物完備，其餘集群端）
- repo：`platform/alb-controller/console-ingress-example.yaml` 為完備模板（ALB IngressClass、TLS13-1-2-2021-06 policy、certificate/waf ARN 為 REPLACE_* placeholder）；在 `platform/traefik-security/kustomization.yaml` 中**刻意註解停用**（實際 ALB 資源由 Terraform 端建立；NV 確認 ALB＋WAF＋ACM＋301 已 live）。
- 缺口（全【集群端】，repo 無可修）：live 流量仍 ALB→NodePort 30090 直連（未經 Traefik console entrypoint）、`/admin*` 未拒（實測 200）、tenant Host 未拒。
- 待辦：Lab 恢復後 TG 切到 Traefik console entrypoint＋重測 /admin 拒絕。

### 1.6a Admin 入口（Cognito）— 維持「部分」
- repo：`platform/traefik-admin/` 6 檔完備（Middleware CR、admin-ingress、values）；admin-basic-auth htpasswd Secret 依慣例**明確不入 Git**。
- 缺口：Traefik-admin hostNetwork:8443 Deployment 不在 repo（NV：未部署）；admin-ingress backend `traefik-admin:8443` 為【推定】placeholder；端對端登入／tenant 帳號拒絕未測 — 全【集群端／Terraform 端】。
- 待辦：部署 Traefik-admin＋Cognito callback 實測。

### 1.6b 平台表面暴露縮減 — 維持「部分」（repo 端暴露已封閉，實測待集群）
- repo 現況（本輪查證）：Traefik Service 僅暴露 80/443；values `ingressRoute.dashboard.enabled: false`；manifests 無 `kind: IngressRoute` → dashboard／ping／metrics **未對外暴露**（`--api.dashboard=true`、`--entryPoints.metrics(:9100)/traefik(:8080)` 雖仍启用，僅集群內可達）。
- traefik-security middlewares 5 支在 repo（console-security-headers／rate-limit／request-size／chain＋admin-ip-allowlist）；NV 確認 9 支 live（含 BY／CA 來源）。
- 缺口：console 回應 headers 實測無 HSTS／CSP／X-Frame（流量未經 Traefik，同 1.6 根因）；「移除 Server 版本資訊」未實測確認【待實測】。
- 註：traefik image `docker.io/traefik:v3.8.2` 無 digest — VAP tenant-image-source 僅規範租戶層，平台層無 digest 慣例（rancher/rke2-upgrade 等亦無），不改。

### 1.8 ESO — 維持「部分」（repo 端完備，IRSA 為外部依賴）
- repo：ESO v2.15.0 manifests＋ClusterSecretStore（AWS）＋ECRAuthorizationToken generator 齐备（WORKPKG-NE 已補 clustersecretstore-aws.yaml、ecr-auth-token.yaml 並列入 kustomization）。
- 缺口：集群無 IRSA（IY 關鍵發現）→ ESO 的 AWS 存取依赖節點角色；ECRAuthorizationToken generator 與 Argo CD 讀 charts／generic-app 未驗【集群端】。
- 待辦：Terraform 端 IRSA＋generator 實測。本 repo 無 terraform 目錄 → 無法修。

### 1.9 Alertmanager → SNS — ✅ repo 端缺口已修（placeholder 待 Terraform）
- 發現缺口：kps 的 Alertmanager CR（manifests L79712）雖設 `alertmanagerConfigSelector: {}`，但全 repo **零個 AlertmanagerConfig／receivers** → 「Alertmanager 通知走 SNS」在 repo 端完全無實作（NV 降等主因：SNS receivers=null）。
- 修正：新增 `platform/kube-prometheus-stack/alertmanagerconfig-sns.yaml`（AlertmanagerConfig CR：route → webhookConfigs → SNS bridge URL placeholder `REPLACE_SNS_BRIDGE_ID`），並列入 kustomization.yaml resources。
- 架構註記：Alertmanager webhook 無法直連 SNS（不實作 SubscriptionConfirmation 交握）→ 需 Lambda／API GW bridge 轉發 SNS Publish（Terraform 端職責）；CloudWatch→SNS 的「控制面掛掉」預警為獨立路徑，不經本 CR。
- 待辦：Terraform 建 SNS bridge＋topic → 替換 REPLACE_SNS_BRIDGE_ID；live 通知投递測試【集群端】。替換前 webhook 投递會失敗（僅 log 錯誤，不影響監控本體）。

### 1.10 Loki S3 儲存 — 維持「部分」（刻意缺口、已文件化，repo 端無法安全補齊）
- repo：`platform/loki/values.yaml` `storage.type: filesystem`＋schemaConfig object_store filesystem。
- values.yaml L3-4 已文件化理由：「本 Cluster（RKE2, 4×t3.large）無 pod-identity-webhook/IRSA、無 S3 log bucket → storage 改 filesystem（PVC gp3），S3/IRSA 留待有 bucket＋role ARN 再切換」。
- 判定：屬**有文件化的刻意決策**而非疏漏；補齊需要 bucket 名稱＋role ARN（Terraform 端；本 repo 無命名慣例可循）→ 盲改會產生無法 apply 的配置。本輪不改。
- 待辦：Terraform 建 log bucket＋IRSA → 切換 values 為 s3。

### 1.12 Kata Containers — 維持「部分」（純集群端，repo 端無動作）
- repo：`platform/kata-deploy`（chart 4.4.0、createDefault defaultName=kata）＋`platform/runtimeclasses/`（kata.yaml 已依 BE 刪除；4.x 用 handler kata-qemu-runtime-rs）。
- 缺口：Lab 不支援 KVM（GPU 執行緒 explicit deny 同源）→ VM runtime 無法建立；kata-deploy DS nodeSelector pool=shared（WORKPKG-FH：KVM 阻擋）。
- 待辦：具 KVM/GPU 能力節點【正式環境】。

### 1.13c VAP 禁 Kata annotation — 維持「部分」（複核依赖 1.12 落地）
- repo：`policies/vap/` 8 檔（validationActions: [Deny]、task 1.17a 標記）；io.katacontainers.* 禁已 apply＋實機拒絕測試（WORKPKG-D）。
- 剩餘：Kata 4.x annotation 前綴（io.katacontainers.* vs runtime-rs 新前綴）需隨 1.12 落地複核 → 本輪無法複核。STATUS.md 另記 ① enable_annotations 白名單未執行（LM；runtime-rs 上限＝enable_iommu/kernel_params/kernel_verity_params/default_vcpus/default_memory）。
- 判定：前綴複核是**驗證動作**而非 manifest 修改 → repo 端無可修缺口。

### 1.16 Kyverno — 維持「部分」（mutation gap／CEL 遷移不可測，不盲改）
- repo：`policies/kyverno/` 4 legacy＋4 CEL＋windows＋tenant-images；CI 口徑（WORKPKG-LO）：v1.20.0 跑 7 個非 legacy 目錄（legacy 4 目錄留 v1.19.2，因 MutatingPolicy CEL 測試在 v1.19.2 會 panic／cel-go reflect.Set bug）。
- 缺口：GW BL-062 — 4 條 legacy ClusterPolicy READY=False（Unsupported、需遷 CEL）；mutation gap 未解 → 矩陣維持部分。
- 判定：CEL 遷移是重寫政策、必須集群／CLI 實測（Lab 中斷、無集群可測）→ 盲改有破壞現有 CI 基線（61/61）之虞。本輪不改，記錄為待上游工作包。

### 1.29 GPU device plugin＋CUDA 範例 — ✅ repo 端缺口已修
- 發現缺口：`nvidia-device-plugin.yaml` 內嵌 cuda-sample-placeholder Job（image `nvidia/cuda:REPLACE_TAG@sha2…6:REPLACE` 無效 placeholder），且**无任何排除機制**（grep 全 repo 無引用）→ 會隨 platform/* ApplicationSet 被 apply，在集群重建 Pending Job（WORKPKG-BW 已將該 Job 自集群刪除；repo 與集群漂移＋噪音）。
- 修正：Job 拆出至 `platform/nvidia-device-plugin/cuda-sample-placeholder.yaml`（**刻意不列入 kustomization resources**；檔頭文件化重新启用步驟：GPU 節點就緒→回填 digest→加入 resources）；原檔只留 Namespace／RuntimeClass／DaemonSet／SA／ClusterRole／CRB；kustomization.yaml 加註記說明排除理由。
- 驗證：kustomize build 輸出 `kind: Job` 計數＝0。
- 待辦：GPU 節點就緒後回填 image digest 启用【正式環境】。

### 1.51 Descheduler — 維持「部分」（契約差異屬 AM 上游、已文件化；本輪不改 manifest）
- repo：`platform/descheduler/` — CronJob `*/2 * * * *`（concurrencyPolicy Forbid）、policy thresholds 60/80、labelSelector `platform.hwyuan.uk/rebalance=allowed`（BE 修補對齊 generic-app chart 1.52）、PodsWithPVC 保護、LowNodeUtilization、kindSelector 排除 7 namespaces。NE：集群已套用（CronJob 版）、totalEvicted=0 屬預期；剩＝CPU>70% 逐出演練【集群端】。
- 與契約（architecture.md §J L604／§14 L1021）差異：①Deployment 模式 deschedulingInterval 10m（repo 為 CronJob 2m）；②thresholds 30/70（repo 為 60/80）；③metricsProviders: KubernetesMetrics（repo 無）；④nodeSelector pool=shared／ignorePvcPods／evictLocalStoragePods／nodeFit／topologySpread 插件（repo 無）；⑤「每輪每台過載節點最多驅逐 1 個」（repo 未見）。
- 判定依據：`descheduler/values.yaml` 已自我文件化「上述契約差異屬 AM 未解決第 2/5 點，留待上游工作包」→ **刻意偏離**而非疏漏。在無法逐出演練（Lab 中斷）下盲改 policy 成 §14 樣板，會造成 repo 與集群（NE 已 apply CronJob 版）不一致，且 BE 註記警告「AZ 子代理正在 apply descheduler，集群狀態以 AZ 實際套用為準」→ 并行修改風險。本輪不改。
- 待辦：AM 上游工作包決定模式／門檻；集群恢復後 CPU>70% 逐出演練。

### 2.2 RKE2 版本鎖 — ✅ repo 端缺口已修（CI 檢查落地）
- 發現缺口：`versions-configmap.yaml` 註解宣告「CI 檢查規則：只能逐 minor 往上升、不得降版（DoD 要求，實作於 CI，不在本檔）」，但 validate.yml **无任何對應 job** → 契約只有 선언、沒有實作。
- 修正：
  1. 新增 `scripts/check-rke2-version.sh` — 三層檢查：① RKE2_VERSION 存在且格式正確（vMAJOR.MINOR.PATCH+rke2rN）；② 一致性：plan-server／plan-agent 的 spec.plan.version 與 INSTALL_RKE2_VERSION env 皆與鎖一致；③ 單調性（與前版比較）：minor 只可持平或 +1（不得跳級）、同 minor 內 patch 不得下降、不得降版、major 變動直接 fail（需人工審查）。前版探索：CI push 用 `github.event.before` → PR 用 `origin/$GITHUB_BASE_REF` → 否則 HEAD~1；皆無（首次提交）→ 跳過單調性（仍做 ①②）。
  2. `validate.yml` 新增 `version-lock` job（checkout fetch-depth: 0；step 显式传 GITHUB_EVENT_BEFORE／GITHUB_BASE_REF env — Actions 不会自动导出 github.event.*）。
  3. `versions-configmap.yaml` 註解更新為指向实际實作位置。
- 實作註記：plan 檔 env value **無引號**、configmap／plan version **有引號＋行尾註解** → 取值以 sed normalize 兼容兩式；不用 awk（部分環境為 mawk，不支援 `[[:space:]]` POSIX class）。
- 驗證：見第三节 T0–T9。

## 二、修改檔案清單（9 檔：3 新增、6 修改）
新增：
1. `hwyuan-gitops/scripts/check-rke2-version.sh`（2.2）
2. `hwyuan-gitops/platform/kube-prometheus-stack/alertmanagerconfig-sns.yaml`（1.9）
3. `hwyuan-gitops/platform/nvidia-device-plugin/cuda-sample-placeholder.yaml`（1.29 拆出）

修改：
4. `hwyuan-gitops/.github/workflows/validate.yml` — 新增 version-lock job＋env 传参（2.2）
5. `hwyuan-gitops/platform/cluster-autoscaler/manifests.yaml` — image v1.35.0→v1.37.0＋註記（1.4）
6. `hwyuan-gitops/platform/system-upgrade-controller/versions-configmap.yaml` — 註解指向 CI 實作（2.2）
7. `hwyuan-gitops/platform/nvidia-device-plugin/nvidia-device-plugin.yaml` — 移除内嵌 Job（1.29）
8. `hwyuan-gitops/platform/nvidia-device-plugin/kustomization.yaml` — 註記排除理由（1.29）
9. `hwyuan-gitops/platform/kube-prometheus-stack/kustomization.yaml` — resources 加 AlertmanagerConfig（1.9）

## 三、離線驗證結果（全數通過）
- `kubectl kustomize` 全部 **31 個 kustomization 目錄：574 個 kind 輸出、0 失敗**（與 validate.yml kustomize job 同口徑；本機無 kustomize 二進位，用 kubectl 自帶）。
- nvidia-device-plugin build：`kind: Job`＝**0**（Job 拆分生效，不再隨 apply 重建）；kube-prometheus-stack build：`kind: AlertmanagerConfig`＝**1**（新 CR 納入）。
- YAML parse：8 個新／改檔案全過；validate.yml jobs＝5（kustomize／kyverno／kyverno-legacy／**version-lock**／yaml-lint）。
- `check-rke2-version.sh`：bash -n 過；**T0** 真實 repo（無 git）exit=0（鎖 v1.37.3+rke2r1、server/agent 一致、單調性跳過）；**T1–T9** 合成 git repo 9 情境全符預期：minor+1→0、patch+1→0、同版重送→0、patch 降→1、跳級→1、降版→1、major 變動→1、lock 與 plan 不一致→1、格式錯誤→1。
- 未做（環境所限）：集群 apply／實測（Lab 中斷）；GitHub Actions 實際 run（repo 非 git repo、無 push 路徑）。

## 四、外部依賴與殘留（本 repo 內無法閉環）
| 依賴 | 影響項 | 屬主 |
|---|---|---|
| 真實 Git remote URL（替換 REPLACE_OWNER ×3） | 1.1, 1.2 | repo 維護者 |
| Terraform：SNS bridge（Lambda）＋topic | 1.9 | Terraform 端 |
| Terraform：S3 log bucket＋IRSA | 1.8, 1.10 | Terraform 端 |
| Terraform：IRSA（ESO／CA） | 1.4, 1.8 | Terraform 端 |
| GPU／KVM 能力節點 | 1.12, 1.13c, 1.29 | 正式環境 |
| Traefik-admin Deployment＋htpasswd Secret | 1.6a | 集群端 |
| AM 上游工作包（descheduler 模式／門檻） | 1.51 | 上游 |
| Kyverno legacy CEL 遷移＋mutation gap | 1.16 | 上游工作包 |
| Lab 恢復後實測：CA apply、console 流量切换、dashboard/ping、Server header、CPU>70% 逐出 | 1.4, 1.6, 1.6b, 1.51 | 集群端 |

## 五、結論
- 15 項中 **4 項 repo 端缺口已修**（1.4 image 對齊、1.9 SNS 路徑、1.29 Job 漂移、2.2 CI 版本鎖）；**11 項維持矩陣「部分」判定**（1.1, 1.2, 1.6, 1.6a, 1.6b, 1.8, 1.10, 1.12, 1.13c, 1.16, 1.51）— 殘留缺口全在集群／AWS／上游端，或屬已文件化的刻意決策。
- STATUS-MATRIX.md 未改；矩陣列升等與否由矩陣維護人依本包判定 — 本包修正皆屬「未 push／未 apply」性質，依矩陣原則（未 push／未 apply 的骨架不算完成）不即視為完成。
