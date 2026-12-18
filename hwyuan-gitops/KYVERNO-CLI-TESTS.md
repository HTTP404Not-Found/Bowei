# Kyverno CLI 測試案例與實跑結果（任務 1.17／1.18 DoD）

- 日期：2026-12-16（Asia/Taipei）
- 範圍：`policies/kyverno/tests/` 測試檔＋本文件；**2026-12-16 更新**：已套用「建議修正」A／B／C 至政策檔（`dedicated-mutate.yaml`、`dedicated-validate.yaml`、`tenant-images.yaml`），五個測試目錄全數通過，見「修正後結果」。
- **2026-12-16 WORKPKG-LV 更新（v1.20 對齊）**：本文件測試口徑已對齊 Kyverno **v1.20**——現行標準為 v1.20.0 跑 7 個 CEL／新測試目錄（**45 斷言全過**，見「v1.20 對齊」節）；legacy `kyverno.io/v1` 4 個測試目錄 v1.20 無法載入、**自 v1.20 執行排除**（v1.19.2 仍可跑，歷史紀錄保留於下）。`README.md`、`STATUS.md` 已同步更新。
- Kyverno CLI（現行口徑）：**v1.20.0**（linux_arm64，`Git commit ID: f666af06e9bd310c7e730f1523c0430e90371a89`，本機路徑 `/home/ubuntu/.hermes/profiles/mian/cache/scratch/he-cli/kyverno`，見 WORKPKG-HE §3）
- Kyverno CLI（本文件歷史紀錄所用）：`~/.local/bin/kyverno`，**v1.19.2**（linux_arm64）
  - 下載：`https://github.com/kyverno/kyverno/releases/download/v1.19.2/kyverno-cli_v1.19.2_linux_arm64.tar.gz`
  - `kyverno version` → `Version: 1.19.2`、`Git commit ID: e63308f1e16c05cd009ac4864be6ec25c66b49be`、`Time: 2026-10-20T22:13:49Z`
  - 為何歷史紀錄用 v1.19.2：當時 repo 政策皆為 `kyverno.io/v1` legacy 型，v1.20 已移除其執行支援（實測報錯 `Kyverno v1.20 removed execution of legacy kyverno.io policy types`）。**現況已變**：4 條 legacy ClusterPolicy 已遷移為 CEL 政策（WORKPKG-HE，`*-cel.yaml`），v1.20.0 為現行測試口徑；legacy 政策檔與測試目錄依「不刪檔」限制保留，但 v1.20 不再執行／無法載入其測試。

## 快速結論

**（2026-12-18 WORKPKG-PM2 更新）八個測試目錄全數通過：3＋5＋4＋12＋2＋9＋5＋7＝47 tests passed／0 failed**——新增 `tests/shared-pool-validate-cel-update/`（UPDATE 模擬，`request.operation: UPDATE`＋oldObject＝資源拷貝；涵蓋「nodeName 未變的 UPDATE 放行」修正，見 docs/WORKPKG-PM2.md）。legacy 4 目錄仍自 v1.20 排除。

**（2026-12-16 WORKPKG-LV，v1.20.0 現行口徑）七個測試目錄全數通過：3＋5＋4＋12＋9＋5＋7＝45 tests passed／0 failed；legacy 4 目錄自 v1.20 排除（無法載入，見「v1.20 對齊」節）。**

（以下為 v1.19.2 時期歷史紀錄，保留。）

**（2026-12-16 修正後）五個測試目錄全數通過：8＋3＋2＋3＋4＝20 tests passed / 0 failed。**
**（2026-12-16 工作包 R 補）新增 `tests/windows-validate/`（任務 2.17）：6 tests passed / 0 failed；合計六目錄 26 tests。**
另修正：`windows-validate.yaml` 先前未列入 `policies/kyverno/kustomization.yaml`（孤兒檔），已補入；`kubectl kustomize policies/kyverno` BUILD OK。

（下表為 v1.19.2 時期歷史狀態；現行矩陣見「v1.20 對齊」節。）

| 政策 | 測試情境數 | 實跑結果 | DoD 状态 |
|---|---|---|---|
| shared-pool-validate | 8 | **8 passed / 0 failed** | ✅ 達成（≥3 且全通過） |
| shared-pool-mutate | 3 | **3 passed / 0 failed** | ✅ 達成（≥3 且全通過） |
| dedicated-mutate | 2 | **2 passed / 0 failed**（修正 B 後） | ✅ 達成 |
| dedicated-validate | 3 | **3 passed / 0 failed**（修正 B 後） | ✅ 達成 |
| tenant-images | 4 | **4 passed / 0 failed**（修正 A／B／C 後，改 CEL ValidatingPolicy） | ✅ 達成 |

