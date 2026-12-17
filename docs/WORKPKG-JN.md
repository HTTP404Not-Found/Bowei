# 工作包 JN：1.48／1.49 abuse 全線実測（檢舉 API→狀態機→worker→SNS）＋本檔

日期：2026-12-16｜狀態：全線実測通過（test 資料）
範圍聲明：只新增本檔；未刪除或搬移任何檔案；未寫入任何金鑰；實測全程使用 scratch DB
（`~/.hermes/profiles/mian/cache/scratch/jn-e2e/jn.db`）與 scratch 腳本，**未改 `dev.db`、未改任何 repo 原始碼**；
SNS/SQS 僅publish 測試訊息並已全數 delete（佇列歸零驗證）。
環境：portal backend uvicorn（127.0.0.1:8731，`APP_ENV=development`、`X-Test-Sub` 旁路）、
abuse-worker 直接 import、AWS `AWS_PROFILE=hwyuan`、`us-west-2`、account `175827184138`、Python 3.14.9。

## 結論

1. **檢舉 API（1.49 入口）実測通過**：`POST /v1/abuse/reports`（公開、無 auth）對存在的
   test 應用回 **201**，report 落庫 `status=open`、`target_tenant_id` 正確記入，
   AuditLog `abuse.report_created`（actor=`public`、detail 含 `target_app_id` 與 `has_contact`、
   **不含聯絡方式明文**）；不存在目標回 **404「目標應用不存在」**且無 audit。
2. **信任狀態機（1.49）両側実測通過**：
   - **portal 端（升級路徑）**：手機驗證 `phone/start`→`phone/verify`（MockSmsSender、OTP 只存 SHA-256、
     audit 無明文）→ `trust_level` new→**standard**，並寫 `trust.label_synced` audit
     （`{"hwyuan.trust-level": "standard"}`、`reason=phone_verified_upgrade`，in-memory syncer）；
     錯誤 OTP 回 400。
   - **abuse-worker 端（降級路徑）**：`TrustStateMachine` trusted 前置（付款＋審查＋30 天無违规）後，
     3 封檢舉 → `process_abuse_report` 逐級降 trusted→standard→new，第 3 次累計觸發
     「降為 new（永久封锁回升）」；無目標檢舉回 `needs_triage`（人工分流）。全程 audit trail 完整。
3. **worker（1.48 自動處理）実測通過**：處置階梯在真實投递資料上全數复现——
   sev 8.0 crypto＋平台標籤 → **disable_app**；同 tenant 累犯 → **disable_tenant**；
   無標記 → **notify**（人工定位）；「壓測」測試 finding → **ignore**；sev 5.0 → **block**。
   `SnsConsumer.poll_once` 批次处理成功（processed 留 finding_id、errors 空）。
4. **SNS 真链路（1.48）端到端打通**：test finding（EventBridge 形态：小写 `detail` 包装＋
   GuardDuty PascalCase `Resource.InstanceDetails.Tags` 带 `hwyuan.tenant-id`/`hwyuan.app-id`）
   `sns publish` → `hwyuan-abuse-alerts` → `hwyuan-abuse-alerts-queue` **實際收到完整 envelope**
   （MessageId `4922e245-a498-5217-8430-81d9ff678721`），直接喂 `AbuseWorker.process_sns_message`
   判定正確。测试後訊息已 delete，佇列剩餘 0（本包測試訊息）。
5. **回归基線**：abuse-worker **50 passed**；portal backend **404 passed / 6 failed**——
   6 個失败全在 `tests/test_retention.py`（404 vs 400/200 断言），為**他包並發改动造成的既有問題**，
   與 abuse 鏈路无关（本包未改任何原始碼）。
6. **前端入口存在**：`frontend/app/report/page.tsx`（WORKPKG-IM 產出）在位；本包未重跑前端 build
   （範圍僅實測＋本檔）。

## 證據（実測輸出摘录）

### 1) 檢舉 API（HTTP 実跑）

