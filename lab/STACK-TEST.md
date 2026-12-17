# STACK-TEST：stack chart 叢集驗收操作記錄（2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

环境：RKE2 v1.37.3+rke2r1、4 节点全 Ready、KUBECONFIG=`lab/kubeconfig.yaml`、helm v4.3.3。
所有 kubectl 加 `--request-timeout`。结论汇总见 `docs/WORKPKG-AW.md`。

## 0. 前置盘點

- 节点：4/4 Ready（ip-172-31-0-41、-30-184、-38-199、-8-178(cp,etcd)）；`kubectl top nodes` 正常。
- StorageClass：`gp3`（ebs.csi.aws.com、Delete、WaitForFirstConsumer）。
- CNI：**rke2-canal**（pod 内含 calico 容器）；Calico CRD 全在（含 globalnetworkpolicies）。
- 准入：Kyverno 4 policies；VAP 6 个，其中 `tenant-image-source`（Fail/Deny、无 matchConditions）要求 ECR digest 映像且正则含未填佔位 `REPLACE_ACCOUNT`。
- Traefik：`rke2-traefik` 在 **kube-system**（values 預設 `[traefik]` 需覆寫）。
- 可用映像（IMG-COMPAT.md 已证）：`busybox:1.36`、`redis:7-alpine`。
- `dependencyWait.image` 預設 `platform-helpers/wait-toolbox:latest` 不存在 → 覆寫為 busybox:1.36。

## 1. 第一次 install：发现 LimitRange bug（问题 A）

```
helm install stack-aw charts/stack -f stack-values.yaml
→ Error: server-side apply failed ... /v1, Kind=LimitRange:
  .spec.limits[0].default.limits: expected any scalar, got &{map[cpu:1 memory:1Gi]}
```

原因：`values.limitRange.default` 預設巢状 `{requests:{...}, limits:{...}}` 被模板直接放进
LimitRange `default:` 欄位，API 要 flat 标量。unittest 测不到（不送 API）。

绕过（不改 repo）：flat 覆寫＋显式 null 移除深合并残留：

```yaml
limitRange:
  default:
    requests: null
    limits: null
    cpu: "1"
    memory: 1Gi
  defaultRequest:
    requests: null
    cpu: 100m
    memory: 128Mi
```

## 2. 正式 install（stack-aw，ns `stack-test`）

values 重点（完整档：scratch/aw/stack-values.yaml）：
- `tenant: aw`、`stack: demo`、`name: stack-test`（覆寫 `t-<tenant>--<stack>`；預設命名另以 helm template 验）
- `dependencyWait.image: busybox:1.36`
- `networkPolicy.traefikNamespaces: [kube-system]`、`allowSameNamespace: false`
- 服务拓扑：`seeder`(mode: job, busybox, 写 /data/seed.txt 到卷 job-data) →
  `db`(redis:7-alpine:6379, extraServiceNames [redis-primary], dependsOn seeder: service_completed_successfully) →
  `web`(busybox sleep, dependsOn db, secrets [test-secret], configFiles [app.conf→/etc/app/app.conf])
- 网络：frontend、backend 两个自定义网络

步骤：
```
helm install stack-aw charts/stack -f stack-values.yaml   # Install complete
kubectl create secret generic test-secret -n stack-test --from-literal=demo=placeholder
kubectl label ns stack-test platform.hwyuan.uk/tenant-    # workaround 问题 B（VAP 拒绝非 ECR 映像）
```

### 2.1 结果（install 后 ~35s）

```
PODS
db-5f5b94874-tbg57     1/1 Running   ip-172-31-30-184
seeder-4ndzq           0/1 Completed ip-172-31-38-199
web-865cc96fbc-6lk8p   1/1 Running   ip-172-31-30-184

JOB      seeder   Complete 1/1（15s）
PVC      job-data Bound  1Gi RWO gp3（WaitForFirstConsumer 正常）
SERVICE  db(ClusterIP None:6379)、redis-primary(None:6379)、seeder(None)、web(None)
NETPOL   stack-baseline、net-frontend、net-backend
RQ       stack-quota（pvc 1/10、pods 0/20、requests.storage 1Gi/50Gi ...）
WAVE     Job/seeder=1 → Deployment/db=2 → Deployment/web=3
```

- 1.58 ✅：seeder Job 先跑完（log `seeded at 2026-12-16T05:28:45Z`），db/web 后起；
  web 的 initContainer：`wait-for-deps`，args `until nc -z db 6379; do sleep 2; done`（image=busybox:1.36）。
- 1.59 ✅：`kubectl exec web -- cat /run/secrets/test-secret/demo` → `placeholder`；
  `cat /etc/app/app.conf` → `hello=world`；卷为 `secret-test-secret`＋`cfgfiles-web-0`（独立 volume、非 subPath）。