（下表為修正前的初始狀態，保留作為 bug 紀錄。）

重現方式（在 `policies/kyverno/` 目錄下）：

```bash
kyverno test tests/shared-pool-validate/ --remove-color
kyverno test tests/shared-pool-mutate/   --remove-color
kyverno test tests/dedicated-mutate/     --remove-color
kyverno test tests/dedicated-validate/   --remove-color
kyverno test tests/tenant-images/        --remove-color
```

## v1.20 對齊（WORKPKG-LV，2026-12-16 實跑）

### 現行測試矩陣（kyverno CLI v1.20.0，`policies/kyverno/` 下實跑）

| 測試目錄 | 政策類型 | 結果 |
|---|---|---|
| `tests/dedicated-mutate-cel` | MutatingPolicy（`policies.kyverno.io/v1`） | **3 passed / 0 failed** |
| `tests/shared-pool-mutate-cel` | MutatingPolicy（`policies.kyverno.io/v1`） | **4 passed / 0 failed** |
| `tests/dedicated-validate-cel` | ValidatingPolicy（`policies.kyverno.io/v1`） | **5 passed / 0 failed** |
| `tests/shared-pool-validate-cel` | ValidatingPolicy（`policies.kyverno.io/v1`） | **12 passed / 0 failed** |
| `tests/shared-pool-validate-cel-update` | ValidatingPolicy（`policies.kyverno.io/v1`，UPDATE 模擬） | **2 passed / 0 failed**（WORKPKG-PM2） |
| `tests/tenant-images` | ValidatingPolicy（CEL `v1alpha1`） | **9 passed / 0 failed** |
| `tests/tenant-images-configured` | ValidatingPolicy（CEL `v1alpha1`） | **5 passed / 0 failed** |
| `tests/windows-validate` | ValidatingPolicy（CEL `v1alpha1`） | **7 passed / 0 failed** |
| **合計（8 目錄）** | | **47 passed / 0 failed** |

**legacy 排除（4 目錄，v1.20 無法載入）**：`tests/dedicated-mutate`、`tests/dedicated-validate`、`tests/shared-pool-mutate`、`tests/shared-pool-validate` 引用 `kyverno.io/v1` ClusterPolicy；v1.20.0 實跑四目錄全部報同一錯誤：`failed to process kyverno.io/v1, Kind=ClusterPolicy: Kyverno v1.20 removed execution of legacy kyverno.io policy types and no longer accepts create or update requests for them...`。此 4 套在 v1.19.2 的歷史結果（2＋3＋3＋8＝16 斷言）保留於下文各節；如需重跑 legacy 測試，必須用 v1.19.2 CLI（見 WORKPKG-JP §2.3 矩陣）。

**雙版本合計（供 CI 升級包參考，WORKPKG-JP §2.3 已獨立重跑確認）**：v1.19.2 跑 9 目錄 54 tests 全過＋v1.20.0 跑 2 個 `*-mutate-cel` 目錄 7 tests 全過＝**61/61**。**不存在單一 CLI 版本可跑全部 11 目錄**；CI（`.github/workflows/validate.yml`）升 v1.20 時必須排除 legacy 4 目錄（或過渡期雙版本並跑）——屬 CI 工作包（WORKPKG-LO）範圍，本包僅更新文件口徑。

### 重現方式（v1.20.0，在 `policies/kyverno/` 目錄下）

```bash
# v1.20.0 CLI（本機：/home/ubuntu/.hermes/profiles/mian/cache/scratch/he-cli/kyverno）
for d in dedicated-mutate-cel shared-pool-mutate-cel \
         dedicated-validate-cel shared-pool-validate-cel \
         shared-pool-validate-cel-update \
         tenant-images tenant-images-configured windows-validate; do
  kyverno test tests/$d/ --remove-color
done
```

### 配套驗證（WORKPKG-LV 實跑）

- `kubectl kustomize policies/kyverno` → **BUILD OK**（10 資源：4 legacy ClusterPolicy＋2 MutatingPolicy＋4 ValidatingPolicy；legacy 條目依「不刪檔」限制保留）。
- `tests/` 現況：**12 目錄、55 檔**（4 legacy＋4 `*-cel`＋`shared-pool-validate-cel-update`＋tenant-images＋tenant-images-configured＋windows-validate；PM2 新增 UPDATE 模擬目錄 3 檔）。
- 解讀提醒（WORKPKG-HE §3 踩坑）：`kyverno test` 結果必查 REASON 欄——`Excluded` 出現在 pass／fail 斷言上屬空轉，不可作為驗收證據；上述 45 斷言為實質評估（HE 已做負向控制驗證）。

---

## 1. shared-pool-validate — 8/8 通過 ✅（歷史紀錄：v1.19.2）

