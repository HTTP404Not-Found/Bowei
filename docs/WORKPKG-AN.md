# WORKPKG-AN 報告：stack chart 1.59／1.60／1.61 收尾

日期：2026-12-16
範圍：`hwyuan-charts/charts/stack/`＋本檔。未觸碰 generic-app（AM 工作包）。
環境：helm v4.3.3+gcd79a89、helm-unittest plugin 1.3.0；不需集群。

## 結論

- **1.59 具名卷共用＋單檔 ConfigMap：完成（chart 層）**。
  - 共用卷：同一堆疊內多個服務引用同一具名卷時，所有相關 Pod 標上 `platform.hwyuan.uk/vol-<卷名>: "true"` 標籤，並注入 podAffinity（`kubernetes.io/hostname`，requiredDuringScheduling），使共用 PVC 的服務排定到同一節點，避免跨節點 attachments 問題。計數範圍為**整個堆疊**（含跨 Pod 的 sidecar），不只本 Pod 容器。
  - 單檔 ConfigMap：服務新增 `configFiles: [{name, path, content, mode?}]`，每服務產生一個 `<服務名>-config-files` ConfigMap（key＝檔名、value＝檔案內容），由 deployment 以 volume `items`（key→path，含 mode）掛到父目錄；**不用 subPath**（Kata 不支援 subPath，architecture.md）。校驗（`stack.validateConfigFiles`）：name／path 必填、path 須為絕對路徑、不得含 `..`、不得直接掛根目錄、單檔 ≤ 1 MiB（1048576 bytes），違反即 `fail`。
- **1.60 network_mode: service：完成（同 Pod 側車模式）**。
  - `networkMode` 支援 `"service:<名稱>"` 字串或 `{service: <名稱>}` map（`stack.networkModeService` 正規化）。
  - sidecar **不單獨產生 Deployment／Service／Job**，改與目標服務共用同一 Pod（共用 network namespace＝compose `network_mode: service:` 的等價實作）。
  - 全域校驗（`stack.validateNetworkModes`）：目標服務須存在、不得自我引用、不得 chain（目標本身也是 sidecar）、目標不得是 `mode: job`、sidecar 不支援 `dependsOn`（依賴須宣告在主服務上）、sidecar 不能是 `mode: job`；違反即 `fail`。job.yaml／service.yaml 遍歷時跳過 sidecar。
- **1.61 namespace 與配額收尾：完成**。ResourceQuota（`stack-quota`）的 `spec.hard` 全部由 `.Values.resourceQuota.hard` 注入（requests/limits cpu+memory、storage、PVC 數、pods 七項），chart 不寫死數值；租戶總量檢查屬 portal-api（1.53），chart 只負責單堆疊配額。namespace 模板既有 PSA 標籤＋`maxServices: 10` 超限 fail 維持不變。
- 文件同步：README（services 欄位表＋限制節）、values.yaml（configFiles／networkMode 註解範例）已更新；全文改用繁體中文臺灣用字。

## 證據

### 驗證結果（2026-12-16，本機）

| 指令 | 結果 |
|---|---|
| `helm lint charts/stack` | exit 0（仅 icon INFO） |
| `helm unittest charts/stack` | **21 passed／21 total**（stack_test.yaml 既有 14＋stack_an_test.yaml 新增 7） |
| `helm template s-demo -f examples/default.yaml` | exit 0，14 資源 |
| `helm template s-cycle -f examples/cycle.yaml` | exit 1（循環依賴負例如預期 fail） |

### 新增測試（`charts/stack/tests/stack_an_test.yaml`，7 個 ≥ 驗收標準 4）

1. 共用同一具名卷的兩個服務都帶 podAffinity 與卷標籤（1.59）
2. configFiles 單檔產生 ConfigMap，data 為檔案內容（1.59）
3. configFiles 以 items 掛到父目錄、不用 subPath（1.59）
4. `network_mode: service:<名稱>` 的 sidecar 併入目標服務的同一 Pod（1.60）
5. sidecar 不單獨產生 Deployment（1.60）
6. networkMode map 形式＝sidecar，不產生自己的 Service（1.60）
7. ResourceQuota hard 數值由 values 控制（1.61）

