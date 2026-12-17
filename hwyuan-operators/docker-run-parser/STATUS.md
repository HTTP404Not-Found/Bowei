# docker-run-parser STATUS（任務 1.37a）

## 狀態：核心邏輯完成，單元測試全數通過

- 元件路徑：`hwyuan-operators/docker-run-parser/`
- 完成日期：2026-12-16
- 測試指令：`cd docker-run-parser && python3 -m pytest test_parser.py -v`
- 結果：**30 passed**（Python 3.14.9、pytest 9.2.0）

## 已完成

依 architecture.md〈介面定義 4〉與 tasks.md 1.37a DoD 實作 `parse_docker_run(line) -> RunOptions`（`parse(line)` 直接回 dict）：

| DoD 要求 | 實作方式 |
|---|---|
| `-p`、`-e`、`-v`、`-w`、`-u`、`-h`、`-i`、`-t`、`-d` | 短參數（含 `-it` 合併旗標）；`-e` 支援 `FOO=bar` 與裸 `FOO`；`-v` 區分 bind／named volume |
| `--cap-add`、`--cap-drop`、`--sysctl`、`--shm-size`、`--tmpfs`、`--read-only`、`--add-host`、`--hostname`、`--ulimit`、`--init` | 全部解析為結構化欄位（sysctls/ulimits/add_hosts 轉 dict） |
| `--gpus` | `gpu_required=True`（`none` 不算），供 dispatch-engine 改派 GPU 節點 |
| `--privileged` | 布林欄位；本身不改派（介面定義 4：共享 Kata VM 內可用） |
| `--device` | 標註 `host_level=True`＋`dedicated_reasons`（架構圖 2 NeedHost：宿主裝置） |
| `--network`、`--pid`、`--ipc` | `host` 值標註 `host_level=True`＋理由 |
| `--restart`、`--entrypoint`、`--memory`、`--cpus`、`--name`、`--security-opt`、`--rm` | 解析為對應欄位 |
| 鏡像與 cmd | 鏡像後所有 token（含 `--` 之後）歸入 `cmd`（docker 語義） |
| 不支援的參數回傳 warnings | 未知長／短參數、缺值、壞 volume 規格、引號不平衡 → `warnings`，不中斷解析 |
| 宿主層級參數自動改派專屬節點 | `host_level`＋`dedicated_reasons` 欄位；docker.sock 例外（介面定義 4：Pod 內私有 dind，共享 Kata 可用，不改派） |

整合測試：parser 輸出直接喂給 dispatch-engine（`--gpus` → dedicated-gpu、`--network host`＋bind mount → dedicated-x86、普通參數 → shared）。

## 設計說明

- **純本地邏輯**：用 `shlex.split` 做 shell 詞法解析，無子行程、無 docker 依賴。
- **與 compose-converter 的邊界**：converter 處理 compose→K8s values（介面定義 3 的一部分）；本元件處理「貼上一行 docker run」的解析（DoD 1.37a 第二句），两產出同屬 runOptions 結構可互補。
- **warnings 而非例外**：貼上的指令可能含平台不支援的參數，DoD 要求「明確提示」，故以 warnings 列表回傳。
- **宿主路徑判定**：bind mount 來源以絕對路徑（`/` 開頭）判定；命名卷不改派。

## 檔案

- `parser.py` — 核心模組（`parse_docker_run()`、`RunOptions`）
- `test_parser.py` — 30 個測試（含 1 個與 dispatch-engine 的整合測試）
- `STATUS.md`、`VERIFY.md` — 本目錄狀態與驗證紀錄

## 未做（超出本任務范围）

- ~~部署精靈前端「貼上 docker run」UI（屬 1.42）~~ 【WORKPKG-JE】已整合：portal backend 鏡像本元件＋dispatch-engine，新增 `POST /v1/docker-run/parse`；精靈步驟 4 送後端取權威派送決策（host 參數自動改派專屬節點），`POST /v1/apps` 帶 `docker_run_command` 時後端改派寫入 `run_options["dispatch"]`＋audit log
- runOptions → K8s values 的完整轉換（屬 compose-converter／介面定義 4 的下游渲染；本元件只到結構化 run_options＋改派標註）
- `--user` 使用者名稱轉 UID【待實測】（介面定義 4 標注，属下游 securityContext 渲染）
