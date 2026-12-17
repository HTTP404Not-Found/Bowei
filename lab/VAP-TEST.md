# VAP 實機驗証報告（任務 1.17a）

- 日期：2026-12-16
- 叢集：RKE2 `v1.37.3+rke2r1`（KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml，kubectl v1.37.4）
- 政策來源：`/home/ubuntu/hwyuan/hwyuan-gitops/policies/vap/`（4 組 VAP + Binding）
- 測試 namespace：`t-vaplab`（標籤 `platform.hwyuan.uk/tenant=t-vaplab`、`platform.hwyuan.uk/tier=shared`），測完已刪除
- 既有 ns（demo、hwyuan-portal、http-demo 等）均未動；既有的 `safe-upgrades.gateway.networking.k8s.io` VAP 未動

## 結論摘要

| VAP | apply 結果 | 實機驗証 |
|---|---|---|
| tenant-runtimeclass-and-nodes | ✅ 編譯成功、已 apply | ✅ 真实拒绝 2 條違規、合法 Pod 通過 |
| tenant-host-isolation | ❌ CEL 編譯失敗 | 修正版 CEL 已實機驗証可拒絕（見下） |
| tenant-image-source | ❌ CEL 編譯失敗 | 修正版 CEL 已實機驗証可拒絕（見下） |
| tenant-kata-annotations-and-svc | ❌ CEL 編譯失敗 | 修正版 CEL 已實機驗証可拒絕（見下） |

**至少一條 VAP（tenant-runtimeclass-and-nodes）已在真實 RKE2 上實際拒絕違規 Pod——驗收標準达成。**
另外三條的規則語意也已用「修正 CEL 後的暫時性 VAP（tfix-*）」在相同 namespaceSelector 條件下實機驗証全部生效，驗完已刪除。

## 1. apply 結果與 CEL 編譯錯誤（原文節錄）

`kubectl apply -f policies/vap/`：

```
validatingadmissionpolicybinding.../tenant-host-isolation created
validatingadmissionpolicybinding.../tenant-image-source created
validatingadmissionpolicybinding.../tenant-kata-annotations-and-svc created
validatingadmissionpolicy.../tenant-runtimeclass-and-nodes created
validatingadmissionpolicybinding.../tenant-runtimeclass-and-nodes created
resource mapping not found for name: "" ... from "policies/vap/kustomization.yaml":
  no matches for kind "Kustomization" in version "kustomize.config.k8s.io/v1beta1"
Error from server (Invalid): ... "tenant-host-isolation" is invalid:
  spec.variables[1].expression: ... compilation failed:
  ERROR: <input>:4:9: undeclared reference to 'flatMap' (in container '')
Error from server (Invalid): ... "tenant-image-source" is invalid:
  spec.validations[0].expression: ... compilation failed:
  ERROR: <input>:2:15: Syntax error: token recognition error at: ''^REPLACE_ACCOUNT\.'
Error from server (Invalid): ... "tenant-kata-annotations-and-svc" is invalid:
  spec.variables[0].expression: ... compilation failed:
  ERROR: <input>:2:3: found no matching overload for '_?_:_'
    applied to '(bool, list(dyn), map(dyn, dyn))'
```

注意：`kustomization.yaml` 不是 K8s 資源，`kubectl apply -f` 目錄時會報错（無害）；建議改用 `kubectl apply -k policies/vap/` 或只 apply 4 個政策檔。

### 三個 CEL 錯誤的原因與修法（修法已實機驗證）

1. **tenant-host-isolation — `flatMap` 不存在**
   CEL 沒有 `flatMap`。且原表达式檢查 `c.securityContext.ports`——**這不是 v1 Pod API 的欄位**（hostPort 實際在 `containers[].ports[].hostPort`），就算編譯通過也永遠不會触发。
   修法（已驗證）：
   ```yaml
   - name: hostPorts
     expression: >-
       object.spec.containers.exists(c,
         c.ports.exists(p, has(p.hostPort) && p.hostPort > 0))
   ```
   對應 validation 改為 `!(variables.tier == 'shared' && variables.hostPorts)`。

2. **tenant-image-source — `\.` 不是合法 CEL 逸出**
   CEL 字串只认 `\\`、`\'`、`\"`、`\n` 等，`\.` 直接語法错误。正則中的點改用字元類別 `[.]`。
   修法（已驗證，含 `+ variables.tenant +` 動態組正則也可正常编译与执行）：
   ```
   img.matches('^REPLACE_ACCOUNT[.]dkr[.]ecr[.]REPLACE_REGION[.]amazonaws[.]com/(docker-hub|ghcr|quay|ecr-public|k8s|gitlab|azurecr|chainguard|mirror-public|platform-helpers)/[^@]+@sha256:[a-f0-9]{64}$')
   ```

3. **tenant-kata-annotations-and-svc — 三元運算子型別不匹配**
   `annotations.filter(...)` 回傳 list，false 分支的 `{}` 是 map，型別衝突。
   修法（已驗證）：false 分支改用 `[]`：
   ```yaml
   - name: kataAnnotations
     expression: >-
       has(object.metadata.annotations)
         ? object.metadata.annotations.filter(k, k.startsWith('io.katacontainers.')) : []
   ```

