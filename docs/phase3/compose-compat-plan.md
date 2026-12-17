# Phase 3 — compose 相容性測試計畫（任務 1.64）

> 依據：hwyuan-cloud-plan tasks.md 任務 1.64「compose 相容性測試」DoD。
> 上游元件：`hwyuan-operators/compose-normalizer/`（任務 1.56，Python）、
> `hwyuan-operators/compose-converter/`（任務 1.57，Go）。
> Fixture 目錄：`hwyuan-operators/compose-normalizer/fixtures/`（本計畫配套，10 檔，皆不含 `build:`）。
> 標記：`[待實測]` 需實際執行後回填；【推定】為建議值，與實際不符時以實際為準。
> 全域限制：測試產出與 fixture 不得寫入任何金鑰、憑据、token 內容；fixture 中所有密碼欄位皆為佔位字串（`placeholder-not-a-real-secret`）。

---

## 1. 目標

驗證「租戶提交 docker-compose → 平台轉換為 generic-app values → 部署」管線對
真實世界常見 compose 檔案的相容性：哪些能完整轉換（已對應）、哪些需要調整、
哪些只出提醒、哪些會被阻擋，並把失敗案例分類回填到 converter 的欄位覆蓋清單。

## 2. Fixture 清單（10 個，awesome-compose 風格，皆不含 build:）

| # | 檔案 | 原型 | 主要覆蓋點 |
|---|---|---|---|
| 1 | `nginx.yaml` | awesome-compose/nginx | ports、唯讀 bind mount、healthcheck、restart |
| 2 | `wordpress-mysql.yaml` | awesome-compose/wordpress-mysql | depends_on condition、具名卷、`${VAR:-default}`、x-hwyuan 擴充 |
| 3 | `redis.yaml` | awesome-compose/redis | command list、具名卷、healthcheck |
| 4 | `nextcloud.yaml` | awesome-compose/nextcloud | mariadb 後端、depends_on list 形式 |
| 5 | `gitea.yaml` | awesome-compose/gitea | GITEA__database__* 環境變數、絕對宿主路徑 mount、多埠 |
| 6 | `postgres.yaml` | 自建 | deploy.resources（limits/reservations）、CMD-SHELL healthcheck |
| 7 | `mongo.yaml` | 自建 | root 凭据環境變數（佔位）、mongosh healthcheck |
| 8 | `minio.yaml` | 自建 | command 字串、雙埠、根凭据環境變數（佔位） |
| 9 | `traefik.yaml` | 自建 | docker.sock mount、labels、command list 多參數 |
| 10 | `grafana-prometheus.yaml` | 自建 | 相對路徑 bind mount、depends_on、雙服務具名卷 |

驗收前置（已通過，2026-12-16）：10/10 fixture 可被 `yaml.safe_load` 解析為含
`services` 的映射，且 `docker compose -f <fixture> config --format json` 全數 exit 0。

## 3. 測試方法：normalizer → converter → 分報告

### 3.1 管線步骤

1. **正規化**（compose-normalizer）：對每個 fixture 執行
   `normalize(compose_text=..., env_text="", runner=SubprocessComposeRunner())`，
   取得 `config_json`（`docker compose config --format json` 結果）與 `missing_vars`。
   - 斷言：不拋 `NormalizeError`（fixture 無遠端 include/extends、無 build 依賴、大小遠低於上限）。
   - 記錄：`missing_vars` 是否為空；fixture 2 含 `${WEB_PORT:-8080}`，有預設值不算缺少。
2. **轉換**（compose-converter）：把 `config_json` 喂入 `converter.Convert()`，
   取得 `Values`（generic-app values）與 `Report`（四類：已對應／已調整／提醒／阻擋）。
3. **分報告比對**：把 Report 與本計畫 §4 的「預期分類表」逐欄比對，差異即為缺陷候選。

### 3.2 執行方式

- Python 端（normalizer）：於 `compose-normalizer/` 下寫一次性腳本或 pytest，
  遍歷 `fixtures/*.yaml`，輸出每个 fixture 的 normalize 結果（JSON）到暫存檔。
- Go 端（converter）：於 `compose-converter/` 加 table-driven test，讀取上一步 JSON
  或直接呼叫 `docker compose config` 取得等價輸入；沿用 `fixture_test.go` 模式。
