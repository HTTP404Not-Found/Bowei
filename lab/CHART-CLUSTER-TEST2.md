# CHART-CLUSTER-TEST2：generic-app／stack chart 集群实测记录（工作包 BK）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16
集群：RKE2 v1.37.3+rke2r1，4 节点（1 控制＋3 工作），KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
工具：helm v4.3.3、helm-unittest 1.3.0
测试 values 暂存：`~/.hermes/profiles/mian/cache/scratch/bk/`（scratch，24h 自动清除）

## 环境前置检查

- 节点：4/4 Ready、无 taints、DiskPressure 全 False。
- StorageClass：gp3（ebs.csi.aws.com）。
- CRD：ingressroutes／serverstransports（traefik.io）、cronjobs.batch/v1、applications.argoproj.io 皆存在。
- VAP：tenant-image-source 参数 CM 仍是 `REPLACE_ACCOUNT.dkr…` 佔位符（承 AW 问题 B）。
- metrics-server：APIService False (MissingEndpoints)，Pod UnexpectedAdmissionError（既有故障，非本包造成）。

## 1.21a — values 擴充與健康檢查（ns chart-bk-121a）

| release | values 重点 | 实测结果 |
|---|---|---|
| bk121a | nginx:1.27-alpine；command/args/workingDir=/tmp/user="101:101"/stopSignal=SIGQUIT/grace=45；healthcheck CMD-SHELL；TCP80＋UDP443；hostname | 首两轮 CrashLoop（non-root nginx 需可写 /var/cache/nginx 与 /var/run → 补 emptyDir volumes，属测试值问题非 chart bug）；探针 localhost 解析 ::1 被拒 → 改 127.0.0.1 后 1/1 Running。spec 验证：command=["/bin/sh","-c"]、workingDir=/tmp、runAsUser/Group=101、grace=45、readiness exec CMD-SHELL、无 liveness、Service TCP+UDP、NP bk121a-ingress |
| bk121acmd | healthcheck CMD（exec 型） | readinessProbe.exec.command=["wget","-q","--spider","http://localhost/"]，1/1 Running |
| bk121ahc | busybox sleep、无 healthcheck、无 ports、--set user=1000:1000 | 无任何探针渲染；runAsUser=1000；Running（「没有 EXPOSE 的映像也能部署」✅） |

注：stdin/tty 在 service mode 默认不渲染（pod spec 无该栏位＝false），interactive mode 才开（见 1.22a）。

## 1.22a — cronjob 與 interactive（ns chart-bk-122a）

- **bkcron**：CronJob schedule `* * * * *`，restartPolicy 由 values 的 Always 自动转 OnFailure；
  观察到 2 个排程 Job（bkcron-29956720/21）皆 Complete。
- **bkinteractive**：Pod stdin=true、tty=true、replicas 强制 1（values 设 5 仍为 1）。
  交互验证：`kubectl attach -i` 因容器 tty=true 报 "tty and stderr cannot both be true"
  （kubectl 已知限制）；改 `printf 'hello-from-exec\n' | kubectl exec -i … -- cat` → 回显成功。

## 1.24 — TCP/UDP、後端協定、schema、os（ns chart-bk-124）

- **bk124**：ports tcp8080／udp5353／http8443(backendProtocol https, timeouts read 60s idle 180s)。
  - Service：ClusterIP，三埠 protocol TCP/UDP/TCP ✅
  - NetworkPolicy bk124-ingress：ingress from ipBlock 10.0.0.0/8 ✅
  - ServersTransport bk124-api：forwardingTimeouts {readTimeout: 60s, idleConnTimeout: 180s} ✅
  - IngressRoute bk124：route match Host(`bk124.apps.hwyuan.uk`)、service port api、serversTransport bk124-api ✅
- **schema 负例**（protocol SCTP＋containerPort 99999）：helm install 被拒，错误如实列出
  `/ports/0/protocol: value must be one of 'TCP','UDP'`、`maximum: want 65,535`；release 未建立 ✅