- 1.60 ✅：`exec web -- nslookup db.stack-test.svc.cluster.local` → 10.42.3.169；
  `printf 'PING\r\nQUIT' | nc db 6379` → `+PONG`。
  （注意：短名 `db` 的 nslookup 走 node resolv.conf search domain 会 NXDOMAIN，FQDN 正常——pod 内 nc 短名可达是因 /etc/hosts＋search 行为差异【不確定细节】，以 FQDN 与 nc 实測为准。）

### 2.2 NetworkPolicy 隔离实測（1.60）

```
kubectl apply -f extras.yaml   # probe-plain（无网络标签）、probe-backend（network-backend=true）
exec probe-plain  -- nc -z -w 3 db 6379  → BLOCKED     ✅ 隔离生效
exec probe-backend -- nc -z -w 3 db 6379 → REACHABLE   ✅ 同网络放行
exec probe-backend -- nc -z -w 3 web 80  → BLOCKED（web 无 80 端口监听，且属 frontend+backend）
```

### 2.3 HPA（1.50）

```
apply hpa-demo Deployment（busybox CPU 烧载，requests.cpu=100m/limits=200m）＋HPA(target 60%, min1 max3)
kubectl top pod -n stack-test → 各 pod CPU/内存正常出数（metrics-server ✅）
HPA conditions：ValidMetricFound → SuccessfulRescale "New size: 3" ✅
（初期 cpu:<unknown>/60% 为 pod 未 ready 期间现象，事件 FailedComputeMetricsReplicas "pods might be unready"）
```

### 2.4 GNP／IMDS（1.19a）— 无法验証 enforcement

```
apply GlobalNetworkPolicy aw-imds-deny-test（Egress Deny 169.254.0.0/16 + Allow，namespaceSelector stack-test）
exec probe-plain -- wget -T 3 http://169.254.169.254/latest/meta-data/ → timed out
delete GNP → 重测 → 仍 IMDS_BLOCKED
```

结论：IMDS 在无 GNP 时也不可达（节点层／IMDSv2 hop-limit【不確定】），且 rke2-canal 的 felix
不实作 Calico GNP → **无法用此集群验証 GNP 模板的拦截效果**。CRD 可建可删（语法至少被 API 接受）。
维持 WORKPKG-G：待 0.25 CNI 决策（真 Calico）后再验。

## 3. 共用卷 podAffinity 实測（1.59，第二 release `stack-aff`，ns `stack-aff-test`）

values：writer＋reader 两 Deployment 共用卷 `shared`(1Gi gp3)，显式 resources（因 quota 要求）。
第一次 install 同样撞 LimitRange bug（问题 A）→ 同法绕过；另注意：

- **问题 B 再现**：tenant 标签未移除前，pod 被 `tenant-image-source` VAP 拒（FailedCreate events）。
  `kubectl label ns stack-aff-test platform.hwyuan.uk/tenant-` 后正常。
- ResourceQuota 拦截实測（问题 A 期间 events）：`failed quota: stack-quota: must specify limits.cpu ...`
  → 1.61 quota enforcement ✅。

结果（install 后 ~45s）：
```
reader-589567cccd-md7fl  1/1 Running  ip-172-31-30-184
writer-67dd4f7f5d-vmmj7  1/1 Running  ip-172-31-30-184   ← 同节点（podAffinity vol-shared@hostname）
PVC shared Bound 1Gi gp3
exec writer -- sh -c 'echo shared-write-... > /shared/test.txt'
exec reader -- cat /shared/test.txt → shared-write-1797399299（同一内容）✅
```

共用卷同节点同时读写验証通过；两 pod 互 required podAffinity 未造成调度死锁（scheduler 先排一个、
第二个跟着 affinity 排同节点）。

## 4. maxServices 上限（1.61）

```
11 個服務 → helm template exit 1:
Error: execution error at (stack/templates/namespace.yaml:3:4):
stack chart: 11 個服務超過上限 maxServices=10（1.61，[待確認]）
```
✅ 拒绝生效（模板端 fail-fast）。

## 5. 清理

```
kubectl delete gnp aw-imds-deny-test
helm uninstall stack-aw / stack-aff
kubectl delete ns stack-test / stack-aff-test
验证：helm list -A 无残留；kubectl get ns 无 stack-* 残留；既有 ns 未动。
```

## 6. 遗留／未測清单

1. LimitRange chart bug（问题 A）——需 repo 修复＋补 schema 级测试。
2. VAP `tenant-image-source` 佔位未填（问题 B）——正式 install 前必须处理。
3. `dependencyWait.image` 預設佔位（问题 C）——待平台快取映像建仓。
4. GNP enforcement（1.19a）——待 0.25 CNI 决策。
5. `network_mode: service:<名称>` sidecar 併 Pod（1.60）——未建实例，仅 repo unittest 覆盖。
6. 跨堆疊隔离（allowTenantStacks: false）——未建第二堆疊实測。
7. 1.62 stack API 叢集端——需 portal-api＋真实 ECR，不在本包。
8. 1.50「Kata Pod top」——本集群未建 Kata pod，未測【不確定：runtimeClass 是否存在未查】。
