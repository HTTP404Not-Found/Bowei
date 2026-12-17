# stack chart

hwyuan.uk 的 docker-compose 堆疊部署 chart。將 compose-converter 產生的服務定義，算繪成 Kubernetes 資源：逐服務 Deployment／Job＋同名 headless Service、depends_on → Argo CD sync wave、具名卷 → PVC、自訂 networks → NetworkPolicy，並配置在 `t-<tenant>--<stack>` namespace。

> 任務對應：1.58（depends_on → sync wave）、1.59（具名卷 → PVC、單檔 ConfigMap＋volume-seed、/var/run/docker.sock → 私有 dind sidecar）、1.60（自訂 networks → NetworkPolicy、network_mode: service → 同 Pod）、1.61（namespace／ResourceQuota／服務上限）。

## 快速上手

```bash
# 渲染範例（db＋cache＋web 三服務）
helm template s-demo charts/stack -f charts/stack/examples/default.yaml

# 負例：循環依賴應在算繪時 fail
helm template s-cycle charts/stack -f charts/stack/examples/cycle.yaml
```

`tenant` 與 `stack` 為必填；留空時本 chart 算繪不出任何資源（方便 `helm lint`／`--dry-run`）。

## Values 欄位

| 欄位 | 型別 | 預設 | 說明 |
|---|---|---|---|
| `tenant` | string | `""` | 必填：租戶 ID |
| `stack` | string | `""` | 必填：堆疊名稱，決定 namespace `t-<tenant>--<stack>` |
| `name` | string | `""` | 覆寫 namespace 名稱（不填則用上方組法） |
| `maxServices` | int | `10` | 每個堆疊服務上限，超過時模板 fail（見「限制」） |
| `resourceQuota.enabled` | bool | `true` | 是否建立 ResourceQuota |
| `resourceQuota.hard` | map | cpu 4／mem 8Gi 等 | ResourceQuota 上限，由 portal-api 依方案注入 |
| `limitRange.enabled` | bool | `true` | 是否建立 LimitRange |
| `limitRange.default` / `defaultRequest` | map | default cpu "1"／mem 1Gi；defaultRequest cpu 100m／mem 128Mi | 容器預設資源上限與請求。值必須是 flat 資源標量（cpu、memory），不可巢狀 {requests, limits}（LimitRange API schema；舊版巢狀寫法模板會展平，見 WORKPKG-BD） |
| `podSecurity.enforce` / `audit` / `warn` | string | `privileged` | namespace 的 Pod Security Admission 等級 |
| `networkPolicy.enabled` | bool | `true` | 是否建立基準 NetworkPolicy |
| `networkPolicy.traefikNamespaces` | list | `[traefik]` | 可叫用 ingress 的 namespace（平台 Traefik 在 ns traefik；集群 rke2-traefik 在 kube-system，驗收時需覆寫，見 0.3.1 節） |
| `networkPolicy.kubeSystemNamespace` | string | `kube-system` | DNS 放行來源 |
| `networkPolicy.egressInternetCIDRs` | list | `[0.0.0.0/0]` | 出站網際網路放行 CIDR |
| `networkPolicy.allowSameNamespace` | bool | `true` | 基準同 namespace 互通；自訂網路隔離優先時設 `false` |
| `networkPolicy.allowTenantStacks` | bool | `false` | `true`＝允許同租戶的堆疊互通（預設堆疊之間不互通） |
| `dependencyWait.image` | string | 平台 ECR busybox 鏡像含 digest（全文見 values.yaml） | depends_on 等待用 initContainer 映像；0.3.1 起預設為平台 ECR 實存參照（原佔位 wait-toolbox 不存在，WORKPKG-AW 問題 C；HF 實測 admitted＋Running） |
| `dind.repository` / `dind.tag` | string | `docker` / `27-dind` | `dockerSocket: true` 啟用之私有 dind sidecar 映像（1.59） |
| `dind.resources` | map | requests cpu 100m／mem 128Mi；limits cpu 1／mem 1Gi | dind sidecar 資源（自動補 ephemeral-storage 1Gi／4Gi） |
| `runtimeClassName` | string | `""` | 選填：Pod runtimeClassName（如 `kata`；共享池的 privileged dind 必须，叢集 VAP 約束）；留空不渲染 |
| `volumes` | map | `{}` | 具名卷 `{ <名稱>: { size, storageClass } }` → 每堆疊各建 PVC |
| `networks` | map | `{}` | 自訂網路 `{ frontend: {} }` → NetworkPolicy「只有同網路服務互通」 |
| `services` | map | `{}` | 服務定義，見下表 |

