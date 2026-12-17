# 工作包 G：hwyuan-charts tenant-stack（WORKPKG-G）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 產生日期：2026-12-16（Asia/Taipei）。依據：`docs/WORK-BREAKDOWN-REMAIN.md` G 節（6 項、19h）、`plan/docs/tasks.md`（1.19／1.19a：行 154–157；1.58–1.61：行 268–275）、`hwyuan-charts/charts/STATUS-tenant-stack.md`、`charts/VERIFY-tenant-stack.md`、`charts/VERIFY-UNITTEST-STACK.md`。
> 範圍聲明：repo 端盤點與 helm 驗證已執行完成；集群端（helm install 至新 ns `pkg-g` 驗証） attempted 但 **API server 不穩／不可達 → BLOCKED**，未建立任何資源、未觸碰現有 namespace。
> 全域限制：本檔不得含金鑰、憑據、token 內容。

## 總覽（6 項）

| # | 任務 | 工时 | repo 端狀態 | 集群端狀態 | 主要缺口 |
|---|---|---|---|---|---|
| 1.19 | tenant chart | 3h | ✅ chart 層完成（lint／template／unittest 18 case 全過） | ❌ BLOCKED | DoD 集群驗收：同 ns 互通、DNS、Traefik 入站连通性；IMDS 與 Pod／Service／VPC CIDR 被擋 |
| 1.19a | Calico GlobalNetworkPolicy | 2h | ⚠️ GNP 模板已存在（tenant chart `globalnetworkpolicy.yaml`）；語法屬【推定】 | ❌ BLOCKED＋環境偏差 | 現況 CNI 為 **canal 非 Calico**；GNP CRD 虽存在但 felix 是否實作 enforcement 未測；待 0.25 決策 |
| 1.58 | stack chart 部署順序 | 4h | ✅ chart 層完成（sync wave、wait-for-deps initContainer、Job 轉換、循環依賴拒绝；unittest 14 case） | ❌ BLOCKED | Argo CD「前 wave 未 Healthy 不部署下一 wave」需集群＋Argo CD（未裝）；與 generic-app 共用範本為「等價實作」偏離 |
| 1.59 | 堆疊的卷與檔案 | 4h | ⚠️ 部分：具名卷→PVC ✅、secrets→`/run/secrets/<名稱>` ✅、共用卷 podAffinity 已实現【待實測】；volume-seed 單檔挂載 ❌（属 1.57／1.22）、docker.sock→dind ❌（属 1.23） | ❌ BLOCKED | 共用卷同節點同時讀寫實測 |
| 1.60 | 堆疊的網路 | 3h | ⚠️ 部分：networks→NetworkPolicy ✅、extraServiceNames（aliases／links／container_name）✅、`allowTenantStacks` 預設不互通 ✅；`network_mode: service:<名稱>` 併 Pod ❌ 未做 | ❌ BLOCKED | 严格隔離語義（k8s NetworkPolicy 為允許列聯集）實測 |
| 1.61 | 堆疊 namespace 與配額 | 3h | ✅ chart 層完成（`t-<tenant>--<stack>` ns＋租戶標籤、ResourceQuota、`maxServices: 10` 超過即 fail） | ❌ BLOCKED | 准入政策與預設網路政策「照常生效」需集群實測；quota 數值為【推定】佔位（由 portal-api 注入，1.53） |

統計：repo 端——chart 層完成 3（1.19、1.58、1.61）、部分完成 2（1.59、1.60）、GNP 模板就绪但語法【推定】1（1.19a）。集群端——6 項全 BLOCKED（見下節）。

---

## 本機驗證記錄（2026-12-16 重跑，repo 端）

| 指令 | 結果 |
|---|---|
| `helm unittest charts/tenant charts/stack` | **32 passed / 32 total**（tenant 18 case＋stack 14 case；2 suites passed） |
| `helm lint charts/tenant charts/stack` | 退出碼 0，2 chart(s) linted, 0 failed |
| `helm template t-demo charts/tenant -f examples/default.yaml` | 退出碼 0，產出 5 個資源（Namespace／ResourceQuota／LimitRange／NetworkPolicy／GlobalNetworkPolicy） |
| `helm template s-demo charts/stack -f examples/default.yaml` | 退出碼 0，產出 14 個資源（含 wave annotation、headless Service、PVC、每網路 NetworkPolicy） |
| `helm template s-cycle charts/stack -f examples/cycle.yaml`（負例） | 退出碼 1——循環依賴正確被拒 |

既有記錄：`charts/VERIFY-tenant-stack.md`、`charts/VERIFY-UNITTEST-STACK.md`（2026-12-16）。逐項明細見 `charts/STATUS-tenant-stack.md`。

---

## 集群驗証（BLOCKED）

**預計做法**（原訂步骤，留待集群恢復後執行）：

