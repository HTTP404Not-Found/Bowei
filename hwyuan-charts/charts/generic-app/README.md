# generic-app

hwyuan.uk 容器租借平台的通用租戶應用 chart。將映像 metadata（由 image-inspector 解析出的 `docker run` 語義）轉為 Kubernetes 工作負載，依 `mode` 渲染 Deployment、StatefulSet、Job、CronJob 及附屬資源（Service、PVC、HPA、PDB、NetworkPolicy、IngressRoute、ServersTransport 等）。

欄位語義依 `architecture.md`〈App Application 範例〉（valuesObject）與〈generic-app chart 會產生的資源〉；全部欄位受 `values.schema.json` 約束。本 chart 不對租戶字串使用 `tpl`（避免樣板注入）。

## 快速使用

```bash
# 渲染（dry-run，不部署）
helm template my-release ./charts/generic-app -f my-values.yaml

# 用內建範例渲染
helm template nginx ./charts/generic-app -f charts/generic-app/examples/basic.yaml

# Lint 與 schema 驗證
helm lint ./charts/generic-app -f my-values.yaml

# 實際部署（透過平台 API 送出的正式流程）
helm upgrade --install my-release ./charts/generic-app -f my-values.yaml -n tenant-<租戶>
```

## Values 參數參考

### 基本模式

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `mode` | string | `service` | `service` \| `job` \| `cronjob` \| `interactive`；決定渲染的工作負載類型 |
| `tier` | string | `shared` | `shared` \| `dedicated`；准入政策用，chart 只記錄 |
| `os` | string | `linux` | `linux` \| `windows`；windows 為 Phase 2，僅 `tier: dedicated` |
| `schedule` | string | `""` | `mode: cronjob` 必填（Cron 格式） |
| `replicas` | int | `1` | `mode: interactive` 時強制 1 |
| `hostname` | string | `""` | `mode: service` 且 `expose: http` 時的 Host 規則 |
| `runtimeClassName` | string | `""` | `os: windows` 時建議 `windows-2022` |
| `fsGroup` | int/null | `null` | persistent 卷建議設置（如 postgres 的 999） |

### image

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `image.repository` | string | `""` | 必填；平台快取或 `tenants/<租戶>/` 前綴 |
| `image.digest` | string | `""` | 建議以 digest 參照（准入政策要求） |
| `image.tag` | string | `""` | digest 為空時使用；留空則 `:latest` |

### docker run 參數對應（介面定義 4）

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `command` | list | `[]` | 覆寫 ENTRYPOINT；空 = 沿用映像 |
| `args` | list | `[]` | 覆寫 CMD；空 = 沿用映像 |
| `workingDir` | string | `""` | 工作目錄 |
| `user` | string | `""` | `"uid"` 或 `"uid:gid"`；使用者名需先轉成 UID |
| `stdin` / `tty` | bool | `false` | 對應 `docker run -i` / `-t` |
| `restartPolicy` | string | `Always` | job／cronjob 為 `OnFailure` 或 `Never` |
| `terminationGracePeriodSeconds` | int | `30` | Pod 終止緩衝秒數 |
| `stopSignal` | string | `""` | 来自映像 StopSignal；K8s PodSpec 無對應欄位，仅记录 |

### ports（多埠）

`ports` 為列表，`expose: http|tcp|udp|none`；没有 EXPOSE 的映像留空即可。

| 子欄位 | 說明 |
|--------|------|
| `name` / `containerPort` / `protocol` | 埠名、连接埠、`TCP` \| `UDP` |
| `expose` | `http` \| `tcp` \| `udp` \| `none` |
| `backendProtocol` | `http` \| `https` \| `h2c` \| `grpc`；`https` → 另建 ServersTransport CR |
| `timeouts` | `{read, idle}` → ServersTransport.forwardingTimeouts |

### healthcheck（→ readinessProbe；預設不設 livenessProbe）

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `healthcheck.source` | string | `none` | `image` \| `custom` \| `none`；none 或 test 為空 = 不設探針 |
| `healthcheck.test` | list | `[]` | 例：`["CMD", "curl", "-f", "http://localhost/"]` |
| `healthcheck.intervalSeconds` | int | `30` | → `periodSeconds` |
| `healthcheck.timeoutSeconds` | int | `5` | → `timeoutSeconds` |
| `healthcheck.retries` | int | `3` | → `failureThreshold` |
| `healthcheck.startPeriodSeconds` | int | `0` | >0 → startupProbe |

> `os: windows` 時 `CMD-SHELL` 的 wrapper 為 `powershell -Command`（Windows 容器無 `/bin/sh`；linux 仍為 `/bin/sh -c`）。`CMD` 两种模式皆直接 exec、不加 wrapper。

### volumes 與 resources

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `volumes` | list | `[]` | 映像 VOLUME 轉為 `type: emptyDir`；`type: persistent` 觸發 StatefulSet（可帶 `size`、`storageClass`、`name`） |
| `resources.requests/limits` | object | 250m/256Mi → 1/512Mi | ephemeral-storage 未填時 chart 注入預設值（requests 1Gi / limits 4Gi） |

