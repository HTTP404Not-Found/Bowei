# 設計文件：日誌串流、網頁終端與 attach（task 1.40）

狀態：骨架已落地（mock 串流＋session 檢查）；真實 k8s 接線為後續工作。
相關檔案：`app/routers/streams.py`、`app/services/k8s_exec.py`、`tests/test_streams.py`。

## 1. 目標與範圍

讓租戶在使用者入口（frontend「我的應用」分頁）做到：

1. **日誌串流**：即時查看自己應用的容器日誌（tail / follow）。
2. **網頁終端**：在瀏覽器裡對自己的 Pod 開互動式 shell。
3. **attach**：附加到正在前景執行的進程（如 `job` 模式應用的主進程）。

不在本骨架範圍：真實 k8s API 呼叫、RBAC 落地、計費關聯（exec 資源消耗）。
`restart / run / metrics / placement` 屬 1.40 其他子任務，本文件只覆蓋
logs / terminal / attach 三者共用的串流基建。

## 2. 總體架構

```
Browser (xterm.js / log viewer)
   │  WSS /v1/apps/{id}/logs?follow=true&tail=200
   │  WSS /v1/apps/{id}/terminal?cols=80&rows=24
   ▼
Portal backend (FastAPI, app/routers/streams.py)
   │  1. Cognito JWT 認證（與 REST 共用 app/auth.py）
   │  2. session 檢查：租戶歸屬 + app 存在 + 未刪除
   │  3. 協定轉換（JSON frame ↔ k8s stream）
   ▼
Kubernetes API（後續接線，經 app/services/k8s_exec.py 抽象層）
   │  pods/log (WebSocket 或 watch)      → logs
   │  pods/exec (SPDY v4.channel.k8s.io) → terminal / attach
   ▼
Tenant namespace 內的 Pod
```

骨架階段 `k8s_exec.get_log_streamer()` 回傳 `MockLogStreamer`（確定性 5 行日誌），
`get_exec_client()` 回傳 `NotImplementedExecClient`（呼叫即拋
`NotImplementedError`）。router 與前端協定不隨實作替換而變。

## 3. 日誌串流設計（/v1/apps/{id}/logs）

### 3.1 認證與授權

- WebSocket 握手前完成認證：沿用 `app/auth.py` 的 Cognito JWT 驗證。
  瀏覽器 WS 無法帶 Authorization header，正式實作需支援
  **subprotocol 或 query token**（見 §7 未決事項）；骨架以
  `X-Test-Sub`／bearer dependency 路徑驗證邏輯。
- 授權鏈：`principal.sub → Tenant → App(id, tenant_id, deleted_at IS NULL)`。
  任一環節失敗即拒絕，close code：
  - `4401` 未認證
  - `4403` 租戶不存在或非本租戶應用
  - `4404` 應用不存在／已刪除
- 拒絕發生在 accept 之前，Starlette 會以 HTTP 403 拒絕握手，不回顯
  應用名稱等細節。

### 3.2 協定（JSON frame，皆含 `type`）

| 方向 | frame | 說明 |
|---|---|---|
| S→C | `{"type":"hello","app_id":...}` | 連線建立確認 |
| S→C | `{"type":"log","timestamp":...,"line":...,"stream":"stdout\|stderr"}` | 日誌行 |
| S→C | `{"type":"stream_end","reason":"eof\|closed"}` | 流結束 |
| C→S | 任意文字 | 骨架視為「客戶端主動結束」；正式實作為控制幀（如 `{"type":"pause"}`） |

Query 參數：`tail`（0–5000，預設 100，對應 k8s `tailLines`）、
`follow`（預設 true，對應 `follow`）、未來加 `since`（對應
`sinceSeconds`）與 `container`（多容器應用選擇）。

### 3.3 真實實作路徑（後續）

- 每租戶 namespace + label `hwyuan.uk/app-id=<app.id>` 選 Pod
  （`k8s_exec.pod_selector_for()` 已定義該約定）。
- 多副本：對每個 Pod 各開一條 log stream，frame 加 `pod` 欄位；
  或經聚合層（Loki 等）——決策見 §7。
- 背壓：k8s watch 通道讀取與 WS 寫出分離，佇列上限（建議 1000 幀）
  溢位時丟棄並送 `{"type":"dropped","count":N}` 控制幀，避免 OOM。
- 閒置逾時：無日誌且無客戶端訊息 60s 後送 `stream_end(eof)` 並關閉；
  前端自動重連（帶 `since` 續傳）。

## 4. exec 進自己的 Pod（服務層抽象）