### `services.<名稱>` 欄位

| 欄位 | 說明 |
|---|---|
| `image.repository` / `image.digest` / `image.tag` | 映像參照；有 `digest` 用 digest，否則 `repository:tag`（缺 tag 用 `latest`） |
| `ports` | `{ name, containerPort, protocol }` 清單 |
| `networks` | 所屬自訂網路清單 |
| `volumes` | `{ name, mountPath }` 清單，name 須存在於 top-level `volumes` |
| `env` | 環境變數清單（範例值僅佔位，production 由 Secrets Manager 注入） |
| `resources` | requests／limits；自動補 `ephemeral-storage` 預設（1Gi／4Gi） |
| `mode` | `service`（預設，Deployment）或 `job`（Job） |
| `extraServiceNames` | aliases／links／container_name 的額外 headless Service 名稱 |
| `secrets` | 既有 Secret 名稱清單，掛在 `/run/secrets/<名稱>`（Secret 由 portal-api 建立） |
| `dependsOn` | 依賴清單：列（字串，condition 預設 `service_started`）或 map（可附 `condition`） |
| `configFiles` | 單檔清單 `{ name, path, content, mode? }` → 每服務一個 `<服務>-config-files` ConfigMap；由 volume-seed initContainer（服務映像本身）先保留映像原父目錄內容、再將檔案內容拷入 emptyDir 掛到目標父目錄（不用 subPath；Kata 不支援 subPath）；單檔 ≤ 1 MiB，`path` 須為絕對路徑且不得含 `..`，`mode` 須為八進位字串（1.59） |
| `networkMode` | `"service:<名稱>"` 字串或 `{ service: <名稱> }` map → 同 Pod 側車模式（1.60）：sidecar 不單獨產生 Deployment／Service／Job，與目標服務共用 network namespace；sidecar 不支援 `dependsOn` 與 `mode: job` |
| `dockerSocket` | bool，預設 `false` → Pod 內加私有 dind sidecar，unix socket 掛到 `/var/run/docker`（compose `/var/run/docker.sock` 掛載的等價實作），服務容器自動得到 `DOCKER_HOST` 環境變數；不暴露 2375/2376 TCP；僅 Deployment 服務支援（1.59） |

## examples/

| 檔案 | 內容 |
|---|---|
| `default.yaml` | 正例：db＋cache＋web 三服務堆疊，展示 depends_on → sync wave 與 initContainer、具名卷 `db-data` → PVC、`frontend`／`backend` 自訂網路 → NetworkPolicy、`extraServiceNames`（redis-primary）、namespace `t-alice--blog`，且 `allowSameNamespace: false` 走自訂網路隔離 |
| `cycle.yaml` | 負例：web ↔ db 互相依賴，`helm template` 應直接 fail，用來驗證循環依賴偵測 |

## depends_on → sync wave（1.58）

- wave 由 `dependsOn` 拓撲計算：無依賴＝wave 1；每個依賴的 wave＋1，取最大值。
- 另加 initContainer 等待依賴服務有 Ready 端點（`dependencyWait.image`），Pod 重啟時也有效。
- `condition: service_completed_successfully` 的依賴會把該依賴轉成 Job。
- 循環依賴被拒絕：算繪遞迴深度超過服務數即 `fail`。

## volume-seed 與 dind sidecar（1.59）

