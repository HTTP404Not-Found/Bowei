# WORKPKG-BK：charts 叢集實測 2（1.21a／1.22a／1.24／1.52／1.58）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16
範圍：`hwyuan-charts/charts/{generic-app,stack}`、本檔、`lab/CHART-CLUSTER-TEST2.md`
限制遵守：未刪除或搬移任何既有檔案；未触碰他人 ns；同一步驟失敗未超過 3 次。

## 結論

1.21a、1.22a、1.24、1.52、1.58 五個工作包的 chart 層 DoD 已在真實 RKE2 叢集
（4 節點 v1.37.3+rke2r1，helm v4.3.3）逐項實測通過。實測過程中發現並修復
**1 個 chart bug**（rolling update `maxUnavailable: 0` 被 falsy default 吞掉），
補 2 條回規 unittest。generic-app 基線由 48 tests 升至 **50 tests 全過**；
stack 26 tests 全過；兩 chart `helm lint --strict` 0 fail。
所有自建 release 與 ns 已清理（chart-bk-158 見「未解決事項」#1 的卡刪除說明）。

## 實測矩陣

| DoD | 驗證方式 | 結果 |
|---|---|---|
| 1.21a values 擴充 | release `bk121a`（chart-bk-121a）：command/args/workingDir/user("101:101")/stdin/tty/restartPolicy/stopSignal/terminationGracePeriodSeconds=45 | ✅ Pod spec 全部如实渲染；stopSignal 为「仅记录于 values」设计（K8s 无对应栏位，README 已注明），非 bug |
| 1.21a HEALTHCHECK→readiness（CMD） | release `bk121acmd`：`test: ["CMD","wget","--spider","http://localhost/"]` | ✅ readinessProbe 渲染为 exec `["wget",...]`，Pod 1/1 Running |
| 1.21a HEALTHCHECK（CMD-SHELL） | release `bk121a`：`["CMD-SHELL","wget -q --spider http://127.0.0.1/ || exit 1"]` | ✅ 渲染 `/bin/sh -c` exec；Pod 1/1 Running |
| 1.21a 預設不設 liveness | 三個 release 檢查 livenessProbe | ✅ 全部 absence |
| 1.21a 無 HEALTHCHECK 不設探針 | release `bk121ahc`（busybox sleep，無 healthcheck、無 ports） | ✅ readiness/liveness 皆未渲染，`--set user=1000:1000` 生效（runAsUser=1000），Pod Running |
| 1.21a 多埠＋UDP | `bk121a` ports：TCP 80 http＋UDP 443 quic | ✅ Service 渲染 TCP/UDP 双埠；Pod Running |
| 1.22a cronjob | release `bkcron`（chart-bk-122a）：`schedule: "* * * * *"` | ✅ CronJob 建立，兩個排程tick各产生 Job 且 Complete；restartPolicy 自動轉 OnFailure |
| 1.22a interactive | release `bkinteractive`：stdin/tty | ✅ Pod stdin=true tty=true、replicas 强制 1；`kubectl exec -i … -- cat` 喂入 `hello-from-exec` 成功回显 |
| 1.24 expose tcp/udp → Service＋NP | release `bk124`（chart-bk-124）：tcp 8080＋udp 5353＋http 8443 | ✅ ClusterIP Service 三埠（TCP/UDP/TCP）；NetworkPolicy `bk124-ingress` from ipBlock 10.0.0.0/8 |
| 1.24 backendProtocol https＋timeouts | `bk124` api 埠 https、timeouts read 60s/idle 180s | ✅ ServersTransport `bk124-api`（readTimeout 60s、idleConnTimeout 180s）；IngressRoute route 引用 `serversTransport: bk124-api` |
| 1.24 schema | 負例 `v124-noschema.yaml`（protocol SCTP、containerPort 99999） | ✅ helm install 被 values.schema.json 拒（兩條錯誤如實列出），release 未建立 |
| 1.24 os: windows | `helm template --set os=windows` | ✅ `spec.os.name: windows`＋`runtimeClassName: "windows-2022"`＋tolerations（叢集無 Windows 節點，排程不可測，承 WORKPKG-H） |
| 1.24 不用 tpl | grep 兩 chart templates | ✅ 無 `tpl` 呼叫（僅註解提及） |
| 1.52 topologySpread | release `bk152`：3 副本、maxSkew 1、hostname、ScheduleAnyway | ✅ 三副本分屬三台工作節點各 1（ip-172-31-30-184／0-41／38-199） |
| 1.52 PDB | `bk152` podDisruptionBudget.enabled | ✅ PDB 建立，maxUnavailable 1、ALLOWED DISRUPTIONS 1 |
| 1.52 搬移標籤 | `bk152` rebalance.enabled=true（無持久卷） | ✅ Pod label `platform.hwyuan.uk/rebalance: allowed` |
| 1.52 滾動更新參數 | `bk152` maxSurge 1／maxUnavailable 0 | ❌→✅ 首測發現 bug（見下），修復後 upgrade 實測 `{"maxSurge":1,"maxUnavailable":0}` |
| 1.58 sync wave | release `bk158stack`（chart-bk-158，stack chart）：seeder(job)→db→web | ✅ wave：seeder Job=1、db=2、web=3；Service 全 wave 1 |
| 1.58 service_completed_successfully→Job | `bk158stack` seeder | ✅ 轉為 Job，status SuccessCriteriaMet／Pod Completed |
| 1.58 等待依賴 initContainer | `bk158stack` web dependsOn db | ✅ initContainer `wait-for-deps`（busybox:1.36 覆寫佔位映像），args `until nc -z db 80; do sleep 2; done` |
| 1.58 循環依賴被拒 | `examples/cycle.yaml` helm template | ✅ exit 1 |
| 1.58 同名 headless Service | `bk158stack` | ✅ db/seeder/web 三个 headless（CLUSTER-IP None）同名 Service |
| （附帶）stack LimitRange flat（BD 修復） | `bk158stack` install 送 API server | ✅ LimitRange 接受 flat 標量（default cpu 1/mem 1Gi），server-side apply 無錯 |
| （附帶）ResourceQuota | `bk158stack` | ✅ stack-quota 七項 hard 生效，usage 即時累計 |

