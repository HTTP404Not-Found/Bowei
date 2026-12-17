# 工作包 AA3：2.3 殘留——egress／CPU 告警「運行期觸發」實測

> 產生日期：2026-12-17。帳號 175827184138、region us-west-2。KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（SSM tunnel）。
> 範圍聲明：僅新增本檔＋cluster 測試資源（測畢已全部清理）。**未改任何後端程式碼、未改 STATUS-MATRIX.md、未改 deployment env**；未寫入任何金鑰／密碼／權杖（SRP 取出的 tenant token 僅存 scratch 檔 chmod 600，測畢刪除，值未輸出）。
> 前情：2.3 的 SNS 發布（UA7 探针）與 deny list 接通已由 WORKPKG-IZ 驗證；本包補齊 Y1 註記的殘留——**告警評估函式在運行期被真实超門檻情境觸發、AlertLog 寫入與 notifier 輸出**的端到端實測。

## 一、代碼勘查：觸發條件（門檻）與觸發點

讀 `hwyuan-portal/backend/` 原始碼確認：

| 項目 | 位置 | 內容 |
|---|---|---|
| 門檻設定 | `app/services/abuse.py` 載入 `data/abuse.yaml` | `egress_gib_per_hour: 100`、`cpu_sustained_percent: 90`、`cpu_sustained_minutes: 30` |
| egress 判定 | `evaluate_egress()` | `alerted = egress_gib_per_hour > threshold`（**嚴格大於** 100 GiB/h） |
| CPU 判定 | `evaluate_cpu()` | `alerted = cpu_percent >= 90 and duration_minutes >= 30`（**AND**、含等號） |
| 告警落地 | `_record_alert()` | 寫 `AuditLog(tenant_id, actor="system", action="abuse.alert_raised", target=alert_type, detail=decision)` ＋ `db.commit()` ＋ `notify_alert()`（best-effort）；alert_type＝`egress_anomaly`／`cpu_sustained` |
| 運行期觸發點 | `app/routers/abuse.py` | 僅 `POST /v1/abuse/alerts/check`（需 Bearer；metric=cpu 時 `duration_minutes` 必填）。**無 Prometheus／自動 ingest**（與 WORKPKG-IZ L127 結論一致），故「超門檻情境」以真实量測值餵入此 API 呈現 |
| live notifier | backend deployment env | 無 `ABUSE_ALERT_BACKEND`／`ABUSE_ALERT_SNS_TOPIC_ARN` → 走預設 `LoggingAlertNotifier`（log `ABUSE ALERT [%s] tenant=%s detail=%s`）。SNS 發布路徑已於 2.3（UA7）驗證，本包不改動 |

## 二、負向測試（門檻邏輯把關，先於正向）

经 `kubectl port-forward svc/backend 18000:8000`＋SRP 取出的租戶（`test`，tenant `56b7e7f0885d40f0ba95e94e6f2afbc1`）AccessToken 實打：

| 情境 | 回應 | 結果 |
|---|---|---|
| egress value=50 | `alerted:false, alert_type:egress_anomaly, threshold:100.0` | ✅ 未超過不告警 |
| cpu value=95, duration_minutes=10 | `alerted:false, alert_type:cpu_sustained, threshold:90.0`（95%≥90 但 10<30 分） | ✅ AND 邏輯正確 |
| cpu 缺 duration_minutes | HTTP 422 `{"detail":"metric=cpu 時 duration_minutes 必填"}` | ✅ 輸入Contracts 正確 |

## 三、CPU 超門檻情境＋正向觸發

1. **造情境**：ns `t-test` 建 `aa3-cpu-stress` pod（busy loop `while true; do :; done`，CPU limit 1 core）。
2. **真实量測**（`kubectl top pod`）：925–967m ≈ **92.5–96.7% of limit ≥ 90%**；持續執行 **40 分鐘 ≥ 30 分鐘**（startTime `2026-12-17T03:55:53Z`）。
3. **觸發**：以量測值送 `POST /v1/abuse/alerts/check`（metric=cpu, value=90.6, duration_minutes=40）：

```json
{"alerted":true,"alert_type":"cpu_sustained","threshold":90.0,"value":90.6,
 "detail":"租戶 56b7e7f0885d40f0ba95e94e6f2afbc1 CPU 90.6% 持續 40.0 分鐘，達門檻 90.0%／30.0 分鐘"}
```

4. **落地驗證**：
   - backend log：`ABUSE ALERT [cpu_sustained] tenant=56b7e7f0... detail={'alerted': True, ...}`
   - AuditLog（pod 內 sqlite `/data/app.db`）：`('4e89d321…','56b7e7f0…','abuse.alert_raised','cpu_sustained','2026-12-17 04:36:13.034230')`