**卷名推導（BUG-IE-1 修，WORKPKG-LT）**：未設 `volumes[].name` 時由 `path` 轉換——`/` 與 `_` → `-`、小寫化（RFC 1123 合法）。例：`/var/jenkins_home` → `var-jenkins-home`（集群實測含底線卷名遭 API 拒收 StatefulSet）。

**volume-seed initContainer（BUG-IE-2/3/4 修，WORKPKG-LT）**：`type: persistent` 時注入 seed initContainer，以同一映像把映像原目錄內容複製到空卷。行為：

- 以 root 執行（`runAsUser: 0`）：`cp -a` 保留映像原始 ownership；避免非根映像（如 jenkins uid 1000）對 root 持有挂载點 preserve ownership/times 時 EPERM（BUG-IE-4）。
- `[ -d <path> ]` 存在性 guard：映像沒有該路徑（如 busybox 無 `/backup`）時跳過複製，而非 Init:Error（BUG-IE-3）。
- lost+found 清理：僅當卷內**只有** mkfs.ext4 产生的 `lost+found`（新卷）時移除，使 postgres initdb 不拒非空資料目錄（BUG-IE-2）；已有資料的卷完全不動。替代方案：以 `env` 設 `PGDATA` 子目錄（見 `examples/persistent.yaml` 註解）。

### 擴展與分佈（1.21a／1.52）

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `autoscaling.enabled/min/max/cpu/memory` | 多型 | false/1/3/70/null | HPA；`memory: null` = 不设 |
| `topologySpread.*` | object | enabled, maxSkew 1 | 預設 `kubernetes.io/hostname`、`ScheduleAnyway` |
| `rebalance.enabled` | bool | `false` | true 且無持久卷時 → Pod 加 label `platform.hwyuan.uk/rebalance: "allowed"`（descheduler 搬移依據；對齊 architecture.md 動態調整分配表。有 PVC 的 Pod descheduler 不搬（ignorePvcPods），故不加標籤） |
| `updateStrategy.maxSurge/maxUnavailable` | string | 25%/25% | Deployment rolling update |
| `podDisruptionBudget.enabled/maxUnavailable` | 多型 | true/1 | 有效副本 ≥2 時才渲染 |

### 環境變數與 Secret

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `env` | list | `[]` | `[{name, value}]` |
| `secretEnv` | list | `[]` | Secret 名稱清单（由 ESO 自 Secrets Manager 同步），以 `envFrom` 引用 |

### runOptions（docker run 進階參數）

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `runOptions.capAdd` / `sysctls` | list | `[]` | `sysctls` 限可命名空間化者 |
| `runOptions.shmSize` | string | `""` | → `/dev/shm` Memory emptyDir（sizeLimit） |
| `runOptions.tmpfs` | list | `[]` | `[{path, size}]` → Memory emptyDir |
| `runOptions.readOnlyRootFilesystem` | bool | `false` | 只讀根文件系统 |
| `runOptions.init` | bool | `false` | → `shareProcessNamespace: true` |
| `runOptions.hostAliases` | list | `[]` | `[{ip, hostnames}]` |
| `runOptions.devices` | list | `[]` | 未實作（需要真實節點裝置，超出 chart 范围） |
| `runOptions.privileged` | bool | `false` | Windows 一律 false（`os: windows` 時 chart 會 fail） |
| `runOptions.dockerSocket` | bool | `false` | true → 注入 dind sidecar；socket 以 emptyDir 共享，不暴露 2375/2376 TCP |

### dind sidecar（1.23；`runOptions.dockerSocket: true` 時生效）

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `dind.image` / `dind.tag` | string | `docker` / `27-dind` | 平台部署時應換成 ECR 快取前綴 |
| `dind.resources` | object | 100m/128Mi → 1/1Gi | sidecar 資源 |

#### 准入政策例外（1.23／1.24）

dind sidecar 為 `privileged: true`，集群准入政策对其的要求（本 chart 不改政策，僅列出部署時必須滿足的條件）：

| 政策 | 要求 | chart／values 對應 |
|------|------|--------------------|
| VAP `tenant-host-isolation`（`hwyuan-gitops/policies/vap/`） | privileged 容器僅允許：① `tier: shared` ＋ `runtimeClassName: kata`；或 ② `tier: dedicated` ＋ nodeSelector 含 `node-restriction.kubernetes.io/tenant` | `examples/dind.yaml` 目前為 `tier: shared` 且未設 runtimeClassName → **部署前需補 `runtimeClassName: kata`**（chart 已支援 linux RuntimeClass 透傳，見 `tests/dind_test.yaml`） |
| Kyverno `deny-privileged-windows`（`hwyuan-gitops/policies/kyverno/windows-validate.yaml`） | `os: windows` ＋ privileged 一律拒絕 | chart 已 fail：`os: windows` ＋ `runOptions.dockerSocket/privileged` 直接渲染錯誤（`tests/windows_test.yaml`） |