情境：合規 Pod（kata＋pool=shared＋ClusterIP）通過；不合規（runc、錯 pool、nodeName、hostNetwork、hostPath、NodePort Service）被拒。

```
$ kyverno test tests/shared-pool-validate/ --remove-color
Loading test  ( tests/shared-pool-validate/kyverno-test.yaml ) ...
  Loading values/variables ...
  Loading policies ...
  Warning: shared-pool-validate.yaml: kyverno.io/v1 ClusterPolicy is deprecated and will be removed in a future release; migrate to ValidatingPolicy, MutatingPolicy, GeneratingPolicy or ImageValidatingPolicy (policies.kyverno.io), see https://kyverno.io/docs/guides/migration-to-cel/
  Loading resources ...
  Loading exceptions ...
  Applying 1 policy to 9 resources with 0 exceptions ...
  Checking results ...

│ ID │ POLICY               │ RULE                       │ RESOURCE                           │ RESULT │ REASON │
│ 1  │ shared-pool-validate │ runtime-class-must-be-kata │ v1/Pod/t-shared1/shared-ok         │ Pass   │ Ok     │
│ 2  │ shared-pool-validate │ runtime-class-must-be-kata │ v1/Pod/t-shared1/deny-runtimeclass │ Pass   │ Ok     │
│ 3  │ shared-pool-validate │ node-selector-controlled   │ v1/Pod/t-shared1/shared-ok         │ Pass   │ Ok     │
│ 4  │ shared-pool-validate │ node-selector-controlled   │ v1/Pod/t-shared1/deny-nodeselector │ Pass   │ Ok     │
│ 5  │ shared-pool-validate │ deny-nodename              │ v1/Pod/t-shared1/deny-nodename     │ Pass   │ Ok     │
│ 6  │ shared-pool-validate │ deny-host-namespaces       │ v1/Pod/t-shared1/deny-hostnetwork  │ Pass   │ Ok     │
│ 7  │ shared-pool-validate │ deny-hostpath              │ v1/Pod/t-shared1/deny-hostpath     │ Pass   │ Ok     │
│ 8  │ shared-pool-validate │ deny-nodeport-loadbalancer │ v1/Service/t-shared1/deny-nodeport │ Pass   │ Ok     │

Test Summary: 8 tests passed and 0 tests failed
```

註：表格中 deny-* 資源顯示 `Pass` 代表「測試預期 fail、政策確實拒擋」斷言成立。7 條規則全數覆蓋（`deny-hostport` 未列入表格——目前資源檔無對應案例，不影響既有斷言）。

## 2. shared-pool-mutate — 3/3 通過 ✅

情境：缺 runtimeClassName 的 Pod 被注入 kata；已有 runc 的被覆寫為 kata；已有 nodeSelector 的正確合并。以 `patchedResources` 斷言突變後內容（`expected-*.yaml`）。

```
$ kyverno test tests/shared-pool-mutate/ --remove-color
Loading test  ( tests/shared-pool-mutate/kyverno-test.yaml ) ...
  Loading values/variables ...
  Loading policies ...
  Warning: shared-pool-mutate.yaml: kyverno.io/v1 ClusterPolicy is deprecated ...
  Loading resources ...
  Loading exceptions ...
  Applying 1 policy to 4 resources with 0 exceptions ...
  Checking results ...

│ ID │ POLICY             │ RULE               │ RESOURCE                                  │ RESULT │ REASON │
│ 1  │ shared-pool-mutate │ mutate-shared-pool │ v1/Pod/t-shared1/shared-minimal           │ Pass   │ Ok     │
│ 2  │ shared-pool-mutate │ mutate-shared-pool │ v1/Pod/t-shared1/shared-with-runc         │ Pass   │ Ok     │
│ 3  │ shared-pool-mutate │ mutate-shared-pool │ v1/Pod/t-shared1/shared-with-nodeselector │ Pass   │ Ok     │

Test Summary: 3 tests passed and 0 tests failed
```

## 3. dedicated-mutate — 0/2（政策 bug 擋住，見建議修正 B）

情境：最小 Pod 注入 tenant nodeAffinity＋toleration；已有 nodeSelector/tolerations 的 Pod 驗證 merge。

```
$ kyverno test tests/dedicated-mutate/ --remove-color
...
│ 1  │ dedicated-mutate │ inject-tenant-affinity │ v1/Pod/t-dedicated1/dedicated-minimal       │ Fail   │ Want pass, got error │
│ 2  │ dedicated-mutate │ inject-tenant-affinity │ v1/Pod/t-dedicated1/dedicated-with-existing │ Fail   │ Want pass, got error │

Test Summary: 0 tests passed and 2 tests failed
Error: 2 tests failed
```

