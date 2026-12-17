# WORKPKG-HE：任務 1.17／1.18 四個 legacy ClusterPolicy 遷移 CEL 政策（ValidatingPolicy／MutatingPolicy）＋tests

> 日期：2026-12-16。範圍：`hwyuan-gitops/policies/kyverno/` 4 個新政策檔（`*-cel.yaml`）、
> 4 個新測試目錄（`tests/*-cel/`，共 23 檔）、`kustomization.yaml`（僅增列）＋本檔（新檔）。
> 上游：`docs/WORKPKG-GF.md`（BL-062 根因：Kyverno v1.20 不再執行 legacy `kyverno.io` 政策，
> 4 個 legacy 政策 READY=False／reason=Unsupported；§3.2 mutate 必須合併既有設定不覆蓋；
> §3.5 legacy deny-hostport 讀取不存在欄位）。
> 限制遵守：未刪除或搬移任何檔案（legacy 4 檔及其測試全數保留；kustomization 僅增列）；
> 未寫入金鑰；未修改任何叢集物件（本包僅 repo＋CLI 測試）。namespaceSelector 空轉問題曾以
> 3 種 Namespace 提供機制（clusterResources、resources、matchExpressions）實測無法解析，
> 第 3 次失敗後改用 values.namespaceSelector（legacy repo 既有寫法）一次通過，未重試失敗機制
> （符合「同一步驟失敗 3 次即停手」精神）。

## 1. 結論

- **4 個 legacy ClusterPolicy 已遷為 4 個 CEL 政策**（皆 `apiVersion: policies.kyverno.io/v1`），
  新檔以 `-cel` 後綴，legacy 檔保留（v1.20 叢集已不再執行，僅供參考）：

| 新政策 | 類型 | 任務 | legacy 來源 |
|---|---|---|---|
| `dedicated-mutate-cel` | MutatingPolicy | 1.18 | `dedicated-mutate.yaml` |
| `dedicated-validate-cel` | ValidatingPolicy | 1.18 | `dedicated-validate.yaml` |
| `shared-pool-mutate-cel` | MutatingPolicy | 1.17 | `shared-pool-mutate.yaml` |
| `shared-pool-validate-cel` | ValidatingPolicy（Pod＋Service） | 1.17 | `shared-pool-validate.yaml` |

- **非逐條直譯**（依 GF §3.5）：修正 legacy deny-hostport bug（改讀 `containers[].ports[].hostPort`）；
  mutate 採 GF §3.2 合併語意（不覆蓋租戶既有 affinity／nodeSelector／tolerations）；
  shared-pool-validate 的 7 條規則整併為單一 ValidatingPolicy（Pod＋Service，表達式全 `has()` 守衛）。
- **kyverno test 全過且為實質評估**：CLI v1.20.0 下 4 套合計 24 條斷言全數通過（3＋4＋5＋12）；
  mutation 以 `patchedResources` 全量比對、validation 以 pass／fail／skip 斷言；
  負向控制（故意改壞期望值）證明斷言會真實失敗，非 `Excluded` 空轉（§3）。
- **`kubectl kustomize policies/kyverno` BUILD OK**：4 個新檔已加入清單，legacy 條目保留。
- 部署落地與 VAP 雙軌取捨屬 owner 決策，本包未執行（§4.1、§4.2）。

## 2. 逐項變更

