# 工作包 Z：2.3 濫用防護進階／1.11a 儲存與映像大小上限／1.47 金流串接——後端實作＋測試

> 產生日期：2026-12-16。依據：`plan/docs/tasks.md`（2.3 DoD 行 306–307、1.11a DoD 行 128–129、1.47 DoD 行 240–241）、`docs/evaluations/phase2-remaining.md` §1（2.3 設計草案）。
> 範圍聲明：只寫 `hwyuan-portal/backend/` 與本檔；未寫前端、未寫 `hwyuan-gitops`、未改 STATUS-MATRIX.md；未呼叫 aws CLI／kubectl（Lab 憑證已撤、叢集 API timeout）；未寫入任何金鑰／密碼／權杖；**未真接外部金流**（全域規則）。
> 測試基線：本包前 240 passed → 本包後 **267 passed**（新增 27 個測試，舊測試零破壞）。重現：`cd hwyuan-portal/backend && .venv/bin/python -m pytest -q`。

## 一、任務 2.3 濫用防護進階

**DoD 原文**（tasks.md:306–307）：「手機驗證、高風險映像清單、出網流量異常告警、CPU 長時間滿載告警」

| DoD 項目 | 後端落點 | 測試 |
|---|---|---|
| 高風險映像清單 | `data/abuse.yaml`（deny list 設定檔）＋ `app/services/abuse.py`（比對：不區分大小寫子字串）＋ `GET /v1/abuse/high-risk-images`（查詢 API）＋ `POST /v1/abuse/check-image`（部署精靈 pre-check）＋ `POST /v1/apps` 擋線（命中回 403＋寫 `app.create_blocked_high_risk_image` AuditLog） | 4 個（比對、清單 API、check API、部署擋線＋audit） |
| 出網流量異常告警 | `evaluate_egress`：單租戶每小時出網 GiB ＞ 門檻（`data/abuse.yaml`，預設 100【推定】）→ 告警＋寫 `abuse.alert_raised` AuditLog；API `POST /v1/abuse/alerts/check`（metric=egress） | 3 個（超過告警＋audit、未超過靜默、API） |
| CPU 長時間滿載告警 | `evaluate_cpu`：使用率 ≥ 90% **且** 持續 ≥ 30 分鐘才告警（單點滿載不告警，避免合法 batch 誤報）；API 同上（metric=cpu，duration_minutes 必填，缺省回 422） | 2 個（持續性邏輯、API 必填參數） |
| 手機驗證 | OTP skeleton：`POST /v1/account/verification/phone/start`（產生 6 位碼、**只存 SHA-256 雜湊**入庫 `phone_verifications`、经 `SmsSender` 送達）＋ `POST .../phone/verify`（过期／錯誤／鎖定；成功 → `verified_at` 落章、TrustLevel new→standard、寫 `abuse.phone_verified` AuditLog）。**不真送 SMS**：預設 `MockSmsSender`（記憶體記錄）；真實供應商待 1.47 同批確認【待確認】 | 6 個（送達＋雜湊入庫＋audit 不含明文、成功升級信任、錯誤碼累計、過期拒絕、鎖定、格式拒絕） |

**新增／修改檔案**：
- 新增：`data/abuse.yaml`、`app/services/abuse.py`、`tests/test_workpkg_z.py`（2.3 部分 15 個測試）
- 修改：`app/models.py`（+`PhoneVerification` 表）、`app/schemas.py`（+驗證／告警／清單 schema）、`app/routers/abuse.py`（原僅 1 個檢舉端點 → 6 個端點，新增 `verification_router`）、`app/main.py`（+`abuse.verification_router`）、`app/routers/apps.py`（建立應用時高風險映像擋線）

## 二、任務 1.11a 儲存與映像大小上限

**DoD 原文**（tasks.md:128–129）：「根磁碟大小與 kubelet eviction 門檻定案；LimitRange 預設 ephemeral-storage requests／limits；超過方案映像大小上限時部署精靈拒絕或導向專屬節點；寫爆 ephemeral storage 的 Pod 被驅逐而節點不進入 DiskPressure」

| DoD 項目 | 落點 | 狀態 |
|---|---|---|
| 超過方案映像大小上限時部署精靈拒絕 | `POST /v1/quotas/check`（kind=image，超過回 **422**）＋ `POST /v1/apps` 帶 `image_size_mb` 時直接拒絕（422）；上限來源 `data/plans.yaml` 既有 `image_max_size_mb` | **後端已實作**（3 個測試） |
| 卷大小上限验証 | `data/plans.yaml` 新增 `volume_max_size_gib`（6 方案：mini 5／std 20／pro 100／dedicated 250，**【推定】值待確認**）；`plans_data.py` 可選欄位验証（int>0）＋ `Plans.volume_max_size_gib()`；`POST /v1/quotas/check`（kind=volume，超過回 422） | **後端已實作**（3 個測試） |
| 根磁碟大小與 kubelet eviction 門檻定案 | 叢集層（節點磁碟、kubelet 參數）屬 `hwyuan-infra`／gitops 范疇 | **未做**（範圍外） |
| LimitRange 預設 ephemeral-storage requests／limits | `plans.yaml` 的 `limits` 模板目前只有 cpu/memory；ephemeral-storage 需同時改 gitops 的 LimitRange 渲染 | **未做**（範圍外；後端 schema 已預留可加欄位） |
| 寫爆 ephemeral storage 的 Pod 被驅逐而節點不進入 DiskPressure | 需實際叢集演練 | **未做**（範圍外，且 Lab 叢集不可用） |

