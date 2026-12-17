# WORKPKG-CD：1.19 tenant chart 叢集實測（任務 1.19／1.19a 集群端驗證）

日期：2026-12-16（Asia/Taipei）。範圍：`hwyuan-charts/charts/tenant/` 之 helm install 實測——tier 標籤、ResourceQuota、VAP 准入、NetworkPolicy、Calico GNP（合 WORKPKG-BW／CNI-TEST 之 GNP 發現）。
集群：rke2 v1.37.3+rke2r1，4 節點皆 Ready；CNI 為 rke2-canal；helm v4.3.3。KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`。
測試 ns：`t-cd-test`（tenant=cd-test、tier=shared，符合 VAP tenant 規則：t-* 前綴＋`platform.hwyuan.uk/tenant` 標籤）。chart 未改動（BK 在跑）。

## 結論

1. **chart 端可安裝、結構正確**：`helm install` 後 Namespace（含 `platform.hwyuan.uk/tier`、`platform.hwyuan.uk/tenant`、PSA privileged 標籤）、ResourceQuota、NetworkPolicy 均正確產出（WORKPKG-AD 的 tier 標籤在集群端確認生效）。
2. **發現 3 個集群端缺陷**（本工作包最重要產出）：
   - **缺陷 A（chart）**：GNP 模板 apiVersion 用 `projectcalico.org/v3`，但本集群（rke2-canal 附帶）只有 `crd.projectcalico.org/v1` → 預設 values `helm install` 直接失敗（build manifest 階段）。
   - **缺陷 B（chart）**：LimitRange 模板把 `default`／`defaultRequest` 渲染成巢狀 `{requests:{...}, limits:{...}}`；k8s API 的 LimitRangeItem.default 是扁平 `map[string]Quantity`（`kubectl explain` 確認）→ server-side apply 拒绝、release failed。helm unittest 測不到此類 schema 錯誤。
   - **缺陷 C（集群政策，1.17／1.18 端）**：Kyverno ValidatingPolicy `tenant-images` 要求 t-* ns 內所有映像符合 `REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com/...@sha256:...` 正則——**佔位符从未替换**，故目前 t-* ns 內任何真實映像的 pod 都被拒。租戶 workload 在 ECR mirror 設定完成前無法運行。
3. **VAP 錨定實測通過**（缺陷 C 不影響准入層驗證）：三個負例全部被 VAP 拒绝且訊息明確——證明 VAP 的 `namespaceSelector: platform.hwyuan.uk/tenant Exists` 與 `tier` 變數（讀 chart 產出的標籤）確實作用：
   - hostNetwork pod → `tenant-host-isolation` 拒（共享池不得使用 hostNetwork／hostPID／hostIPC）
   - privileged pod → `tenant-host-isolation` 拒（privileged 只在 kata 或 dedicated 專屬節點）
   - NodePort Service → `tenant-kata-annotations-and-svc` 拒（租戶不得建 NodePort／LoadBalancer）
4. **NetworkPolicy 實測通過**（於帶相同租戶標籤的對照 ns `cd-ctl-net`，見「偏差聲明」）：同 ns 互通 ✅、CoreDNS 出站（FQDN 解析→10.43.0.1）✅、網際網路出站（TCP 8.8.8.8:53＋HTTP example.com）✅。
5. **GNP enforcement 實測通過（A/B/A 對照）**：以缺陷 A 的修正版（`crd.projectcalico.org/v1`、spec 同 chart 模板）套用後——TCP 25 出站被擋（timeout）、IMDS 169.254.169.254 被擋（timeout）；:80 與 DNS、一般出站仍通（Allow 基準生效）。刪除 GNP 後 :25 與 IMDS 恢復——**擋除確由 GNP 造成、且可逆**。合 BZ（CNI-TEST T5–T7）：canal 內嵌 Felix 執行 Calico GNP 再次確認。
6. **IMDS 基线可區分**：本集群 IMDS 基线**可達**（無 GNP 時回 HTTP 401）→ GNP 的 IMDS deny 净效果**可区分**（套用後 timeout）。CNI-TEST／WORKPKG-AW 所述「IMDS baseline 不可達、無法區分」的問題在本集群不成立。
7. **ResourceQuota 強制實測通過**：`helm upgrade` 把 `hard.persistentvolumeclaims` 設為 1 後，第 1 個 PVC 成功、第 2 個被拒（`exceeded quota: tenant-quota`），quota status used 正確計數。
8. **清理完成**：release、ns、PVC、GNP 全數移除，殘留檢查通過。

## 逐項證據（實際輸出摘錄）

### 1. 預設 values 安裝失敗（缺陷 A）

```
$ helm install cd-test charts/tenant --set tenant=cd-test -n default
Error: INSTALLATION FAILED: unable to build kubernetes objects from release manifest:
resource mapping not found for name: "t-cd-test-deny" namespace: "" from "":
no matches for kind "GlobalNetworkPolicy" in version "projectcalico.org/v3"
```

```
$ kubectl api-resources | grep globalnetwork
globalnetworkpolicies   crd.projectcalico.org/v1   ...   GlobalNetworkPolicy
```

集群只有 `crd.projectcalico.org/v1`（rke2-canal 附帶）；chart 模板写 `projectcalico.org/v3`（Tigera operator 系）。CNI-TEST 實測用 `crd.projectcalico.org/v1` 可建可擋。

### 2. LimitRange 失敗（缺陷 B）

關掉 GNP 後重裝：Namespace／ResourceQuota／NetworkPolicy 建成，LimitRange 被 SSA 拒：

```
Error: INSTALLATION FAILED: server-side apply failed for object t-cd-test/tenant-defaults /v1, Kind=LimitRange:
  .spec.limits[0].default.limits: expected any scalar, got &{map[cpu:1 memory:1Gi]}
  .spec.limits[0].default.requests: expected any scalar, got &{map[cpu:100m memory:128Mi]}
  .spec.limits[0].defaultRequest.requests: expected any scalar, got &{map[cpu:100m memory:128Mi]}
