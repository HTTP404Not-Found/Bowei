# WORKPKG-OA — hwyuan-charts 任務 1.58–1.61 對照＋補缺口（2026-12-16）

範圍：僅改 `hwyuan-charts/**`（本檔為任務指定交付物，依慣例放 `docs/`）。**未改 STATUS-MATRIX.md**；**未依賴集群**（Lab 2026-12-16 19:26 中斷）。判定依據：STATUS-MATRIX v11（1.58–1.61 列）＋WORKPKG-NG（稽核）／IQ（chart 側實作）／AN／BD／AW／HF／LB／G／BN／DL 及 `lab/STACK-TEST.md`。

## 一、逐項判定

### 1.58 stack chart 與部署順序 — chart 層完成；2 項殘留非 chart 缺口
| 子項 | 判定 | 依據 |
|---|---|---|
| 逐服務資源／headless Service／sync-wave／循環依賴拒／wait-for-deps initContainer／completed_successfully→Job | ✅ 已實作＋unittest | `stack_test` suite（wave 1/2/3、cycle 負例 exit 1、Job OnFailure） |
| generic-app 拆出可重用範本 | ⚠️ 偏離（等價實作），**不擅改** | NG 判定留主代理裁決：改 library chart 會破坏 generic-app 獨立 OCI push／安裝；維持偏差記錄 |
| Argo CD 依 wave 部署（前 wave 未 Healthy 不部署下一 wave） | ⚠️ 集群側行為 | chart 已产 `argocd.argoproj.io/sync-wave` annotation；門控需集群實測 → Lab 中斷受阻，非 chart 缺口 |
| **缺口（已修）**：`dependencyWait.image` 預設 `platform-helpers/wait-toolbox:latest` 不存在 | ✅ 已修 | AW 問題 C、NG 残留④。改為平台 ECR 實存映像 `175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:b7f3d86d…e29f`（實為 busybox:1.36 linux/amd64，含 /bin/sh、nc、nslookup）：HF 推送＋集群實測 admitted、1/1 Running（t-hf-test）；IQ 查證倉內容。測試斷言同步 |

### 1.59 堆疊的卷與檔案 — chart 層全部實作（矩陣「未做」已過時）
- PVC／共用卷 podAffinity（requiredDuringScheduling, hostname）／secrets→`/run/secrets/<名稱>`：✅ 既有（AN suite 覆蓋 podAffinity）。
- **ConfigMap＋volume-seed 單檔挂載**：✅ AN／IQ 已實作（`templates/configmap.yaml`＋seed initContainer→emptyDir，不用 subPath；IQ 集群實測渲染 mode 420 正常）——STATUS-tenant-stack.md 原標 ❌ 已更新。
- **docker.sock→私有 dind**：✅ IQ 已實作（服務級 `dockerSocket: true`→privileged sidecar、unix socket emptyDir 共享、不暴露 2375/2376 TCP、Job＋dockerSocket 直接 fail；`dind.digest`／`imagePullSecrets`／`tier`／`runtimeClassName` 已補作）——原標 ❌ 已更新。
- 殘留：集群實測（共用卷同節點同時读写、dind 端到端）受阻 Lab 中斷；**dind 的 ECR 鏡像倉尚缺**（平台需建倉推送 docker:27-dind 含 digest——非 chart 可修，HF 查證 10 個鏡像前綴無 dind）。

### 1.60 堆疊的網路 — chart 層全部實作（矩陣「未做」已過時）
- networks→NetworkPolicy（同網路才互通）／extraServiceNames／堆疊預設不互通（`allowTenantStacks: false`）：✅ 既有。
- **network_mode: service:<名稱>→同一 Pod**：✅ AN 已實作（`networkMode: service:<名稱>` sidecar 併 Pod；sidecar 不支援 dependsOn／mode: job、引用不存在目標 fail）——原標 ❌ 已更新。
- 殘留：集群连通性實測 [待實測]；`networkpolicy-networks.yaml` 尚無 unittest 断言（仅 helm template 冒烟，已記於 VERIFY 文件）。

### 1.61 堆疊 namespace 與配額 — chart 層完成
- `t-<tenant>--<stack>` ns＋租戶標籤／PSA／ResourceQuota／LimitRange／`maxServices: 10` 超過即 fail：✅ 既有（quota 數值【推定】佔位、由 portal-api 注入屬設計）。
- portal-api 檢查租戶總量：➖ 屬 1.53（hwyuan-portal/backend），不在本包範圍。
- 准入政策端到端生效：⚠️ Kyverno／VAP／Calico GNP 政策本身不在本 chart；需集群實測 → Lab 中斷受阻。