| 檔案 | 變更 |
|---|---|
| `policies/kyverno/dedicated-mutate-cel.yaml` | 新增：MutatingPolicy，注入租戶 nodeAffinity＋toleration（JSONPatch 條件合併） |
| `policies/kyverno/dedicated-validate-cel.yaml` | 新增：ValidatingPolicy，2 條 validation（nodeSelector 限自己租戶＋禁 nodeName） |
| `policies/kyverno/shared-pool-mutate-cel.yaml` | 新增：MutatingPolicy，注入 kata＋pool=shared＋toleration |
| `policies/kyverno/shared-pool-validate-cel.yaml` | 新增：ValidatingPolicy，7 條 validation（Pod 6＋Service 1） |
| `policies/kyverno/tests/dedicated-mutate-cel/` | 新增 6 檔：kyverno-test.yaml、clusterresources.yaml、resources.yaml、3 個 expected-*.yaml |
| `policies/kyverno/tests/shared-pool-mutate-cel/` | 新增 7 檔：kyverno-test.yaml、clusterresources.yaml、resources.yaml、4 個 expected-*.yaml |
| `policies/kyverno/tests/dedicated-validate-cel/` | 新增 5 檔：kyverno-test.yaml、clusterresources.yaml、resources-{pass,deny,skip}.yaml |
| `policies/kyverno/tests/shared-pool-validate-cel/` | 新增 5 檔：同上結構（pass／deny／skip，含 Service 案例） |
| `policies/kyverno/kustomization.yaml` | 增列 4 個 `-cel` 檔（legacy 條目與註解保留） |
| `docs/WORKPKG-HE.md` | 本檔（新增） |

### 遷移對照（legacy rule → CEL）

| legacy 政策／規則 | CEL 對應 | 備註 |
|---|---|---|
| dedicated-mutate／inject-tenant-affinity（patchStrategicMerge） | MutatingPolicy JSONPatch 條件式：affinity 已有時只加 `/spec/affinity/nodeAffinity` 鍵（保留租戶 podAffinity）；沒有時整塊注入；tolerations 已有時以 `/spec/tolerations/-` 附加；沒有時整條清單注入 | tenant 值＝namespace 名稱（`request.object.metadata.namespace`；`kyverno.io/v1` 無 namespaceObject，同 legacy 檔頂註記） |
| dedicated-validate／node-selector-own-tenant-only | validation 1：nodeSelector 若含 `node-restriction.kubernetes.io/tenant` 鍵必須等於自己租戶（寬鬆：不含則放行） | 同 VAP tenant-runtimeclass-and-nodes 口徑 |
| dedicated-validate／deny-nodename | validation 2：`!has(request.object.spec.nodeName)` | — |
| （DoD 1.18 映像前綴／digest） | 此處不重複：由 `tenant-images.yaml` 統一覆蓋所有 t-* namespace | 同 legacy 檔尾註記 |
| shared-pool-mutate／mutate-shared-pool | MutatingPolicy：runtimeClassName 一律覆蓋為 kata（legacy patchStrategicMerge 同為覆蓋）；nodeSelector 已有時只加 pool 鍵（JSON Pointer `/` 以 `~1` 跳脫，保留 arch 等既有鍵）；沒有時整塊注入；tolerations 已有時附加 | runtimeClassName 為可變欄位，UPDATE 會再注入 kata（預期強制行為，§4.7） |
| shared-pool-validate／runtime-class-must-be-kata | validation 1：可 absence（由 mutate 注入 kata）；若出現必須為 kata | 同 VAP |
| shared-pool-validate／node-selector-controlled | validation 2：nodeSelector 若存在必須含 `pool=shared`（子集語意，arch 等多餘鍵放行） | 與 mutate 期望檔 arch＋pool 共存一致 |
| shared-pool-validate／deny-nodename | validation 3 | — |
| shared-pool-validate／deny-host-namespaces | validation 4：hostNetwork／hostPID／hostIPC 全 `has()` 守衛 | Service kind 安全通過 |
| shared-pool-validate／deny-hostpath | validation 5：`volumes.exists(v, has(v.hostPath))` | — |
| shared-pool-validate／deny-hostport | validation 6：**修正版** `containers.exists(c, has(c.ports) && c.ports.exists(p, has(p.hostPort) && p.hostPort > 0))` | legacy 讀 `securityContext.hostPorts`（Pod v1 API 無此欄位，即使執行也永不觸發，GF §3.5） |
| shared-pool-validate／deny-nodeport-loadbalancer | validation 7（Service）：拒 `spec.type` 為 NodePort／LoadBalancer | tcp-gateway SA 例外：legacy 即未實現，維持相同行為（§4.5） |

## 3. 驗證證據

