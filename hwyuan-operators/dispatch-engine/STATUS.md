# dispatch-engine STATUS（任務 1.37）

## 狀態：核心邏輯完成，單元測試全數通過

- 元件路徑：`hwyuan-operators/dispatch-engine/`
- 完成日期：2026-12-16
- 測試指令：`cd dispatch-engine && python3 -m pytest -v`
- 結果：**52 passed**（Python 3.14.9、pytest 9.2.0；test_engine.py 30＋test_matrix.py 22）

## 已完成

依 architecture.md「圖 2：映像取得與派送決策」與 tasks.md 1.37 DoD 實作 `decide(image_info, run_options, config=None) -> Decision`：

| DoD 測試涵蓋項 | 實作方式與測試 |
|---|---|
| Windows 2022 | `os.version` 前綴比對 `10.0.20348.*` → `dedicated-windows-2022`；`test_windows_2022_ok_after_phase2` |
| Phase 2 前 Windows 2022「即將支援」 | `config["windows_phase2_ready"]=False`（預設）→ `status=coming_soon`、notes 含「即將支援」；`test_windows_2022_coming_soon_before_phase2` |
| 其他 Windows 拒絕 | 非 10.0.20348.* → `reject` 並說明原因；`test_windows_other_version_rejected`（17763、6.3、26100） |
| amd64 | → 共享池（無 GPU、無 host 需求時）；`test_amd64_plain_goes_shared` |
| 386 | 走 amd64/386 分支 → 共享池；`test_386_goes_shared` |
| arm64-only | → `dedicated-arm64`（Graviton）；`test_arm64_only_goes_dedicated_arm64` |
| arm/v7 | variant 標記為 `arm/v7`，仍屬 ARM-only → `dedicated-arm64`；`test_arm_v7_only_goes_dedicated_arm64`、`test_string_platform_entries_parsed` |
| ppc64le 拒絕 | 非 amd64/386/arm → `reject`；`test_ppc64le_rejected`、`test_s390x_rejected` |
| GPU | `gpu_required` 或 `gpus` → `dedicated-gpu`（優先於 NeedHost，依圖 2 順序）；`test_gpu_goes_dedicated_gpu`、`test_gpu_beats_oversized` |
| hostNetwork | `network=host` 或 parser 的 `host_level` → `dedicated-x86`；`test_host_network_goes_dedicated_x86` |
| privileged | 單獨不改派（介面定義 4：共享 Kata VM 內生效），notes 說明；privileged+docker.sock 疊加 → 改派專屬；`test_privileged_alone_stays_shared`、`test_privileged_with_docker_socket_goes_dedicated` |
| 超大映像 | `compressed_size` 超過 `plan_max_image_bytes` → `dedicated-x86`；`test_oversized_image_goes_dedicated_x86` 等 3 個 |
| hostPath／宿主裝置／核心模組 | parser `host_level`＋`dedicated_reasons`、`requires_kernel_modules` → `dedicated-x86`；`test_host_path_bind_mount_goes_dedicated_x86`、`test_device_goes_dedicated_x86`、`test_kernel_modules_goes_dedicated_x86` |
| Schema 1 拒絕 | `schema_version==1` → `reject`；`test_schema1_rejected` |

另含：多架構 amd64 優先、無平台條目拒絕、dict/物件雙輸入、`to_dict()`、預設值等測試。

## 設計說明

- **純本地邏輯，無網路呼叫**：全部測試用 dict fixture。
- **與上游的邊界**：圖 2 的「映像來源分流」（PTC／image-importer）與「image-inspector 讀取」屬其他元件（1.36／1.36a）；本元件只吃 inspector 風格的 `image_info` 與 parser 風格的 `run_options` 做派送決策。
- **方案映像上限**：`plan_max_image_bytes` 預設 10 GiB 為【推定】範例值，實際依方案（plan）定義，可經 `config` 覆寫。
- **Windows 節點池代號**：`dedicated-windows-2022`；Phase 2 就緒與否由 config 旗標 `windows_phase2_ready` 控制（部署環境設定，不在本元件內）。
- **ARM-only + GPU**：目前無 Graviton GPU 節點池，回傳 `dedicated-arm64` 並在 notes 標【不確定】，待政策定案。