- 兩端各自產出「每 fixture × 每欄位 → 分類」矩陣，彙整成相容性報表
  `[待實測]`（本計畫交付時僅定義方法，實測結果回填至本檔 §6）。

### 3.3 通過判準

| 判準 | 門檻 |
|---|---|
| F1 解析率 | 10/10 fixture 通過 `yaml.safe_load` ＋ `docker compose config`（已達成 ✅） |
| F2 正規化率 | 10/10 不拋 NormalizeError（2026-12-16 smoke 已達成 ✅，見 §6） |
| F3 轉換率 | ≥9/10 非 Blocked（唯 traefik 的 docker.sock 可能命中未覆蓋路徑，見 §4） `[待實測]` |
| F4 分類正確率 | Report 分類與 §4 預期表一致率 100%；不一致者開缺陷單 `[待實測]` |
| F5 缺變數清單 | fixture 2 的 `${WEB_PORT:-8080}` 有預設值、不出現於 missing `[待實測]` |

## 4. 各 fixture 預期分類（比對基準）

依 converter 規則摘要（介面定義 17）：

| Fixture | 預期出現的分類 |
|---|---|
| nginx | 已對應（image/healthcheck/restart）；已調整（ports、bind mount 相對路徑） |
| wordpress-mysql | 已調整（ports 含變數、具名卷）；已對應（x-hwyuan plan/subdomain）；提醒（labels 無） |
| redis | 已對應；已調整（ports、具名卷） |
| nextcloud | 已對應；已調整（ports、具名卷、depends_on→部署順序 1.58 範疇→提醒【推定】） |
| gitea | 已調整（絕對宿主路徑 mount、多埠）；提醒（environment 大量變數） |
| postgres | 已調整（deploy.resources.limits/reservations、ports） |
| mongo | 已調整（ports）；已對應（healthcheck） |
| minio | 已調整（ports ×2、command）；已對應 |
| traefik | **docker.sock mount**：converter 未涵蓋（1.59 註記「docker.sock→dind 未做」）→ 預期落入提醒或已調整，若誤判為已對應即缺陷 `[待實測]` |
| grafana-prometheus | 已調整（相對路徑 mount、ports）；已對應 |

已知未覆蓋欄位（converter STATUS 列出，本輪只驗證「報告有誠實標記」，不要求轉換成功）：
`links`、`os: windows`、`ulimits`、`network_mode: service`、`jobs/pre_start/post_start`。

## 5. 失敗案例分類與回填流程

每個失敗（F2–F5 任一不通過）依下表分類，回填至
hwyuan-operators/compose-converter/STATUS.md（**尚未建立**——converter 目录現無 STATUS.md；本輪先回填本檔 §6，STATUS.md 建立後同步）與本檔 §6：

| 類別 | 定義 | 回填去向 |
|---|---|---|
| A. 解析失敗 | fixture 本身有語法錯或 compose 版本不相容 | 修 fixture 或記錄 compose spec 版本需求 |
| B. 正規化失敗 | NormalizeError（大小、遠端引用、timeout、非映射） | normalizer STATUS；多為 fixture 選錯，檢視是否該收錄 |
| C. 轉換阻擋 | Report 出現 Blocked（build、external 資源等） | 對照介面定義 17 確認是否為預期阻擋 |
| D. 分類錯誤 | 欄位被標「已對應」但實際未轉換（漏轉換） | converter 缺陷單，補測試案例 |
| E. 報告缺漏 | 欄位完全沒出現在 Report | converter 覆蓋清單補項（如 links、ulimits） |
| F. 變數處理 | missing_vars 誤報／漏報 | normalizer `scan_variables` 缺陷單 |

## 6. 實測結果回填區

### 6.1 已執行：normalizer smoke test（2026-12-16，本機 docker 29.1.3＋compose v2.40.3）

指令：於 `compose-normalizer/` 執行一次性腳本，對 `fixtures/*.yaml` 逐一呼叫
`normalize(compose_text=..., runner=SubprocessComposeRunner())`。

結果：**10/10 通過**（無 NormalizeError；`missing_vars` 全空，含 fixture 2 的
`${WEB_PORT:-8080}` 因有預設值未列入缺變數）。各 fixture 解析出的服務數：