## 2. apply 後確認

```
$ kubectl get validatingadmissionpolicies
NAME                                      VALIDATIONS   AGE
safe-upgrades.gateway.networking.k8s.io   2             132m   （既有，未動）
tenant-runtimeclass-and-nodes             4             3m37s

$ kubectl get validatingadmissionpolicybindings
NAME                                      POLICYNAME
safe-upgrades.gateway.networking.k8s.io   ...
tenant-host-isolation                     tenant-host-isolation              ← 孤兒 binding（政策編譯失敗，未生效）
tenant-image-source                       tenant-image-source                ← 同上
tenant-kata-annotations-and-svc           tenant-kata-annotations-and-svc    ← 同上
tenant-runtimeclass-and-nodes             tenant-runtimeclass-and-nodes
```

3 個失敗政策的 Binding 已建立但指向不存在的政策，屬無 effect 的孤兒資源；政策修好 apply 後即自動生效。

## 3. 實機拒絕驗証（ns t-vaplab，tier=shared）

### 3a. 真实 VAP：tenant-runtimeclass-and-nodes（集群上实际生效中）

違規 1 — nodeName：
```
$ kubectl apply -f 10-pod-nodename.yaml
The pods "bad-nodename" is invalid: : ValidatingAdmissionPolicy 'tenant-runtimeclass-and-nodes'
with binding 'tenant-runtimeclass-and-nodes' denied request: 租戶 Pod 不得設定 nodeName
```

違規 2 — shared tier 自指定 runtimeClassName=crun：
```
$ kubectl apply -f 11-pod-runtimeclass.yaml
The pods "bad-runtimeclass" is invalid: : ValidatingAdmissionPolicy 'tenant-runtimeclass-and-nodes'
with binding 'tenant-runtimeclass-and-nodes' denied request: 共享池 Pod 的 runtimeClassName 必須為 kata，不得自行指定
```

合法 Pod（無 nodeName、無 runtimeClassName）：
```
$ kubectl apply -f 12-pod-valid.yaml
pod/ok-plain created
```

### 3b. 修正 CEL 後的 tfix-* 暫時性 VAP（同 namespaceSelector 條件，驗完已刪）

| 測試 | 結果（kubectl 實際輸出） |
|---|---|
| hostNetwork: true | ❌ denied：`tfix-host-isolation ... denied request: shared pool Pods must not use hostNetwork/hostPID/hostIPC` |
| hostPort 8080（containers[].ports[].hostPort） | ❌ denied：`... denied request: shared pool Pods must not use hostPort` |
| annotation `io.katacontainers.config.hypervisor.default_vcpus` | ❌ denied：`tfix-kata ... denied request: Pods must not have io.katacontainers.* annotations` |
| Service type=NodePort | ❌ denied：`tfix-kata ... denied request: tenants must not create NodePort or LoadBalancer Services` |
| image `nginx:latest`（無 digest、非允許前綴） | ❌ denied：`tfix-image-source ... denied request: images must come from the platform cache or the tenant's own repo, and must be referenced by digest` |
| image 平台快取前綴 + sha256 digest | ✅ `pod/ok-image-cache created` |
| image 自己租戶 `tenants/t-vaplab/` + digest | ✅ `pod/ok-image-tenant created` |
| image 他人租戶 `tenants/other-tenant/` + digest | ❌ denied（動態 tenant 正則生效） |

備註：第一次 hostPort 測試用的是 `securityContext.ports`（不存在的欄位），被 API server strict decoding 擋下（`unknown field "spec.containers[0].securityContext.ports"`）——這正好证实原政策 hostPort 表達式检查的欄位位置是錯的，見上文修法 1。

## 4. 清理

```
$ kubectl delete -f 30/31/32-vap-tfix-*.yaml   # tfix VAP + binding 全部 deleted
$ kubectl delete ns t-vaplab                    # namespace deleted（get 確認 NotFound）
```

集群留存狀態：`tenant-runtimeclass-and-nodes` VAP + Binding（真实政策，验証通过）；3 個失敗政策的 Binding（孤兒，無 effect）；既有資源全部未動。

## 5. 未解決事項

1. **3 個原始 VAP 檔的 CEL 需按上文修法修改後重新 apply**（本次只在 tfix 暫時性物件上验证修法，未改 repo 內的原始檔——改檔属修改設定，待確認）。
2. **tcp-gateway ServiceAccount 建立 NodePort/LB Service 的例外**：VAP 無法依 `request.userInfo` 排除特定 SA（原檔註解已標记不確定）。實測確認「全拒」行為正確，但例外机制仍未解，需照原規劃改由 binding matchConditions 或 chart 層處理。
3. 集群目前**沒有 kata RuntimeClass**（只有 crun、nvidia、nvidia-experimental），故 shared tier「runtimeClassName 必須為 kata」規則實際上会拒绝一切显式 runtimeClassName——與設計（由 Kyverno mutate 注入）一致，但若要在本集群跑 kata 工作负载需先装 kata + 建 RuntimeClass。
4. `kubectl apply -f policies/vap/` 会对 `kustomization.yaml` 報错（非 K8s 資源）；建議 gitops 端用 `kubectl apply -k` 或排除該檔。