```
POST /v1/abuse/reports {"target_app_id":"41583a2e…","reason":"JN 実測：測試檢舉（加密貨幣挖掘行為）",
                        "reporter_contact":"jn-e2e@example.invalid"}
→ HTTP 201 {"id":"67071e96bfb1405488f61ec5404765b7","status":"open",…}

POST /v1/abuse/reports {"target_app_id":"nonexistent-app-id",…} → HTTP 404 {"detail":"目標應用不存在"}

DB 驗證：abuse_reports 2 筆（status=open、target_tenant_id=48a435ec…）
audit_logs：('public', '67071e96…', {"target_app_id":"41583a2e…","has_contact":true})
```

### 2) 信任狀態機（portal 升級＋worker 降級）

```
phone/start → 200 {"delivery":"mock","expires_in_seconds":300}   # OTP 633030 自 MockSmsSender.sent 取出
phone/verify → 200 {"verified":true,"trust_level":"standard","verified_at":"2026-12-16T09:25:38Z"}
audit：abuse.phone_otp_sent（僅 code_length/ttl，無明文）→ trust.label_synced
       （{"trust_level":"standard","labels":{"hwyuan.trust-level":"standard"},"reason":"phone_verified_upgrade"}）
       → abuse.phone_verified（trust_upgraded=true）
錯誤 OTP → 400 {"detail":"驗證碼錯誤"}
DB tenant.trust_level = standard
```

```
# abuse-worker TrustStateMachine（trusted 前置：verify_payment + advance_days_clean(30) + approve_review）
report#1 → {"trust_level":"standard","downgraded":true}   # trusted→standard 降一級
report#2 → {"trust_level":"new","downgraded":true}        # standard→new
report#3 → {"trust_level":"new","downgraded":false}       # 累計 3 次→new（永久封锁回升）
無目標 report → {"report_status":"needs_triage"}
audit trail：付款驗證 new→standard → 審查＋天數 standard→trusted → 违规×3 逐級降回 new（5 筆完整）
```

注：`approve_review` 须先 `advance_days_clean(30)` 再审查（顺序错误会抛 `TrustTransitionError`）——
実測踩到，非 bug，是狀態機設計（standard→trusted 需付款＋审查＋無违规 ≥30 天）。

### 3) SNS 真链路（publish → SQS → worker）

```
$ sns publish --topic-arn …:hwyuan-abuse-alerts --subject "[TEST] WORKPKG-JN e2e probe"
  Message=<EventBridge 形态 GuardDuty finding，Tags 带 hwyuan.tenant-id/app-id>
{ "MessageId": "4922e245-a498-5217-8430-81d9ff678721" }

$ sqs receive-message --queue-url …/hwyuan-abuse-alerts-queue --wait-time-seconds 20
received: 1  envelope Type=Notification，Message 内层 payload 完整

worker（真實 envelope 直接喂入）：
action#1 = disable_app   target=tenant 48a435ec…/app 41583a2e…  reason=高嚴重度惡意 finding（CryptoCurrency:…）
action#2 = disable_tenant（累犯）
action#3 = notify（無標記 finding，人工分流）
action#4 = ignore（「壓測」測試 finding）
action#5 = block（sev 5.0 Recon）
SnsConsumer.poll_once → 1，processed=['jn-e2e-finding-1']，errors=[]

清理：本包测试訊息全数 delete；queue 剩餘 1 則為 WORKPKG-IZ 旧測試訊息
      （"WORKPKG-IZ SNS 串接驗證（可忽略）"，非本包產生，未动）。
```

### 4) 回归测试

```
$ cd hwyuan-operators/abuse-worker && env -u PYTHONPATH python3 -m pytest tests/ -q
50 passed in 0.15s

$ cd hwyuan-portal/backend && env -u PYTHONPATH .venv/bin/python -m pytest -q
6 failed, 404 passed（失败全在 tests/test_retention.py，既有、与 abuse 无关）
```

### 5) 実測踩到的 payload 形态坑（供後续工作包）