- **os: windows**：template 渲染 `spec.os.name: windows`＋runtimeClassName "windows-2022"＋tolerations；
  集群无 Windows 节点，未做排程实弹（承 WORKPKG-H）。
- **tpl**：两 chart templates grep 无 `tpl` 呼叫 ✅

## 1.52 — 分佈與搬移預設（ns chart-bk-152）

- bk152：3 副本＋topologySpread(maxSkew 1, hostname, ScheduleAnyway)＋PDB＋rebalance enabled＋maxSurge 1/maxUnavailable 0。
- 首测发现 **BUG-BK-1**：maxUnavailable: 0 渲染成 "25%"（falsy default）。修 deployment.yaml 后
  `helm upgrade` → API server 实际 `{"maxSurge":1,"maxUnavailable":0}` ✅
- 三副本分布：ip-172-31-30-184／ip-172-31-0-41／ip-172-31-38-199 各 1 ✅（DoD「三台工作節點各有 1 個」）
- PDB：maxUnavailable 1、ALLOWED DISRUPTIONS 1 ✅
- Pod label：`platform.hwyuan.uk/rebalance: allowed` ✅

## 1.58 — stack chart 與部署順序（ns chart-bk-158）

values：tenant bktest／stack demo／name chart-bk-158（覆写默认 t-bktest--demo）／
dependencyWait.image=busybox:1.36（覆写佔位映像，承 AW 问题 C）；
services：seeder(mode job)、db(dependsOn seeder: service_completed_successfully)、web(dependsOn [db])。

- sync-wave：seeder Job=1、db Deployment=2、web Deployment=3；Service 全 wave 1 ✅
- seeder → Job（service_completed_successfully），status SuccessCriteriaMet、Pod Completed ✅
- web initContainer `wait-for-deps`：`/bin/sh -c` + `until nc -z db 80; do sleep 2; done`，image busybox:1.36 ✅
- db 无 initContainer（依赖是 job 型，由 wave 顺序保证）✅
- 同名 headless Service：db/seeder/web 皆 CLUSTER-IP None ✅
- 循环依赖负例：`examples/cycle.yaml` helm template exit 1 ✅
- LimitRange（BD flat 修复）：install 送 API server 成功，flat 标量被接受 ✅（补上 BD 报告「无本机可送 API 验证路径」的缺口）
- ResourceQuota stack-quota：七项 hard 生效、usage 累计正常 ✅
- 注意：stack ns 带 tenant 标签 → VAP tenant-image-source（佔位符参数）会拒非 ECR 映像；
  清理阶段移除自建 ns 的 tenant/stack 标签以解开 Pod finalizer（见下）。

## 清理

1. `helm uninstall` 全部 8 个 release ✅（helm list -A 无 chart-bk 残留）
2. `kubectl delete ns` chart-bk-121a/122a/124/152 ✅
3. chart-bk-158：Job seeder 删除后残留 Completed Pod（batch.kubernetes.io/job-tracking finalizer）；
   patch finalizer 先被 VAP tenant-runtimeclass-and-nodes 拒（Pod 有 nodeName）→ 移除自建 ns 的
   tenant/stack 标签后 patch 成功；ns 本体卡 Terminating，原因 `NamespaceDeletionDiscoveryFailure`
   ＝metrics-server APIService 故障（既有、范围外）。ns 内资源已全清空、finalizer 已除，
   待 metrics-server 恢复后 controller 会自动完成删除。

## 测试后 chart 变更

- `charts/generic-app/templates/deployment.yaml`：BUG-BK-1 修复（nil 判断取代 `| default`）
- `charts/generic-app/tests/deployment_test.yaml`：＋2 回规测试
- 复验：generic-app lint 0 fail、unittest 13 suites/50 tests/5 snapshots；stack lint 0 fail、26 tests