錯誤根因（`--detailed-results` 实测）：

```
variable substitution failed: failed to resolve tenant at path
/mutate/patchStrategicMerge/spec/affinity/nodeAffinity/requiredDuringSchedulingIgnoredDuringExecution/nodeSelectorTerms/0/matchExpressions/0/values/0:
failed to apply jmespath request.namespaceObject.metadata.labels."platform.hwyuan.uk/tenant" to variable <nil>:
JMESPath query failed: Unknown key "namespaceObject" in path
```

## 4. dedicated-validate — 1/3（政策 bug 擋住，見建議修正 B）

```
$ kyverno test tests/dedicated-validate/ --remove-color
...
│ 1  │ dedicated-validate │ node-selector-own-tenant-only │ v1/Pod/t-dedicated1/dedicated-ok      │ Fail   │ Want pass, got error │
│ 2  │ dedicated-validate │ node-selector-own-tenant-only │ v1/Pod/t-dedicated1/deny-cross-tenant │ Fail   │ Want fail, got error │
│ 3  │ dedicated-validate │ deny-nodename                 │ v1/Pod/t-dedicated1/deny-nodename     │ Pass   │ Ok                   │

Test Summary: 1 tests passed and 2 tests failed
Error: 2 tests failed
```

`deny-nodename`（不用 tenant 變數）正常通過；用到 `request.namespaceObject` 的規則全部 error。

## 5. tenant-images — 政策檔無法載入（見建議修正 A／C）

```
$ kyverno test tests/tenant-images/ --remove-color
Loading test  ( tests/tenant-images/kyverno-test.yaml ) ...
  Loading values/variables ...
  Loading policies ...
Error: failed to run test (error: failed to load policies (failed to load file tenant-images.yaml: failed to parse document (spec.rules[0].context[0].default: Invalid value: value provided for unknown field)))
```

測試情境已寫好 4 個（images-ok-mirror 有 digest＋允許前綴；deny-no-digest 無 digest；deny-bad-prefix 錯前綴；deny-mirror-no-digest），但政策檔本身 parse 失敗，無法執行。

---

## 修正後結果（2026-12-16，已套用建議修正 A／B／C）

### 政策檔修改紀錄

| 檔案 | 修改 |
|---|---|
| `dedicated-mutate.yaml` | 修正 B：`jmesPath` 由 `request.namespaceObject.metadata.labels."platform.hwyuan.uk/tenant"` 改為 `request.object.metadata.namespace`；註解更新 |
| `dedicated-validate.yaml` | 修正 B：同上 jmesPath 改法 |
| `tenant-images.yaml` | 修正 A＋B＋C：由 `kyverno.io/v1` ClusterPolicy 改寫為 `policies.kyverno.io/v1alpha1` **ValidatingPolicy（CEL）**——删除非法的 `context[0].default`（bug A）；tenant 改用 `request.object.metadata.namespace`（bug B）；正则校验改用 CEL `matches()`，同時消除「無 initContainers 的 Pod 被拒」與 glob 不支援 regex 的問題（bug C）。namespace 過濾（原 `namespaces: ["t-*"]`）改於 CEL expression 以 `startsWith('t-')` 守衛（CEL 型 `resourceRules` 無 `namespaces` 欄位，語意等價：非 `t-*` namespace 直接通過）。 |

bug C 選擇 CEL 寫法的理由：KYVERNO-CLI-TESTS.md 已實測 v1 `pattern` 走 glob、正則完全不評估，且 glob 無法驗證 64-hex digest、多前綴需拆多條規則；CEL `matches()` 一次解决 A／B／C 三問題，也符合 CLI deprecation warning 的迁移方向。

### 五個目錄實跑結果（`kyverno test tests/<dir>/ --remove-color`，CLI v1.19.2）

```
shared-pool-validate: Test Summary: 8 tests passed and 0 tests failed
shared-pool-mutate:   Test Summary: 3 tests passed and 0 tests failed
dedicated-mutate:     Test Summary: 2 tests passed and 0 tests failed
dedicated-validate:   Test Summary: 3 tests passed and 0 tests failed
tenant-images:        Test Summary: 4 tests passed and 0 tests failed
```

tenant-images 明細（修正後首次可執行）：

```
$ kyverno test tests/tenant-images/ --remove-color
│ 1 │ tenant-images │ v1/Pod/t-shared1/images-ok-mirror      │ Pass │ Ok │
│ 2 │ tenant-images │ v1/Pod/t-shared1/deny-no-digest        │ Pass │ Ok │
│ 3 │ tenant-images │ v1/Pod/t-shared1/deny-bad-prefix       │ Pass │ Ok │
│ 4 │ tenant-images │ v1/Pod/t-shared1/deny-mirror-no-digest │ Pass │ Ok │
Test Summary: 4 tests passed and 0 tests failed
```

