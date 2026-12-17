# 工作包 AQ：hwyuan-operators Wave 2 收尾（WORKPKG-AQ）

> 產生日期：2026-12-16。依據：`plan/docs/tasks.md` 任務 1.30／1.36／1.36a／1.37／1.57 與 `plan/docs/architecture.md`（圖 2、介面定義 3／4／17）。
> 範圍聲明：全部為本機離線元件（Python／Go 單元測試），**未使用 cluster、未真呼 AWS、未連 registry**。
> 全域限制：本檔不得含金鑰、憑據、token 內容；所有測試皆以 mock／注入 fake 完成。

## 總覽（5 項）

| # | 任務 | 元件 | 測試數（前→後） | 狀態 | 本輪動作 |
|---|---|---|---|---|---|
| 1.30 | tcp-gateway 真實 NLB client | `hwyuan-operators/tcp-gateway/` | 15→**28** | ✅ 完成（mock 測試） | 新增 `NLBCommandError`／`BotoNLBClient`（boto3 elbv2，延遲 import）／`SubprocessNLBClient`（aws cli）＋`__init__` 匯出；13 個新測試以 FakeELBv2／fake runner 驗證 |
| 1.36 | image-inspector Kata Job manifest 產生器 | `hwyuan-operators/image-inspector/` | 45→**57** | ✅ 完成（輸出 YAML 字串） | 新增 `kata_job.py`：`build_kata_inspection_job()`（batch/v1 Job、runtimeClassName kata、restartPolicy Never、digest 釘選、automountServiceAccountToken false）、`build_egress_network_policy()`（僅 443／80＋kube-system DNS 53）、`build_inspection_bundle()`；12 個新測試 |
| 1.37 | dispatch-engine 派送矩陣 | `hwyuan-operators/dispatch-engine/` | 30→**52** | ✅ 完成（文件＋資料驅動測試） | 新增 `matrix.py`（`MATRIX_ROWS` 決策列、`PLAN_QUOTAS`、`plan_quota()`、`check_resources()`、`image_over_plan_limit()`）＋`DISPATCH-MATRIX.md`；10 個 test 函式經 parametrize 展開為 22 個測試案例，逐列比對 `decide_dict()` |
| 1.36a | image-importer crane 真實執行介面 | `hwyuan-operators/image-importer/` | 29→**39** | ✅ 完成（subprocess 介面＋注入 fake） | 新增 `executor.py`：`ExecutionResult`／`parse_command()`（`SSL_CERT_FILE=<path>` 前綴→環境變數、其餘 shlex.split 還原 argv）／`CraneExecutor`（runner 可注入）；`__init__` 匯出；10 個新測試不真跑程序 |
| 1.57 | compose-converter 介面定義表補填 | `hwyuan-operators/compose-converter/` | Go 21→**27** | ✅ 完成 | `converter.go` 新增 `links`（→`linkedServices`，含 alias 解析）／`ulimits`（→`runOptions.ulimits`）／`os: windows`（→`os`＋`runtimeClassName: windows-2022`；privileged 阻擋、docker.sock 不產生 dind）／`pid: host`／`ipc: host`（→`hostPID`／`hostIPC`，已調整「改派專屬節點」）；6 個新 Go 測試 |

統計：5/5 項收斂。新測試合計 **63 個案例**（Python 57＋Go 6），≥10 門檻通過。
全元件重跑結果：tcp-gateway **28 passed**、image-inspector **57 passed**、image-importer **39 passed**、dispatch-engine **52 passed**、compose-converter `go test` **ok**（27 PASS，`go vet` 無問題）。

## 本輪新增／修改檔案