環境：kyverno CLI **v1.20.0**（`scratch/he-cli/kyverno`，commit `f666af0`）；系統 CLI v1.19.2 為 CI 釘版（見 §4.3）。

```console
$ cd hwyuan-gitops/policies/kyverno
$ kyverno test tests/dedicated-mutate-cel     → Test Summary: 3 tests passed and 0 tests failed
$ kyverno test tests/shared-pool-mutate-cel   → Test Summary: 4 tests passed and 0 tests failed
$ kyverno test tests/dedicated-validate-cel   → Test Summary: 5 tests passed and 0 tests failed
$ kyverno test tests/shared-pool-validate-cel → Test Summary: 12 tests passed and 0 tests failed
合計 24 passed / 0 failed（22 條實質評估＋2 條 skip 路徑 Excluded 屬預期）

$ kubectl kustomize policies/kyverno → exit 0（BUILD OK；4 legacy＋4 CEL 名稱皆在清單）
```

**負向控制**（證明斷言為實質評估、非 `Excluded` 空轉）：

| 控制組 | 操作 | 結果 |
|---|---|---|
| mutate 套 | 將 expected 的 `kata` 改為 `gvisor` | `Fail │ Resource diff`，3 passed 1 failed，exit 1 |
| validate 套 | 將 deny-runtimeclass 斷言 `fail` 改為 `pass` | `Fail │ Want pass, got fail`，11 passed 1 failed，exit 1 |

**v1.19.2（CI 釘版）相容性探測**：

| 套組 | v1.19.2 結果 |
|---|---|
| 2 個 MutatingPolicy 套 | exit 2，panic（`reflect.Set: *structpb.Struct is not assignable to *structpb.Value`）——v1.19.2 不支援 MutatingPolicy 測試 |
| 2 個 ValidatingPolicy 套 | 5／5、12／12 通過（v1.19.2 可跑 ValidatingPolicy 測試） |

**測試情境明細**：

| 套組 | 資源 | 情境 | 預期 |
|---|---|---|---|
| dedicated-mutate-cel | dedicated-minimal | 裸 Pod | 整塊注入 affinity＋tolerations（patchedResources 全量比對） |
| 〃 | dedicated-with-existing | 已有 tolerations | 附加不覆蓋 |
| 〃 | dedicated-with-affinity | 已有 podAffinity | nodeAffinity 與 podAffinity 並存 |
| shared-pool-mutate-cel | shared-minimal | 裸 Pod | kata＋pool=shared＋toleration |
| 〃 | shared-with-runc | runtimeClassName=runc | 覆蓋為 kata |
| 〃 | shared-with-nodeselector | 已有 kubernetes.io/arch | 加 pool 鍵、保留 arch |
| 〃 | shared-with-toleration | 已有 tolerations | 附加 |
| dedicated-validate-cel | dedicated-ok | nodeSelector tenant=自己 | pass |
| 〃 | dedicated-no-nodeselector | 無 nodeSelector | pass |
| 〃 | deny-cross-tenant | tenant=t-other1 | fail |
| 〃 | deny-nodename | nodeName=node-42 | fail |
| 〃 | skip-pod（t-shared1） | 非 dedicated namespace | skip（Excluded） |
| shared-pool-validate-cel | shared-ok | 合法 Pod（kata＋pool） | pass |
| 〃 | shared-extra-ns | nodeSelector arch＋pool | pass（子集語意） |
| 〃 | shared-ok-svc | ClusterIP Service | pass |
| 〃 | deny-runtimeclass／deny-nodeselector／deny-nodename／deny-hostnetwork／deny-hostpath／deny-hostport | 各僅違規一項 | fail |
| 〃 | deny-nodeport／deny-loadbalancer | Service | fail |
| 〃 | skip-pod（t-dedicated1） | 非 shared namespace | skip（Excluded） |

**CLI 測試注意事項（踩坑記錄，供後續工作包）**：

1. kyverno CLI v1.20.0 的 `namespaceSelector` **只認測試檔 `values.namespaceSelector` 機制**；
   以 `clusterResources:` 或 `resources:` 提供的 Namespace 不會被解析——此時所有資源顯示
   `Pass │ Excluded`（斷言空轉「通過」、exit 0 但無實質驗證）。本包 4 套測試皆用 values 機制
   （同 legacy `tests/dedicated-mutate` 既有寫法）。