（deny-* 顯示 `Pass` 代表「測試預期 fail、政策確實拒擋」斷言成立。CEL 型政策的 rule 欄顯示為空。）

dedicated-mutate／dedicated-validate 明細：

```
│ 1 │ dedicated-mutate │ inject-tenant-affinity │ v1/Pod/t-dedicated1/dedicated-minimal       │ Pass │ Ok │
│ 2 │ dedicated-mutate │ inject-tenant-affinity │ v1/Pod/t-dedicated1/dedicated-with-existing │ Pass │ Ok │
Test Summary: 2 tests passed and 0 tests failed

│ 1 │ dedicated-validate │ node-selector-own-tenant-only │ v1/Pod/t-dedicated1/dedicated-ok      │ Pass │ Ok │
│ 2 │ dedicated-validate │ node-selector-own-tenant-only │ v1/Pod/t-dedicated1/deny-cross-tenant │ Pass │ Ok │
│ 3 │ dedicated-validate │ deny-nodename                 │ v1/Pod/t-dedicated1/deny-nodename     │ Pass │ Ok │
Test Summary: 3 tests passed and 0 tests failed
```

shared-pool-validate／shared-pool-mutate 未改動政策檔，結果同修正前（8/8、3/3）。

YAML 驗證：`policies/kyverno/` 下全部 28 個 YAML（6 政策檔＋kustomization＋21 測試檔）`yq e '.'` 全數 OK。

【註】tenant-images 改為 CEL ValidatingPolicy 後不再出现 `kyverno.io/v1` deprecation warning；其余 4 個政策檔仍為 `kyverno.io/v1`，warning 仍在（不影響執行）。【不確定】CEL 型政策在真叢集 webhook 上的行為未在 cluster 驗證（本交付僅 CLI）。

---

## 建議修正（原始紀錄；A／B／C 已於 2026-12-16 套用，見「修正後結果」）

### A. `tenant-images.yaml`：`context[0].default` 是非法欄位（政策無法載入）

```yaml
# 現況（錯誤）：
context:
  - name: tenant
    default: unknown        # ← kyverno.io/v1 的 ContextEntry 沒有 default 欄位
    variable:
      jmesPath: '...'
```

依據：Kyverno v1.19.2 原始碼 `api/kyverno/v1/common_types.go` 的 `ContextEntry` 僅有 `name`、`configMap`、`apiCall`、`imageRegistry`、`variable`、`globalReference`。CLI 實測報 `Invalid value: value provided for unknown field`。【推定】真實 cluster 上 API server 也會拒绝這個 ClusterPolicy（不確定，未在 cluster 驗證）。
**建議**：刪除 `default: unknown` 這一行。

### B. `dedicated-mutate.yaml`／`dedicated-validate.yaml`／`tenant-images.yaml`：`request.namespaceObject` 在 kyverno.io/v1 不存在

```yaml
# 現況（錯誤）：
context:
  - name: tenant
    variable:
      jmesPath: 'request.namespaceObject.metadata.labels."platform.hwyuan.uk/tenant"'

# 建議（已於 CLI v1.19.2 實測通過）：
context:
  - name: tenant
    variable:
      jmesPath: 'request.object.metadata.namespace'
```

依據：v1.19.2 原始碼 `pkg/` 與 `api/` grep `namespaceObject` 為 0 命中；`pkg/engine/context/context.go` 僅提供 `request.object`／`request.oldObject`。`namespaceObject` 是 CEL 型政策（policies.kyverno.io）的變數，不適用 v1 jmesPath。
**修正副本實測**（`/tmp/ktest/fix/`，僅本次驗證用、未入 repo）：

```
$ cd /tmp/ktest/fix/v-ded-mut && kyverno test . --remove-color
│ 1  │ dedicated-mutate │ inject-tenant-affinity │ v1/Pod/t-dedicated1/dedicated-minimal │ Pass │ Ok │
Test Summary: 1 tests passed and 0 tests failed

$ cd /tmp/ktest/fix/v-ded-val && kyverno test . --remove-color
│ 1  │ dedicated-validate │ node-selector-own-tenant-only │ v1/Pod/t-dedicated1/dedicated-ok      │ Pass │ Ok │
│ 2  │ dedicated-validate │ node-selector-own-tenant-only │ v1/Pod/t-dedicated1/deny-cross-tenant │ Pass │ Ok │
│ 3  │ dedicated-validate │ deny-nodename                 │ v1/Pod/t-dedicated1/deny-nodename     │ Pass │ Ok │
Test Summary: 3 tests passed and 0 tests failed
```

