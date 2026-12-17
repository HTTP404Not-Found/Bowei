# WORKPKG-NY：hwyuan-operators 未完 8 項對照＋補缺口（2026-12-16 21:0x）

## 1. 範圍與做法

- 對象：STATUS-MATRIX（第十一版／WORKPKG-NV）8 列——0.28、1.26、1.27、1.27a、1.36a、1.37、1.57、2.1a；全部屬 `hwyuan-operators/**`。
- 方法：逐項比對 plan/docs/tasks.md DoD 原文 × 矩陣現況列 × 各元件 STATUS.md；本機可補的缺口直接修（只動 hwyuan-operators/**＋本文件）；pytest／go test 全量重跑。
- 環境限制：Lab 叢集 19:26 中斷——所有需 apply／真 AWS／真集群之項不執行、不假測；本包另以本機 docker＋crane（v0.22.1 linux/arm64）補做 1.36a 的自簽 CA／自架 registry 實測（不需 Lab）。
- 邊界：未改 STATUS-MATRIX.md；未寫入任何金鑰、token、憑據。

## 2. 逐項判定

| 任務 | 判定 | 依據 |
|---|---|---|
| 0.28 node-attestor | **維持部分**（無本機可補缺口） | Attest 決策＋20 Go tests 全過（go test ok）。殘留屬部署層：static pod 實際部署（manifests/node-attestor.yaml 為範例、image 佔為設計如此）、IAM 綁定、VAP 聯動（1.17a 已在 JP 驗證）——皆需 Lab，中斷中 |
| 1.26 node-broker 建立節點 | **維持部分**（無本機可補缺口） | 72 tests 全過（含 AE 真實 client 介面層、JD 回收/EIP 強化）。殘留：真實 boto3 端到端需 Lab＋正式環境 IAM（Lab 禁 CreateRole，0.19） |
| 1.27 node-broker token 交付與健康 | **維持部分**（無本機可補缺口） | TTL 900s／SSM 交付／Node 出現即撤銷／健康替換邏輯＋fake 注入測試全過。殘留：真實 SSM Run Command＋`rke2 token create` 端到端需 Lab（先前 blocker 為 DiskPressure，今 Lab 中斷） |
| 1.27a node-attestor 專屬節點 | **維持部分**（無本機可補缺口） | dedicated 決策＋登錄表介面（registry.py）＋測試全過；attestor 比對鏈路 8 個 Go 測試（含 fail-closed）過。殘留：部署層（真實登錄表來源 S3、static pod）需 Lab |
| 1.36a image-importer | **維持部分，缺口已縮小（本輪有實質補強）** | 本機實測補上 DoD 兩項：①**自簽 CA＋自架 registry 全鏈路 PASS**（TLS registry：無 CA→x509 拒絕；`SSL_CERT_FILE` 前綴→push／pull 成功；CraneExecutor 真實 runner 帶 CA rc=0 產 4MB tarball、不帶 rc=1 x509；可重現腳本 `scripts/selfsigned_registry_smoke.py`）②**nvcr.io manifest 解析成功**（`crane digest nvcr.io/nvidia/pytorch:24.12-py3`→sha256:4ff5b7…）。殘留：私有 Docker Hub／私有 GHCR（無憑據，與 1.36b 联动）、Kata Job 内執行（Lab 中斷）；MCR 已由 KH 覆蓋。109 tests 全過 |
| 1.37 派送決策引擎 | **維持部分**（無本機可補缺口） | DoD 決策列（Windows 2022／其他 Windows／amd64／386／arm64-only／arm/v7／ppc64le／GPU／hostNetwork／privileged／超大映像）單元測試全覆盖，60 tests 全過。殘留：Argo 路徑 G1（repo 非 git、ArgoCD 無 repositories/Applications）需集群，Lab 中斷 |
| 1.57 compose-converter | **維持部分；建議矩陣維護者考慮升等**（本輪補聯動缺口） | DoD 各子項均有本機證據：欄位轉換＋四類報告＋埠推測＋x-hwyuan（AQ 補齊 links/ulimits/os）；「每個映像走 1.36 的解析與匯入」本輪以**雙側契約測試鎖住**：Go `converter_ny_test.go`（image 直通、無空白、私有 registry 引用直通）＋Python `test_linkage_157.py`（demo-stack 引用→ImportPlanner：mirror-public／去重／tenants＋SSL_CERT_FILE／拒絕空白），42 Go＋109 Python tests 全過。是否升等由矩陣維護者決定（本包不改矩陣） |
| 2.1a 租戶自助備份 | **維持部分；測試缺口已修** | 修 `pyproject.toml` dev 依賴補 `kubernetes`：此前 test_real_kube／test_delete_dbr 因 importorskip 在乾淨環境默默 skip（本機原僅 55 passed＋2 skipped）；修復後 **65 passed、0 skipped**，與 WORKPKG-JQ 記的 65/65 對齊。殘留（承 NV）：備份下載真 E2E 待 S3／MinIO 凭据、計費依賴 1.44、RBAC manifest 未 apply（Lab 中斷） |

## 3. 改動檔案（全部於 hwyuan-operators/**，另加本文件）

| 檔案 | 改動 |
|---|---|
| `tenant-backup-api/pyproject.toml` | dev 依賴新增 `kubernetes>=28.0`（消除離線 fake 測試的默默 skip） |
| `compose-converter/converter_ny_test.go` | 新增：image 直通契約 2 測試（demo-stack 逐字直通＋私有 registry 引用直通） |
| `image-importer/tests/test_linkage_157.py` | 新增：1.57→1.36a 聯動 4 測試（規劃／去重／私有＋CA／拒絕空白） |
| `image-importer/scripts/selfsigned_registry_smoke.py` | 新增：自簽 CA＋自架 registry 全鏈路 smoke（docker＋crane；缺工具/無網 exit 2 skip） |
| `image-importer/STATUS.md` | 末尾新增 WORKPKG-NY 節（實測證據＋殘留缺口） |
| `tenant-backup-api/STATUS.md` | 末尾新增 WORKPKG-NY 節（skip 修復＋65/65） |
| `STATUS.md`（元件總表） | 測試數實測回填：合計 587→**700**（Python 638＋Go 62）；compose-converter 27→42、image-importer 105→109、dispatch-engine 52→60、node-broker 38→72、tcp-gateway 28→33、billing-worker 51→61、app-reconciler 14→33、tenant-backup-api 47→65（原表落後於 JD/JU/KU/JQ 等後續包，本輪一併校正為實測值） |
| `docs/WORKPKG-NY.md` | 本文件 |

## 4. 驗證

- Python 12 元件：image-inspector 57、image-importer **109**、compose-normalizer 30、tcp-gateway 33、billing-worker 61、node-broker 72、dispatch-engine 60、docker-run-parser 30、abuse-worker 50、app-reconciler 33、plan-controller 38、tenant-backup-api **65（0 skipped）**＝**638 passed、0 失敗**。
- Go：`go test -count=1 ./...` → compose-converter **42**、node-attestor 20，全 ok（頂層測試 62）；`go vet` 通過。
- 1.36a 實測：`scripts/selfsigned_registry_smoke.py` 本機實跑 **PASS**（WITH CA ok=True rc=0；NO CA ok=False x509=True）；nvcr.io digest 解析成功。
- 注意（承 WORKPKG-GM 2.6-B）：`make test` 預設 pytest 環境無 fastapi 時 tenant-backup-api 會 collection error——属環境依賴落點問題，非代碼缺陷；CI（tests.yml）自行安裝依賴不受影響，本輪亦已在 dev 依賴补齐 kubernetes。

## 5. 未解決事項（移交）

- 需 Lab／集群恢復：0.28 static pod 部署、1.26／1.27 真實 AWS／SSM 端到端、1.27a 部署層、1.36a Kata Job、1.37 Argo G1、2.1a RBAC apply。
- 需凭据：2.1a 備份下載真 E2E（S3／MinIO）、1.36a 私有 DH／GHCR（1.36b 联动）。
- 1.57 升等建議留待矩陣維護者（第十二版）裁決；本包未改 STATUS-MATRIX.md。