```

```
$ kubectl explain limits.spec.limits
  default  <map[string]Quantity>   ← 扁平結構，非巢狀 ResourceRequirements
```

chart 模板（`limitrange.yaml`）渲染 `default: {requests: {...}, limits: {...}}`；正確寫法應為 `default: {cpu: "1", memory: 1Gi}`（扁平）。values.yaml 的數值本身正確，只是模板巢狀錯誤。

### 3. 繞過缺陷後安裝成功＋結構驗證

```
$ helm install cd-test charts/tenant --set tenant=cd-test \
    --set calicoGlobalPolicy.enabled=false --set limitRange.enabled=false -n default
NAME: cd-test   STATUS: deployed
```

Namespace `t-cd-test` 標籤（實測）：

```
platform.hwyuan.uk/tenant=cd-test
platform.hwyuan.uk/tier=shared          ← WORKPKG-AD 新增之 tier 標籤，集群端確認
pod-security.kubernetes.io/enforce=privileged（audit／warn／enforce-version=latest 同）
```

ResourceQuota `tenant-quota` hard：`requests.cpu:4, requests.memory:8Gi, limits.cpu:8, limits.memory:16Gi, requests.storage:50Gi, persistentvolumeclaims:10, pods:20` ✅
NetworkPolicy `tenant-baseline`：ingress（同 ns＋`kubernetes.io/metadata.name in [traefik]`）、egress（kube-system:53 UDP/TCP＋同 ns＋0.0.0.0/0 ipBlock）✅（本集群 traefik 確實位于 `traefik` ns，與 WORKPKG-G 記錄的「traefik 在 kube-system」不同——集群其後已改，chart 預設值現在恰好正確）。

### 4. VAP 准入實測（t-cd-test，tier=shared）

| 測試 | 結果 | 實際訊息 |
|---|---|---|
| 一般 pod（busybox:1.36） | ❌ 被 **Kyverno** 擋（非 VAP） | `admission webhook "vpol.validate.kyverno.svc-fail" denied: Policy tenant-images failed: 映像必須來自平台快取 ECR 前綴或自己租戶的 tenants/<tenant>/ repo，且以 digest（@sha256:...）參照` |
| hostNetwork pod | ✅ VAP 拒 | `ValidatingAdmissionPolicy 'tenant-host-isolation' ... denied: 共享池 Pod 不得使用 hostNetwork／hostPID／hostIPC` |
| privileged pod | ✅ VAP 拒 | `...'tenant-host-isolation' ... denied: privileged 只在 kata runtime 或自己租戶的專屬節點允許` |
| NodePort Service | ✅ VAP 拒 | `...'tenant-kata-annotations-and-svc' ... denied: 租戶不得建立 NodePort 或 LoadBalancer Service` |

順序觀察：VAP（in-tree）先於 Kyverno webhook 評估——hostNetwork／privileged pod 拿到的是 VAP 訊息而非映像政策訊息。

**缺陷 C 細節**：`tenant-images` 是 Kyverno `policies.kyverno.io/v1` ValidatingPolicy（annotation `hwyuan.uk/task: 1.17,1.18`），表達式對 `t-` 前綴 ns 要求映像符合含**字面 `REPLACE_ACCOUNT`／`REPLACE_REGION`** 的正則（mirrorRe／tenantRe 變數）。佔位符未替换→正則永不匹配→t-* ns 內無 pod 可建。VAP 端 `tenant-image-source` 的 params ConfigMap 同為 REPLACE 佔位，但其表達式有 `ecrHost.contains('REPLACE')` 放行分支，故 VAP 不擋；擋除的是 Kyverno 側。

### 5. 偏差聲明：NetworkPolicy／GNP 連通性測試於對照 ns

因缺陷 C，t-cd-test 內無法跑任何 pod，連通性測試改於對照 ns `cd-ctl-net` 執行：
- 標籤 `platform.hwyuan.uk/tenant=cd-test`（使 chart 语義的 GNP namespaceSelector 锚定得到）；**無** t- 前綴（使 tenant-images 不適用、busybox／nginx 可跑）。
- 套用 **chart 渲染出的同一份** NetworkPolicy（`helm template --show-only templates/networkpolicy.yaml`，僅 namespace 改名）。
- 此為等價測試：NP／GNP 語義与 ns 名称无关；t-cd-test 端的結構驗證（§3）与准入驗證（§4）仍直接在 t-cd-test 完成。

### 6. NetworkPolicy 基线（對照 ns，GNP 未套用）

| # | 測試 | 結果 |
|---|---|---|
| T1 | client→sink:80（同 ns） | ✅ `ok80` |
| T2 | client→sink:25（同 ns、有聆聽） | ✅ `ok25`（基线：k8s NP 不擋、GNP 未套用） |
| T3 | DNS | ✅ CoreDNS 10.43.0.10 回應（busybox 短名 NXDOMAIN 属正常，FQDN 见 T9） |
| T4 | 網際網路出站 | ✅ `nc 8.8.8.8 53` OK＋`wget http://example.com/` 取回 HTML |
| T5 | IMDS 基线 | ✅ **可達**：`HTTP/1.1 401 Unauthorized`（非 timeout——基线可区分） |

