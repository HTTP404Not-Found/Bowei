# VAP CEL 編譯錯誤修正報告

- 日期：2026-12-16
- 範圍：`policies/vap/` 下 3 個 CEL 編譯失敗的 ValidatingAdmissionPolicy（依 `lab/VAP-TEST.md` 已驗證修法）
- 結果：**3 檔全數修正、yq 可解析、kubectl apply 成功、實機拒絕測試全數通過**

## 修改內容

### 1. tenant-host-isolation.yaml
- **錯誤**：`spec.variables[1]`（hostPorts）用了 CEL 不存在的 `flatMap`，且檢查 `containers[].securityContext.ports`——这不是 v1 Pod API 欄位（hostPort 實際在 `containers[].ports[].hostPort`），就算編譯通過也永不觸發。
- **修法**：
  ```yaml
  - name: hostPorts
    expression: >-
      object.spec.containers.exists(c,
        has(c.ports) && c.ports.exists(p, has(p.hostPort) && p.hostPort > 0))
  ```
  對應 validation 改為 `!(variables.tier == 'shared' && variables.hostPorts)`（hostPorts 變數現在是 bool）。
- **額外發現（VAP-TEST.md 修法未涵蓋）**：`VAP-TEST.md` 的驗證版表达式没有 `has(c.ports)` 守衛；實測無 `ports` 欄位的容器會觸發 runtime error（`composited variable "hostPorts" fails to evaluate: no such key: ports`），failurePolicy: Fail 下連合法 Pod 都被拒。已加 `has(c.ports) &&` 守衛並實測通過。**建議 VAP-TEST.md 的修法 1 同步更新。**

### 2. tenant-image-source.yaml
- **錯誤**：正則中 `\.` 不是合法 CEL 逸出（CEL 只认 `\\`、`\'`、`\"`、`\n` 等），語法錯誤。
- **修法**：兩條正則的 `\.` 全部改成字元類別 `[.]`（含 `+ variables.tenant +` 動態拼接那條）。

### 3. tenant-kata-annotations-and-svc.yaml
- **錯誤**：`annotations.filter(...)` 回傳 list，三元運算 false 分支的 `{}` 是 map，型別不符（`found no matching overload for '_?_:_''`）。
- **修法**：false 分支改用 `[]`。

三檔各加了說明註解（为何改、欄位位置），未改任何語意以外的行為。

## 驗證結果

### yq 解析（policies/vap/ 全部 5 檔）
```
yq OK: kustomization.yaml
yq OK: tenant-host-isolation.yaml
yq OK: tenant-image-source.yaml
yq OK: tenant-kata-annotations-and-svc.yaml
yq OK: tenant-runtimeclass-and-nodes.yaml
```

### kubectl apply（RKE2 v1.37.3+rke2r1，KUBECONFIG=lab/kubeconfig.yaml）
```
validatingadmissionpolicy.../tenant-host-isolation created
validatingadmissionpolicy.../tenant-image-source created
validatingadmissionpolicy.../tenant-kata-annotations-and-svc created
validatingadmissionpolicybinding.../tenant-host-isolation unchanged   ← 原孤兒 binding 现指向真實政策
validatingadmissionpolicybinding.../tenant-image-source unchanged
validatingadmissionpolicybinding.../tenant-kata-annotations-and-svc unchanged
```
`kubectl get validatingadmissionpolicies`：4 條 tenant-* VAP 全部在位（validations 4/1/2/4），无编译错误。

### 實機拒絕測試（ns t-vapfix，labels tenant=t-vapfix、tier=shared；測完已刪）
| 測試 | 结果 |
|---|---|
| hostNetwork: true | ❌ denied by **tenant-host-isolation**：共享池 Pod 不得使用 hostNetwork／hostPID／hostIPC |
| hostPort 8080（containers[].ports[].hostPort） | ❌ denied by **tenant-host-isolation**：共享池 Pod 不得使用 hostPort |
| annotation `io.katacontainers.config.hypervisor.default_vcpus` | ❌ denied by **tenant-kata-annotations-and-svc** |
| Service type=NodePort | ❌ denied by **tenant-kata-annotations-and-svc** |
| image `nginx:latest`（無 digest、非允許前綴） | ❌ denied by **tenant-image-source** |
| 合法 Pod（平台快取前綴 + sha256 digest） | ✅ `pod/ok-plain created` |

每一條違規都被「其對應的政策」拒絕（測試時把違規 Pod 的 image 换成合法快取 image，避免 image-source 抢先拒絕而掩盖其他政策的验证）。

## 未解決事項
1. `kubectl apply -f policies/vap/`（整目錄）仍会对 `kustomization.yaml` 報错（非 K8s 資源）；gitops 端建议用 `kubectl apply -k` 或排除该档（同 VAP-TEST.md §5.4）。
2. tcp-gateway ServiceAccount 的 NodePort/LB 例外仍未解（VAP 无法依 request.userInfo 排除特定 SA；原檔註解已标记，属既有规划问题，非本次修改范围）。
3. VAP-TEST.md 修法 1 的表达式缺 `has(c.ports)` 守衛，建议同步更新（本报告 §1 有说明）。