## 檔案

- `engine.py` — 核心模組（`decide()`、`Decision`、節點池常數）
- `matrix.py` — 派送矩陣（`MATRIX_ROWS`、`PLAN_QUOTAS`、`check_resources()`）
- `DISPATCH-MATRIX.md` — 節點池表與決策列規則文件
- `test_engine.py` — 30 個測試
- `test_matrix.py` — 22 個測試（10 個 test 函式經 parametrize 展開）
- `STATUS.md`、`VERIFY.md` — 本目錄狀態與驗證紀錄

## 未做（超出本任務範圍）

- 實際 K8s 派送（nodeSelector/taint/runtimeClassName 渲染）屬下游（app-reconciler／Argo CD）
- Windows 2022 Phase 2 節點池實際建置（屬 infra／Phase 2 範圍）

## 2026-12-16 工作包 AQ 回顧（1.37 派送矩陣）

- 新增 `matrix.py`：`MATRIX_ROWS`（圖 2 決策列資料表）、`PLAN_QUOTAS`／`plan_quota()`、`check_resources()`（方案 CPU／記憶體配額）、`image_over_plan_limit()`＋`DISPATCH-MATRIX.md`。
- 新增 `test_matrix.py`：10 個 test 函式經 parametrize 展開為 22 個測試案例（逐列比對 `decide_dict()`、池覆蓋、配額斷言）。
- 測試：`python3 -m pytest -q` → **52 passed**（原 30＋新 22）。詳見 `docs/WORKPKG-AQ.md`。

## 2026-12-16 工作包 ND 回顧（1.37 對照＋HX 回填）

- 回填 WORKPKG-HX（本回顾节補登，HX 当时未改本檔）：新增 `cluster_bridge.py`（Decision→Pod manifest、`PoolGapError`、kubectl apply/wait）＋`test_cluster_bridge.py` 8 測試；**60 passed**（52＋8）。真派送實證：pod `dispatch-shared-01`（ns `dispatch-hx`、`runtimeClassName: kata`）於 `ip-172-31-6-23` 12 秒 Running，VM 內核 6.18.62（宿主 7.0.0-1021-aws）；測試資源已清理。詳見 `docs/WORKPKG-HX.md`。
- 1.37 列對照結論見 `docs/WORKPKG-ND.md`（建議升完成；剩餘 G1–G6 為環境／強化項，G4 ResourceQuota 未接入 bridge 屬后续工程項）。
- 本包改動：僅本回顾节；測試重跑 60 passed。

## 2026-12-17 工作包 UA6 — G4 ResourceQuota 接入 bridge（仅新增檔案）

- **新增 `quota_bridge.py`**：`check_plan()`（用 `matrix.check_resources()`／
  `image_over_plan_limit()` 檢查 starter／standard／pro 配額，違規 fail-closed；
  映像超限只標記不封鎖——架構規則超限→專屬節點，engine 已路由）、
  `namespace_quota()`（可注入 runner 讀命名空间实际 ResourceQuota，subprocess kubectl
  路徑免 kubernetes 函式庫）、`dispatch_with_quota()`（包装 `cluster_bridge.dispatch`，
  違規時 `blocked=True` 且**不呼叫**底層派送）。**未改** engine.py／matrix.py／
  cluster_bridge.py／既有測試。
- **新增 `test_quota_bridge.py`**：13 測試（配額違規／通過／超限標記／未知方案 KeyError／
  namespace quota 解析／fail-closed／gap 传递／to_dict roundtrip）。
- 測試：`python3 -m pytest -q` → **73 passed**（原 60＋新 13，零回归）。
- WORKPKG-ND 判定之「G4 属后续工程項」已於本包補上（程式層）；真集群 apply 验证
  待 Lab 恢復（2026-12-17 session 遭撤銷 `voc-cancel-cred`）。詳見 `../../docs/WORKPKG-UA6.md`。