注意：dind socket 路徑為 `unix:///var/run/docker/docker.sock`（emptyDir 掛在 `/var/run/docker`），與 tasks.md 1.23 DoD 原文 `unix:///var/run/docker.sock` 不同——刻意採子目錄，避免與 host socket 語義混淆；DoD 的「`ss -lnt` 看不到 2375/2376」由 dind 容器不设任何 ports，**加上**显式設 `DOCKER_TLS_CERTDIR=""` 满足（BUG-IE-5 修，WORKPKG-LT）：docker:dind entrypoint 預設 `DOCKER_TLS_CERTDIR=/certs` 會自動加聽 `tcp://0.0.0.0:2376 --tlsverify`（集群實測 `:::2376 LISTEN`，DoD 違反），設為空字串後 dockerd 只听 chart args 的 unix socket（`tests/dind_test.yaml` env 斷言）。

**Kata 限制（BUG-IE-6，WORKPKG-LT）**：Kata 下共享 emptyDir 走 virtiofs，集群實測 app 容器無法經共享卷連上 dind 的 unix socket（dind 容器內 `docker ps/build/run` 全通）。目前 workaround：docker 指令在 dind 容器內執行（`kubectl exec <pod> -c dind -- docker ...`）。改走 TCP＋TLS 與 DoD「禁 2375/2376」矛盾，需 owner 裁決（見 `docs/WORKPKG-LT.md` 未解決事項）。

### 網路（1.24）

| 欄位 | 型別 | 預設 | 說明 |
|------|------|------|------|
| `networkPolicy.enabled` | bool | `true` | 有 tcp/udp 埠時自動渲染入站 NetworkPolicy |
| `networkPolicy.from` | list | `[]` | 入站來源；空 = 不限制來源。元素格式：`{namespaceSelector}` \| `{podSelector}` \| `{ipBlock: {cidr}}` |
| `ingressRoute.entryPoints` | list | `[web]` | Traefik entrypoint 名稱（以實際部署為準） |
| `hostname` | string | `""` | 非空時渲染 IngressRoute（`Host(<hostname>)`）；**照字面渲染、不对租戶字串使用 `tpl`** |
| `ports[].backendProtocol` | enum | — | `http/https/h2c/grpc`；`https` 時渲染 ServersTransport 並由 IngressRoute 引用 |
| `ports[].timeouts` | object | — | `{read, idle}` → ServersTransport `forwardingTimeouts.readTimeout/idleConnTimeout` |
| `runtimeClassName` | string | `""` | windows 預設 `windows-2022`；linux 非空才渲染（如 `kata`，見上方准入政策例外） |

## Examples 說明

| 檔案 | 情境 | 重點 |
|------|------|------|
| `examples/basic.yaml` | 基本服務（`mode: service`，無持久卷） | nginx 映像＋自訂 readiness＋HPA＋`expose: http` |
| `examples/persistent.yaml` | 持久化服務（service ＋ persistent 卷） | postgres → StatefulSet＋PVC＋volume-seed＋fsGroup；新卷 `lost+found` 由 seed 自動清理，initdb 原样可用（BUG-IE-2 修） |
| `examples/job.yaml` | 一次性任務（`mode: job`） | busybox＋persistent 卷（獨立 PVC）；seed 對映像不存在的 `/backup` 自動跳過（BUG-IE-3 修），原样可 install |
| `examples/dind.yaml` | dind sidecar（1.23） | `dockerSocket: true`；socket 以 emptyDir 共享，不暴露 TCP（`DOCKER_TLS_CERTDIR=""` 关闭映像預設 2376 TLS 监听，BUG-IE-5 修）；Kata 下 app 端連不通 socket 的限制見上文 dind 節（BUG-IE-6） |
| `examples/windows.yaml` | Windows 模式（Phase 2） | `os: windows` → `spec.os.name` ＋ runtimeClassName；Windows 專屬＝dedicated tier |

```bash
# 各範例渲染方式
helm template demo ./charts/generic-app -f charts/generic-app/examples/persistent.yaml
```

## 測試

chart 附 helm-unittest 測試（`tests/`）：

```bash
helm unittest ./charts/generic-app
```

覆盖 deployment、statefulset、hpa、dind（含 runtimeClassName）、windows、network（Service/NetworkPolicy）、ingress（IngressRoute/ServersTransport、no-tpl）、rebalance 標籤等模板；`values.schema.json` 的驗證由 helm-unittest 渲染管線與 `helm lint --strict` 雙重把關。

### CI（1.24 DoD：「CI 跑 helm lint 與 unittest」）

repo 的 `.github/workflows/helm.yml` 目前只跑 `helm lint --strict` 與 `helm template`（含 examples 迴圈），**尚未跑 unittest**。workflow 檔不在 chart 可寫範圍，CI 侧應加入（對 helm v3.16.2，見 helm-unittest plugin README 的 Helm 3 段）：

```yaml
    - name: Install helm-unittest
      run: helm plugin install https://github.com/helm-unittest/helm-unittest.git
    - name: helm unittest
      run: helm unittest charts/${{ matrix.chart }}
```

本機驗證指令（helm v4.3.3＋helm-unittest 1.3.0 實測通過）：

```bash
helm lint charts/generic-app --strict
helm unittest charts/generic-app
```

## 版本規則

- major：對應平台相容性
- minor：values 新增
- patch：模板修正
