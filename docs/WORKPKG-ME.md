# 工作包 ME：test_retention.py 6 失敗修復驗證 → backend 全庫零失敗＋本檔

> 接 WORKPKG-JN（2026-12-16 17:30 報告 backend「404 passed / 6 failed」，6 個失敗全在
> `tests/test_retention.py`，404 vs 400/200 断言）。目標：讓全庫測試零失敗，並記錄驗證過程。
> 執行時間：2026-12-16 18:05–18:32（Asia/Taipei）。
>
> 範圍聲明：只新增本工作包文件；**未修改任何原始碼或測試檔**（驗證確認无需改碼，見下）；
> 未刪除或搬移任何檔案；未寫入任何金鑰。測試执行全程使用 conftest 之 in-memory SQLite
> （StaticPool），未改 repo 設定。

## 結論

1. **JN 報告的 6 個 retention 失敗已不復現，全庫零失敗已達成。**
   - `tests/test_retention.py` 單跑：**26 passed**（本包內重跑 8 次全綠）。
   - 全库 `pytest -q`：**573 passed / 0 failed**（2026-12-16 18:32 最终验证，exit 0）。
     本包執行期間全库測試數隨並發工作包成長：464 → 509 → 550 → 573，每次皆零失敗。
2. **無需改碼**：retention 相关檔案（router/service/test）最後修改時間為 17:12–17:20，
   早於 JN 文件（17:30）但晚於 JN 的 pytest 執行窗口；當前代碼＋測試已一致且全綠。
3. **根因判定（高confidence推論，無 git 歷史可 100% 確認）**：JN 的失敗執行發生在
   IN 工作包作者改寫 retention 档案的中间状态窗口（router/service 17:12、test 17:20）。
   「404 vs 400/200」形态與「PATCH/purge 未seed政策时回 404」一致；当前测试档已在需要
   400/200 断言的测试内显式调用 `ensure_default_policies(db_session)`（如
   test_invalid_delete_method_400 第 111 行），且 `svc.purge` 内部自带 seeding
   （app/services/retention.py:177）。JN 文件（17:30）引用的应是 17:20 修复前的旧执行结果。
4. 旁证：17:48 的 `.pytest_cache/v/cache/lastfailed`（全库执行产物）仅含
   `test_docker_run.py::test_missing_image_rejected`，**不含任何 retention 条目**
   → 17:48 时 retention 已全绿，且 17:20 后 retention 档案无人再改。

## 證據（実測輸出摘录）

### 1) retention 单跑＋组合＋顺序压力（全部 26/26）

```
$ env -u PYTHONPATH .venv/bin/python -m pytest tests/test_retention.py -q
26 passed, 1 warning in 3.11s        # 另含 2.22s / 3.49s / 2.29s / 2.35s / 1.99s / 4.48s / 3.11s 共 8 次

# 與共用 dependency_overrides 的档案组合（排除跨档污染）
$ pytest tests/test_retention.py tests/test_costguard_api.py tests/test_admin_ops.py tests/test_account.py -q
56 passed, 1 warning in 4.50s

# 顺序压力：retention 排在一堆 workpkg 档案之后
$ pytest tests/test_workpkg_ak.py tests/test_workpkg_co.py tests/test_workpkg_mf.py tests/test_workpkg_z.py tests/test_retention.py -q
119 passed, 1 warning in 10.25s

# 稳定性：单跑 x3
26 passed / 26 passed / 26 passed
```

### 2) 全库（本包期间 5 次，皆零失败；测试数因并发工作包而增长）

```
18:05–18:07  464 passed, 1 warning（x2，28.51s / 26.93s）
18:12        509 passed（收集数与通过数一致，nodeids 快取 467 为过期残留）
18:16–18:17  550 passed, 1 warning in 46.58s   EXIT=0
18:32        573 passed, 1 warning in 44.09s   ← 最终验证
```

### 3) 檔案 mtime 時序（無 git repo，以此重建时间线）