### traefikNamespaces 預設值判定（NG §四.3「留待 IQ 後」、G 移交項）→ **判定維持 `[traefik]`，不改值**
- G／NG 記載「預設 `[traefik]` 與集群實際不符（rke2-traefik 在 kube-system）」。
- 复核查證：gitops `platform/traefik` 與 `platform/traefik-security` 均落在 **ns traefik**（`namespace.yaml` 明寫 `name: traefik`；BN／DL 2026-12-16 部署記錄）→ 平台設計的 ingress 位置就是 ns traefik，chart 預設與平台一致；rke2-traefik 是 RKE2 內建的另一套 Traefik。
- 处置：不改預設（改 `[kube-system]` 會放行 kube-system 任意 Pod 進堆疊、且與平台 gitops 設計脱節）；改为在 values 註解＋README 明示集群驗收覆寫方式 `--set networkPolicy.traefikNamespaces={kube-system}`（`lab/STACK-TEST.md` 已示範）。此即 NG 残留的 closes-with-evidence 处理。

## 二、修改檔案（全部於 hwyuan-charts/**，另加本檔）
| 檔案 | 變更 |
|---|---|
| `charts/stack/values.yaml` | `dependencyWait.image` 預設→平台 ECR busybox@digest（含證據註解）；`traefikNamespaces` 判定＋覆寫指引註解 |
| `charts/stack/Chart.yaml` | version 0.3.0→**0.3.1**（patch：渲染輸出變更） |
| `charts/stack/tests/stack_test.yaml` | initContainer image 断言同步新預設；`helm.sh/chart`→stack-0.3.1 |
| `charts/stack/tests/stack_iq_test.yaml` | `helm.sh/chart`→stack-0.3.1 |
| `charts/stack/README.md` | values 表 2 列更新；新增「0.3.1（WORKPKG-OA）」節 |
| `charts/stack/examples/default.yaml` | 头部註明映像為渲染佔位（仅 helm template 冒烟；實deploy 由 portal-api 注入 ECR 參照，G 移交項） |
| `charts/STATUS-tenant-stack.md` | 1.59×2＋1.60×1「❌未做」→✅（chart 層，AN／IQ 依據）；交付清單補 configmap.yaml／tests／README／VERIFY-UNITTEST；未解決事項 #4、#6 更新；頂部加 OA 註記 |
| `charts/VERIFY-UNITTEST-STACK.md` | 新增「WORKPKG-OA 复验」節（三 chart 現況＋限制更正） |
| `docs/WORKPKG-OA.md` | 本檔 |

未動：`STATUS-MATRIX.md`（禁改）、tenant／generic-app chart（无缺口）、hwyuan-gitops／portal／operators（範圍外）。

## 三、驗證（本機，無集群依赖）
- `helm lint charts/stack --strict` → **0 failed**
- `helm unittest`：stack **4 suites／36 PASS**；tenant 1／**35 PASS**；generic-app 16／**59 PASS**（含 5 snapshots）
- `helm template s-demo -f examples/default.yaml` → exit 0；渲染 `wait-for-deps` 映像＝新預設 ECR 參照
- `helm template s-cycle -f examples/cycle.yaml` → exit 1（循環依賴拒，預期）
- 残留引用扫描：`wait-toolbox`／`stack-0.3.0` 仅存於歷史記錄檔（VERIFY-tenant-stack.md 舊渲染輸出）與本次「原佔位不存在」说明註解，無功能性残留

## 四、殘留／移交
1. **集群實測項**（Lab 恢复後）：1.58 Argo wave 門控、1.59 共用卷同節點同時读写＋dind 端到端、1.60 sidecar 连通性、1.61 准入端到端。`lab/STACK-TEST.md` 已有完整.values 与指令；若以 rke2-traefik 為 ingress 需覆寫 `traefikNamespaces={kube-system}`。
2. **平台側待建倉**：dind 鏡像倉（docker:27-dind 含 digest）→ 建好後填 `dind.digest`；專職 wait-toolbox 倉 → 建好後再替換 `dependencyWait.image` 預設。
3. **`dependencyWait.image` 預設的查證限制**：本次 AWS CLI token 已失效（UnrecognizedClientException），无法实时核对 ECR；新預設以 WORKPKG-HF（集群實測 admitted＋Running）与 WORKPKG-IQ（查證倉內容）之文件證據為據。若 library-nginx 倉內容其後被改动，需复验该 digest。
4. **1.58 generic-app 共用範本**（library chart／子 chart）：留主代理裁決（NG 同判定），本包未擅改。
5. portal-api 租戶總量檢查：屬 1.53。