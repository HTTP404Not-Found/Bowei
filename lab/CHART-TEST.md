# generic-app chart 實測報告（cert-demo @ RKE2）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（Asia/Taipei）
Chart：`/home/ubuntu/hwyuan/hwyuan-charts/charts/generic-app/`
Cluster：RKE2 v1.37.3+rke2r1，4× t3.large（3 worker + 1 control-plane）
Namespace：`cert-demo`（本測新建）

## 結論摘要

| 項目 | 結果 |
|---|---|
| helm template 渲染 | ✅ 成功（Deployment/Service/HPA/PDB/IngressRoute 五種資源） |
| Deployment Running | ✅ 曾達 2/2 Available，pod 分散在 2 台 worker |
| Service 连通 | ✅ pod 內 `curl http://cert-demo/` 回 200 + nginx HTML |
| HPA | ✅ 物件建立成功，metrics-server 有回 cpu 利用率（0%→30%/70%）；未完成scale-up驗証（見下方事故） |
| PDB | ✅ 建立成功，`ALLOWED DISRUPTIONS=1` |
| IngressRoute (Traefik CRD) | ✅ 建立成功（traefik.io/v1alpha1） |
| topologySpread | ✅ constraint 渲染正確；實際觀測 2 個 pod 落在不同節點（ip-172-31-38-199 / ip-172-31-0-41） |
| readiness/startup probe | ✅ HEALTHCHECK→probe 轉換正確（CMD-SHELL → /bin/sh -c） |

## 使用的 values

以 `examples/basic.yaml` 為本改寫 `/tmp/cert-demo-values.yaml`，主要差異：
- image 改用節點已快取的 `nginx:latest`（避免拉新鏡像）
- `networkPolicy.enabled: false`（無 tcp/udp 埠時不會渲染，明示关闭）
- hostname/NGINX_HOST 改為 `cert-demo.apps.hwyuan.uk`

## Chart bug（實測發現）

### Bug 1：`hostname` 同時注入 Pod `spec.hostname`，含點時 Deployment 被 APIServer 拒絕

`values.hostname`（IngressRoute Host 規則用，如 `cert-demo.apps.hwyuan.uk`）被
`templates/_helpers.tpl` 的 `generic-app.podSpec` 直接塞進 pod spec 的 `hostname` 欄位：

```
The Deployment "cert-demo" is invalid: spec.template.spec.hostname:
Invalid value: "cert-demo.apps.hwyuan.uk": must not contain dots
```

K8s pod hostname 不得含點。凡是 uses FQDN hostname 的 service mode 部署都会直接失败。
**臨時规避**：render 後手動刪掉 `hostname:` 行再 apply（本測做法，見 `/tmp/chart-test-fixed.yaml`）。
**建議修正**：pod hostname 要嘛不渲染、要嘛取 FQDN 第一段（`cert-demo`）。

### Bug 2：`examples/basic.yaml` 的 healthcheck 用 `wget`，但 `nginx:latest`（debian 基）無 wget

```
Startup probe failed: /bin/sh: 1: wget: not found
```

pod 反覆重啟（startup probe 失敗）。改 `curl -fsS` 後正常。範例檔建議改用 curl 或標注映像需求。

### 操作備忘

- chart 產出的 manifest **沒有 namespace 欄位**，`kubectl apply -f` 前需 `kubectl apply -n cert-demo -f ...`（本測第一次 apply 誤落入 `default` ns，已删除該誤建 deployment）。

## 实际輸出（證據）

### helm template

```
$ helm template cert-demo . -f /tmp/cert-demo-values.yaml -n cert-demo
→ 渲染出：PodDisruptionBudget / Service / Deployment / HPA / IngressRoute（5 種）
```

### Deployment Running（2/2，topologySpread 生效，跨 2 台 worker）

```
$ kubectl get pods -n cert-demo -o wide
NAME                        READY   STATUS    RESTARTS   AGE   IP           NODE
cert-demo-c785745f5-6ltgc   1/1     Running   0          20s   10.42.4.35   ip-172-31-38-199
cert-demo-c785745f5-mrhrb   1/1     Running   0          31s   10.42.1.45   ip-172-31-0-41

$ kubectl get deploy cert-demo -n cert-demo
NAME                  READY   UP-TO-DATE   AVAILABLE   AGE
deployment.apps/cert-demo   2/2     2            2           2m5s
```

### Service / Endpoints / 连通

