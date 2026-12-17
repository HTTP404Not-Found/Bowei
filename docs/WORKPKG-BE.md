# WORKPKG-BE：修補遺留缺陷（J-1 x-hwyuan、descheduler labelSelector、kata RC 重複、dind example、charts CI unittest）

日期：2026-12-16
範圍：`hwyuan-operators/compose-normalizer/`、`hwyuan-gitops/platform/descheduler/`、`hwyuan-gitops/platform/runtimeclasses/`、`hwyuan-charts/charts/generic-app/examples/dind.yaml`、`hwyuan-charts/.github/workflows/helm.yml`、本檔。
背景：承接 WORKPKG-J（未解第 5 點）、WORKPKG-AQ（未解第 5/6 點）、WORKPKG-AM（未解第 1/2/3 點）、WORKPKG-AV（① RC 同名互打風險）。約束：不碰其他子代理征用中檔案（charts/stack、policies/vap、system-upgrade-controller 未動）。

## 結論

5 項全部完成（4 項實際修改＋1 項刪除重複檔），每項皆有實測證據：

1. **J-1（compose-normalizer 丟 x-hwyuan）— 已修**。根因實錘：`docker compose config --format json`（本機實測 compose v2.40.3）**丟棄服務層級 `x-*` 擴充欄位，top-level `x-*` 保留**。converter 從 Service 層讀 `x-hwyuan`（converter.go:119），故資料在 normalizer→converter 交界遺失。修法：`normalize.py` 新增 `restore_extensions()`，在 config 輸出解析後、從管線第 3 步已安全載入的原始 compose 文件把服務層級 `x-*` 補回 `config_json`（僅補缺、不覆蓋上游既有值），並匯出至套件 API。converter 端**無需改動**（回填後既有的 `XHwyuan map[string]any json:"x-hwyuan"` 直接收得到）。
2. **descheduler labelSelector — 已補**。`hwyuan-gitops/platform/descheduler/` 的 DefaultEvictor 補 `labelSelector.matchLabels: platform.hwyuan.uk/rebalance: "allowed"`，對齊 generic-app chart 1.52 已渲染的搬移標籤（architecture.md:604/1036；chart 側 `_helpers.tpl:389` 早已對齊，缺口純在 gitops 侧）。values.yaml＋manifests.yaml 同步更新；manifests.yaml 以上游 chart descheduler/descheduler 0.37.0 重新渲染（先驗證舊渲染與 repo 檔除註解外完全一致，再換新渲染，checksum/config 隨 policy 重算）。**已查証** v0.37.0 `DefaultEvictorArgs` 支援 `labelSelector`（pkg/framework/plugins/defaultevictor/types.go，GitHub API 實讀）。
3. **runtimeclasses/kata.yaml 重複 — 已刪除**。RC `kata` 的唯一來源為 `platform/kata-deploy/`（chart 4.4.0 渲染：handler `kata-qemu-runtime-rs`＋overhead podFixed 320Mi/250m，已實測套用集群，WORKPKG-AV）。舊 `runtimeclasses/kata.yaml` 為 kata 3.x 假設（handler `kata` 不存在於 4.x、無 overhead），且 `applicationset-platform.yaml` 的 `platform/*` 會把兩個目錄各建一個 Application → 同名 RC 互打（AV ① 已標風險）。刪除後 kustomization 只留 `windows-2022.yaml`，新增 `README.md` 記載刪除理由與「日後改回手寫 RC」的條件。名稱錨點不受影響：Kyverno `shared-pool-mutate` 與 VAP 均以 RC **名稱** `kata` 為準。
4. **examples/dind.yaml — 已補 `runtimeClassName: kata`**。AM 未解第 3 點：`tier: shared`＋privileged 會被 VAP `tenant-host-isolation` Deny；集群 RC `kata` 已就緒（AV 實測）。`helm template` 驗證 podSpec 渲染出 `runtimeClassName: "kata"`，`helm lint --strict` 過。
5. **charts CI helm unittest — 已補進 workflow**。`.github/workflows/helm.yml` 新增「安裝 helm-unittest（釘 `--version 1.3.0`）」＋「helm unittest」兩步（matrix 三 chart 各跑）。附帶順修既有 CI bug：lint 步驟的 `--set-string tag=ci-test` 對 generic-app 失敗（values.schema.json 根層 `additionalProperties: false` 不允許根層 `tag`），改 `--set-string image.tag=ci-test`（三 chart 實測 `--strict` 全過；三 chart 模板皆用 `image.tag`，語義正確）。

## 逐項變更

