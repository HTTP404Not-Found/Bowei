# abuse-worker（任務 1.48 / 1.49）STATUS

## 狀態：核心邏輯與單元測試完成 ✅

實作內容（Python 3.14，純邏輯＋mock，不連真實 AWS）：

| 檔案 | 內容 |
|---|---|
| `abuse_worker/findings.py` | GuardDuty finding 解析（SNS→EventBridge→finding 三層剝皮；tenant/app 由 `Resource.InstanceDetails.Tags` 的 `hwyuan.tenant-id` / `hwyuan.app-id` 定位）；`classify_finding` 判定自動處置：測試 finding（壓測／電話）→ IGNORE、無標記／PenTest／低嚴重度 → NOTIFY、4.0–6.9 → BLOCK（隔離出站）、≥7.0 惡意類型（Trojan/Crypto/Backdoor/Botnet）→ DISABLE_APP（累犯 → DISABLE_TENANT） |
| `abuse_worker/trust.py` | `TrustStateMachine`：new→standard（付款驗證）、standard→trusted（付款驗證＋管理員審查＋無违规 ≥30 天）；违规逐級降級、累计 ≥3 次或 permanent → 降為 new 且不再自動回升；`review_new_tenant_request`：new 租戶只能最小方案、不能 TCP/UDP 埠、不能專屬節點；所有變更寫入 audit log |
| `abuse_worker/worker.py` | `AbuseWorker`：`process_sns_message`（SNS 訊息→判定→執行注入 hook：notify/block/disable_app/disable_tenant；停用 tenant 同時永久下調信任分級）、`process_abuse_report`（檢舉 intake→违规累計→自動下調 trust_level；無目標 → needs_triage） |
| `tests/fixtures.py` | 「壓測」「電話」測試 finding fixture＋真實 finding fixture（加密貨幣挖掘、对外掃描、低嚴重度、PenTest、無標記） |
| `tests/test_abuse_worker.py` | 28 個單元測試全過 |

## 測試覆蓋

finding 解析（tags 定位、SNS envelope）、處置判定（壓測／電話 IGNORE、高嚴重度停用 app、累犯停用 tenant、中嚴重度封堵、低嚴重度與 PenTest 通知、無標記人工分流）、worker hook 執行與违规累計、停用 tenant 永久降級、信任狀態機（付款升級、審查升級、逐級降級、永久降級封鎖回升、audit log）、new 租戶三項限制審查、檢舉自動下調與分流。

## 未做（超出本任務範圍）

- 真实 SNS subscription／SQS consumer 常駐进程、Calico GlobalNetworkPolicy 下發、app 停用 API 呼叫（由呼叫端注入 hook 實作；本元件提供判定與流程與 consumer 接線層，見下）。
- 与 portal DB（tenants/apps/abuse_reports/audit_logs）的持久化串接。
- trusted 升級天數（30 天）与违规降級門檻（3 次）為示例值，正式值待確認。

## 2026-12-16 工作包 K 更新（1.48 接線）

新增模块（既有檔未改）：

| 檔案 | 內容 |
|---|---|
| `abuse_worker/sns_consumer.py` | 1.48 接線層：`SnsConsumer`（可注入 `receive(max) -> list[dict]`，真实部署走 SQS Long Polling／SNS subscription；批次处理、单笔坏訊息隔離到 `errors` 不中斷批次、`processed` 留 finding_id 軌跡）＋ `build_wired_worker(...)`（四个副作用 hook 預綁記錄型骨架，呼叫端換成 SNS 通知／Calico 下發／portal 停用 API） |
| `tests/test_sns_consumer.py` | 5 个新测试：hook 接線、批次处理＋disable_app 執行、坏訊息隔離、run_forever 收斂、「壓測」finding 走完整路径 IGNORE 不誤停 |

測試：33 passed（原 28＋新 5），`pytest -q` 全過。

接線位置（既有）：EventBridge `hwyuan-guardduty-to-sns` → SNS `hwyuan-platform-alerts` → 本 consumer；檢舉進口為 portal backend `POST /v1/abuse/reports`（`app/routers/abuse.py`，AbuseReport 模型），其 `process_abuse_report` 已对应。

仍未做（需真实环境）：SQS/SNS 真实 subscription 与 visibility timeout／ACK 处理、Calico GlobalNetworkPolicy 实际下發、portal 停用 API 呼叫、DB 持久化。

## 2026-12-16 工作包 BJ 更新（1.48 补测试／1.49 信任分级回归）

新增／改動（未刪除或搬移任何檔案）：

| 檔案 | 內容 |
|---|---|
| `abuse_worker/trust.py`（改動） | 新增 `TRUST_LABEL_KEY`（值＝namespace 信任标签键）与 `namespace_trust_labels(level)`：把 TrustLevel 转成可下发的 namespace labels dict（new→standard 键值对、trusted 同理），供 1.19a 标签联动；只产生内容、不碰集群，实际下发由呼叫端执行 |
| `abuse_worker/__init__.py`（改動） | 导出 `TRUST_LABEL_KEY`、`namespace_trust_labels` |
| `tests/test_sns_consumer_more.py`（新檔） | 7 個 SNS consumer 补测试：累犯升级 DISABLE_TENANT、混合批次各严重度分别处置、有状态 receive 跨 poll 清空队列、block hook 收到目标且违规累计、无标记 finding 只通知不副作用 |
| `tests/test_trust_flow.py`（新檔） | 10 個信任分級回归：new→standard（付款验证）、standard→trusted（付款＋审查＋无违规 ≥30 天）、违规逐級降级、累计 ≥3 次降为 new 且永久封锁回升、`review_new_tenant_request` 三项限制（最小方案／无 TCP-UDP 埠／无专属节点）、`namespace_trust_labels` 三种 level 输出、audit log 轨迹 |

測試：50 passed（原 33＋新 17），`pytest -q` 全過。

已知環境備註：`tests/fixtures.py` 與 `tests/fixtures/` 目录（billing-worker 侧）在合并跑时曾因 namespace package 解析冲突；以干净 shell（无 PYTHONPATH 污染）跑全组件 277 passed，无残留问题。

仍未做：与 portal DB 持久化串接、Calico 实际下發、trusted 天数（30）与违规门槛（3）正式值确认（示例值）。