```
17:12:26  app/routers/retention.py, app/services/retention.py   ← IN 包改寫
17:15     app/models.py
17:20:19  tests/test_retention.py                                ← IN 包修复测试（显式 seeding）
17:30:29  docs/WORKPKG-JN.md                                     ← JN 报告 404/6 failed（引用旧执行）
17:43     app/main.py（docker_run router 挂载，JE 包）
17:48     .pytest_cache lastfailed：仅 docker_run 一条，无 retention → 17:48 已全绿
18:05+    本包验证开始
```

### 4) 代码审查（确认当前逻辑自洽，404 只在真不存在时出现）

- `app/routers/retention.py` `patch_policy`：仅当 `svc.get_policy(db, category) is None` 回 404；
  无效 `delete_method` 经 `ValueError` → 400。测试端先 `ensure_default_policies(db_session)` 再 PATCH。
- `svc.purge`（app/services/retention.py:177）：内部先 `ensure_default_policies(db)`，
  未知 category → `PurgeError` → 404；billing/非 purge_job → 400。与测试断言一致。
- `app/main.py:81` 挂载 `retention.router`（prefix `/v1/admin`）；路由表无重复/冲突
  （create_app 后 `/v1/admin` 路由枚举正常）。
- `tests/conftest.py`：in-memory SQLite（StaticPool）每测试新建；autouse 限流 monkeypatch
  （1000000/min）；`client` fixture teardown 清除所有 dependency_overrides → 无跨测试泄漏。

### 5) 期间观察到的其他工作包瞬时失败（与本包无关，均由其作者自行修复）

- 18:21 `tests/test_workpkg_md.py` 语法错误（`***` 红字伪影）→ 整库收集中断；MD 作者 18:23:31 修复。
- 18:26 全库 2 failed（test_workpkg_md.py，单独跑 8/8 绿 → 顺序瞬时）；18:28 2 failed
  （test_workpkg_mj.py，单独跑 13/13 绿）；18:30 1 failed（MD）；18:32 全库 573/573 绿。
- 印证 WORKPKG-IN.md §3/§5.8 记载的共享 tree 并发编辑模式：瞬时失败、重跑/作者修复即恢复。

## 未解決事項

1. **无 git 历史**：`/home/ubuntu/hwyuan/hwyuan-portal` 非 git repo，无法 diff 确认 17:20
   测试修复的具体改动内容；根因判定基于 mtime 时序＋失败形态＋lastfailed 快取之旁证
   （UNVERIFIED：高confidence推论）。建议后续工作包初始化 git repo 以便追溯。
2. **`.pytest_cache` 过期残留**：17:48 的 lastfailed 仍含 `test_docker_run.py::test_missing_image_rejected`
   （该测试当前 27/27 通过）；nodeids 快取 467 笔 vs 当前收集 573。属快取陈旧，非失败。
3. **`dev.db` 被测试触碰**：lifespan `Base.metadata.create_all(bind=engine)` 在 TestClient
   进入时会对默认 `sqlite:///./dev.db` 建表（dev.db mtime 18:16）。既有行为、非本包造成、
   不影响测试结果（测试请求走 override 的 in-memory session）；正式环境应如 main.py 注释
   改用 Alembic migration。
4. **JN 遗留 8 项未解决事项**（report status 状态机未闭环、worker hooks 记录型骨架、
   trust label 未接线、queue 内旧测试訊息、email SNS 订阅 PendingConfirmation 等）仍属
   原工作包范畴，本包未处理。
5. **并发工作包仍在新增测试**：本包验证期间测试数 464→573 持续增长；后续任何时刻的全库
   结果可能因新档案中间状态而瞬时波动（见证据 §5），验收时应以「重跑恢复」为判准。

## 驗收對照

| 验收项 | 状态 |
|---|---|
| test_retention.py 6 失败修复 | ✅ 不復現（26/26，8 次重跑全绿） |
| 全库零失败 | ✅ 573 passed / 0 failed（18:32，exit 0） |
| docs/WORKPKG-ME.md | ✅ 本档 |
| 不删档/不搬档/不写金钥 | ✅ 仅新增本档，未改任何码 |