### 7. GNP 實測（手動修正版，spec＝chart 模板；A/B/A）

手動 GNP：`apiVersion: crd.projectcalico.org/v1`、`namespaceSelector: platform.hwyuan.uk/tenant == 'cd-test'`、order 100、Egress deny（169.254.0.0/16；TCP 25/465/587；UDP 19/123/137/138/1900/5353/11211）＋末位 Allow。套用後等 70s（CNI-TEST T5' 之 felix 同步延遲經驗）：

| # | 測試 | GNP 套用後 | 刪除 GNP 後（70s 後重測） |
|---|---|---|---|
| T6/T11 | client→sink:25 | ❌ `wget: download timed out`（GNP deny TCP 25） | ✅ `ok25`（恢復） |
| T7/T13 | client→sink:80 | ✅ `ok80`（Allow 基準） | ✅ `ok80` |
| T8/T12 | IMDS 169.254.169.254 | ❌ `timed out`（GNP deny 169.254.0.0/16；基线 401 可区分） | ✅ `401 Unauthorized`（恢復可達） |
| T9 | DNS FQDN | ✅ `kubernetes.default.svc.cluster.local → 10.43.0.1` | — |
| T10 | 8.8.8.8:53 | ✅ OK（不在 deny 清單） | — |

结论：canal Felix 對本 GNP 的 egress deny（網段＋埠）enforcement 成立，且刪除後恢復——合 BZ／CNI-TEST T7 的發現，並補上「IMDS deny 净效果可区分」的結論。chart GNP 模板的**語義**（含末位 Allow 基準）正確；問題只在 apiVersion（缺陷 A）。

### 8. ResourceQuota 強制實測（t-cd-test）