| 檔案 | 變更 |
|---|---|
| `compose-normalizer/compose_normalizer/normalize.py` | 新增 `restore_extensions(doc, config_json)`；管線第 6 步（json 解析）後呼叫；docstring 記載根因與 include/extends 限制【不確定】 |
| `compose-normalizer/compose_normalizer/__init__.py` | 匯出 `restore_extensions` |
| `compose-normalizer/tests/test_normalize.py` | 新增 4 測試：服務層 x- 補回、不覆蓋既有值、非 x- 鍵/缺服務忽略、端到端（mock runner 重現上游丟棄行為）；26→30 全過 |
| `compose-normalizer/STATUS.md` | 新增「J-1 修補」段＋測試數更新 |
| `hwyuan-gitops/platform/descheduler/values.yaml` | DefaultEvictor args 補 `labelSelector.matchLabels`；頭註記載 BE 修補與契約其餘差異归属 |
| `hwyuan-gitops/platform/descheduler/manifests.yaml` | 上游 chart 0.37.0 重新渲染（含 labelSelector；checksum/config 重算為 `1b39604d…6b82d97`）；頭註記載渲染方式與 AZ 並行風險 |
| `hwyuan-gitops/platform/runtimeclasses/kata.yaml` | **刪除**（理由見結論 3） |
| `hwyuan-gitops/platform/runtimeclasses/kustomization.yaml` | resources 移除 kata.yaml；头註改記載刪除理由 |
| `hwyuan-gitops/platform/runtimeclasses/README.md`（新） | 記載現況表、刪除理由、名稱錨點不受影響、改回條件 |
| `hwyuan-charts/charts/generic-app/examples/dind.yaml` | 補 `runtimeClassName: kata`＋理由註解 |
| `hwyuan-charts/.github/workflows/helm.yml` | 新增 helm-unittest 安裝（釘 1.3.0）＋unittest 兩步；lint 的 `tag=` 改 `image.tag=`；首行註解更新 |

## 驗證證據

| 項 | 指令 | 結果 |
|---|---|---|
| J-1 單元測試 | `python3 -m pytest tests/ -q`（compose-normalizer） | **30 passed**（含 4 新測試） |
| J-1 端到端（真實 docker compose v2.40.3） | `normalize(compose_text=fixtures/wordpress-mysql.yaml)` | `config_json.services.wordpress.x-hwyuan == {"plan":"starter","subdomain":"blog-demo"}` ✅（修前實測上游輸出無此欄位） |
| descheduler schema 查証 | GitHub API 讀 `kubernetes-sigs/descheduler` v0.37.0 `pkg/framework/plugins/defaultevictor/types.go` | `DefaultEvictorArgs` 含 `LabelSelector *metav1.LabelSelector` ✅ |
| descheduler 渲染一致性 | 舊 values `helm template` vs repo manifests.yaml | 除註解外完全一致（確認渲染管線無漂移）→ 新渲染僅差 labelSelector＋checksum |
| descheduler YAML | `python3 yaml.safe_load_all`＋`kubectl kustomize platform/descheduler` | 5 docs 解析 OK；kustomize build OK |
| runtimeclasses | `kubectl kustomize platform/runtimeclasses`＋yaml 解析 | build OK |
| dind example | `helm template -f examples/dind.yaml`＋`helm lint --strict` | podSpec 含 `runtimeClassName: "kata"`；lint 0 failed |
| CI unittest（本機替身） | `helm unittest charts/{generic-app,tenant,stack}`（helm v4.3.3＋plugin 1.3.0） | 13/48、1/21、3/26 suites/tests **全過** |
| CI lint（本機替身） | `helm lint --strict --set-string image.tag=ci-test` 三 chart | 全過（舊 `tag=ci-test` 對 generic-app 實測失敗，已修） |
| workflow YAML | `yaml.safe_load` | OK |

## 未解決事項

1. **converter 端 compat 斷言未翻轉**：`compose-converter/compat_test.go:134` 以 notWant 斷言「x-hwyuan 不存在」（AQ 未解第 6 點），`testdata/compat/*.json` 亦為修前產生。J-1 修後重新跑 `scripts/run_compat_fixtures.py` 時需同步把該 notWant 翻為 want（converter 不在本包可寫範圍，未動）。
2. **CI helm v3.16.2 × plugin 1.3.0 未實測**：本機無法執行 helm 3 二進位（Go runtime 與容器內核不相容，v3.16.2/v3.19.0 皆 crash），僅以 helm v4.3.3＋plugin 1.3.0 實測全過；plugin.yaml 無 helm 版本限制聲明，v1.x 官方支援 helm 3.x，【不確定】首次 CI 跑是否通過，需看 Action 結果。
3. **AZ 並行 apply descheduler**：本包改了 `platform/descheduler/` repo 檔；AZ 正在 apply 集群侧，若 AZ 已套用舊 policy，需等下一次 Argo sync（或 AZ 重 apply）才會带上 labelSelector。集群實際狀態以 AZ 為準【不確定】。
4. **descheduler 契約其餘差異未動**（AM 未解第 2/5 點）：metricsProviders `KubernetesMetrics`、Deployment 模式（契約）vs CronJob `*/2`（現況，且 values 的 `deschedulingInterval: 5m` 與 CronJob  不一致）、nodeSelector/labelSelector 之外的 `ignorePvcPods/evictLocalStoragePods/nodeFit` 栏位、topologySpread 插件、thresholds 30/70 vs 現況 60/80。属上游決策，本包仅補 labelSelector（任務指定範圍）。
5. **AQ 未解第 5 點（links/ulimits/os/pid/ipc 是否被上游丟棄）未查**：本包只處理 x- 欄位；這五個是 compose 標準欄位，`docker compose config` 應會保留（未實測逐欄位），若實測發現丟棄再另包處理。
6. **runtimeclasses 集群侧**：舊 `kata.yaml` 從未套用（AV 記載），刪除 repo 檔不需集群清理動作；但 Argo 若已建立 `platform-runtimeclasses` Application，刪除後 sync 會 prune——因目前集群無任何 Application（AV：Argo 裝了但無 Application），無實際影響。
7. `hwyuan-gitops` 非 git repository，無法 commit/diff 留存变更記錄（同 AM 未解第 6 點情况）。