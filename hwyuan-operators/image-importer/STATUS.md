# image-importer STATUS（任務 1.36a）

## 狀態：核心邏輯完成，單元測試全數通過

- 元件路徑：`hwyuan-operators/image-importer/`
- 完成日期：2026-12-16
- 測試指令：`cd image-importer && python3 -m pytest tests/ -v`
- 結果：**105 passed**（Python 3.14.9、pytest 9.2.0；test_importer.py 29＋test_executor.py 10＋test_ssrf.py 66）

## 已完成

| DoD 項目（tasks.md 1.36a） | 實作方式 |
|---|---|
| 公開 registry → `mirror-public/` | `target_path(digest)` → `mirror-public/<digest>`（tenant 為 None） |
| 私有映像 → `tenants/<租戶>/mirror/` | `target_path(digest, tenant)` → `tenants/<tenant>/mirror/<digest>`；租戶名驗證沿用任務 1.33 的 `[a-z0-9]{3,20}`（不得含 `-`） |
| 依 digest 去重 | `ImportPlanner(existing_digests=...)`；同 digest 不重複產生命令（批次內與跨呼叫都跳過，回傳 `None` 並記入 `plan.skipped`） |
| 只複製需要的平台 | `ImportRequest.platform`（如 `linux/amd64`）→ 命令带 `--platform`；未给則不加（複製整個 manifest） |
| crane 命令列表（可測試字串） | `build_crane_command()` → `crane pull [--platform P] <source>@<digest> <target>`；`shlex.quote` 处理特殊字符 |
| 支援租戶自簽 CA `[待實測]` | `ImportRequest.ca_bundle` → 命令前缀 `SSL_CERT_FILE=<ca路径>`（Go runtime 认可）；命令格式已單元測試，實際 CA 行為待 Kata Job 實測 |
| MCR、nvcr.io、私有 Docker Hub、私有 GHCR、自架 registry 各成功一次 | 属實際執行驗證（需真實 registry 與 Kata Job），超出本元件范围；命令產生層已支援任意合法 source（含 `registry:port/path` 形式）。**2026-12-16 部分實測**：Docker Hub 公開映像已用本機 gcrane 執行通過（見下節）；GHCR 公開 repo digest 解析通過；MCR／nvcr.io／私有 registry／自簽 CA 仍 `[待實測]` |

## crane 本機實測（2026-12-16，不需 AWS）

環境：gcrane v0.20.7（`go install github.com/google/go-containerregistry/cmd/gcrane@v0.20.7`）、本機網路。

| 測試 | 結果 |
|---|---|
| `gcrane manifest redis:7-alpine`（Docker Hub） | ✅ 取得 manifest list（含 amd64/arm64/arm/v7 等平台條目） |
| `gcrane digest redis:7-alpine` | ✅ `sha256:7f7d…287fbe` |
| `gcrane config redis:7-alpine` | ✅ schemaVersion 2、linux/amd64 |
| `gcrane manifest --platform linux/arm64 redis:7-alpine` | ✅ 解析出單一平台 manifest |
| `gcrane digest ghcr.io/renovatebot/renovate:latest`（GHCR 公開） | ✅ `sha256:a1ea…5979`；不存在 repo 正確報 credential/token 錯 |
| **end-to-end**：ImportPlanner 產生命令 → 以 gcrane 實際執行 | ✅ `crane pull --platform linux/amd64 docker.io/library/redis@sha256:7f7d… <target>` 換成 gcrane 後 exit 0，產出 16,429,056 bytes tar；同 digest 第二次 plan 回傳 None（去重生效） |

未實測（需環境）：租戶自簽 CA（`SSL_CERT_FILE` 前綴）、私有 registry 認證、MCR／nvcr.io、Kata Job 內執行。

## 設計說明