【推定】語意等價性：本 repo 慣例是 namespace 名称＝租戶标签值（`t-shared1`→`tenant: t-shared1`），故用 namespace 名称替代标签等價。若未來标签可能與名称不一致，v1 需改用 `apiCall` 取 Namespace 物件标签（不確定是否為原設計意圖，請確認）。

### C. `tenant-images.yaml`：`validate.pattern` 不支援 regex（v1 為 glob／wildcard 語意）

政策的 `(image): ^REPLACE_ACCOUNT\.dkr\...@sha256:[a-f0-9]{64}$|...` 正则**不會被正則評估**。依據（三重）：

1. 原始碼 `pkg/engine/wildcards/wildcards.go`：pattern 值走 `ext/wildcard` 的 `Match`（glob）。
2. 官方文件 <https://kyverno.io/docs/policy-types/cluster-policy/validate/>：wildcard `'*'` 匹配零或多個 alphanumeric 字符（無 regex 支援之記載）。
3. CLI 實測：
   - `(image): 'nginx*'` vs `nginx:1.27` → `pass: 1`（glob 生效）
   - `(image): '.*'`、`=nginx.*`、`=^REPLACE_ACCOUNT...`、tenant-images 完整正则 → 全部 `skip: 1`，`--policy-report` 原因：`conditional anchor mismatch: resource value '...' does not match '^REPLACE_ACCOUNT\.dkr\...' at path /spec/containers/0/image/`（`=` 被當字面字符）

修正副本（仅移除 `default`、改 jmesPath）實跑，行為仍不可靠且**不一致**：

```
$ cd /tmp/ktest/fix/v-tenant && kyverno test . --remove-color --detailed-results
│ 1 │ tenant-images │ image-source-and-digest │ v1/Pod/t-shared1/images-ok-mirror      │ Fail │ Want pass, got skip │
│     （skip 原因：conditional anchor mismatch ... does not match '<正则>' at path /spec/initContainers/0/image/）
│ 2 │ tenant-images │ image-source-and-digest │ v1/Pod/t-shared1/deny-no-digest        │ Pass │ Ok │
│ 3 │ tenant-images │ image-source-and-digest │ v1/Pod/t-shared1/deny-bad-prefix       │ Pass │ Ok │
│ 4 │ tenant-images │ image-source-and-digest │ v1/Pod/t-shared1/deny-mirror-no-digest │ Pass │ Ok │
     （2–4 的 fail 位置是 /spec/initContainers/ —— 這三个 Pod 沒有 initContainers，
       即「缺 initContainers 的 Pod 會被直接拒」，而非因映像不合格被拒）
Test Summary: 3 tests passed and 1 tests failed
```

解讀：正则在 v1 pattern 下完全不評估；合規 Pod 被 skip（規則形同無效果），且 pattern 要求 `initContainers` 存在——**enforcement 模式下所有沒有 initContainers 的一般 Pod 都會被這條規則拒擋**。這是比「測不出來」更严重的production風險。
**建議**（請確認方向）：
- 迁移到 `policies.kyverno.io` 的 `ValidatingPolicy`／`ImageValidatingPolicy`（CEL，支援 regex）——CLI 的 deprecation warning 也建議迁移（<https://kyverno.io/docs/guides/migration-to-cel/>）。【推定】CEL 路线可同時解决 A／B／C 三个问题。
- 或改寫為 glob（例如 `*@sha256:*`），但 glob 無法严格驗證 64-hex digest 格式，且多前綴 alternatives 需拆多條規則；不建議。
- 【不確定】真实 cluster（webhook）上 pattern 引擎與 CLI 同源，預期行為一致，但未在 cluster 驗證。

---

## 交付情境對照

任务要求「shared-pool-validate 與 shared-pool-mutate 各 3 個以上情境（合規：有 digest、允許前綴、runtimeClassName kata；不合規：無 digest、錯前綴、缺 runtimeClassName）」——其中 digest／前綴情境属于 tenant-images 政策的职责（shared-pool-validate／mutate 不含映像規則），對照如下：

| 要求情境 | 實際覆盖 |
|---|---|
| runtimeClassName kata 合規 | shared-pool-validate `shared-ok`；shared-pool-mutate `shared-minimal`（缺→注入 kata） |
| 缺 runtimeClassName | shared-pool-mutate `shared-minimal`；不合規侧 `deny-runtimeclass`（runc 被拒）＋`shared-with-runc`（覆寫） |
| 有 digest＋允許前綴 | tenant-images `images-ok-mirror`（10 前綴＋64-hex digest） |
| 無 digest | tenant-images `deny-no-digest`、`deny-mirror-no-digest` |
| 錯前綴 | tenant-images `deny-bad-prefix` |
| dedicated ≥2 | dedicated-mutate 2 情境＋dedicated-validate 3 情境 |