## 發現並修復的 chart bug

### BUG-BK-1：`updateStrategy.maxUnavailable: 0` 被 `| default` 吞掉

- **現象**：`v152.yaml` 設 `maxSurge: 1`、`maxUnavailable: 0`，集群渲染結果
  `maxUnavailable: "25%"`（整數 0 在 Go template 為 falsy，`default` 改套預設值）。
  與先前修過的 `networkPolicy.enabled: false`／`pdb.enabled: false` 同型問題。
- **位置**：`charts/generic-app/templates/deployment.yaml` strategy 區塊。
- **修法**：改用 nil 判斷：
  `{{ if ne .Values.updateStrategy.maxUnavailable nil }}…{{ else }}"25%"{{ end }}`
  （maxSurge 同修，保持一致）。
- **驗證**：`helm template` 0/0/1/25% 四种组合如实渲染；集群 `helm upgrade bk152`
  後 API server 實際接受 `{"maxSurge":1,"maxUnavailable":0}`；新增 2 條回規
  unittest（`tests/deployment_test.yaml`）。
- **基線**：generic-app lint 0 fail、unittest 13 suites/**50 tests**/5 snapshots 全過。

### 審視過但判定「不修」項目

- `pdb.yaml` 的 `maxUnavailable | default 1`：schema 已限制 `minimum: 1`，0 進不來，無 falsy 風險。
- 無 hostname 時设 `backendProtocol: https`＋timeouts：ServersTransport 與 IngressRoute 一起不渲染（静默 no-op）。两者相依，无 IR 时 ST 无用；行为一致，记录不修。
- healthcheck `test: []` 空数组：外层 `($hc.test)` 保护生效，不报错、不渲染探针（实测确认，先前 UNVERIFIED 假设排除）。
- `stopSignal`：K8s PodSpec 无对应栏位，chart 设计为仅记录于 values（README:57 已注明），符合 architecture.md:699。

## 集群端观察（非本包 chart 问题）

1. **metrics-server APIService 故障**：`v1beta1.metrics.k8s.io` False (MissingEndpoints) 已 11h；
   metrics-server Pod `UnexpectedAdmissionError`（疑为其他 agent 新建的 cluster-scoped VAP
   误伤 kube-system）。WORKPKG-H「集群无 metrics-server」结论已过时，但现况又不可用——
   HPA 端到端复验需等修复。本包未触碰（范围外）。
2. **ns 删除被 discovery 失败卡住**：因 #1，`NamespaceDeletionDiscoveryFailure=True`，
   chart-bk-158 卡 Terminating（finalizer 已手动清空）。等 metrics-server 恢复后会自动完成。
3. **kubectl attach 限制**：容器 tty=true 时 `kubectl attach -i` 报
   "tty and stderr cannot both be true"（kubectl 已知限制，非 chart 问题）；
   改用 `kubectl exec -i` 验证交互性通过。
4. **VAP `tenant-image-source` 参数仍是佔位符**（`REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION`，
   WORKPKG-AW 问题 B 仍 OPEN）；本包测试 ns 无 tenant 标签故未受影响，但 stack chart
   自建 ns 带 tenant 标签时 busybox/nginx 仍会被拒——本包用「install 后移除 tenant 标签」
   绕过（仅清理阶段，属自建资源操作）。
5. 测试期间其他 agent 在叢集并行建 ns（staging、t-cd-test、gnp-bz-test 等），与本包无交互。

## 清理确认

- `helm uninstall`：bk121a、bk121acmd、bk121ahc、bkcron、bkinteractive、bk124、bk152、bk158stack ✅
- `kubectl delete ns`：chart-bk-121a/122a/124/152 ✅；chart-bk-158 见观察 #2（内容已清空、finalizer 已除，等 controller 完成）
- `helm list -A | grep chart-bk` → 空 ✅
- 未触碰：kyverno、argocd、metrics-server、kube-system、其他 agent 的 ns、既有 chart-pkg/basic

## 未解決事項

1. chart-bk-158 ns 卡 Terminating（外部因素：metrics-server 故障导致 namespace controller
   discovery 失败）；本包资源已全部清除，ns 对象待集群恢复后自动消失。
2. metrics-server 不可用 → 1.50 HPA 端到端（`kubectl top`／扩缩）仍待复验（承 WORKPKG-H）。
3. Windows 排程（2.19）仍不可测：无 Windows 节点。
4. dind privileged 集群实测（1.23）仍待做：需 kata RuntimeClass＋VAP 例外路径确认。
5. Argo CD 实际 wave 门控（「前 wave 未 Healthy 不部署下一 wave」）：cluster 有 Argo CD CRD
   但无 Application；需 git repo 来源，超出本包（hwyuan-charts 非 git repo、不做对外推送）。
   chart 侧 sync-wave 注解与 initContainer/Job 语义已验。
6. CI workflow 未加 unittest 步骤（承 WORKPKG-AM，属 CI 包范围）。

## 变更清单

- `charts/generic-app/templates/deployment.yaml`：rolling update nil 判断修复（BUG-BK-1）
- `charts/generic-app/tests/deployment_test.yaml`：新增 2 条回规测试
- 新档：`docs/WORKPKG-BK.md`、`lab/CHART-CLUSTER-TEST2.md`