# WORKPKG-HU：1.19b — tenant chart GNP 改正式版（allow DNS／Traefik／同 ns，deny IMDS／郵件埠／跨 ns）＋helm unittest

- 日期：2026-12-16（Asia/Taipei）
- 範圍：`hwyuan-charts/charts/tenant/` ＋ 本文件
- 上游：WORKPKG-GA 偏差聲明 §3（正式 1.19a 租戶政策需保留 allow 規則）、WORKPKG-FB（spec 層級 selector 已集群實測）、WORKPKG-BZ 新发现①／WORKPKG-ED（apiGroup 可配置）、architecture.md〈介面定義 10〉

## 1. 結論

- tenant chart 的 Calico `GlobalNetworkPolicy`（`t-<tenant>-deny`）由「Egress-only deny 測試版」改為 **1.19b 正式版**：`types: [Ingress, Egress]`，同時涵蓋入站與出站。
- **ingress**：Allow Traefik namespace（復用 `networkPolicy.traefikNamespaces`，多 ns 以 `||` OR 串列）＋ Allow 同租戶 namespace；其餘預設拒絕 → **跨 ns／跨租戶入站被擋**。
- **egress**（規則順序即語意，first match wins）：
  1. Allow DNS 53（`networkPolicy.kubeSystemNamespace`，UDP／TCP 各一條）
  2. Deny 郵件埠 TCP 25／465／587（在同租戶 allow 之前，維持無條件擋埠語意）
  3. Deny UDP 放大埠（19、123、137、138、1900、5353、11211）
  4. Allow 同租戶 namespace（同 ns 互通；须在下方 CIDR deny 之前，因 Pod IP 落於 Pod CIDR）
  5. Deny `deniedNets`（預設 169.254.0.0/16 含 IMDS；Pod／Service／VPC CIDR 由 portal-api 注入 → **跨 ns 出站被擋**）
  6. Allow 基準（網際網路出站；否則 GNP 會把選取 ns 的出站全部擋掉）
- 與 k8s `NetworkPolicy tenant-baseline` 的允許語意一致（Calico 多政策交集語義）；GNP 額外補 NP 無法表達的 deny。
- **helm unittest：35/35 通過**（原 27 測試＋GNP 正式版相關 8 新测试，含邊界案例）；helm lint 0 失敗；helm template 各情境算繪驗證通過（§4）。
- 未刪除或搬移任何檔案；模板改寫採「scratch `.tpl` → `cp` 原地覆盖」（寫入工具對 `.yaml` 做 YAML 語法驗證，Go 模板 `{{-` 會被拒，見 §6 工具備忘）。

## 2. 執行步驟摘要

1. 盤點現況：旧 GNP 為 Egress-only deny（types [Egress]）；`networkpolicy.yaml tenant-baseline` 已含 ingress 同 ns＋Traefik、egress DNS＋同 ns＋internet；基線 helm unittest 27/27 通過。
2. 重寫 `templates/globalnetworkpolicy.yaml`：types 改 [Ingress, Egress]；新增 ingress 規則（Traefik OR 串列、同租戶）；egress 插入順序敏感規則（DNS allow 最前、郵件／UDP deny 在同租戶 allow 前、CIDR deny 在 Allow 基準前）。
3. 更新 `values.yaml` 註解：標記 1.19b 正式版語意、GNP 復用 `networkPolicy.traefikNamespaces`／`kubeSystemNamespace`（單一資料來源）。
4. 扩充 `tests/tenant_test.yaml`：27 → 35 測試（GNP 正式版斷言：types、ingress selector、DNS egress[0]、郵件／UDP deny、同租戶 allow 位置、IMDS deny＋Allow 基準、自訂 deniedNets、apiGroup 預設／canal、enabled=false）。
5. 修 helm unittest 兩個失敗：indexed `set`（`list[0]:`）擴充串列時行為異常（索引 0 渲染為空、deniedNets[1] 為 null）→ 改用 `values:` ＋ `tests/fixtures/*.yaml` 整列覆寫。
6. 修邊界案例：`traefikNamespaces` 為空列表時旧写法會產出 `kubernetes.io/metadata.name == ''` 無效 selector → 模板加 `{{- if . }}` 跳過空元素、ingress 規則改以 `$traefikConds` 非空為條件；新增對應unittest。
7. helm template 验证（§4）＋ helm lint ＋ 本文件。