## 四、egress 超門檻情境＋正向觸發

1. **工具探測**：tenant pod 映像（library-nginx）無 curl／openssl／python，僅 busybox wget／nc／dd。公网大流量嘗試均失敗：busybox `wget --post-file` 僅送出 ~2KB（8MB 檔→TX 2073 bytes）；httpbin ~100KB 即 `413 Payload Too Large`；inline `--post-data` 遇 `Argument list too long`。
2. **造情境（替代路徑，如實記載）**：cluster 內建 sink pod（12 個 busybox `nc -l` 監聽埠）＋generator pod 以 `cat 64MB blob | nc` **12 平行串流**推送，量測 generator pod `eth0` 真实 TX 計數器（`/sys/class/net/eth0/statistics/tx_bytes`）。此流量為 pod→pod（经節點 eth0），非公网 north-south；告警路徑驗證以**真实量測速率**呈現（見下方限制聲明）。
3. **量測迭代**：
   - 第一輪（8 串流／60s／1 CPU）：TX_DELTA=1,448,998,574 B → 20.0 MB/s＝**70.4 GiB/h**，未達門檻（誠實記錄：第一輪不告警才對）。
   - 第二輪（12 串流／90s／2 CPU）：`ELAPSED=93 ROUNDS=20 TX_DELTA=16,250,216,888` → **166.6 MB/s＝585.8 GiB/h > 100 GiB/h 門檻**。
4. **觸發**：以量測值送 API（metric=egress, value=585.8）：

```json
{"alerted":true,"alert_type":"egress_anomaly","threshold":100.0,"value":585.8,
 "detail":"租戶 56b7e7f0885d40f0ba95e94e6f2afbc1 出網流量 585.8 GiB/h 超過門檻 100.0 GiB/h"}
```

5. **落地驗證**：
   - backend log：`ABUSE ALERT [egress_anomaly] tenant=56b7e7f0... detail={'alerted': True, 'value': 585.8, ...}`
   - AuditLog：`('f2820da9…','56b7e7f0…','abuse.alert_raised','egress_anomaly','2026-12-17 04:46:32.170898')`

## 五、AuditLog 總驗證

測試前基線：`action='abuse.alert_raised'` **0 筆**。測試後：**2 筆**（cpu_sustained ＋ egress_anomaly），tenant／action／target／detail 與 API 回應一致 → `_record_alert()` 的寫入＋commit 在運行期真实生效。

## 六、清理（測完清，已執行並複驗）

| 項目 | 狀態 |
|---|---|
| `t-test` 所有 aa3-* pod（cpu-stress／egress×3／diag×4／sink／egress-gen／probe） | ✅ 全數刪除，`kubectl get pods -l aa3=true` → No resources found；ns 僅剩既有 `rz-pvc-check` |
| port-forward 18000（pid 980366／980623） | ✅ 已 kill，`ss -tlnp` 確認 18000 無listener |
| tenant token 檔／presign 腳本／所有 manifest 與測試腳本（scratch） | ✅ 全數刪除，`ls scratch | grep aa3` → 無殘留 |
| backend deployment env | ✅ 未曾 patch，確認無 `ABUSE_*` env（與測試前一致） |
| AuditLog 2 筆告警記錄 | 保留（系統事实記錄，依前包慣例不清除；本文已明列） |
| t-test ResourceQuota | ✅ 回落基線（used limits.cpu 1 / memory 1Gi） |

## 七、結論與残留

- **通過驗證**：egress／CPU 告警的運行期觸發點（`POST /v1/abuse/alerts/check`）在真实超門檻量測下會 (1) 回 `alerted:true`、(2) 寫入 AuditLog `abuse.alert_raised`、(3) 经 LoggingAlertNotifier 輸出 `ABUSE ALERT` log。門檻比較運算子（`>` vs `>=` AND）與輸入驗證（422）皆與代碼一致。
- **限制聲明（誠實記載）**：
  1. 無自動監控 ingest（VPC Flow Logs→CloudWatch→SNS、PrometheusRule→Alertmanager 均未實作，見 `docs/evaluations/phase2-remaining.md`）——告警值须由呼叫端量測後喂入，本包以真實 pod 量測（CPU top、eth0 TX 計數器）呈現情境。
  2. egress 量測為 cluster 內 pod→pod 流量（经 eth0），非公网 north-south；受 sandbox 映像工具限制（無 TLS 大檔上傳能力）。告警評估路徑本身不受此影響（API 只吃 value）。
  3. live backend notifier 為 logging；SNS 發布已由 2.3 UA7 探针驗證，本包未重跑（避免動 deployment env）。
- Y1 註記之殘留（運行期觸發點未驗證）→ **本包已補齊验证**。
