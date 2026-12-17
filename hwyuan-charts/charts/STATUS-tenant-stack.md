# STATUS — tenant／stack chart（任務 1.19、1.58–1.61）

日期：2026-12-16。chart 位置：`charts/tenant/`、`charts/stack/`（repo：`/home/ubuntu/hwyuan/hwyuan-charts`）。WORKPKG-OA（2026-12-16）更新：1.59／1.60 三個「未做」列已過時（WORKPKG-AN／IQ 已實作，stack chart 0.3.x），本檔已同步；逐項判定與殘留詳見 `docs/WORKPKG-OA.md`。
驗證記錄：`charts/VERIFY-tenant-stack.md`（helm lint 兩 chart 退出碼 0；helm template 各範例退出碼 0；循環依賴負例正確 fail）。
狀態圖例：✅ chart 層完成並通過 helm 驗證｜⚠️ 部分完成／需集群實測｜❌ 未做｜➖ 不在本 chart 範圍

## 1.19 tenant chart（S｜3h）

DoD 原文：namespace（PSA privileged）、ResourceQuota、LimitRange、〈介面定義 10〉修正後的網路政策；同 namespace 互通、DNS 解析、Traefik 入站都正常；IMDS 與 Pod／Service／VPC CIDR 被擋

| 項目 | 狀態 | 說明 |
|---|---|---|
| Namespace＋PSA privileged | ✅ | `templates/namespace.yaml`；enforce/audit/warn 皆 privileged（〈介面定義 10〉行 948） |
| ResourceQuota | ✅ | `templates/resourcequota.yaml`；數值為【推定】佔位，實際由 portal-api 依方案注入（1.53／1.11a） |
| LimitRange | ✅ | `templates/limitrange.yaml`；容器未声明 resources 時的預設值 |
| 網路政策：同 namespace 互通（入站＋出站） | ✅ | `templates/networkpolicy.yaml`（tenant-baseline） |
| 網路政策：DNS 解析（CoreDNS UDP/TCP 53） | ✅ | 同上，egress 規則 |
| 網路政策：Traefik 入站 | ✅ | 同上，ingress namespaceSelector（`traefikNamespaces` 可設） |
| 網路政策：網際網路出站 | ✅ | 同上，egress ipBlock |
| 阻 IMDS（169.254.0.0/16） | ⚠️ | `templates/globalnetworkpolicy.yaml`（Calico GNP deny）；k8s NetworkPolicy 無法表達 deny，故依〈介面定義 10〉分工由 GNP 實作。**GNP 語法需以 kubectl 對實際 Calico 版本實測**【推定】 |
| 阻 Pod／Service／VPC CIDR 往返 | ⚠️ | 同上（`deniedNets` 由 portal-api 依叢集注入）；需實測 |
| 同 namespace 互通、DNS、Traefik 入站「都正常」 | ⚠️ | chart 已产生規則；實際连通性需集群部署後驗證（1.19 DoD 的集群验收部分） |
| expose: tcp/udp 入站 | ➖ | 〈介面定義 10〉标明「chart 依應用產生」→ 屬 generic-app（1.24），不在本 chart |

## 1.58 stack chart 與部署順序（S｜4h）

DoD 原文：generic-app 拆出可重用的範本；stack chart 逐服務產生資源與同名 headless Service；depends_on 轉成 sync wave（循環依賴被拒）與等待依賴的 initContainer；service_completed_successfully 依赖轉成 Job；Argo CD 依 wave 部署，前一個 wave 未 Healthy 時不部署下一個

| 項目 | 狀態 | 說明 |
|---|---|---|
| generic-app 拆出可重用的範本 | ⚠️ | **偏離**：generic-app 正由另一子代理建中（任務範圍禁止碰），stack chart 採「等價實作」自帶 Deployment/Service/PVC 範本，未直接 import generic-app 範本。若需真正共用，應等 generic-app 完成後改為 library chart 依赖或子 chart【推定方案，待與主代理確認】 |
| 逐服務產生資源 | ✅ | `templates/deployment.yaml`（或 Job，見下）；含 enableServiceLinks: false、automountServiceAccountToken: false、ephemeral-storage 自動注入 |
| 同名 headless Service | ✅ | `templates/service.yaml`；clusterIP: None |
| depends_on → sync wave | ✅ | `stack.wave` helper 拓撲計算（wave = 1 + max(依赖 wave)）；範例實測 db/cache=1、web=2 |
| 循環依賴被拒 | ✅ | 递归深度超過服務數即 fail；負例 `examples/cycle.yaml` 實測退出碼 1 |
| 等待依賴的 initContainer | ✅ | wait-for-deps（nc/nslookup 探测依赖端口）；completed_successfully 依赖不等待（由 wave＋Job 语义处理） |
| service_completed_successfully → Job | ✅ | `stack.isJob` 自動偵測（或 `mode: job`）→ `templates/job.yaml`；實測 migrate→Job wave 1 |
| Argo CD 依 wave 部署 | ⚠️ | chart 已产生 `argocd.argoproj.io/sync-wave` annotation；「前 wave 未 Healthy 不部署下一 wave」是 Argo CD 行为，需集群实測 |

