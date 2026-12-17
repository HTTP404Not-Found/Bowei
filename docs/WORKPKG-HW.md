# WORKPKG-HW — 修 A9：XFF 偽造繞過 per-IP 限流（middleware 改可信來源）＋429 回歸測試

> 工作包識別：HW（DO §4 A9 移交之開發實作）
> 状态：**完成**（2026-12-16）
> 范围：`hwyuan-portal/backend/`＋本檔。未刪除／搬移任何檔案；未寫入金鑰。
> 上游：`docs/WORKPKG-DO.md` §4（A9 移交建議）、`docs/pentest/RESULTS.md` A9（高風險）。

## 1. 問題（A9，高）

`backend/app/middleware.py:36-37`（修正前）：

```python
ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "unknown")
ip = ip.split(",")[0].strip()
```

per-IP 限流鍵直接取 X-Forwarded-For **第一值** — 該標頭完全由客戶端可控。
pentest 實測：limit=3 時，攻擊者每个請求带不同偽造 XFF 值（7 個）全部 200，
per-IP 限流可被无限繞過。

## 2. 修正內容

### 2.1 `app/config.py` — 新增可信 proxy 數設定

| 欄位 | 環境變數 | 預設 | 語意 |
|---|---|---|---|
| `rate_limit_trusted_proxy_count` | `RATE_LIMIT_TRUSTED_PROXY_COUNT` | `0` | 0＝不信任任何 proxy（忽略 XFF，用 TCP peer）；N>0＝取 XFF **右起第 N 值** |

### 2.2 `app/middleware.py` — 新增 `_client_ip()`，per-IP 鍵只來自可信來源

解析順序（取代原「XFF 第一值」邏輯）：

1. **`trusted_proxy_count == 0`（預設）**：直接用 `request.client.host`
   （TCP 連線來源位址，客戶端無法偽造）；XFF 完全忽略。
2. **`N > 0`**：明確知道前方有 N 個可信 reverse proxy 時，取 XFF
   **右起第 N 值**（`parts[-N]`，由最後一個可信 proxy 附加、客戶端控制不了
   右側）；XFF 缺失或值數不足 N 時 fallback 回 `request.client.host`。

對應 DO §4 建議 2 的兩條路徑，且以環境變數開關讓部署端（ALB/WAF 確認結果，
DO §4 建議 1）决定採哪一種。tenant 限流鍵（`X-Tenant-Id`／`X-Test-Sub`）
語意不变，不在本包范围。

## 3. 新增 `tests/test_workpkg_hw.py`（7 測試）

| 类别 | 覆盖 |
|---|---|
| `TestXffSpoofDoesNotBypass` | **A9 原始挑釁回歸**：同一 TCP peer 带 7 個不同偽造 XFF → `[200,200,200,429,429,429,429]`（修正前全 200）；多值偽造 XFF 換組仍吃同一 peer 桶；不同 TCP peer 互不影響（非全域封鎖） |
| `TestTrustedProxyChain` | `trusted=1`：偽造左值無效、右起第 1 值（真實 client）定桶，同真實 client 不同偽造左值仍累計至 429；`trusted=2` 但 XFF 值數不足／缺失 → fallback peer 桶 |
| `TestRateLimit429Contract` | 429 契約鎖定：status 429、`Retry-After: 60`、body `{"detail": "IP 速率超過限制"}`；limit=1 邊界 `[200,429,...]` |

測試以 `TestClient(app, client=(host, port))` 控制 TCP peer，`monkeypatch`
替換 `app.middleware.settings`（沿用 `tests/conftest.py` 既有模式），无真實網路呼叫。

## 4. 执行結果（2026-12-16，Python 3.14、pytest 9.2.0、venv `.venv/bin/python`）

| 指令 | 結果 |
|---|---|
| `.venv/bin/python -m pytest tests/test_workpkg_hw.py -q` | **7 passed** |
| `.venv/bin/python -m pytest tests -q`（全 suite） | **359 passed**（含本包新 7 測試，無既有測試破壞） |

修改檔案清單：

- 修改：`backend/app/middleware.py`（`_client_ip()`＋docstring）、
  `backend/app/config.py`（`rate_limit_trusted_proxy_count`）
- 新增：`backend/tests/test_workpkg_hw.py`、`docs/WORKPKG-HW.md`（本檔）

## 5. 部署備註（移交 OPERATIONS／CO）

- 預設值 `RATE_LIMIT_TRUSTED_PROXY_COUNT=0` 即安全（用 TCP peer），**不需任何
  部署变更**；A9 繞過路徑已堵死。
- 若生产环境 API 前方有 ALB 且希望按「真實 client IP」限流（而非 ALB 自身
  IP），先依 DO §4 建議 1 確認 ALB 是否强制覆寫 XFF，再设
  `RATE_LIMIT_TRUSTED_PROXY_COUNT=<可信 proxy 數>`。未確認前保持 0。
- 纵深防御（DO §4 建議 3）：ALB/WAF 层 per-source-IP 限流仍為第一道；本
  middleware 定位不變（testable 的第二道）。

## 6. 未解決事項

- ALB/WAF 是否强制覆寫 XFF 仍未實機確認（DO §4 標【不確定】）— 不阻塞本包，
  因預設 0 已安全；確認結果只影響要不要把 `RATE_LIMIT_TRUSTED_PROXY_COUNT`
  設為 >0。
- `docs/pentest/RESULTS.md` A9 條目與 `docs/pentest/` 挑釁腳本未同步更新
  （本包范围僅 backend＋本檔）；建议后续工作包把 A9 標記為已修並更新腳本斷言。