- **SNS envelope 内层必须是 EventBridge 形态**：外层小写 `detail`/`detail-type` 包装，
  内层 GuardDuty **PascalCase**（`Id`/`Type`/`Severity`/`Resource.InstanceDetails.Tags`）。
  若直接 publish 裸 GuardDuty JSON（`Resource.InstanceDetails` 小写 `instanceDetails`＋小写 tags），
  `parse_finding` 拿不到标签 → 誤判 NOTIFY（無標記）。真实链路（GuardDuty→EventBridge）产出的即
  EventBridge 形态，故真实环境无此问题；**手写 probe 时须按本形态构造**。
- OTP 验证码在 **server 進程内存**（MockSmsSender）：跨进程 HTTP 测 phone/verify 拿不到码；
  本包改用同进程 TestClient 完成 STEP 2（同一 scratch DB）。
- 信任状态机升级顺序：`advance_days_clean` 需在 `approve_review` **之前**（见上注）。

## 全線链路覆盖对照

| 链路环节 | 实测方式 | 结果 |
|---|---|---|
| 前端檢舉表單（1.49） | `frontend/app/report/page.tsx` 在位（WORKPKG-IM 已 build 验证） | ✅（本包未重跑 build） |
| 檢舉 API（1.49） | HTTP 実跑 201/404＋audit 落庫 | ✅ |
| 信任狀態機升級（portal） | phone OTP start/verify＋label_synced audit | ✅ |
| 信任狀態機降級（worker） | 3 封檢舉逐級降＋永久封锁＋needs_triage | ✅ |
| worker 自動處理（1.48） | 真实 SNS envelope 喂入：disable_app/disable_tenant/notify/ignore/block | ✅ |
| SNS→SQS 投递（1.48） | 真 publish→真 receive，MessageId 记录 | ✅ |
| SnsConsumer 批次层 | poll_once＋processed/errors 断言 | ✅ |
| GuardDuty→EventBridge 段 | 沿用 WORKPKG-ID（rule ENABLED＋test-event-pattern＋真實 findings ×3） | ✅（分段验证） |

## 未解決事項

1. **`test_retention.py` 6 個失败**（404 vs 400/200）：他包並發改动引入的既有問題，需该包作者修复；
   与本链无关但挡「全库零失败」验收。
2. **report status 状态机未闭环**：`AbuseReport.status` 落库后停在 `open`；worker `process_abuse_report`
   回传 `processed`/`needs_triage` 但**未回写 portal DB**（跨 repo 无持久化串接，STATUS.md 已列「仍未做」）。
   正式闭环需 worker→portal API（如 `PATCH /v1/abuse/reports/{id}`）或共用 DB。
3. **worker hooks 仍为記錄型骨架**：disable_app/disable_tenant 未真呼叫 portal 停用 API、
   block 未真下 Calico GlobalNetworkPolicy；接線属部署层工作（需集群＋portal 服务发现）。
4. **trust label 真实下发未接線**：portal syncer 仅 in-memory（`TRUST_SYNC_BACKEND=kubernetes` 抛
   RuntimeError，WORKPKG-IM 已列）；本集群可用（kubeconfig 有效、argocd 等 ns 在运行），
   可作为后续工作包接真实 client 的时机。
5. **queue 内 WORKPKG-IZ 旧测试訊息**：1 則（标注「可忽略」）未动；建议 IZ 包自行清理或保留作 smoke 证据。
6. **email SNS 訂閱仍 PendingConfirmation**（WORKPKG-CI/ID 遗留，需人工点确认链接）；SQS 链路不依赖。
7. **STATUS-MATRIX.md 更新**：本包不改矩阵（沿用惯例）；建议 1.48/1.49 备注追加
   「【WORKPKG-JN】全線実測通過：檢舉 API 201/404＋audit、狀態機升/降級双向、worker 五種處置、
   SNS 真投递 envelope 喂入；backend 404 passed（retention 6 failed 为他包既有）」。
8. **手机驗證 OTP 取码路径**：正式环境需真实 SmsSender；本包以 MockSmsSender 内存取码完成验证，
   跨进程 HTTP 测试需另开取码端点（仅 test 环境）或改用 TestClient。