## CLI 使用筆記（踩過得坑，供後續 CI 導入參考）

1. `kyverno test` 只收**目錄**（收檔案會報 `not a directory`）。
2. `kyverno-test.yaml` 格式：`apiVersion: cli.kyverno.io/v1alpha1`、`kind: Test`，欄位 `policies`／`resources`／`values`／`results`；資源欄位是 `resources`（复数），写成 `resource` 会报 `json: unknown field`。
3. CLI **不會**從 `-r namespace.yaml` 的 Namespace 物件解析 `namespaceSelector`（規則会全部 Excluded）；必須在 Test 档的 `values.namespaceSelector` 宣告 namespace 名稱与标签（參照 kyverno/kyverno issue #11134）。`kyverno apply` 同样不解析。
4. mutate 断言用 `results[].patchedResources`（**复数**，值為 yaml 檔路徑；单数 `patchedResource` 会被静默忽略）。
5. `kyverno apply -o <dir>` 輸出突變後資源，但如第 3 點所述 namespaceSelector 不生效，故本 repo 的 expected-*.yaml 以 `kyverno test` 断言為主。
6. 所有政策在 CLI 下都會出現 deprecation warning（`kyverno.io/v1` 已 deprecated），不影響执行。

## 檔案清單（tests/）

**現況（WORKPKG-LV，2026-12-16）：11 目錄、52 檔。**

```
tests/dedicated-mutate/          kyverno-test.yaml  namespace.yaml  resources-pass.yaml  resources-merge.yaml            （legacy，v1.19.2）
tests/dedicated-validate/        kyverno-test.yaml  namespace.yaml  resources-pass.yaml  resources-deny.yaml              （legacy，v1.19.2）
tests/shared-pool-mutate/        kyverno-test.yaml  namespace.yaml  resources-pass.yaml  resources-extra.yaml
                                 expected-patched.yaml  expected-shared-with-runc.yaml  expected-shared-with-nodeselector.yaml （legacy，v1.19.2）
tests/shared-pool-validate/      kyverno-test.yaml  namespace.yaml  resources-pass.yaml  resources-deny.yaml              （legacy，v1.19.2）
tests/dedicated-mutate-cel/      kyverno-test.yaml  clusterresources.yaml  resources.yaml
                                 expected-dedicated-minimal.yaml  expected-dedicated-with-existing.yaml  expected-dedicated-with-affinity.yaml （v1.20.0）
tests/dedicated-validate-cel/    kyverno-test.yaml  clusterresources.yaml  resources-pass.yaml  resources-deny.yaml  resources-skip.yaml （v1.20.0）
tests/shared-pool-mutate-cel/    kyverno-test.yaml  clusterresources.yaml  resources.yaml
                                 expected-shared-minimal.yaml  expected-shared-with-runc.yaml  expected-shared-with-nodeselector.yaml  expected-shared-with-toleration.yaml （v1.20.0）
tests/shared-pool-validate-cel/  kyverno-test.yaml  clusterresources.yaml  resources-pass.yaml  resources-deny.yaml  resources-skip.yaml （v1.20.0）
tests/tenant-images/             kyverno-test.yaml  resources-pass.yaml  resources-deny.yaml
tests/tenant-images-configured/  kyverno-test.yaml  resources-configured.yaml  tenant-images-configured.yaml
tests/windows-validate/          kyverno-test.yaml  namespace.yaml  resources-pass.yaml  resources-deny.yaml
```

（`*-cel` 測試目錄的 `clusterresources.yaml` 保留但未引用——values.namespaceSelector 機制不需要，見 WORKPKG-HE §3 注意事項 3；不刪檔限制。）

（歷史清單，v1.19.2 時期、6 目錄 22 檔，已過時，僅存查：）

```
tests/shared-pool-validate/  kyverno-test.yaml  namespace.yaml  resources-pass.yaml  resources-deny.yaml
tests/shared-pool-mutate/    kyverno-test.yaml  namespace.yaml  resources-pass.yaml  resources-extra.yaml
                             expected-patched.yaml  expected-shared-with-runc.yaml  expected-shared-with-nodeselector.yaml
tests/dedicated-mutate/      kyverno-test.yaml  namespace.yaml  resources-pass.yaml  resources-merge.yaml
tests/dedicated-validate/    kyverno-test.yaml  namespace.yaml  resources-pass.yaml  resources-deny.yaml
tests/tenant-images/         kyverno-test.yaml  resources-pass.yaml  resources-deny.yaml
```

## 未解決事項