## 1.59 堆疊的卷與檔案（S｜4h）[待實測]

DoD 原文：具名卷 → PVC；共用同一具名卷的服務排在同一節點並能同時讀寫；壓縮檔內的單一檔案經 ConfigMap＋volume-seed 放到目標路徑（不用 subPath）；secrets 掛在 /run/secrets/<名稱>；/var/run/docker.sock 轉成私有 dind

| 項目 | 狀態 | 說明 |
|---|---|---|
| 具名卷 → PVC | ✅ | `templates/pvc.yaml`（top-level `volumes:` → 每堆疊各自 PVC） |
| 共用卷 → 同一節點 | ⚠️ | `stack.sharedVolumes` helper＋podAffinity（requiredDuringScheduling，topologyKey hostname）已实現在模板；「能同時讀寫」需集群實測（RWO＋同節點）[待實測] |
| 單一檔案 ConfigMap＋volume-seed | ✅ | 已实作（WORKPKG-AN／IQ）：`templates/configmap.yaml`＋seed initContainer 將單檔复制到目標路徑（emptyDir，不用 subPath）；集群实測渲染 mode 420 正常（IQ）；unittest 覆盖（AN／IQ suites） |
| secrets → /run/secrets/<名稱> | ✅ | 服务级 `secrets:` → 挂載既有 Secret 於 `/run/secrets/<名稱>`（readOnly）；Secret 本身由 portal-api 建立（chart 不存機密） |
| docker.sock → 私有 dind | ✅ | 已实作（WORKPKG-IQ）：服务级 `dockerSocket: true` → Pod 内 dind sidecar（privileged、unix socket 以 emptyDir 共享、不暴露 2375/2376 TCP）；Job 設定 dockerSocket 直接 fail；unittest 覆盖（IQ suite）。残留：dind 的 ECR 鏡像倉尚缺（平台需建倉推送 docker:27-dind 含 digest；`dind.digest`／`imagePullSecrets`／`tier`／`runtimeClassName` 已補作）；集群端到端实測 [待實測] |

## 1.60 堆疊的網路（S｜3h）

DoD 原文：自訂 networks 轉成 NetworkPolicy（只有同網路的服務互通）；aliases、links、container_name 建立額外的 headless Service；network_mode: service:<名稱> 併成同一個 Pod [待實測]；堆疊之間預設不互通，開啟設定後才可

| 項目 | 狀態 | 說明 |
|---|---|---|
| 自訂 networks → NetworkPolicy | ✅ | `templates/networkpolicy-networks.yaml`：每網路一政策，Pod 带 `platform.hwyuan.uk/network-<名稱>` 標籤，ingress/egress 只放行同網路 Pod（另保留 DNS＋網際網路出站）。注意：k8s NetworkPolicy 為允許列聯集語義，严格隔離时基准政策 `allowSameNamespace` 需設 false（模板註解已说明） |
| aliases/links/container_name → 额外 headless Service | ✅ | 服务级 `extraServiceNames:`（由轉換器 1.57 填入）→ 同 selector 的额外 headless Service；範例实測 `redis-primary` |
| network_mode: service:<名稱> → 同一 Pod | ✅ | 已实作（WORKPKG-AN）：`networkMode: service:<名稱>` → sidecar 与目標服务同 Pod（共享 network namespace＝compose `network_mode: service:` 等價実作）；sidecar 不支援 `dependsOn` 與 `mode: job`，引用不存在目標會 fail；unittest 覆盖（AN suite）；集群连通性实測 [待實測] |
| 堆疊之间預設不互通，开启後才可 | ✅ | `networkPolicy.allowTenantStacks`（預設 false）；true 时基准政策加同租戶 namespaceSelector 規則（入站＋出站） |

