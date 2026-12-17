# generic-app chart 後續任務驗證（VERIFY-FOLLOWUP.md）

日期：2026-12-16。環境：helm v4.3.3+gcd79a89，本機 `charts/generic-app/`。
所有指令在 `/home/ubuntu/hwyuan/hwyuan-charts/charts/generic-app/` 执行。

## helm lint

```
$ helm lint .
==> Linting .
[INFO] Chart.yaml: icon is recommended

1 chart(s) linted, 0 chart(s) failed
退出码：0
```

## helm template（全部 examples）

| 指令 | 退出码 |
|---|---|
| `helm template t . -f examples/basic.yaml` | 0 |
| `helm template t . -f examples/dind.yaml` | 0 |
| `helm template t . -f examples/job.yaml` | 0 |
| `helm template t . -f examples/persistent.yaml` | 0 |
| `helm template t . -f examples/windows.yaml` | 0 |

全部退出码 0。

## 验收点抽查（实际输出）

### 1.23 dind（examples/dind.yaml）

```
$ helm template t . -f examples/dind.yaml | grep -c "name: dind"
6            # dind sidecar 存在（容器＋卷引用＋挂载）

$ helm template t . -f examples/dind.yaml | grep -n "2375\|2376"
（无输出）    # 无 2375/2376 TCP 埠

渲染片段：
        - name: dind
          image: "123456789012.dkr.ecr.ap-northeast-1.amazonaws.com/docker-hub/library/docker:27-dind"
          args:
            - --host=unix:///var/run/docker/docker.sock
          securityContext:
            privileged: true
          volumeMounts:
            - name: dind-socket
              mountPath: /var/run/docker
            - name: dind-lib
              mountPath: /var/lib/docker
```
app 容器另有 `- name: DOCKER_HOST / value: unix:///var/run/docker/docker.sock` env 与 `dind-socket` 挂载（emptyDir）。

### 2.19 Windows（examples/windows.yaml）

```
$ helm template t . -f examples/windows.yaml | grep -A1 "os:"
      os:
        name: windows
$ helm template t . -f examples/windows.yaml | grep runtimeClassName
      runtimeClassName: "windows-2022"
```

### 1.24 ServersTransport＋timeouts（examples/basic.yaml，http 埠带 timeouts: {read: 60s, idle: 180s}）

```
kind: ServersTransport
metadata:
  name: t-http
spec:
  forwardingTimeouts:
    readTimeout: 60s
    idleConnTimeout: 180s
```
IngressRoute service 引用 `serversTransport: t-http`。

### 1.24 入站 NetworkPolicy（tcp/udp，--set 临时 values）

```
$ helm template t . --set image.repository=x --set mode=service \
    --set 'ports[0].name=pg' --set 'ports[0].containerPort=5432' --set 'ports[0].protocol=TCP' --set 'ports[0].expose=tcp' \
    --set 'ports[1].name=pgudp' --set 'ports[1].containerPort=5433' --set 'ports[1].protocol=UDP' --set 'ports[1].expose=udp'
kind: NetworkPolicy
metadata:
  name: t-ingress
spec:
  podSelector: {matchLabels: app.kubernetes.io/name: t, app.kubernetes.io/instance: t}
  policyTypes: [Ingress]
  ingress:
    - ports: [{port: 5432, protocol: TCP}]
    - ports: [{port: 5433, protocol: UDP}]
退出码：0
```

### 1.52

- topologySpreadConstraints：basic.yaml 渲染 1 处（默认 enabled，maxSkew 1 / kubernetes.io/hostname / ScheduleAnyway，labelSelector=selectorLabels）。
- PDB：replicas=1 且 autoscaling 关闭 → 0 个 PDB；basic.yaml（HPA min 2）→ 渲染，maxUnavailable 可由 `podDisruptionBudget.maxUnavailable` 调整。
- rebalance：`--set rebalance.enabled=true` → Pod template 出現 `platform.hwyuan.uk/rebalance: "allowed"`（1.52 修正後；有持久卷時不加，斷言見 `tests/rebalance_test.yaml`）。
- rolling update：Deployment 渲染 `strategy.rollingUpdate.maxSurge/maxUnavailable: 25%`；StatefulSet 渲染 `updateStrategy.type: RollingUpdate`。

### 防呆与 schema

```
$ helm template t . -f examples/windows.yaml --set runOptions.privileged=true
Error: execution error at (generic-app/templates/deployment.yaml:30:10): os: windows 不支援 runOptions.privileged（Windows 一律 false）

$ helm template t . --set image.repository=x --set mode=service --set bogus=1
Error: values don't meet the specifications of the schema(s) ...   # additionalProperties: false 生效
```

## 未验证（需实际集群）

- dind sidecar 在共享池能否以 privileged 运行：VAP `tenant-host-isolation` 要求 `tier: shared` ＋ `runtimeClassName: kata`（chart 已支援 linux RuntimeClass 透傳＋斷言）；`examples/dind.yaml` 尚缺 `runtimeClassName: kata`（examples/ 不在本工作包可寫範圍）。實際集群驗證仍待做。
- Windows 节点排程（taint toleration／nodeSelector）与 `spec.os.name` 之集群版本支持。
- ServersTransport 实际被 Traefik 读取（需集群有 traefik.io CRD）。
- descheduler rebalance 標籤名：chart 側已對齊 `platform.hwyuan.uk/rebalance: "allowed"`（architecture.md 契約）；但 `hwyuan-gitops/platform/descheduler/manifests.yaml` 尚無 labelSelector 篩選（唯讀範圍，未改）→ 集群生效前需 platform 侧補上（見 WORKPKG-AM.md）。