```
$ helm upgrade cd-test ... --set resourceQuota.hard.persistentvolumeclaims=1   # REVISION 2
$ kubectl apply -f pvc1.yaml   → persistentvolumeclaim/cd-pvc-1 created
$ kubectl apply -f pvc2.yaml   → Error: exceeded quota: tenant-quota,
    requested: persistentvolumeclaims=1, used: persistentvolumeclaims=1, limited: persistentvolumeclaims=1
$ quota status.used → persistentvolumeclaims:1, requests.storage:1Gi   ✅
```

（以 PVC 計數測試，因缺陷 C 使 pod 無法建立；quota 對 pod 的強制属同一機制。）

### 9. dedicated tier 集群實測：BLOCKED

- `helm install cd-ded ... --set tier=dedicated`：第一次因 **API server 中斷**（`dial tcp ...:6443: i/o timeout`，与 WORKPKG-G 記錄同類）失敗；其後集群中斷約 15 分钟（重試 14+ 次）。
- 恢復後重試：`t-cd-ded` ns 卡 Terminating（中斷殘留），两次 install 均被 `being terminated` 拒；第三次等待後 ns 已消失但 install 又遇殘留冲突。已達 3 次失敗停手条件。
- **已證**：`--set tier=dedicated` 时 ns 標籤產出 `platform.hwyuan.uk/tier=dedicated`（第一次 install 成功時實測到）；VAP `tier` 變數讀该標籤的机制已由 shared tier 三個負例證明。
- **未證**【不確定】：dedicated 专属規則（無 runtimeClassName 被拒、privileged＋專屬節點 nodeSelector 放行）在集群端的實际行為。

### 10. 其他集群觀察

- Kyverno legacy ClusterPolicy `dedicated-mutate`／`dedicated-validate`／`shared-pool-mutate`／`shared-pool-validate` 全部 `READY=False`：「legacy kyverno.io policies are no longer supported, migrate to policies.kyverno.io」——WORKPKG-AD 所述以 Kyverno 准入政策锚定 tier 的路線，在本集群 Kyverno 版本下**未 enforcement**；實际生效的是 VAP 側（tenant-host-isolation 等）。
- traefik：`traefik` ns 存在、svc 為 LoadBalancer 但 `EXTERNAL-IP=<pending>` → Traefik 入站連通性無法實測（NP 的 traefik ns 錨定僅結構驗證）。
- API server 不穩：測試期間約 15 分钟完全不可達（多节点重試皆 timeout），与 WORKPKG-G 記錄的集群不穩一致。

### 11. 清理（實測）

```
helm uninstall cd-test / cd-ded        → uninstalled
kubectl delete ns cd-ctl-net           → deleted
殘留檢查：無 t-cd*／cd-ctl* ns、無 cd-* release、無 cd 相关 GNP、無 cd-pvc   ✅
```

（t-cd-test ns 随 release 移除级联刪除；t-cd-ded 卡 Terminating 後經確认已完全消失。）

## 未解決事項

1. **缺陷 A**：chart `globalnetworkpolicy.yaml` 的 `projectcalico.org/v3` 与本集群 `crd.projectcalico.org/v1` 不符。修法【建議】：apiVersion 改為可配置 value（或探測），或改 `crd.projectcalico.org/v1`。本工作包未改 chart（BK 在跑）。
2. **缺陷 B**：chart `limitrange.yaml` 巢狀結構錯誤（應扁平）。未改 chart。helm unittest 無法捕捉此類錯誤——【建議】加一個以真實 API schema 驗證的測試環节（如 `helm template | kubectl apply --dry-run=server`）。
3. **缺陷 C**：`tenant-images` ValidatingPolicy 的 ECR 佔位符未替换→t-* ns 內無法跑任何 workload。属 1.17／1.18／ECR mirror 端；在替换前，租戶 ns 的「部署後驗證」類工作皆会被擋。
4. dedicated tier 集群實測 BLOCKED（§9）；VAP dedicated 規則實际行為【不確定】。
5. Traefik 入站連通性未測（LB EXTERNAL-IP pending）；NP traefik 錨定僅結構驗證。
6. Kyverno legacy 政策未 enforcement（§10）——WORKPKG-AD 對 Kyverno 側 tier 锚定的依赖需重新评估。
7. quota 的 pod／cpu／memory 强制未直接實測（以 PVC 等价證明机制）；LimitRange default 注入因缺陷 C 无法實測（schema 錯誤已由 explain＋SSA 錯誤證明，修正方向已给）。