| Fixture | 結果 | services |
|---|---|---|
| gitea | ✅ | db, server |
| grafana-prometheus | ✅ | grafana, prometheus |
| minio | ✅ | minio |
| mongo | ✅ | mongo |
| nextcloud | ✅ | db, nextcloud |
| nginx | ✅ | web |
| postgres | ✅ | db |
| redis | ✅ | cache |
| traefik | ✅ | reverse-proxy |
| wordpress-mysql | ✅ | db, wordpress |

注意：`NormalizeResult.config_json` 回傳的已是 dict（非字串），下游餵 converter 時
勿再 `json.loads`（本輪 smoke 曾因此誤報，已於腳本修正；converter 端串接時留意）。

### 6.2 已回填：converter 分類比對（F3–F5，WORKPKG-J，2026-12-16）

> 回填來源：`docs/WORKPKG-J.md` §1.64（管線：`fixtures/*.yaml` → normalizer → `compose-converter/testdata/compat/*.json` → converter `Convert()` → Report 四類比對；Go 端 `go test` 33 頂層測試全過、`go vet` 無警告）。 WORKPKG-MY 文件對照補回填。

| 判準 | 門檻 | 實測 | 結果 |
|---|---|---|---|
| F1 解析率 | 10/10 | 10/10 | ✅ |
| F2 正規化率 | 10/10 不拋 NormalizeError | 10/10（腳本重跑確認） | ✅ |
| F3 轉換率 | ≥9/10 非 Blocked | **10/10 非 Blocked**（traefik docker.sock 由 converter 標「已調整」，未落入阻擋） | ✅ |
| F4 分類正確率 | 與 §4 預期表一致 | 9/10 一致；1 項偏差＝缺陷 J-1 | ◐ |
| F5 缺變數清單 | fixture 2 `${WEB_PORT:-8080}` 不列入 missing | 10/10 missing_vars 全空；converter MissingVariables 亦空 | ✅ |

**缺陷 J-1（未解，已立缺陷單）**：`x-hwyuan` 擴充欄位經 `docker compose config --format json` 後遭上游丟棄，converter 收不到 → wordpress-mysql 的 x-hwyuan plan/subdomain「已對應」條目不存在。非 converter 缺陷，屬 normalizer 上游（compose 工具）限制。

**DoD 差距註記（WORKPKG-MY）**：DoD 之「自動部署並檢查健康」（實際部署至 Lab 叢集＋健康驗證）仍未執行（屬 1.58–1.63 集群端範疇，見 §7 範圍外第 2 項）；任務 1.64 維持「部分」。

### 6.3 更新（2026-12-16 晚，WORKPKG-OC 對照回填：WORKPKG-IQ chart 侧收尾）

- IQ 完成 stack chart 0.2.0→0.3.0（新增 `imagePullSecrets`、`tier` 標籤、`dind.digest`；修 `stack.octalToInt`）：`helm lint --strict` 0 failed、`helm unittest` 4 suites／36 tests 全 PASS（282.25ms）、`go test ./compose-converter/` **40 PASS**（含 `compat_test.go` 10 fixtures）。
- **Test C（Pod 級實部署）已設計未完成**：control plane `16.147.49.51:6443` 間歇性 i/o timeout（IQ 執行期間即受阻）；19:26 Lab 中斷後無法補驗。
- **1.64 自動部署路徑缺口（IQ 發現）**：compose-converter 無 CLI（無 `cmd/`）；portal `POST /v1/stacks:convert` 輸出 schema ≠ stack chart values schema→「convert→deploy」自動化尚無實作。
- **1.64 判定（OC）**：维持「部分」——DoD「自動部署並檢查健康」未執行、缺陷 J-1（`x-hwyuan` 擴充欄位遭 `docker compose config --format json` 丟棄）未解。

## 7. 範圍外

- 含 `build:` 的 compose（converter 設計上直接阻擋，不属相容性測試標的）。
- 實際部署到 Lab 叢集的端到端驗證（属 1.58–1.63 stack chart／API／前端範疇）。
- 遠端 include/extends（normalizer 1.56 已拒，另有測試）。
- Windows 堆疊（`os: windows`，Phase 2 範疇）。
