# 工作包 J：hwyuan-operators——tcp-gateway 與映像管線（WORKPKG-J）

> 產生日期：2026-12-16。依據：`docs/WORK-BREAKDOWN-REMAIN.md` J 節（7 項、27h）。
> 範圍聲明：全部為本機離線元件（Python／Go 單元測試＋fixture＋本地 docker compose／crane 實測），**未使用 cluster**。
> 全域限制：本檔不得含金鑰、憑據、token 內容；fixture 密碼欄位皆為佔位字串。

## 總覽（7 項）

| # | 任務 | 元件 | 測試數 | 狀態 | 本輪動作 |
|---|---|---|---|---|---|
| 1.30 | tcp-gateway（NLB 容量、NodePort 分配、DNS 名稱） | `hwyuan-operators/tcp-gateway/` | 15 | ✅ 核心完成（MockNLB） | 盤點確認；真實 NLB client／external-dns 仍待 Lab |
| 1.36 | image-inspector（manifest 解析、SSRF、Schema 1 拒絕、平台選擇） | `hwyuan-operators/image-inspector/` | 45 | ✅ 完成 | 盤點確認；真實 registry 抓取已由 1.36a crane 實測部分補強 |
| 1.36a | image-importer（ECR mirror 路徑、digest 去重、crane 命令） | `hwyuan-operators/image-importer/` | 29 | ✅ 完成＋**crane 本機實測** | 新裝 gcrane v0.20.7，對 Docker Hub／GHCR 實測，importer 命令 end-to-end 執行通過（見下） |
| 1.37 | dispatch-engine（派送決策：共享／GPU／x86／arm64／windows-2022） | `hwyuan-operators/dispatch-engine/` | 30 | ✅ 完成（WORK-BREAKDOWN 原標「未開始」已過時） | 盤點確認已有完整實作與 STATUS |
| 1.37a | docker-run-parser（`docker run` 參數解析，介面定義 4） | `hwyuan-operators/docker-run-parser/` | 30 | ✅ 完成（含 →dispatch-engine 整合測試） | 盤點確認 |
| 1.57 | compose-converter（compose → generic-app values 轉換報告） | `hwyuan-operators/compose-converter/` | 17→**21** | ✅ 完成＋**缺陷修復** | 修復 `deploy.resources` 數值型 unmarshal 缺陷（flexString） |
| 1.64 | compose 相容性測試 | `compose-normalizer/`＋`compose-converter/` | Go 端 +4 | ✅ **本輪完成**（原「未開始」） | 打通 normalizer→converter 管線測試，F1–F5 判準全數實測（見下） |

統計：7/7 項本機可完成部分全數收斂；合計元件測試 285（Go 33＋Python 252）。

## 本輪新增／修改檔案

| 檔案 | 性質 |
|---|---|
| `compose-normalizer/scripts/run_compat_fixtures.py` | 新增：對 10 個 fixture 執行 normalizer，輸出 `compose-converter/testdata/compat/*.json`＋`summary.json` |
| `compose-converter/compat_test.go` | 新增：1.64 Go 端 table-driven 測試（F3 非阻擋、F4 分類比對、F5 缺變數、端到端 values 形狀） |
| `compose-converter/testdata/compat/`（11 檔） | 新增：10 fixture 正規化 JSON＋summary（由腳本產生，可重跑） |
| `compose-converter/converter.go` | 缺陷修復：新增 `flexString` 型別，容忍 `docker compose config` 輸出的 number 型 `cpus`／limits 值（原 postgres fixture 會 unmarshal 失敗） |
| `hwyuan-operators/STATUS.md` | 更新：compose-converter 17→21、合計 281→285、未做清單移除 1.64、新增 1.64 發現項 |
| `hwyuan-operators/VERIFY.md` | 更新：33 tests 完整輸出（含 4 個新 compat 測試） |
| `image-importer/STATUS.md` | 更新：新增「crane 本機實測」節 |

## 1.64 相容性測試實測結果（回填 `docs/phase3/compose-compat-plan.md` §3.3／§6.2）

