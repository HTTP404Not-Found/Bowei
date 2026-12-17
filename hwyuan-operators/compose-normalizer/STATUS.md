# STATUS.md — compose-normalizer（任務 1.56）

## DoD 對照（tasks.md 第 264–265 行）

DoD 原文：接收 compose（≤256 KiB）、`.env`、專案壓縮檔（≤10 MiB）；解壓時拒絕絕對路徑、`..` 與符號連結；執行 `docker compose config --format json`；遠端 `include`／`extends` 被拒；YAML 別名展開與執行時間有上限；缺少的變數列成清單回傳。

| DoD 要求 | 狀態 | 實作位置 |
|---|---|---|
| 接收 compose（≤256 KiB） | ✅ | `limits.py` `Limits.compose_max_bytes=256*1024`；`normalize()` 入口檢查，超過拋 `ValueError` |
| 接收 `.env` | ✅ | `normalize()` 的 `env_text` 參數＋`parse_env_file()`（支援 `export`、引號、註解）；壓縮檔內 `.env` 自動讀取。大小上限 256 KiB 為【推定】（DoD 未明訂 `.env` 上限） |
| 專案壓縮檔（≤10 MiB） | ✅ | `Limits.project_archive_max_bytes=10*1024*1024`；超過拋 `ValueError` |
| 解壓拒絕絕對路徑 | ✅ | `safe_extract.py` `_is_unsafe_name()`：POSIX `/`、Windows 磁碟、UNC 全拒 |
| 解壓拒絕 `..` | ✅ | 同上：任何路徑段為 `..` 即拒（含 `a/../../x` 這類中間遍歷） |
| 解壓拒絕符號連結 | ✅ | `safe_extract.py`：檢查 ZIP `external_attr` mode bits 是否為 `S_IFLNK` |
| 解壓拒絕硬連結 | ➖ 不適用（見下） | ZIP 格式無法表達硬連結（那是 tar 的概念）；本模組只處理 ZIP。程式碼註解已標明：若來源改為 tar 需另行檢查 `tarfile` 的 LNKTYPE |
| 檔案數與大小限制 | ✅ | `max_extract_files=256`、`max_uncompressed_bytes=64 MiB`、`max_member_bytes=10 MiB`（皆【推定】，防 zip bomb）；先全部檢查完才寫入，實際寫入時再擋一次 |
| 執行 `docker compose config --format json` | ✅ | `SubprocessComposeRunner`（真實子行程，含 timeout）＋`ComposeRunner` Protocol（可注入 mock）。本機 docker 29.1.3＋compose v2.40.3 已實際跑通（見 VERIFY.md smoke test） |
| 遠端 `include`／`extends` 被拒 | ✅ | `find_remote_refs()`：偵測任何 URI scheme（`https://` 等）與 `git::` 前綴，含 top-level `include`（字串／映射／列表）與各服務 `extends.file`；命中即拋 `NormalizeError` |
| YAML 別名展開上限 | ✅ | `yaml_safe.py`：只允許 `yaml.safe_load`；載入後遍歷展開態物件圖，節點數上限 `max_alias_expansion=100,000`【推定】，抵擋 billion-laughs |
| 執行時間上限 | ✅ | `Limits.compose_config_timeout_seconds=30.0`【推定】；`SubprocessComposeRunner` 用 `subprocess.run(timeout=...)`，超時轉 `NormalizeError` |
| 缺少的變數列成清單回傳 | ✅ | `scan_variables()`＋`missing_variables()`：解析 `${VAR}`、`${VAR:-def}`、`${VAR:?err}`；有預設值不算缺少；比對程序環境與 `.env`；結果在 `NormalizeResult.missing_vars` |

## J-1 修補（WORKPKG-BE，2026-12-16）

`docker compose config --format json`（實測 v2.40.3）會丟棄**服務層級**的 `x-`
擴充欄位（top-level `x-` 保留），導致下游 compose-converter 收不到服務上的
`x-hwyuan`。修補：`normalize.py` 新增 `restore_extensions()`，在 config 輸出
解析後從原始已安全載入的 compose 文件把服務層級 `x-*` 補回 `config_json`
（僅補缺、不覆蓋）。測試 4 個（含端到端回歸）；真實 docker compose 對
`fixtures/wordpress-mysql.yaml` 驗證 `x-hwyuan` 已保留。注意：下游
compose-converter 的 `compat_test.go` 以 notWant 斷言舊行為，重新產生
`testdata/compat/*.json` 時需同步翻轉該斷言（屬 converter 工作包範圍，本包未動）。

## 檔案結構

```
compose-normalizer/
├── compose_normalizer/
│   ├── __init__.py        # 公開 API
│   ├── limits.py          # 大小／資源上限（DoD 明訂 vs 推定分开標註）
│   ├── safe_extract.py    # 安全 ZIP 解壓
│   ├── yaml_safe.py       # YAML 安全載入＋alias 展開上限
│   └── normalize.py       # 主流程、遠端引用偵測、變數掃描、compose runner
├── tests/
│   ├── conftest.py
│   └── test_normalize.py  # 30 個測試（含 J-1 x- 擴充欄位保留 4 個）
├── STATUS.md
└── VERIFY.md
```

## 使用方式

```python
from compose_normalizer import normalize, SubprocessComposeRunner

result = normalize(
    compose_text=open("docker-compose.yml").read(),   # 或 project_archive=zip bytes
    env_text="WEB_PORT=9090",
    runner=SubprocessComposeRunner(),                  # 或注入 mock
)
result.config_json   # docker compose config --format json 解析結果
result.missing_vars  # 缺少值的變數清單
```

## 備註

- Kata Job／完全不能連網的部署面（pod spec、NetworkPolicy）不在本元件範圍；本元件是純函式庫＋CLI 可呼叫的邏輯，`SubprocessComposeRunner` 只呼叫本機 docker，無網路請求。
- `.env` 大小上限、解壓檔案數／總大小、alias 展開節點數、config 執行時間上限皆為【推定】值，可經 `Limits` dataclass 覆寫。
- 未碰 repo 其他子代理的目錄（node-attestor/、compose-converter/、tcp-gateway/ 等）；repo 根部的 STATUS.md／VERIFY.md 為其他任務所有，未修改。