```
$ kubectl get svc -n cert-demo
NAME        TYPE        CLUSTER-IP    PORT(S)
service/cert-demo   ClusterIP   10.43.44.27   80/TCP

$ kubectl get endpoints cert-demo -n cert-demo
NAME        ENDPOINTS
cert-demo   10.42.4.58:80,10.42.4.59:80

$ kubectl exec -n cert-demo <pod> -- curl -s -o /dev/null -w '%{http_code}' http://cert-demo/
200
```

### HPA（metrics-server 有供指標）

```
$ kubectl get hpa -n cert-demo
NAME        REFERENCE              TARGETS        MINPODS   MAXPODS   REPLICAS
cert-demo   Deployment/cert-demo   cpu: 30%/70%   2         5         2
（壓測前曾見 cpu: 0%/70%；rke2-metrics-server 存在且 kubectl top 正常）
```

HPA scale-up 未完整驗証：壓測期間集群disk壓力爆發（見下），為止血已刪 HPA 並縮 deployment 至 0。

### PDB

```
$ kubectl get pdb -n cert-demo
NAME               MIN AVAILABLE   MAX UNAVAILABLE   ALLOWED DISRUPTIONS
poddisruptionbudget.policy/cert-demo   N/A             1                 1
```

### IngressRoute（Traefik CRD 存在，rke2-traefik 在跑）

```
$ kubectl get ingressroute cert-demo -n cert-demo -o jsonpath='{.spec}'
{"entryPoints":["web"],"routes":[{"kind":"Rule","match":"Host(`cert-demo.apps.hwyuan.uk`)","services":[{"name":"cert-demo","port":"http"}]}]}
```

### topologySpread constraint（渲染正確）

```
$ kubectl get pod <pod> -o jsonpath='{.spec.topologySpreadConstraints}'
[{"labelSelector":{"matchLabels":{"app.kubernetes.io/instance":"cert-demo","app.kubernetes.io/name":"cert-demo"}},
  "maxSkew":1,"topologyKey":"kubernetes.io/hostname","whenUnsatisfiable":"ScheduleAnyway"}]
```

實際觀測：2 個 Running pod 分别落在 ip-172-31-38-199 與 ip-172-31-0-41（不同節點，maxSkew=1 满足）。

### probe 轉換（HEALTHCHECK → readiness/startup）

```
$ kubectl get pod <pod> -o jsonpath='{.spec.containers[0].readinessProbe.exec.command}'
["/bin/sh","-c","curl -fsS http://localhost/ > /dev/null || exit 1"]
```

## 事故記錄：壓測引發集群 disk-pressure（未完成 HPA scale-up 驗証的原因）

1. 用兩個 `nginx` image 的壓測 pod（`cpu-load`/`cpu-load2`）以無限 curl 迴圈打 cert-demo Service。
2. cert-demo pod 的 nginx **access log 寫入 stdout → 節點 ephemeral-storage**，加上壓測 pod 自身日誌與反复 image pull（kubelet imageGC 删 image → 再 pull），三个 worker  nodes 接連進入 `DiskPressure=True`（05:46–05:47 起），全部掛上 `node.kubernetes.io/disk-pressure:NoSchedule` taint。
3. kubelet 開始 eviction 循環：cert-demo、demo（nginx/whoami）、hwyuan-portal（backend/frontend）的 pod 都被 evict，deployment 不斷重建 → 日誌與 image 再塞磁碟 → 恶性循環。
4. 止血措施（已執行）：
   - 删除 `cpu-load`/`cpu-load2` 壓測 pod
   - `kubectl delete hpa cert-demo -n cert-demo`
   - `kubectl scale deploy cert-demo --replicas=0`
   - 清掉各 ns 的 Failed/Succeeded（Evicted/Completed）pod 物件释放日誌
   - **未**删除任何既有 deployment/service；未 SSH 節點（private IP 不通、aws CLI 憑證 AuthFailure，無法手動清 disk）
5. 現況：節點 taint  intermittently 恢复（ip-172-31-0-41 曾一度 `<none>`），imageGC 持续收斂中。demo ns 的 nginx/whoami 仍在重建（部分 Running）。

### 教訓（chart/流程层面）

- 压测类工作负载应限制日誌量（`terminationLogPolicy`、或压测时临时调低 nginx access log），且避免在 disk 紧的集群上跑无限迴圈压测。
- HPA scale-up 驗証應改用「burn CPU in existing pod」（本測後段已改用此法，惟被 eviction 中斷）。

## 檔案

- `/tmp/cert-demo-values.yaml` — 實測用 values
- `/tmp/chart-test.yaml` — helm template 原始輸出
- `/tmp/chart-test-fixed.yaml` — 移除 pod hostname 行後的實際 apply 版本
- 本檔：`/home/ubuntu/hwyuan/lab/CHART-TEST.md`
