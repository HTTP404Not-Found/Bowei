# generic-app chart 後續任務狀態（STATUS-FOLLOWUP.md）

日期：2026-12-16。範圍：仅 `charts/generic-app/`（不动 charts/tenant、charts/stack、原 STATUS.md/VERIFY.md）。

## 1.23 dind（docker-in-docker sidecar）

DoD（依 values.yaml 原註解「dind sidecar 属 1.23」推導；plan 原文不在本機，逐字 DoD 不確定）：
`runOptions.dockerSocket: true` 時注入 dind sidecar，docker socket 以 emptyDir 共享，不暴露 2375/2376 TCP 埠。

| 項目 | 狀態 | 說明 |
|---|---|---|
| dind sidecar 注入 | ✅ | `_helpers.tpl` 新增 `generic-app.dindContainer`；podSpec 於 `dockerSocket: true` 時附加 |
| socket 走 emptyDir | ✅ | `dind-socket`（emptyDir， mount 於 app `/var/run/docker` 與 dind `/var/run/docker`）＋`dind-lib`（emptyDir，dind `/var/lib/docker`）；app 注入 `DOCKER_HOST=unix:///var/run/docker/docker.sock` |
| 不暴露 2375/2376 TCP | ✅ | dind 容器无任何 ports；helm template grep 無 2375/2376 |
| dind 映像與資源可調 | ✅ | `values.dind.image/tag/resources`（默认 docker:27-dind；平台部署應換 ECR 快取前綴） |
| example | ✅ | `examples/dind.yaml` |

注意：dind 容器 `privileged: true` 是 docker:dind 執行所需；共享池准入政策若限制 privileged，部署時需對應 policy 例外（本 chart 层無法確認集群政策，【不確定】）。

## 1.24 剩餘項

DoD 原文（STATUS.md 第 79 行）：「`expose: tcp/udp` 產生 ClusterIP Service 與入站 NetworkPolicy；`backendProtocol`（https 用 ServersTransport）與 `timeouts`；`os: windows` 產生 `spec.os.name` 與 RuntimeClass；`values.schema.json`；CI 跑 helm lint 與 unittest；不對租戶字串使用 `tpl`」

| 項目 | 狀態 | 說明 |
|---|---|---|
| expose: tcp/udp → ClusterIP Service | ✅（先前已完成） | service.yaml 既有 |
| 入站 NetworkPolicy | ✅ 新增 | `templates/networkpolicy.yaml`：有 tcp/udp 埠時渲染 `networking.k8s.io/v1` NetworkPolicy（Ingress、逐埠 TCP/UDP）；来源預設不限制（流量经平台 gateway/NLB），可用 `networkPolicy.from`（namespaceSelector/podSelector/ipBlock）收緊 |
| backendProtocol: https → ServersTransport | ✅ 新增 | `templates/serverstransport.yaml`：`traefik.io/v1alpha1` ServersTransport（名 `<release>-<埠名>`）；IngressRoute service 引用 `serversTransport` |
| timeouts | ✅ 新增 | `ports[].timeouts.read` → `forwardingTimeouts.readTimeout`；`.idle` → `forwardingTimeouts.idleConnTimeout`（欄位依 Traefik v3 ServersTransport 官方文件，已快取核对） |
| os: windows → spec.os.name＋RuntimeClass | ✅ 新增 | 見下方 2.19 |
| values.schema.json | ✅ 更新 | 新增 topologySpread/rebalance/updateStrategy/podDisruptionBudget/dind/networkPolicy/runtimeClassName 欄位；维持 additionalProperties: false |
| 不對租戶字串使用 tpl | ✅ | 全部模板無 `tpl` |
| CI unittest | ✅ chart 側補齊（1.24） | tests/ 已含 network/ingress/rebalance/dind/runtimeClassName 斷言（helm unittest 48 tests 全過）；CI 指令與 workflow 補丁寫入 README「測試→CI」段與 WORKPKG-AM.md（`.github/workflows/helm.yml` 不在 chart 可寫範圍，尚未改） |

## 1.52 分佈與搬移預設