**新增／修改檔案**：
- 新增：`app/services/quotas.py`、`app/routers/quotas.py`
- 修改：`data/plans.yaml`（+`volume_max_size_gib`×6＋欄位說明）、`app/services/plans_data.py`（可選欄位验証＋facade helper＋docstring）、`app/schemas.py`（`AppCreate.image_size_mb`、`PlanLimitsOut`、`QuotaCheck*`）、`app/main.py`（+quotas router）、`app/routers/apps.py`（映像大小 422 挡線）

## 三、任務 1.47 金流串接

**DoD 原文**（tasks.md:240–241）：「儲值成功後回呼入帳；退款與失敗流程有紀錄」`[待確認服務商]`

| DoD 項目 | 落點 | 測試 |
|---|---|---|
| 儲值成功後回呼入帳 | `POST /v1/billing/checkout`（建立結帳，回 `checkout_url`）→ `POST /v1/billing/webhook`（公開端點，服務層 HMAC-SHA256 驗章 → 錢包入帳 → `billing.webhook_credited` AuditLog；`event_id` 冪等，重複送達不再入帳） | 2 個（checkout＋webhook 入帳含冪等） |
| 退款有紀錄 | `process_refund`：訂單归属核对 → 餘額够扣 → `provider.refund`（累計不超過訂單金額、僅已付款訂單）→ 錢包扣除 → `billing.refund_processed` AuditLog（含 reason）；API `POST /v1/billing/refund` | 3 個（退款扣款＋audit、超餘額拒絕、未付款拒絕） |
| 失敗流程有紀錄 | `process_webhook` 任何失敗（驗章／未知訂單／金額不符／租戶不存在）先寫 `billing.webhook_failed` AuditLog（含 reason）再擲錯；API 回 400 | 1 個（假簽章 400＋失敗 audit） |

**Provider 介面**（`app/services/payments.py`）：`PaymentProvider` Protocol 扩充為三方法 `create_checkout`／`verify_webhook`／**`refund`**；`MockProvider` 沙箱模擬（簽章密鑰 execution-time 隨機產生、**不落盤不進版控**）；`set_payment_provider`／`get_payment_provider` 注入點（未注入時延遲建立 MockProvider）。

**金流商選擇保留給使用者決定**（DoD 標記 `[待確認服務商]`）：本包**未接任何真實廠商**；未來替換只需實作同 Protocol。`docs/evaluations/payment-provider.md` 存在但本包未讀（見未解決事項）。

**新增／修改檔案**：
- 修改：`app/services/payments.py`（+`RefundResult`、`refund`、`get_order`、`process_refund`、失敗記錄、provider 注入）、`app/routers/billing.py`（stub topup 保留；+checkout／webhook／refund 三路由）、`app/schemas.py`（+`Checkout*`／`Webhook*`／`Refund*`）

## 四、測試匯總

- 新增 `tests/test_workpkg_z.py`：**27 個測試**（2.3：15、1.11a：6、1.47：6），全過。
- 全庫：240 → **267 passed**（1 warning 為既有 Starlette httpx deprecation，與本包無關）。
- 測試基建沿用 `conftest.py`（in-memory SQLite、`X-Test-Sub` 旁路、限流 monkeypatch）；provider／SMS sender 均以 fixture 注入獨立實例，測試後重設，不跨測試污染。

## 五、未解決事項

1. **金流服務商未選**（1.47 `[待確認服務商]`）：`docs/evaluations/payment-provider.md` 本包未讀；真實 provider 實作、正式環境 webhook 端點 security（IP _allowlist／mTLS）留待決定後補。
2. **告警門檻為【推定】值**（出網 100 GiB/h、CPU 90%/30min、OTP 6 碼/300s/5 次）：需與營運定案；正式告警鏈（CloudWatch/PrometheusRule → SNS）屬 gitops，不在後端。
3. **高風險映像清單比對可繞**：子字串比對僅為 skeleton；正式准入需 Kyverno／image-inspector 以 digest 比對（`phase2-remaining.md` §1.5 已列）；清單初始內容需法遵／營運共同定案。
4. **OTP 供應商與費率待定**：`SmsSender` 介面已預留真實供應商實作點；簡訊在 us-west-2 送達率【未實測】。驗證碼雜湊演算法為 SHA-256（無 salt；OTP 短生命週期下可接受，正式環境可加 HMAC pepper）。
5. **手機驗證信任聯動僅到 new→standard**：完整「付款驗證後升級＋namespace 信任標籤」屬 1.49（連動 1.19a），本包未做。
6. **1.11a 叢集層三項未做**（根磁碟／eviction 門檻、LimitRange ephemeral-storage、寫爆驱逐演練）：屬 `hwyuan-infra`／gitops 與實機演練，範圍外。
7. **`volume_max_size_gib` 數值【推定】**（5/20/100/250 GiB）：待方案定價（3.10）一併定案。
8. **`POST /v1/billing/topup` 直接入帳 stub 保留未動**：避免破壞既有測試；正式環境應下線或改為只建立 checkout。
9. **webhook 端點為公開**：安全性完全依赖服務層驗章；無 rate-limit 例外設定（沿用全域 middleware）。
10. **未跑 alembic 迁移**：`PhoneVerification` 表靠 lifespan `create_all`（development 慣例）；正式環境需补 migration（既有任務已註明生產用 Alembic）。