1. `helm install pkg-g-tenant charts/tenant --set tenant=pkgg --set name=pkg-g`——以 `name` 覆寫讓 tenant chart 資源落在新 ns `pkg-g`（GNP `enabled: true`，deniedNets 含 169.254.0.0/16）。
2. `helm install pkg-g-stack charts/stack`——真實映像（`busybox:1.36`、`redis:7-alpine`，先前 IMG-COMPAT 已證可拉取）＋ `dependencyWait.image` 覆寫為 busybox；驗證 sync wave、wait-for-deps、`service_completed_successfully`→Job、PVC Bound、`redis-primary` 額外 headless Service、每網路 NetworkPolicy。
3. 探測：test pod DNS 解析、IMDS（169.254.169.254）連通性（測 GNP deny）、ResourceQuota 拒绝（如 `pods: "2"` 後建第三個 pod 應被拒）。
4. 驗證後 `helm uninstall` 並刪除自建 ns（不動現有資源）。

**實際執行情況與證據**：

- 會話初期（約 06:55）API 可連：4 節點皆 Ready；但 `ip-172-31-38-199` **DiskPressure=True**、控制節點 `ip-172-31-8-178` 带 `node.kubernetes.io/disk-pressure:NoSchedule` taint；全集群 **833–1061 個 Evicted pod** 殘骸（與 WORKPKG-S 記錄的磁碟阻塞一致）。
- CNI 為 **rke2-canal**（4 個 `rke2-canal` pod Running），**非 Calico**——但 `globalnetworkpolicies.crd.projectcalico.org` 等 Calico CRD 已存在（rke2-canal 附帶安裝），故 GNP 資源「apply 會被 API 接收」，enforcement 是否生效需實測（1.19a 偏差點）。
- Traefik 為 `rke2-traefik`，位于 **kube-system**（非 `traefik` ns）——集群驗收時 `networkPolicy.traefikNamespaces` 需 set 為 `{kube-system}`。
- 其後所有 `kubectl` 呼叫逾時：`dial tcp 44.247.27.229:6443: i/o timeout`，**跨約 5 分鐘重試 7 次全部 exit=124**（含 `get nodes`、`get ns`、`get --raw /readyz`）。
- **結論：集群不健康 → 集群端驗証 BLOCKED**。未建立 ns `pkg-g`、未安裝任何 helm release、未刪改任何現有資源。

---

## 逐項狀態與缺口

### 1.19 tenant chart（3h）
- **DoD**：namespace（PSA `privileged`）、ResourceQuota、LimitRange、〈介面定義 10〉修正後的網路政策；同 namespace 互通、DNS 解析、Traefik 入站都正常；IMDS 與 Pod／Service／VPC CIDR 被擋。
- **repo 端**：✅ `charts/tenant/` 齊備——`namespace.yaml`（enforce／audit／warn 皆 privileged）、`resourcequota.yaml`、`limitrange.yaml`、`networkpolicy.yaml`（tenant-baseline：同 ns 互通＋DNS（kube-system UDP/TCP 53）＋Traefik 入站＋網際網路出站 ipBlock）、`globalnetworkpolicy.yaml`（deny 項）。unittest 18 case 過。
- **集群端**：❌ BLOCKED——「都正常」与「被擋」属连通性実測，需集群恢復後執行上節步骤 1＋3。
- **備註**：ResourceQuota 數值為【推定】佔位，實際由 portal-api 依方案注入（1.53／1.11a）。

### 1.19a Calico GlobalNetworkPolicy（2h）
- **DoD**：全域拒绝 `169.254.0.0/16`；依 namespace 信任等級标签拒绝 TCP 25／465／587 與 UDP 放大埠；租戶政策無法覆蓋。
- **repo 端**：⚠️ GNP 模板已写於 tenant chart（`order: 100`、`types: [Egress]`、`namespaceSelector: platform.hwyuan.uk/tenant == '<tenant>'`、deny 169.254.0.0/16＋TCP 25/465/587＋UDP 放大埠〔19、123、137、138、1900、5353、11211，【推定】清單〕＋基準 Allow）。`namespaceSelector` 表示式語法属【推定】，需 kubectl 對實際 Calico 版本実測。
- **集群端**：❌ BLOCKED＋**環境偏差**——WORK-BREAKDOWN G 節明示「1.19a 需真 Calico（現況 canal，見 0.25）」「若 canal 環境則先記偏差、待 0.25 決策」。本集群確為 canal；Calico CRD 虽在，felix 對 GNP 的 enforcement 未驗證。**記偏差，待 0.25（CNI 決策）後実測。**

### 1.58 stack chart 與部署順序（4h）
- **DoD**：generic-app 拆出可重用的範本；逐服務產生資源與同名 headless Service；`depends_on`→sync wave（循環依赖被拒）＋等待依赖的 initContainer；`service_completed_successfully`→Job；Argo CD 依 wave 部署。
- **repo 端**：✅（除第一項）——`stack.wave` 拓撲計算（無依赖＝1）、`stack.isJob` 自动偵測、`wait-for-deps` initContainer（`nc -z`／`nslookup`）、負例 `examples/cycle.yaml` 退出碼 1（本次重跑確認）。unittest 14 case 過。
- **集群端**：❌ BLOCKED——Argo CD wave 行為需集群＋Argo CD（现集群未裝 Argo CD）。
- **偏離記載**：「generic-app 拆出可重用的範本」未做——generic-app 由另一子代理建中（範圍禁止碰），stack chart 採等價實作自帶範本；是否改 library chart／子 chart 依赖待 generic-app 完成後由主代理決定（STATUS-tenant-stack.md 未解決事項 1）。