- **純本地邏輯，無網路呼叫**：所有測試以字串断言命令與路徑，不執行 crane。
- **fail-fast**：source/digest/tenant/platform 任何一项不合法即拋 `PathRuleError`，不污染去重狀态（已驗證：批次中第二笔非法時，第一笔的去重記録保留、非法笔從未被規划）。
- 目標路徑以 digest 為檔名（content-addressed），同 digest 天然冪等。
- `ImportPlanner` 為無狀態可重建：`existing_digests` 由上層（DB/存儲盤點）提供。

## 檔案

- `image_importer/` — Python 套件
  - `models.py`（ImportRequest）、`paths.py`（路徑規則＋驗證）、`crane.py`（命令產生）、`planner.py`（去重＋規劃）、`__init__.py`（Public API）
- `tests/test_importer.py` — 29 個測試
- `tests/test_executor.py` — 10 個測試（`CraneExecutor`／`parse_command()`，工作包 AQ）
- `tests/test_ssrf.py` — 66 個測試（SSRF 守衛＋egress NetworkPolicy，工作包 DO）
- `conftest.py` — 讓 pytest 可 import 套件
- `STATUS.md`、`VERIFY.md`

## 未做（超出本任務范围）

- 實際執行 crane（Kata Job 執行層）、自簽 CA 實測、五种 registry 各成功一次的驗證【待實測】

## 2026-12-16 工作包 BJ 回顧（1.36a）

- crane 执行介面已由工作包 AQ 补上：`image_importer/executor.py`（`CraneExecutor`：runner 可注入、不真跑程序；`parse_command()`：`SSL_CERT_FILE=<path>` 前缀→环境变数、其余 shlex 还原 argv；`ExecutionResult`）＋`tests/test_executor.py` 10 測試；本元件現在共 **39 passed**（29 planner＋10 executor）。詳見 `docs/WORKPKG-AQ.md`。
- 剩余缺口（需真实環境）：Kata Job 内实际执行、自签 CA（`SSL_CERT_FILE`）实测、MCR／nvcr.io／私有 registry 各成功一次。
- 本包改動：僅本回顾节；测试重跑 39 passed。

## 2026-12-16 工作包 DO — SSRF 守衛＋egress NetworkPolicy（修 pentest S7-1）

- 新增 `image_importer/ssrf.py`：`assert_public_host`／`is_private_address`／`validate_source_public`（與 image-inspector 守衛同構；黑名單额外涵盖 S7-3 点名的 100.64.0.0/10、0.0.0.0/8、fe80::/10）。`PrivateAddressError`／`UnsafeURLError` 為 `PathRuleError` subclass，維持既有 fail-fast 語意。
- 接線：`validate_source(source, resolver=None)` 格式檢查後套用 SSRF 守衛；`build_crane_command(request, target, resolver=None)` 命令產生前守衛；`ImportPlanner(existing_digests=(), resolver=None)` 可注入 resolver 做 DNS rebinding 檢查。resolver=None（預設）只做 IP 字面量／主機名格式檢查，**不發任何網路請求**（離線測試語意）。
- 新增 `image_importer/egress_policy.py`：`build_egress_network_policy(job_name)` — importer Job 的「只出不進、僅網際網路＋DNS」Egress NetworkPolicy（0.0.0.0/0 minus 私網黑名單、TCP 443/80、kube-system DNS 53），補上與 inspector 不对称的網路層防護。
- 新增 `tests/test_ssrf.py` 66 測試（含 S7-1 原始挑釁 source `169.254.169.254:5000/metadata/latest` 的回歸測試、DNS rebinding 混合回覆、十進位/整數 IP 變體、URL 協定限制、Policy YAML 一致性、既有公開 source 不誤殺）。
- 測試：`python3 -m pytest tests/ -q` → **105 passed**（原 39 全數保留通過＋新 66）。回歸：image-inspector 57 passed、node-broker 38 passed、backend 291 passed。
- 詳見 `docs/WORKPKG-DO.md`。