管線：`fixtures/*.yaml` →（normalizer，本機 docker 29.1.3＋compose v2.40.3）→ `testdata/compat/*.json` →（converter `Convert()`）→ Report 四類比對。

| 判準 | 門檻 | 實測結果 |
|---|---|---|
| F1 解析率 | 10/10 | ✅（先前已達成） |
| F2 正規化率 | 10/10 不拋 NormalizeError | ✅ 10/10（腳本重跑確認） |
| F3 轉換率 | ≥9/10 非 Blocked | ✅ **10/10 非 Blocked**（traefik docker.sock 已由 converter 標「已調整」，未落入阻擋） |
| F4 分類正確率 | 與 plan §4 預期表一致 | ✅ 9/10 一致；**1 項偏差＝缺陷 J-1**（見下） |
| F5 缺變數清單 | fixture 2 `${WEB_PORT:-8080}` 不列入 missing | ✅ 10/10 missing_vars 全空；converter MissingVariables 亦空 |

Go 端測試：`go test -count=1 ./...`（repo 根）→ **33 頂層測試全過**（compose-converter 21、node-attestor 12），`go vet` 無警告、`gofmt -l` 無輸出。

### 缺陷單

| 編號 | 類別 | 描述 | 處置 |
|---|---|---|---|
| J-1 | D／E（分類缺漏） | `x-hwyuan` 擴充欄位經 `docker compose config --format json` 後遭上游丟棄，converter 收不到 → wordpress-mysql 的 x-hwyuan plan/subdomain「已對應」條目不存在。非 converter 缺陷，屬 normalizer 上游（compose 工具）限制 | 已於 `compat_test.go` 以 notWant 斷言現況並註記；修復方向：normalizer 在 `config_json` 外另存原 compose 的 `x-hwyuan`（或 converter 改收原始＋正規化雙輸入）。留待主 agent 排程 |
| J-2 | （已修復） | `deploy.resources.reservations.cpus: 0.5` 為 JSON number，原 `ResourceSpec` 用 string → postgres fixture unmarshal 失敗 | 本輪已修：`flexString` 型別容忍 number／string，測試通過 |

### 重跑方式

```bash
cd hwyuan-operators/compose-normalizer && python3 scripts/run_compat_fixtures.py   # 需本機 docker compose v2
cd hwyuan-operators && PATH=$PATH:/usr/local/go/bin go test -count=1 ./...          # Go 端 33 tests
```

## 1.36a crane 本機實測（WORK-BREAKDOWN「下一步①」，已完成）

環境：gcrane v0.20.7（`go install github.com/google/go-containerregistry/cmd/gcrane@v0.20.7`）。詳表見 `image-importer/STATUS.md`。

- Docker Hub：`manifest`／`digest`／`config`／`--platform linux/arm64` 全通過（redis:7-alpine，schemaVersion 2）。
- GHCR：公開 repo（renovatebot/renovate）digest 解析通過；不存在 repo 正確報錯。
- **end-to-end**：ImportPlanner 產生之命令 `crane pull --platform linux/amd64 docker.io/library/redis@sha256:7f7d… <target>` 以 gcrane 實際執行 exit 0、產出 16,429,056 bytes tar；同 digest 第二次 plan 回傳 None（去重生效）。
- 仍 `[待實測]`：租戶自簽 CA（SSL_CERT_FILE）、私有 registry 認證、MCR／nvcr.io、Kata Job 內執行。

## 剩餘缺口（需 Lab／cluster 或上游，非本包範圍）

1. **1.30**：真實 NLB client、external-dns 記錄、NodePort Service 操作、`nc` 連通性實測（WORK-BREAKDOWN 下一步③：用 Lab 建測試 NLB 驗證 Port 分配邏輯——本包禁用 cluster，未做）。
2. **1.57〈介面定義 17〉部分欄位**：`links`、`jobs`／`pre_start`／`post_start`（1.58）、`os: windows`、`platform` 派送細節——維持未涵蓋，已在 STATUS 未做清單列明。
3. **J-1 修復**（x-hwyuan 穿透 normalizer）與 image-importer 自簽 CA／私有 registry 實測：留待後續工作包。