### 1.59 堆疊的卷與檔案（4h）[待實測]
- **DoD**：具名卷→PVC；共用卷同節點同時讀寫；壓縮檔單檔經 ConfigMap＋volume-seed 挂載（不用 subPath）；secrets→`/run/secrets/<名稱>`；docker.sock→私有 dind。
- **repo 端**：⚠️ 部分——PVC ✅（`templates/pvc.yaml`）；共用卷→podAffinity（requiredDuringScheduling，topologyKey hostname）已实現模板【待集群實測】；secrets 挂載 ✅（readOnly，Secret 本体由 portal-api 建立，chart 不存機密）。**未做**：volume-seed 單檔挂載（属 1.57 compose-converter／1.22）、docker.sock→dind（属 1.23）——非本 chart 職責範囲。
- **集群端**：❌ BLOCKED——「同時讀寫」需 RWO＋同節點実測。

### 1.60 堆疊的網路（3h）
- **DoD**：自訂 networks→NetworkPolicy（只有同網路服务互通）；aliases／links／container_name→額外 headless Service；`network_mode: service:<名稱>` 併成同一 Pod [待實測]；堆疊之間預設不互通。
- **repo 端**：⚠️ 部分——`networkpolicy-networks.yaml`（每網路一政策，pod 带 `platform.hwyuan.uk/network-<名稱>` 标签，保留 DNS＋網際網路出站）✅；`extraServiceNames:` →額外 headless Service ✅（範例 `redis-primary`）；`networkPolicy.allowTenantStacks` 預設 false ✅。**未做**：`network_mode: service` 併 Pod（需 sidecar 机制，留待轉換器／generic-app 对齊）。
- **集群端**：❌ BLOCKED——注意 k8s NetworkPolicy 為允許列聯集語義，严格隔離时基准政策 `allowSameNamespace` 需設 false（範例已示範），实际隔離效果需集群実測。

### 1.61 堆疊 namespace 與配額（3h）
- **DoD**：`t-<用戶>--<堆疊>` namespace 帯租戶标签；准入政策與預設網路政策照常生效；每 namespace 有 ResourceQuota（portal-api 檢查租戶總量）；每堆疊最多 10 個服务 [待確認]。
- **repo 端**：✅——`stack.nsName` 産生 `t-<tenant>--<stack>`＋`platform.hwyuan.uk/tenant` 标签；`resourcequota.yaml` ✅（數值【推定】佔位）；`maxServices: 10` 超過時模板 fail ✅。portal-api 檢查租戶總量属 1.53（➖不在 chart 範囲）。
- **集群端**：❌ BLOCKED——「准入政策照常生效」需集群（且 Kyverno／VAP 現况亦受磁碟阻塞影響，見 WORKPKG-S）。

---

## 本次盤點新發現（集群恢復後需处理）

1. **`dependencyWait.image` 預設值為不存在之佔位**（`platform-helpers/wait-toolbox:latest`）——集群 install 若不覆寫必致 wait-for-deps initContainer `ImagePullBackOff`；production 需換成平台 ECR 快取映像（含 digest，准入政策要求）。
2. **stack examples 映像為 ECR 佔位 digest**（`sha256:0000…`）——集群驗收需以真實映像（如 `busybox:1.36`、`redis:7-alpine`）覆寫 `image.repository`／`tag`。
3. **`traefikNamespaces` 預設 `[traefik]` 与本集群不符**（rke2-traefik 在 kube-system）——集群驗收需 `--set networkPolicy.traefikNamespaces={kube-system}`；production 部署時需与平台 Traefik 位置對齊。
4. **集群磁碟阻塞連鎖**：DiskPressure（1 節點）＋控制節點 taint＋833+ Evicted pod 殘骸导致 API 不稳——与 WORKPKG-S 3.1 BLOCKED 同源；集群恢復前所有集群端 DoD 无法回填。

## 下一步（集群恢復後，依序）

1. 重跑上節「預計做法」步骤 1–4（ns `pkg-g`＋`t-pkgg--demo`，真实映像，验後清理自建資源）。
2. 回填 `charts/STATUS-tenant-stack.md` 之 ⚠️ 項（连通性、共用卷读写、wave 行為）。
3. 1.19a：記 canal 偏差，待 0.25 CNI 決策後以真 Calico 実測 GNP enforcement（含 `namespaceSelector` 語法）。
4. 1.58 第一項（generic-app 共用範本）与 1.59／1.60 未做子項：由主代理排入 generic-app（H 包）／compose-converter（J 包）完成後处理。
