# TENANT-CHART-TEST：tenant chart 集群實測記錄（WORKPKG-CD 附件）

日期：2026-12-16（Asia/Taipei）。集群：rke2 v1.37.3+rke2r1（4 節點 Ready）、rke2-canal、helm v4.3.3。
測試 ns：`t-cd-test`（tenant=cd-test、tier=shared）；連通性對照 ns：`cd-ctl-net`（同租戶標籤、無 t- 前綴）。
chart：`hwyuan-charts/charts/tenant/`（未改動）。正式報告見 `docs/WORKPKG-CD.md`。本檔為指令＋實際輸出記錄。

## 0. 前置檢查

```
$ kubectl version → Server v1.37.3+rke2r1；4 節點 Ready
$ kubectl get ns → traefik ns 存在（svc LoadBalancer、EXTERNAL-IP=<pending>）
$ kubectl api-resources | grep globalnetwork
  globalnetworkpolicies   crd.projectcalico.org/v1   GlobalNetworkPolicy
  （無 projectcalico.org/v3 group）
$ kubectl get vpol → tenant-images（READY=true）
$ kubectl get clusterpolicy → dedicated-mutate/validate、shared-pool-mutate/validate 全 READY=False（legacy 不支援）
```

## 1. helm install 實測

### 1.1 預設 values → 失敗（GNP apiVersion）

```
$ helm install cd-test charts/tenant --set tenant=cd-test -n default
Error: INSTALLATION FAILED: unable to build kubernetes objects from release manifest:
resource mapping not found for name: "t-cd-test-deny" namespace: "" from "":
no matches for kind "GlobalNetworkPolicy" in version "projectcalico.org/v3"
ensure CRDs are installed first
```

失敗於 build 階段、未建立任何资源（`helm list` 空、無 ns）。

### 1.2 關 GNP → 部分成功、LimitRange 被拒

```
$ helm install cd-test charts/tenant --set tenant=cd-test --set calicoGlobalPolicy.enabled=false -n default
Error: INSTALLATION FAILED: server-side apply failed for object t-cd-test/tenant-defaults /v1, Kind=LimitRange:
  .spec.limits[0].default.limits: expected any scalar, got &{map[cpu:1 memory:1Gi]}
  .spec.limits[0].default.requests: expected any scalar, got &{map[cpu:100m memory:128Mi]}
  .spec.limits[0].defaultRequest.requests: expected any scalar, got &{map[cpu:100m memory:128Mi]}
```

已建：Namespace t-cd-test、ResourceQuota、NetworkPolicy。`kubectl explain limits.spec.limits` → `default <map[string]Quantity>`（扁平）確認模板巢狀錯誤。

### 1.3 關 GNP＋LimitRange → 成功

```
$ helm install cd-test charts/tenant --set tenant=cd-test \
    --set calicoGlobalPolicy.enabled=false --set limitRange.enabled=false -n default
NAME: cd-test  STATUS: deployed  CHART: tenant-0.1.0
```

## 2. 結構驗證（t-cd-test）

```
$ kubectl get ns t-cd-test --show-labels
platform.hwyuan.uk/tenant=cd-test, platform.hwyuan.uk/tier=shared,
pod-security.kubernetes.io/enforce=privileged, audit=privileged, warn=privileged,
enforce-version=latest, kubernetes.io/metadata.name=t-cd-test, helm.sh/chart=tenant-0.1.0

$ kubectl get resourcequota tenant-quota -n t-cd-test -o jsonpath='{.spec.hard}'
{"limits.cpu":"8","limits.memory":"16Gi","persistentvolumeclaims":"10","pods":"20",
 "requests.cpu":"4","requests.memory":"8Gi","requests.storage":"50Gi"}

$ kubectl get networkpolicy tenant-baseline -n t-cd-test -o yaml
  ingress: 同 ns podSelector ＋ namespaceSelector kubernetes.io/metadata.name In [traefik]
  egress:  kube-system:53 UDP/TCP ＋ 同 ns ＋ ipBlock 0.0.0.0/0
```

## 3. VAP 准入實測（t-cd-test）

```
# 一般 pod → Kyverno tenant-images 擋（缺陷 C；REPLACE 佔位符未替换）
$ kubectl apply -f pod-normal.yaml
Error: admission webhook "vpol.validate.kyverno.svc-fail" denied the request:
Policy tenant-images failed: 映像必須來自平台快取 ECR 前綴或自己租戶的 tenants/<tenant>/ repo，且以 digest（@sha256:...）參照

# hostNetwork → VAP 拒 ✅
$ kubectl apply -f pod-hostnetwork.yaml
Error: ValidatingAdmissionPolicy 'tenant-host-isolation' with binding 'tenant-host-isolation'
denied request: 共享池 Pod 不得使用 hostNetwork／hostPID／hostIPC

# privileged → VAP 拒 ✅
Error: ...'tenant-host-isolation'... denied request: privileged 只在 kata runtime 或自己租戶的專屬節點允許

# NodePort Service → VAP 拒 ✅
Error: ValidatingAdmissionPolicy 'tenant-kata-annotations-and-svc'...
denied request: 租戶不得建立 NodePort 或 LoadBalancer Service（tcp-gateway 例外另行處理）
```