## 1.61 堆疊 namespace 與配額（S｜3h）

DoD 原文：t-<用戶>--<堆疊> namespace 帶租戶標籤；所有准入政策與預設網路政策照常生效；每個 namespace 有 ResourceQuota，portal-api 檢查租戶總量；每個堆疊最多 10 個服務 [待確認]

| 項目 | 狀態 | 說明 |
|---|---|---|
| t-<用戶>--<堆疊> namespace＋租戶標籤 | ✅ | `templates/namespace.yaml`：`t-<tenant>--<stack>`，带 `platform.hwyuan.uk/tenant` 標籤 |
| 准入政策與預設網路政策照常生效 | ⚠️ | namespace 带租戶標籤 → Kyverno／VAP／Calico GNP 选择器照常命中（1.16–1.19a 的정책本身不在本 chart）；實際生效需集群實測。stack chart 自带 PSA＋ResourceQuota＋LimitRange＋基準 NetworkPolicy |
| 每 namespace ResourceQuota | ✅ | `templates/resourcequota.yaml`；數值【推定】佔位，由 portal-api 注入 |
| portal-api 檢查租戶總量 | ➖ | 属 portal-api（1.53），不在 chart 範围 |
| 每堆疊最多 10 個服務 [待確認] | ✅ | `maxServices: 10`，超過時模板 fail（values 與模板註解已标明 [待確認]） |

## 交付檔案清单

- `charts/tenant/`：Chart.yaml、values.yaml、examples/default.yaml、templates/{_helpers.tpl, namespace.yaml, resourcequota.yaml, limitrange.yaml, networkpolicy.yaml, globalnetworkpolicy.yaml}
- `charts/stack/`：Chart.yaml（0.3.1）、values.yaml、README.md、examples/{default.yaml, cycle.yaml}、templates/{_helpers.tpl, namespace.yaml, resourcequota.yaml, limitrange.yaml, networkpolicy.yaml, networkpolicy-networks.yaml, configmap.yaml, pvc.yaml, service.yaml, deployment.yaml, job.yaml}、tests/{stack_test.yaml, stack_an_test.yaml, stack_bd_test.yaml, stack_iq_test.yaml}
- `charts/STATUS-tenant-stack.md`（本檔）、`charts/VERIFY-tenant-stack.md`、`charts/VERIFY-UNITTEST-STACK.md`

## 未解決／需確認事項

1. **1.58「generic-app 拆出可重用的範本」**：stack chart 目前為等價實作（未共用 generic-app 範本，因 generic-app 由另一子代理建中、範圍禁止碰）。是否改为 library chart／子 chart 依赖，待 generic-app 完成後由主代理決定。
2. **Calico GNP 語法【推定】**：`namespaceSelector` 表示式（`platform.hwyuan.uk/tenant == 'alice'`）与 GNP egress 規則欄位需以 kubectl 對實際 Calico 版本實測（與计划「實作時以 kubectl 實測」約定一致）。
3. **集群验收項**：同 namespace 互通／DNS／Traefik 入站连通性、IMDS 与 CIDR 实际被挡、Argo CD wave 行为、共用卷同节点读写——均需集群部署后验证。
4. **1.59／1.60 子項已实作（WORKPKG-AN／IQ；WORKPKG-OA 2026-12-16 对照更新，原「未做」記載過時）**：ConfigMap＋volume-seed 單檔挂載、docker.sock→私有 dind、network_mode: service 併 Pod 均完成 chart 層並有 unittest 覆盖。残留：集群實測（共用卷同節點同時读写、dind 端到端、sidecar 连通性）——Lab 2026-12-16 19:26 中斷，待恢复後重测；dind 的 ECR 鏡像倉尚缺（平台需建倉推送含 digest）。
5. **ResourceQuota 數值**为【推定】佔位，實際由 portal-api 依方案（1.11a）注入。
6. ~~`dependencyWait.image` 為佔位值~~ → **已修（WORKPKG-OA）**：預設改为平台 ECR 實存 busybox:1.36（amd64）含 digest 參照（HF 集群實測 admitted＋Running；IQ 查證倉內容）；repo 名與內容不符屬 HF 鏡像倉現況，平台建專職 wait-toolbox 倉後應再替換。