## 3. 变更檔案清單

| 檔案 | 变更 |
|---|---|
| `charts/tenant/templates/globalnetworkpolicy.yaml` | 重寫為正式版（107 行；Ingress＋Egress、順序敏感規則、`$traefikConds` 邊界防护） |
| `charts/tenant/values.yaml` | 註解更新（1.19b 語意說明；无新增值 key，預設值不变） |
| `charts/tenant/tests/tenant_test.yaml` | 27 → 35 測試 |
| `charts/tenant/tests/fixtures/gnp-multi-traefik-ns.yaml` | 新增（多 Traefik ns 情境 values） |
| `charts/tenant/tests/fixtures/gnp-custom-denied-nets.yaml` | 新增（portal-api 注入 CIDR 情境 values） |
| `charts/tenant/tests/fixtures/gnp-empty-traefik-ns.yaml` | 新增（空 traefikNamespaces 邊界情境 values） |

未触碰：`networkpolicy.yaml`（tenant-baseline 保留作深層防禦）、`_helpers.tpl`、其余 templates、Chart.yaml。

## 4. 證據

### 4.1 helm unittest（35/35）

```
$ helm unittest .
Charts:      1 passed, 1 total
Test Suites: 1 passed, 1 total
Tests:       35 passed, 35 total
Time:        ~200ms
```

GNP 正式版相关测试（13 條，含原有 apiGroup／enabled 测试）：
- 名稱為 `t-<tenant>-deny`、order 100、types Ingress＋Egress
- ingress 允許 Traefik＋同租戶（其餘預設拒絕）
- ingress Traefik 多 ns OR 串列：`kubernetes.io/metadata.name == 'traefik' || kubernetes.io/metadata.name == 'edge'`
- 未設定 Traefik ns 時不輸出 Traefik 規則（僅同租戶入站，ingress 長度 1）
- egress[0] 放行 DNS 53（UDP／TCP）；DNS selector 跟隨 `kubeSystemNamespace`（設 coredns 時断言 `'coredns'`）
- egress 拒絕郵件埠與 UDP 放大埠（在同租戶 allow 之前）
- egress 允許同租戶（置於 CIDR deny 之前）
- egress 拒絕 169.254.0.0/16（IMDS）＋Allow 基準收尾
- 自訂 deniedNets（注入 10.42.0.0/16、10.43.0.0/16）随 portal-api 渲染
- apiGroup 預設 `projectcalico.org/v3`／canal `crd.projectcalico.org/v1`
- `calicoGlobalPolicy.enabled=false` 時不產生 GNP

### 4.2 helm template（實測）

| 情境 | 指令 | 結果 |
|---|---|---|
| 預設（tenant=alice） | `helm template t . --set tenant=alice --show-only templates/globalnetworkpolicy.yaml` | apiVersion `projectcalico.org/v3`；ingress 2 條（Traefik＋同租戶）；egress 6 條（DNS UDP／TCP→郵件 deny→UDP deny→同租戶→IMDS deny→Allow 基準） |
| 全 chart 算繪 | `helm template t . --set tenant=alice` | 5 資源：Namespace、NetworkPolicy、ResourceQuota、LimitRange、GlobalNetworkPolicy |
| canal apiGroup | `--set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1` | `apiVersion: "crd.projectcalico.org/v1"` |
| enabled=false | `--set calicoGlobalPolicy.enabled=false` | 无 GNP 資源（grep 仅命中 NP 模板註解） |
| tenant 留空 | `--set tenant=''` | 0 資源（chart 約定：留空不算繪） |
| 多 Traefik ns | `--set 'networkPolicy.traefikNamespaces={traefik,edge}'` | `namespaceSelector: "kubernetes.io/metadata.name == 'traefik' \|\| kubernetes.io/metadata.name == 'edge'"` |
| 注入 CIDR | `--set 'calicoGlobalPolicy.deniedNets={169.254.0.0/16,10.42.0.0/16,10.43.0.0/16,10.0.0.0/16}'` | Deny nets 4 條完整渲染，後接 Allow 基準 |
| 空 traefikNamespaces | values 檔 `traefikNamespaces: []` 及 `--set '...={}'` | 两种写法均只輸出同租戶 ingress 規則（無空 selector） |
| helm lint | `helm lint . --set tenant=alice` | 1 chart linted, 0 failed |