顺序：VAP（in-tree）先於 Kyverno webhook（hostNetwork／privileged 拿到 VAP 訊息而非映像訊息）。

## 4. 對照 ns 連通性（cd-ctl-net；chart 同一份 NP＋busybox client／nginx sink 80&25）

基线（GNP 未套用）：

```
T1 同 ns :80   → ok80            ✅ NP 同 ns 互通
T2 同 ns :25   → ok25            ✅ 基线可通（有聆聽）
T3 DNS         → CoreDNS 10.43.0.10 回應 ✅（busybox 短名 NXDOMAIN 属正常）
T4 網際網路    → nc 8.8.8.8 53 OK＋wget example.com 取回 HTML ✅
T5 IMDS        → HTTP/1.1 401 Unauthorized ✅ 基线可達（可区分）
```

## 5. GNP 實測（A/B/A；手動修正版＝chart spec＋crd.projectcalico.org/v1）

套用後等 70s：

```
T6  :25 → wget: download timed out        ❌ 被擋（GNP deny TCP 25）✅预期
T7  :80 → ok80                            ✅ Allow 基準生效
T8  IMDS → wget: download timed out       ❌ 被擋（GNP deny 169.254.0.0/16）✅预期；基线 401 可区分
T9  DNS FQDN → kubernetes.default.svc.cluster.local → 10.43.0.1  ✅
T10 8.8.8.8:53 → OK                       ✅ 不在 deny 清單
```

刪除 GNP、等 70s 重測：

```
T11 :25 → ok25（恢復）   T12 IMDS → 401（恢復可達）   T13 :80 → ok80
```

结论：canal Felix 執行本 GNP 之 egress deny（網段＋埠）成立、可逆；chart GNP 語義正確、僅 apiVersion 錯誤。

## 6. ResourceQuota 強制（t-cd-test；以 PVC 計數）

```
$ helm upgrade cd-test ... --set resourceQuota.hard.persistentvolumeclaims=1  → REVISION 2 deployed
$ kubectl apply -f pvc1.yaml → cd-pvc-1 created
$ kubectl apply -f pvc2.yaml → Error (Forbidden): exceeded quota: tenant-quota,
    requested: persistentvolumeclaims=1, used: persistentvolumeclaims=1, limited: persistentvolumeclaims=1
$ status.used → persistentvolumeclaims:1, requests.storage:1Gi ✅
```

## 7. dedicated tier（BLOCKED）

- 第一次 `helm install cd-ded --set tier=dedicated`：ns 標籤實測到 `platform.hwyuan.uk/tier=dedicated` ✅，其後 API server 中斷。
- 集群中斷約 15 分钟（`dial tcp ...:6443: i/o timeout`，重試 14+ 次；与 WORKPKG-G 同類）。
- 恢復後 `t-cd-ded` 卡 Terminating、install 被 `being terminated` 拒×2；達 3 次失敗停手。ns 其後確认完全消失。
- dedicated VAP 規則（runtimeClassName required 等）集群行為【不確定】；shared tier 之 tier 變數錨定已證。

## 8. 清理

```
helm uninstall cd-test / cd-ded → uninstalled
kubectl delete ns cd-ctl-net    → deleted
殘留檢查：無 t-cd*／cd-ctl* ns、無 cd-* release、無 cd 相关 GNP、無 cd-pvc ✅
```

## 9. 缺陷汇總（供 chart／政策端修復）

| # | 位置 | 問題 | 建議修法 |
|---|---|---|---|
| A | chart `globalnetworkpolicy.yaml` | `projectcalico.org/v3` 本集群只有 `crd.projectcalico.org/v1` → install 失敗 | apiVersion 设 value 或探測；或改 canal 系 group |
| B | chart `limitrange.yaml` | default／defaultRequest 巢狀渲染；API 要扁平 `map[string]Quantity` | 改扁平；加 `--dry-run=server` 類 schema 驗證測試 |
| C | Kyverno `tenant-images`（1.17／1.18 端） | ECR 佔位符未替换→t-* ns 無 pod 可建 | 替換為真實 ECR host 或加放行分支（對齊 VAP 側 `contains('REPLACE')` 設計） |