DoD 原文已核對（`plan/docs/tasks.md:254`）：「〈介面定義 15〉的 topologySpreadConstraints、PDB、搬移標籤、滾動更新參數；3 副本應用在三台工作節點上各有 1 個」。介面定義 15 實際為 `plan/docs/architecture.md` 的「動態調整分配」表（:600–608）與 :1025–1064 段（「介面定義 14／15」字樣不存在於該檔，見 WORKPKG-AM.md）：

| 項目 | 狀態 | 說明 |
|---|---|---|
| topologySpreadConstraints | ✅ 新增 | `topologySpread`（enabled/maxSkew/topologyKey/whenUnsatisfiable，默认 enabled: true、maxSkew 1、kubernetes.io/hostname、ScheduleAnyway）；於 podSpec 渲染，labelSelector 用 selectorLabels |
| PDB | ✅ 調整 | 原本硬編碼 `maxUnavailable: 1`；改為 `podDisruptionBudget.enabled/maxUnavailable`（默认 enabled、1），沿用「有效副本 ≥2 才渲染」邏輯（HPA 開啟時以 autoscaling.min 計） |
| rebalance label | ✅ 已對齊 | 原【推定】標籤名 `hwyuan.uk/rebalance: "true"` 已改為 `platform.hwyuan.uk/rebalance: "allowed"`（僅無持久卷時；Deployment/StatefulSet/Job/CronJob 皆套用），對齊 `plan/docs/architecture.md:604/1036/1062` 與 `hwyuan-gitops/platform/descheduler` policy 語義。⚠️ descheduler gitops manifest 本身尚無 labelSelector（只讀範圍外，見 WORKPKG-AM.md 未解決事項）。斷言：`tests/rebalance_test.yaml` |
| rolling update 預設 | ✅ 新增 | Deployment `strategy.rollingUpdate.maxSurge/maxUnavailable`（`updateStrategy`，默认 25%/25%）；StatefulSet `updateStrategy.type: RollingUpdate` |

## 2.19 Windows 模式

DoD 逐字不在本機；依 1.24 DoD（「os: windows 產生 spec.os.name 與 RuntimeClass」）＋runbooks/windows-node-failure.md 實作：

| 項目 | 狀態 | 說明 |
|---|---|---|
| spec.os.name: windows | ✅ 新增 | `os: windows` → podSpec 渲染 `os.name: windows` |
| RuntimeClass | ✅ 新增 | `runtimeClassName`（默认 `windows-2022`，依 runbook；可经 values 覆盖） |
| privileged 一律 false | ✅ 防呆 | `os: windows` 且 `runOptions.privileged: true` → helm 渲染直接 fail |
| example | ✅ | `examples/windows.yaml`（tier: dedicated；Windows 专属方案） |

【不確定】事项：
- Windows 節點排程（nodeSelector kubernetes.io/os=windows、taint toleration `os=windows:NoSchedule`）未写入 chart：runbook 显示節點有 taint，若 chart 不加 toleration 则 Pod 排不上；但共享池 Kyverno/VAP 政策对 labels/tolerations 的约束未在 chart 层验证，建议部署前以实际集群测试决定是放在 chart（需 values 开关）还是由平台层（operator/portal 生成 values 时注入）。
- `spec.os.name` 需 Kubernetes ≥1.25（beta）/1.26+（稳定）；目标集群版本本次无法确认。
- Windows 专属＝dedicated tier：chart 未强制 `os: windows` 必须 `tier: dedicated`（准入政策层负责），仅于 example 标注。

## 2026-12-16 工作包 H 追加（docs/WORKPKG-H.md）

- helm-unittest 測試檔已建且全過（4 檔、20 tests、5 snapshots）；上表「CI unittest ⚠️ 未做」之測試檔部分已補（CI 管線仍屬 P 包）。
- 集群實測：examples/basic install 到 ns chart-pkg 成功（发现並修正 hostname 渲染進 spec.hostname 的 bug；K8s 不允許含點）。
- OCI push：ECR repo hwyuan-charts/generic-app（us-west-2）已建並 push 0.1.0 成功；其後 IAM voc-cancel-cred explicit deny 擋住 pull／重 push，registry 上為 hostname 修正前版本【待 IAM 放行後重 push】。