## 2026-12-16 工作包 NY — 1.36a 缺口補強（自簽 CA＋自架 registry 本機實測、1.57 聯動）

- **自簽 CA＋自架 registry 全鏈路本機實測通過**（不依賴 Lab 叢集；crane v0.22.1 linux/arm64、registry:2、openssl 自我簽名 CA＋localhost SAN）：
  - TLS registry 啟動後：無 CA → `x509: certificate signed by unknown authority`（拒絕，符合預期）；`SSL_CERT_FILE=<ca.pem>` → catalog/push 成功；
  - `crane pull --format=oci` alpine:3.20 → OCI layout → `SSL_CERT_FILE` 前綴 `crane push` 至 `127.0.0.1:<port>/smoke/alpine`（digest `sha256:45e099…9e1d`）；
  - 用本元件 `CraneExecutor`（真實 subprocess runner）回 pull：帶 `SSL_CERT_FILE` 前綴 → rc=0、產出 4,096,512 bytes tarball；不帶 → rc=1 且 stderr 含 x509；`parse_command()` 正確拆出環境前綴與 argv；
  - 可重現腳本：`scripts/selfsigned_registry_smoke.py`（缺 docker／crane／openssl 或無網時 exit 2 skip；本次實跑 PASS）。
- **nvcr.io**：`crane digest nvcr.io/nvidia/pytorch:24.12-py3` 成功解析（`sha256:4ff5b7…bb87`）→ DoD「nvcr.io 成功一次」之 manifest 解析層已達；完整 pull（GB 級）未做。
- **1.57 聯動測試**（DoD「每個映像走 1.36 的解析與匯入」）：新增 `tests/test_linkage_157.py` 4 測試——讀 `../compose-converter/testdata/demo-stack.json`，image 引用展開（短名補全 docker.io/library/）後走 `ImportPlanner`：公開來源→`mirror-public/`、同 digest 去重、私有 registry＋租戶＋CA→`tenants/<租戶>/mirror/`＋`SSL_CERT_FILE` 前綴、帶空白引用拒絕（與 Go 側直通契約測試互鎖；Go 側見 `compose-converter/converter_ny_test.go`）。
- **殘留缺口（無本機可補者）**：私有 Docker Hub／私有 GHCR 各成功一次——無可用憑據（與 1.36b 联动）；Kata Job 內執行——Lab 19:26 中斷；MCR 已由工作包 KH 覆蓋。
- 測試：`python3 -m pytest tests/ -q` → **109 passed**（原 105＋新 4）。

## 2026-12-17 工作包 UA6 — 1.36a 覆蓋＋1.57 聯動真測（撤銷前實測）

- **新增 `scripts/registry_coverage_e2e.py`**（真 gcrane v0.20.7，無 mock）：
  docker.io／mcr.microsoft.com／ghcr.io 真 digest＋真 pull 全 OK；nvcr.io digest 解析 OK
  （映像過大不下載）→ 公開 registry **4/4 PASS**。私有 Docker Hub／私有 GHCR 無凭據 →
  待處理（不猜密码）。自簽 CA＋自架 registry 已由 `selfsigned_registry_smoke.py` 覆蓋（PASS）。
- **新增 `scripts/linkage_real_e2e.py`（1.57↔1.36 聯動真測）**：讀
  `../compose-converter/testdata/demo-stack.json` → 真 digest 解析（nginx:1.27→
  `sha256:6784fb08…`、postgres:16→`sha256:a58e0deb…`）→ `ImportPlanner.plan_many()`
  → `CraneExecutor` 真 subprocess pull → 產物 72,402,432／175,475,200 bytes →
  **RESULT: PASS**。1.57 列「聯動實測未做」缺口已補。
- 測試回归：**109 passed**。Lab session 2026-12-17 遭撤銷（`voc-cancel-cred`），
  Kata Job 內 crane 验证待 Lab 恢復。詳見 `../../docs/WORKPKG-UA6.md`。