- **volume-seed**：`configFiles` 不经 ConfigMap `items` 直接掛載，而是加一個 `seed-<服務>-<n>` initContainer（用服務映像本身），先將映像原父目錄內容拷入 emptyDir（保留映像原有檔案），再疊上 ConfigMap 內容，最後掛到目標父目錄——等價 compose 單檔掛載語義，避免 `items` 直掛父目錄會蓋掉映像原內容的問題；不用 subPath（Kata 不支援）。
- **dind**：`dockerSocket: true` 時 Pod 加 privileged `dind` sidecar（`--host=unix:///var/run/docker/docker.sock`），socket 以 emptyDir（`dind-socket`）Pod 內共享、daemon 資料目錄 `dind-lib`（emptyDir）；服務容器自動注入 `DOCKER_HOST`。全程不暴露 2375/2376 TCP。
- **runtimeClassName**：共享池（tier=shared）部署 privileged dind 時须设 `runtimeClassName: kata`（叢集 VAP `tenant-runtimeclass-and-nodes`／`tenant-host-isolation` 約束）。

## 限制

- **每個堆疊最多 10 個服務**（`maxServices`，可調整但建議保持）；超過時模板直接 fail。
- `dependsOn` 不得形成循環；引用不存在的服務也會 fail。
- 堆疊之間預設不互通，需同租戶堆疊互通時設 `networkPolicy.allowTenantStacks: true`。
- 本 chart 不對租戶字串使用 `tpl`（避免樣板注入），與 generic-app 同一約定。
- 同一具名卷被堆疊內多個服務共用時，相關 Pod 會標上 `platform.hwyuan.uk/vol-<名稱>` 標籤並以 podAffinity（`kubernetes.io/hostname`，required）排在同一節點，避免 PVC 跨節點 attachments 問題 [待實測]（1.59）。
- `networkMode: service:<名稱>` 的 sidecar 與目標服務同 Pod（共用 network namespace＝compose `network_mode: service:` 的等價實作）；sidecar 不支援 `dependsOn` 與 `mode: job`，引用不存在的目標服務會 fail（1.60）。
- volume-seed initContainer 以服務映像本身執行 `cp`，映像须含 `/bin/sh` 與 `cp`（busybox／coreutils 等）；無 shell 的映像（如 distroless）不支援 `configFiles` [待實測]。
- `dockerSocket` 的 dind sidecar 為 privileged，僅 Deployment 服務支援；Job 設定會直接 fail。
## 0.3.0 收尾補作（WORKPKG-IQ）
- `imagePullSecrets`：頂層陣列，渲染到 Deployment／Job 的 Pod spec（ECR 私有映像拉取所需；Secret 由 portal／平台建立）。
- `tier`：渲染 `platform.hwyuan.uk/tier` 標籤到 namespace（叢集 VAP tenant-host-isolation 以 tier＋runtimeClassName 判斷 privileged／dind 可行性）。
- `dind.digest`：設定後 dind sidecar 以 `repository@digest` 參照（tenant-images 准入政策要求 digest）。

## 0.3.1（WORKPKG-OA，2026-12-16）
- `dependencyWait.image` 預設改為平台 ECR 實存映像 `175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:b7f3d86d…e29f`（實為 busybox:1.36 linux/amd64：WORKPKG-HF 推送、集群實測 admitted＋1/1 Running；WORKPKG-IQ 查證倉內容）。原佔位 `platform-helpers/wait-toolbox:latest` 不存在（WORKPKG-AW 問題 C、NG 残留④）；平台建專職 wait-toolbox 倉後應再替換。
- `networkPolicy.traefikNamespaces` 預設維持 `[traefik]`：與平台 Traefik 位置一致（gitops `platform/traefik`＋`platform/traefik-security` 均在 ns traefik，WORKPKG-BN/DL）。集群另有 rke2-traefik（kube-system）——集群驗收以它為 ingress 時需 `--set networkPolicy.traefikNamespaces={kube-system}` 覆寫（WORKPKG-G／NG 移交，lab/STACK-TEST.md 已示範）。判定理由詳見 `docs/WORKPKG-OA.md`。
- `examples/default.yaml` 映像引用為渲染佔位（仅供 helm template 冒烟）；實際部署到 t-* ns 須用平台 ECR 鏡像前綴＋digest（VAP tenant-images 准入，實值由 portal-api 注入）。