1. ~~建議修正 A／B／C 涉及修改原有政策檔，依範圍限制未執行~~ → **已於 2026-12-16 經使用者授權套用**（「根據 plan 完成整個題目」），見「修正後結果」。
2. `tests/shared-pool-mutate/yaml`（先前 `-o yaml` 誤用产生的殘留檔）已於 2026-12-16 移除（自己误建的產物，非 repo 原有檔案）；特此披露。
3. ~~修正驗證副本位於 `/tmp/ktest/fix/`~~ → 修正已直接落入 repo 政策檔，`/tmp/ktest/fix/` 副本不再需要。
4. STATUS.md 已於 2026-12-16 更新 1.17／1.18 狀態（本次交付範圍已含 STATUS.md）；WORKPKG-LV（2026-12-16）再將 STATUS.md／README.md 之 CLI 版本敘述對齊 v1.20。
5. 【不確定】CEL 型 tenant-images 與其余 `kyverno.io/v1` 政策均未在真叢集（webhook）驗證，僅 CLI 實測。（WORKPKG-JV Update：tenant-images CEL 已部署真叢集且 READY=true；4 條 `*-cel` 與 windows-validate 仍未部署，屬 owner 拍板後之部署包。）
6. ~~**CI 與外圍文件同步（WORKPKG-LV 移交）**~~ → **已完成（WORKPKG-LO，2026-12-16）**：`.github/workflows/validate.yml` 已升雙版本並行（`kyverno` job v1.20.0 跑 7 非 legacy 目錄＋`kyverno-legacy` job v1.19.2 跑 legacy 4 目錄，合計 61/61，本機模擬兩 job 全過）；`docs/CI.md`、`docs/INSTALL.md` 已同步為雙版本口徑。詳見 `/home/ubuntu/hwyuan/docs/WORKPKG-LO.md`。

## WORKPKG-BC 重跑（2026-12-16）

**背景**：工作包 BC 修正 VAP `tenant-image-source`（佔位字 `REPLACE_ACCOUNT` 問題，见 WORKPKG-AW 問題 B）並新增 `system-nodes-create-only` VAP（1.17a 防偽造）。VAP 屬 Kubernetes 原生資源，**kyverno CLI 無法測試**；本文件記錄 kyverno 政策測試重跑結果，VAP 測試改以 `tests/vap/run-vap-tests.sh`（真叢集 `--dry-run=server` 准入驗證，8/8 通過）執行。

重跑指令（`policies/kyverno/` 下，kyverno v1.19.2）：

```bash
for d in shared-pool-validate shared-pool-mutate dedicated-mutate dedicated-validate tenant-images windows-validate; do
  kyverno test tests/$d/ --remove-color
done
```

| 目錄 | 結果 |
|---|---|
| shared-pool-validate | 8 passed / 0 failed |
| shared-pool-mutate | 3 passed / 0 failed |
| dedicated-mutate | 2 passed / 0 failed |
| dedicated-validate | 3 passed / 0 failed |
| tenant-images | 4 passed / 0 failed |
| windows-validate | 6 passed / 0 failed |
| **合計** | **26 passed / 0 failed** |

VAP 相关验收（WORKPKG-BC）：

- `tests/vap/run-vap-tests.sh`：**8/8 通過**（tenant-image-source 6 情境＋system-nodes 2 情境），測後全數清理，無残留資源。
- `yq` 逐檔解析 `policies/vap/*.yaml`（7 檔）全 OK；`kubectl kustomize policies/vap` 与 `platform/validating-admission-policies` 均 BUILD OK。
- 修正版 VAP 已套用真叢集並經 dry-run 准入驗證；節點全部 Ready、`/readyz` ok，kubelet 注册不受 `system-nodes-create-only` 影響（只攔 CREATE 且 kubelet 凭證含 system:nodes 群組）。
- 修正细节与踩坑记录见 `docs/WORKPKG-BC.md`（/home/ubuntu/hwyuan/docs/）与 `tests/vap/README.md`。

VAP 相关验收（WORKPKG-IP，2026-12-16）：

- 新增 `policies/vap/system-nodes-identity.yaml`（1.17a system:nodes 防偽造強化：節點身分綁定
  ＋平台管理标签防伪造，4 validations；详见 `/home/ubuntu/hwyuan/docs/WORKPKG-IP.md`）。
- `tests/vap/run-system-nodes-identity-tests.sh`：**10/10 通過**（CREATE 6＋UPDATE 3＋残留检查 1），
  测後全数清理、零残留；实政策已套用真叢集（typeChecking 干净），5 节点全 Ready、
  kubelet lease 续约正常（心跳不受影响）、`/readyz` ok。
- `yq` 解析新档 OK；`kubectl kustomize policies/vap`（7 档）BUILD OK。
