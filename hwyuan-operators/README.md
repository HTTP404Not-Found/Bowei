# hwyuan-operators

hwyuan 平台「可獨立實作與測試」的決策／轉換／策略元件集合：14 個元件，
以 Go 1.24（`go.mod` module `github.com/hwyuan/hwyuan-operators`）與 Python 3.12+ 實作，
全部以單元測試離線驗證（mock，不連真實 AWS／K8s）。

## 元件清單

| 元件 | 語言 | 任務 | 功能 |
|---|---|---|---|
| `node-attestor/` | Go | 0.28、1.27a | 控制／專屬節點認證（含 `manifests/node-attestor.yaml` 範例） |
| `compose-converter/` | Go | 1.57 | compose → generic-app values 轉換報告（含 `testdata/` fixture） |
| `compose-normalizer/` | Python | 1.56 | compose 正規化：大小上限、安全解壓、變數插值、缺變數清單 |
| `image-inspector/` | Python | 1.36 | registry manifest 解析、SSRF 守衛、Schema 1 拒絕、平台選擇 |
| `image-importer/` | Python | 1.36a | ECR mirror 路徑規劃、digest 去重、crane 命令產生（只產生不執行） |
| `dispatch-engine/` | Python | 1.37 | 映像取得與派送決策：共享／dedicated-gpu／dedicated-x86／arm64／windows-2022 |
| `docker-run-parser/` | Python | 1.37a | `docker run` 參數解析（輸出直接喂 dispatch-engine） |
| `node-broker/` | Python | 1.26–1.28 | 專屬節點建立、token 交付、健康替換、回收、EIP（MockIAM/EC2/SSM） |
| `tcp-gateway/` | Python | 1.30 | TCP 路由：NLB listener 容量公式、NodePort 分配、DNS 名稱（MockNLB） |
| `billing-worker/` | Python | 1.45 | 計費：費率預估、OpenCost 對帳多退少補、餘額狀態機（Decimal） |
| `abuse-worker/` | Python | 1.48、1.49 | GuardDuty finding 處置、信任狀態機、檢舉分流（hook 注入模式） |
| `app-reconciler/` | Python | 1.38 | desired vs Argo CD actual 差異比對與矯正（missing／orphan／drift） |
| `plan-controller/` | Python | 2.22 | 讀 `plans.yaml` 產生／套用租戶 namespace 的 ResourceQuota＋LimitRange（render／patch／apply，預設 dry-run） |
| `tenant-backup-api/` | Python | 2.1a | 租戶自助備份 API：Velero Backup／Restore CR、配額、稽核（FastAPI，離線可測） |

合計 587 個單元測試（Python 12 個元件 540、Go 2 個元件 47 個頂層測試；2026-12-16 實測），14 個元件全數通過。

## 目錄結構

```
hwyuan-operators/
├── go.mod                    # Go module 根（node-attestor、compose-converter）
├── <component>/              # 每個元件目錄：pyproject.toml 或 *.go + *_test.go
│   ├── STATUS.md             # 該元件 DoD 對照
│   ├── VERIFY.md             # 該元件實測輸出
│   └── tests/ 或 *_test.go
├── manifests/                # node-attestor.yaml 等部署範例（未 apply）
├── tests/                    # 整合／叢集層腳本：isolation-test.sh、
│                             # exposure-scan.sh、chaos-control-node.sh、
│                             # phase3-chaos-az.sh、phase3-dr-cluster-rebuild.sh、
│                             # phase3-dr-etcd-restore.sh、phase3-stress-test.js
├── .github/workflows/        # tests.yml（Python pytest 矩陣＋Go job）、isolation-test.yml、exposure-scan.yml（排程）
├── STATUS.md                 # 全 repo 元件總表
└── VERIFY.md
```

## 跨元件整合點

- `docker-run-parser` → `dispatch-engine`：parser 的 `host_level`／`dedicated_reasons`／`gpu_required` 直接作為 dispatch 輸入（已做整合測試）。
- `compose-normalizer` → `compose-converter`：normalizer 產生「已正規化」compose JSON，為 converter 的輸入契約。
- `plan-controller` ← `hwyuan-portal/backend/data/plans.yaml`：唯讀方案定義；`render`／`patch`／`apply` 三模式，預設 dry-run，`--execute` 才呼叫 kubectl。
- `tenant-backup-api` → Velero：封裝 `velero` namespace 的 Backup／Restore CR（前置實測見 `docs/WORKPKG-BS.md`；`manifests/tenant-backup-rbac.yaml` 未 apply）。

## 測試方式

1. **Go**：repo 根執行 `go vet ./...` 與 `go test ./... -v`（涵蓋 `node-attestor/`、`compose-converter/`）。
2. **Python**：各元件目錄內直接 `pytest -v`（`pyproject.toml` 已設 `pythonpath=["."]`，免安裝；裸 `pytest` 同時涵蓋 `tests/` 與元件根 `test_*.py` 兩種佈局）。外部依賴：`pyyaml`（compose-normalizer、image-importer、image-inspector、plan-controller）、`fastapi`＋`httpx`（tenant-backup-api），其餘僅需 pytest。
3. **整合腳本**：`tests/` 內 shell／JS 腳本用於隔離、暴露掃描、chaos 與 DR 驗證（需在 lab cluster 環境執行）。
4. **CI**：`.github/workflows/tests.yml` — Python 矩陣涵蓋全部 12 個 Python 元件（含 plan-controller、tenant-backup-api），各跑 `pytest -v`；Go job 跑 `go vet ./...`＋`go test ./... -v`。

## 備註

- 所有元件以 mock 離線驗證；本 repo 不含任何金鑰或真實 AWS 憑證。
- 各子目錄 `STATUS.md`／`VERIFY.md` 為該元件的詳細交付證據。