| 檔案 | 性質 |
|---|---|
| `tcp-gateway/tcp_gateway/nlb_real.py` | 新增：真實 NLB client（Boto／Subprocess 兩種實作，實作 `nlb.NLBClient` Protocol） |
| `tcp-gateway/tcp_gateway/nlb.py` | 修改：抽出 `NLBClient` Protocol、`ListenerSpec.target_group_arn`、`TargetGroupSpec.arn`（預設空字串，向後相容）；`plan_sync()` 改吃 Protocol |
| `tcp-gateway/tcp_gateway/__init__.py` | 修改：Public API 14→20 項（新增 `NLBClient` 與 `nlb_real` 五個符號） |
| `tcp-gateway/tests/test_nlb_real.py` | 新增：13 個測試（FakeELBv2、fake CLI runner、TG 名稱快取、重複埠 ValueError、缺 TG arn ValueError 等） |
| `image-inspector/kata_job.py` | 新增：Kata Job／NetworkPolicy／bundle YAML 字串產生器（映像 `docker.io/hwyuan/image-inspector:1` 為佔位，部署時換成實際 ECR 位址） |
| `image-inspector/test_kata_job.py` | 新增：12 個測試（YAML 可解析、欄位斷言、封鎖 CIDR 與 `inspector._PRIVATE_V4_NETWORKS` 一致等） |
| `dispatch-engine/matrix.py` | 新增：派送矩陣（資料驅動決策列＋方案 CPU／記憶體配額檢查；配額數值為【推定】範例，實際以 portal-api／方案定義為準） |
| `dispatch-engine/DISPATCH-MATRIX.md` | 新增：節點池表（shared／dedicated-x86／dedicated-gpu／dedicated-arm64／dedicated-windows-2022／reject）＋決策列規則文件 |
| `dispatch-engine/test_matrix.py` | 新增：10 個 test 函式（parametrize 逐列比對 `decide_dict()`、池覆蓋、配額斷言） |
| `image-importer/image_importer/executor.py` | 新增：`CraneExecutor`（subprocess、runner 可注入）＋`parse_command()`＋`ExecutionResult` |
| `image-importer/image_importer/__init__.py` | 修改：匯出 `CraneExecutor`／`ExecutionResult`／`parse_command` |
| `image-importer/tests/test_executor.py` | 新增：10 個測試（FakeRunner 注入、SSL_CERT_FILE 前綴解析、shlex 還原、失敗路徑） |
| `compose-converter/converter.go` | 修改：`ServiceConfig` 新增 `Links`／`Ulimits`／`Os`／`Pid`／`Ipc` 欄位；五段轉換邏輯（見總覽 1.57） |
| `compose-converter/converter_aq_test.go` | 新增：6 個 Go 測試（links／ulimits／windows／windows+privileged 阻擋／pid+ipc／向後相容） |

## 設計邊界聲明

- **元件只做純本地邏輯**：命令字串／YAML／矩陣產生；NLB 實際呼叫、K8s Job 實際提交、registry 實際抓取屬「執行層」，本輪僅交付介面＋mock 測試。
- **不寫金鑰、不做對外動作**：`BotoNLBClient` 延遲 import boto3、憑證由環境/provider chain 提供；測試一律注入 fake。
- **既有測試零破壞**：五個元件原有測試（15／45／29／30／Go 21）全數通過；`nlb.py` 的 `target_group_arn`／`arn` 預設空字串維持向後相容。
- **簡體字檢查**：本輪新增程式與文件已逐檔確認用繁體中文（臺灣用字）。

## 未解決事項（留待後續工作包／Lab）

1. `BotoNLBClient`／`SubprocessNLBClient` 未對真實 AWS NLB 實測（本輪禁止對外呼叫）；TG 名稱快取為 instance 內記憶體，生產上應由 gateway 路由狀態持久化。
2. Kata Job 未在真實 cluster 執行；inspector 映像位址為佔位字串。
3. `PLAN_QUOTAS` 的 CPU／記憶體／映像大小配額數值為【推定】範例值（architecture.md 無以 CPU／記憶體為軸的派送規則），實際數字以 portal-api／方案定義為準。
4. crane 未對五種 registry（含自簽 CA、私有 registry 認證、MCR／nvcr.io）實測；`CraneExecutor` 僅以注入 runner 驗證。
5. `compose-normalizer` 程式碼未見 `links`／`ulimits`／`os`／`pid`／`ipc` 欄位（grep 無命中）；若正規化會丟棄未知欄位，converter 端 1.57 邏輯在實際管線可能收不到這些欄位（單元測試直接餵 JSON 不受影響），需於 normalizer 工作包確認。
6. J-1 缺陷（`x-hwyuan` 遭 `docker compose config --format json` 上游丟棄）未修，維持 `compat_test.go` 以 notWant 斷言現況，留待主 agent。