### 修改檔案清單

| 檔案 | 變更 |
|---|---|
| `templates/_helpers.tpl` | 新增 `stack.networkModeService`、`stack.validateNetworkModes`、`stack.validateConfigFiles`；sidecar dependsOn／mode:job fail 校驗；**刪除** `stack.sidecarsOf`、`stack.sharedVolumes`（helm v4 `fromYaml` 無法解析 YAML list，見下） |
| `templates/deployment.yaml` | sidecar 併入目標服務 Pod（inline range 收集）；共用卷全堆疊計數→podAffinity＋卷標籤；configFiles volume 以 ConfigMap `items` 掛載；修 `---` 文件分隔符 chomp bug |
| `templates/configmap.yaml` | **新檔**：`<服務名>-config-files` ConfigMap（data＝檔名→內容） |
| `templates/job.yaml`、`templates/service.yaml` | 遍歷服務時跳過 sidecar；接入 `stack.validateNetworkModes` |
| `tests/stack_an_test.yaml` | **新檔**：上述 7 個測試 |
| `README.md`、`values.yaml` | 文件與範例註解更新（configFiles／networkMode／共用卷 podAffinity 說明） |

### 除錯過程發現並修復的 bug

1. **helm v4 `fromYaml` 無法解析 YAML list**（`json: cannot unmarshal array into map[string]interface{}`）：原以 helper＋`fromYaml` 計算 sidecar 清單與共用卷計數，在 helm v4 下回傳 Error 物件而非清單→改用模板內 inline 計算並刪除該兩個 helper。此 bug 同時使共用卷 podAffinity 從未生效。
2. **`---` chomp bug**：`ephemeral-storage: 4Gi---`（`{{- end -}}` 吃掉換行）使 unittest 將兩個 Deployment 合併成同一文件→`mapping key "apiVersion" already defined`，13 個既有測試全 errored。改 `{{- end }}`（去掉尾端 `-`）保留換行後，既有 14 測試全過。
3. **共用卷計數範圍 bug**：`$myShared` 只計本 Pod 容器→共用卷分屬不同 Deployment 時計數永遠 ≤1、podAffinity 永不渲染。改為遍歷 `$.Values.services` 全堆疊（含 sidecar）後測試通過。
4. **configmap 尾端換行丟失**：`{{- end }}`（左 trim）吃掉 `toYaml` 輸出末行的換行，使最後一個 key 的 block scalar 解析成 `"y"` 而非 `"y\n"`。經孤立 chart 對照實驗（minichart 系列）排除「plugin set 丟換行」假設後定位為模板 chomp 問題；改 `{{ end }}` 保留換行，21 測試全過。
5. unittest 測試檔必須以 `_test.yaml` 結尾才會被 plugin 發掘（`tests/t.yaml` 跑 0 tests）。
6. unittest `path` 断言不支援含點號的 key（`data.other.txt` → unknown path）→改断言整個 `data` map。

## 未解決事項

- **集群端驗證仍 BLOCKED**（承 WORKPKG-G）：共用卷 podAffinity 實際排定效果、sidecar 同 Pod 在 Kata 上的可行性、單檔 ConfigMap ≤1 MiB 與 volume-seed 在 Kata 上的行為、sync wave／Job／PVC Bound／ResourceQuota 拒绝，均需集群/API server 穩定後實測（模板層已標 `[待實測]`）。
- **Argo CD 未安裝**：1.58 DoD「前 wave 未 Healthy 不部署下一 wave」需集群環境驗證。
- **文件殘留引用**（範圍外，未改）：`charts/STATUS-tenant-stack.md:47` 與 `charts/VERIFY-UNITTEST-STACK.md:54` 仍描述已刪除的 `stack.sharedVolumes` helper，建議後續工作包更新。
- **`maxServices: 10`** 是否為最終決策值仍標 `[待確認]`（tasks.md／architecture.md）。
- 本 repo 非 git repository，變更僅檔案級，無 commit 記錄。