# VERIFY: streams router 接線（task 1.40）

日期：2026-12-16

## 變更
- 新增 `app/routers/streams.py`：最小 WebSocket 路由 `GET(WS) /v1/apps/{app_id}/logs`
  （accept → 送 hello frame → 環回客戶端訊息為 log frame，斷線結束）。
- `app/main.py`：import `streams` 並 `application.include_router(streams.router)`。
- 新增 `tests/test_streams.py`：路由註冊檢查 + WebSocket hello/echo 測試。

## 注意
FastAPI 0.168.1 將 include 的 router 以 `_IncludedRouter` 延遲包裹，
`app.routes` 頂層看不到子路由；路由實際存在（經 `original_router.routes` 可確認
`APIWebSocketRoute /v1/apps/{app_id}/logs`），測試以遞迴方式收集驗證。

## pytest 輸出（.venv/bin/python -m pytest -q）
基線：148 passed（接線前）
接線後：

```
150 passed, 1 warning in 7.41s
```

測試總數 148 → 150（新增 2 條 streams 測試），全數通過，無失敗、無跳過。