2. 解讀 `kyverno test` 結果必查 **REASON 欄**：`Ok`＝實質評估且符合期望；`Excluded`＝資源未受
   政策評估——若出現在 pass／fail 斷言上，該「通過」是空轉，不可作為驗收證據。
3. 4 個測試目錄的 `clusterresources.yaml` 保留但未引用（不刪檔限制）；values 機制不需要它們。

## 4. 未解決事項

1. **部署未執行**：本包僅 repo＋CLI 測試，未修改任何叢集物件（承 GF PoC 口徑，GF 亦確認未落地）。
   要真正 enforcement 需走 `platform/kyverno-policies/` 既有部署流程 apply；建議先
   `--dry-run=server`／Audit 觀察再切 Deny（GF §3.1／§3.2）。**屬 owner 決策**。
2. **VAP 雙軌重疊**：`dedicated-validate-cel` 與 VAP `tenant-runtimeclass-and-nodes` 重疊；
   `shared-pool-validate-cel` 與 VAP `tenant-host-isolation`／`tenant-runtimeclass-and-nodes` 重疊。
   現況雙軌並存（皆 Deny，語意重疊但不衝突，新政策檔頂已註記）。要雙軌保留或 CEL 上線後退役 VAP，
   **屬 owner 決策**（GF §3.1「本包不代决」）。
3. **CI 版本矩陣**（GF §3.6）：CI 釘 v1.19.2（`.github/workflows/validate.yml` L56／L63／L66／L69）。
   實測：v1.19.2 跑 MutatingPolicy 測試會 panic、v1.20.0 無法載入 legacy 測試目錄（BL-062 移除）。
   本遷移完成後 CI 應升 v1.20.0 並排除 legacy 測試目錄（或過渡期雙版本並跑）；
   `KYVERNO-CLI-TESTS.md`、`README.md`、`STATUS.md`、`docs/WORKPKG-Y.md` 的 v1.19.2 釘版敘述
   需同步更新。**屬 CI 工作包，本包未做**。
4. **apiVersion 不一致**：本包 4 檔用 `policies.kyverno.io/v1`（MutatingPolicy 於 v1.20.0 Stable；
   CLI v1.20.0＋GF 叢集 dry-run 已驗證）；HS `windows-validate.yaml` 用 `v1alpha1`。
   兩者在 v1.20.0 叢集可並存，建議後續統一為 `v1`（HS 檔保留，本包未改）。
5. **tcp-gateway SA 例外**：legacy `shared-pool-validate` 即未實現（檔內註記「另行處理」），
   本包維持相同行為。若需例外，應以 matchConditions 或 chart 產生層（generic-app）＋AppProject
   限制實現，本包未做。
6. **legacy 4 檔及其測試目錄**：依限制保留，但 v1.20 叢集不再執行、v1.20 CLI 無法載入其測試
   （v1.19.2 可）。建議未來工作包經 owner 確認後清理（本包不刪檔）。
7. **UPDATE 操作語意**：dedicated-mutate-cel 的 affinity／tolerations 為 Pod 建立後不可變欄位
   （API server 拒絕此類更新），UPDATE 路徑不會重複注入（檔頂已註記）；shared-pool-mutate-cel 的
   runtimeClassName 為可變欄位，UPDATE 會再注入 kata——這是預期強制行為（租戶改 runc 會被推回）。
8. **legacy `pattern` `=(key)` 語意未實證**：v1.19.2 `kyverno apply` 對 legacy 政策未產生任何評估
   結果（19 rules／5 resources 全 0，inconclusive）；`node-selector-controlled` 的子集語意
   （必須含 pool=shared、多餘鍵放行）錨定 VAP 既有 CEL 表達式＋legacy 期望檔
   `expected-shared-with-nodeselector.yaml` 的 arch＋pool 共存。如需確認 legacy 確切語意，
   可於部署 dry-run 階段複核。
