# image-inspector STATUS（任務 1.36）

## 狀態：核心邏輯完成，單元測試全數通過

- 元件路徑：`hwyuan-operators/image-inspector/`
- 完成日期：2026-12-16
- 測試指令：`cd image-inspector && python3 -m pytest -v`
- 結果：**57 passed**（Python 3.14.9、pytest 9.2.0；test_inspector.py 45＋test_kata_job.py 12）

## 已完成

| DoD 項目（tasks.md 1.36） | 實作方式 |
|---|---|
| 讀 manifest list 與 config | `parse_manifest_list()`、`parse_config()`、主入口 `inspect()` |
| OS、`os.version`、所有平台 | `ImageInfo.os` / `.os_version`（platform 條目或 config 顶層）、`.platforms`（全部條目） |
| ExposedPorts、Volumes、Env、Entrypoint、Cmd、User、WorkingDir、Healthcheck、StopSignal | `parse_config()` 逐欄抽出，`ImageInfo` 對應欄位 |
| 壓縮後大小 | 預設取平台條目 `size`；给 `image_manifest` 時改用 layers 壓縮大小總和 |
| 回傳結構化結果（含 digest） | `ImageInfo` dataclass（含 `to_dict()`）；digest 可自带或取所選平台條目 |
| 拒絕 Schema 1 | `schemaVersion == 1` 拋 `UnsupportedSchemaError`；另偵測 Docker Schema 1 指紋（無 schemaVersion 但有 fsLayers/signatures） |
| 拒絕非映像 artifact | mediaType 含 `artifact`（不分大小寫）拋 `ArtifactManifestError`（manifest list 與 config 都檢查） |
| 連往私有網段的位址被拒（SSRF） | `assert_public_host()` / `is_private_address()`：拒 127.0.0.0/8、10.0.0.0/8、172.16.0.0/12、192.168.0.0/16、169.254.0.0/16、fc00::/7、::1，含 IPv4-mapped IPv6 與十進位/八進位 IP 變體（如 `2130706433`）、非 http(s) 通訊協定 |
| 平台選擇 | `select_platform()`：依 architecture/os/variant；无條件且多平台拋 `AmbiguousPlatformError`；單平台自動選擇 |

## 設计說明

- **純本地邏輯，無網路呼叫**：單元測試全部用 fixture JSON；DNS 相關測試注入 fake resolver，不觸及真實網路。
- **與 Kata Job 的邊界**：DoD 的「以 Kata Job 執行、只能連網際網路、向上游解析 tag → digest」属于執行層（K8s Job / 上層 orchestration），本元件提供解析與 SSRF 守衛函式供該層呼叫；`assert_public_host` 的 resolver 參數讓抓取端在實際發請求前驗證目標。
- `compressed_size` 的語義：registry 對 manifest list 條目回報的 `size` 是平台 manifest blob 大小；若要映像層壓縮大小總和，需另给 image manifest（函式已支援）。【推定】此為合理解讀，實際上游欄位以 real-world 數據為準。

## 檔案

- `inspector.py` — 核心模組（解析 + SSRF 守衛）
- `kata_job.py` — Kata Job／NetworkPolicy manifest 產生器（工作包 AQ）
- `test_inspector.py` — 45 個測試
- `test_kata_job.py` — 12 個測試
- `STATUS.md`、`VERIFY.md` — 本目錄狀態與驗證紀錄

## 未做（超出本任務范围）

- 實際 registry 網路抓取與 tag→digest 解析（Kata Job 執行層）
- Windows 映像的 real-world fixture 驗證【待實測】

## 2026-12-16 工作包 BJ 回顧（1.36）

- DoD 的「以 Kata Job 執行、只能連網際網路」已由工作包 AQ 补上 manifest 產生器：`kata_job.py`（`build_kata_inspection_job()`：batch/v1、`runtimeClassName: kata`、`restartPolicy: Never`、digest 钉选、automountServiceAccountToken false；`build_egress_network_policy()`：仅放行 443/80＋kube-system DNS 53；`build_inspection_bundle()`）＋`test_kata_job.py` 12 測試；本元件現在共 **57 passed**（45 核心＋12）。詳見 `docs/WORKPKG-AQ.md`。
- 剩余缺口（需集群）：实际以 Job 执行、真实 registry 网络抓取与 tag→digest 解析。
- 本包改動：僅本回顾节；测试重跑 57 passed。

## 2026-12-16 工作包 ND 對照（1.36／1.36a）

- WORKPKG-JA §7-2 元件端文件修正：`kata_job.py` 模組 docstring 明寫 CLI 契約（`inspector inspect --image <ref> --format json [--platform os/arch]`，ref 可帶 `@sha256:`）與「元件核心不含 CLI 入口」邊界（`inspector.inspect()` 為純本地解析入口；CLI 與 crane 抓取由映像建置端提供，實跑 glue 見 `lab/kata-ja-build/inspector/inspector_cli.py`，收编進元件屬產品化工作包）。僅文件改动、無行為變更。
- 1.36／1.36a 列對照結論見 `docs/WORKPKG-ND.md`；測試重跑 57 passed（45 核心＋12 kata）。