`app/services/k8s_exec.py` 定義三個介面，router 只依賴介面：

- `LogStreamer.stream(app, LogStreamRequest) -> AsyncIterator[LogFrame]`
- `ExecSession`：`send_input / receive_output / resize / close`
- `ExecClient.open_session(app, command, container, tty) -> ExecSession`

約束（正式實作必須遵守）：

1. **只能進自己的 Pod**：session 檢查在 router 層已完成（租戶歸屬），
   service 層再以 `pod_selector_for(app)` 限定 namespace，雙重防線。
2. **命令白名單／審計**：terminal attach 寫 `audit_logs`
   （action=`app.terminal.attach`，含 actor、target、cols/rows），
   骨架已實作；正式實作另記 command 與結束時間。
3. **併發上限**：每租戶同時 terminal session 數建議上限 5，超出回
   自訂 close code（如 `4429`）或 `{"type":"error"}`。

## 5. 互動式 attach（網頁終端，/v1/apps/{id}/terminal）

### 5.1 協定（骨架已實作）

| 方向 | frame | 說明 |
|---|---|---|
| S→C | `{"type":"hello","app_id":...,"pty":{"cols":80,"rows":24}}` | 握手 |
| C→S | `{"type":"stdin","data":"..."}`（或純文字＝stdin） | 輸入 |
| C→S | `{"type":"resize","cols":N,"rows":M}` | PTY 尺寸變更 |
| C→S | `{"type":"close"}` | 主動關閉 |
| S→C | `{"type":"output","data":"..."}` | 輸出（mock 為 echo） |
| S→C | `{"type":"resized",...}` / `{"type":"closed",...}` / `{"type":"error",...}` | 控制回應 |

骨架行為：stdin 回顯 `[mock] echo: <data>`；resize 只確認不調整；
未知控制幀回 `{"type":"error"}` 但**不斷線**（前端可容錯）。

### 5.2 真實實作路徑（後續）

- k8s `pods/exec` 使用 SPDY（或新版 WebSocket）四通道：
  `stdin(0) / stdout(1) / stderr(2) / resize(3, error)`。
- backend 作為代理：瀏覽器 WS ↔ backend ↔ k8s exec stream，
  逐 frame 轉發；resize 映射到 channel 3。
- attach 模式（前景進程）：`ExecClient.open_session` 帶
  `command=None` 時取容器主進程（kubectl attach 語意），
  與 exec 共用同一 `ExecSession` 抽象。
- 前端用 xterm.js；斷線重連不保留 PTY 狀態（shell 進程隨 WS 死亡），
  UI 需提示。

## 6. 測試（tests/test_streams.py，9 條）

1. `test_stream_routes_registered`：兩條 WS 路由已註冊（遞迴收集，
   因 FastAPI ≥0.168 延遲包裹 router）。
2. `test_logs_rejected_without_auth`：無憑據拒絕握手。
3. `test_logs_rejected_for_unknown_tenant`：非本租戶 sub 拒絕。
4. `test_logs_rejected_for_missing_app`：應用不存在拒絕。
5. `test_logs_streams_mock_frames`：hello → N 條 log frame →
   `stream_end(eof)`（`follow=false&tail=3`）。
6. `test_logs_follow_waits_for_client_close`：follow 模式 mock 5 行後
   阻塞等待，客戶端訊息觸發 `stream_end(closed)`。
7. `test_terminal_echo_resize_close`：hello(pty) → stdin echo →
   resize 確認 → close，並驗證 `audit_logs` 寫入。
8. `test_terminal_unknown_control_frame`：未知幀回 error 且連線可用。
9. `test_terminal_rejected_for_other_tenant`：跨租戶 terminal 拒絕。

跑法：`.venv/bin/python -m pytest -q`。

## 7. 未決事項（交接給實作階段）

1. **瀏覽器 WS 認證方式**：JWT 放 query（有 log 洩漏風險，需短效）
   或 `Sec-WebSocket-Protocol` 攜帶 token，或先經 REST 換短效
   ticket。建議 ticket 方案；需與 frontend（1.43）約定。
2. **多副本日誌聚合**：per-pod fan-out vs Loki；影響 frame 是否帶
   `pod` 欄位與前端 UI。
3. **namespace/label 約定**需與 app-reconciler（Argo CD）對齊後凍結。
4. **exec 計費**：terminal 占用是否計入 cpu/mem 配額（建議不計，
   另計 session 時長審計）。
5. `main.py` 已 include `streams.router`（先前接線完成），本次未改動。