### 4.3 与既有实测的衔接

- spec 層級 `namespaceSelector`（`platform.hwyuan.uk/tenant == '<tenant>'`）語法已由 WORKPKG-FB REVISION 2／4 集群實測通過（enforcement＋可逆性）。
- kubelet liveness／readiness 探針：Calico 對 pod↔node 流量預設恒允許，GNP 新增 ingress 規則不中斷探針（官方文件；【推定】集群再验证，見 §5）。

## 5. 偏差聲明與未解決事項

1. **【推定】rule 層級 selector 未集群實測**：本正式版新增的 `ingress[].source.namespaceSelector` 與 `egress[].destination.namespaceSelector`（含 OR 串列）為 1.19b 新語法面；FB 實測僅覆盖 spec 層級。canal `crd.projectcalico.org/v1` 對 rule 層級 selector／`ports` 列表的支援度待部署後以 FB §4 探測方法複验。
2. **【推定】kubelet 探針不中斷**：依 Calico 文件 pod↔node 恒允許推定；正式部署後應以 live pod 验证 liveness／readiness 仍正常。
3. **跨租戶矩陣未在集群验证**：本包為 chart 層验证（unittest＋template）；「同 ns 互通、DNS 解析、Traefik 入站正常、IMDS／跨 ns 被擋」的 1.19 DoD 矩陣需實際部署後执行（建议沿用 FB 探測 pod 方法＋GA 等價對照 ns 方法规避缺陷 C）。
4. **缺陷 C 仍在線**：Kyverno `tenant-images` 旧版含 `REPLACE_ACCOUNT`／`REPLACE_REGION` 字面量，`t-*` ns 建 pod 會被拒 → enforcement 驗證須用等價對照 ns（同 GA §5）。
5. **helm-unittest indexed `set` 缺陷（工具層）**：`set: { list[0]: x, list[1]: y }` 在扩充 chart 預設串列時渲染异常（索引 0 空值、新增索引 null）；helm CLI `--set 'list[0]=x'` 則正常。已改用 `values:` ＋ fixture 檔规避；若未来升级 helm-unittest 可回测 indexed set 是否修复。
6. **集群残留（未动，依任务規則）**：FB 的 `fb-test` release（REVISION 4）與 GNP `t-fb-test-deny` 仍保留在集群；清理指令見 FB §6.3，本包未执行。
7. **UDP 放大埠清單為【推定】**：values 註解已標記；plan 只写「UDP 放大埠」未列舉，實際以營運政策為準。

## 6. 工具備忘（重現指引）

- 本環境 `write_file`／`patch` 對 `.yaml` 候選內容做 YAML 語法驗證，Helm 模板（`{{-` 开头）會被拒（`YAMLError: while parsing a flow node`）。重現模板改寫方式：先 write 到 scratch `*.tpl`（无 linter），再 `cp` 原地覆盖目标檔（只换内容、不删除／搬移檔案，符合追加規則）。scratch 副本保留於 `~/.hermes/profiles/mian/cache/scratch/gnp-119b.tpl`。
- helm unittest 的 `values:` 只吃檔案路徑（不吃 inline map），路徑相对測試檔所在目錄解析（故为 `fixtures/...` 而非 `tests/fixtures/...`）。
- 重現验证：`cd hwyuan-charts/charts/tenant && helm unittest . && helm lint . --set tenant=alice && helm template t . --set tenant=alice`。

## 7. 验收对照

| 验收项 | 状态 |
|---|---|
| GNP 改正式版（allow DNS 53／Traefik ingress／同 ns；deny IMDS／郵件／跨 ns） | ✅ types [Ingress, Egress]；ingress allow Traefik＋同租戶；egress allow DNS→deny 郵件／UDP→allow 同租戶→deny IMDS／CIDR→allow 基準 |
| helm unittest 過 | ✅ 35/35 |
| helm template 輸出验证 | ✅ §4.2 矩陣（9 情境） |
| docs/WORKPKG-HU.md | ✅ 本文件 |
| 不删除／不搬移檔案 | ✅ 仅新增 fixtures×3＋本文件；模板原地覆盖内容 |
| 繁體中文台灣用字／不寫金鑰 | ✅ |