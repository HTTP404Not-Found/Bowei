# WORKPKG-GE — BL-071：OpenCost 24h window 再驗

> 日期：2026-12-16（16:03–16:06 CST，08:03–08:06 UTC）
> KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 範圍：唯讀查詢（port-forward 與 API 代理）＋本檔（`docs/WORKPKG-GE.md`）；未修改叢集資源、未刪除或搬移任何檔案
> 對應條目：`docs/BACKLOG.md` BL-071（OpenCost 1h window 僅 1 列且成本極低，代表性不足 → 拉長 window 如 24h 複核）

## 一、結論

**24h window 目前無法取得有效資料：HTTP 200，但回傳 0 列、成本 $0（空物件），不能當作「24 小時成本為 0」。** 原因是叢集恢復後，OpenCost／監控體系的歷史資料僅回溯到 06:04–06:45 UTC，當下約只有 1.3–2 小時；查詢窗口一旦往前超出這段歷史（3h、6h、12h、24h、48h）就回傳空結果。

**EH 所述「1h 只有 1 列」在本次重測已不復現**：16:03 CST 查 1h 得 149 列／22 個 namespace，16:05 CST 長到 151 列；研判為恢復後資料尚未填滿時的短暫狀態，而非 OpenCost 持續只產生 1 列。

| 窗口 | 列數 | namespace 數 | 成本（USD） | OpenCost 標示窗口（UTC） | 判定 |
|---|---:|---:|---:|---|---|
| `1h` | 151 | 22 | $0.022160 | 2026-12-16 08:00–09:00 | 有效（本小時進行中） |
| `2h` | 168 | 22 | $0.145820 | 2026-12-16 07:00–09:00 | 有效（含進行中時段） |
| `3h` | 0 | 0 | $0.000000 | 06:00–09:00 | 空結果（歷史不足） |
| **`24h`** | **0** | **0** | **$0.000000** | **前一日 09:00–當日 09:00（換算）** | **空結果，無法驗收** |
| `today` | 175 | 25 | $0.170210 | 2026-12-16 00:00–24:00 | 有效，但實際僅涵蓋 06:04 UTC 之後 |
| `6h`／`12h`／`48h` 等 | 0 | 0 | $0.000000 | — | 皆空結果 |

- 24h 空回應本體：`{"code": 200, "data": [{}]}`（等同 `{"code":200,"data":[{}]}`，25 bytes）。
- 以有效窗口換算：2h 約 `$0.0729/hr`（`$0.145820 ÷ 2`，僅供參考，因含尚未結束的本小時）；`today` 的 `$0.170210` 也只反映 06:04 UTC 後約 2 小時，不是完整單日。
- OpenCost pod `opencost-7455db55d9-hh7gd`：2/2 Running，pod 起始 06:04:18 UTC，兩個容器各重啟 1 次（07:19:39 UTC 終止、07:21:15 UTC 重新啟動）。

## 二、實測證據

### 1. 直接以 port-forward 查 `/allocation?window=24h`

16:03:34 CST 執行 `kubectl port-forward -n opencost svc/opencost 19003:9003`，再 `GET /allocation?window=24h`：

```
HTTP/1.1 200 OK
Content-Type: application/json
Date: Wed, 16 Dec 2026 08:03:34 GMT
Content-Length: 25

{"code":200,"data":[{}]}
```

同時查 `window=1h`：HTTP 200、149 列、22 ns、總成本 $0.014040；`window=today`：HTTP 200、173 列、25 ns、總成本 $0.159880。1h 與 today 的數字隨後隨時間增加（見 §2 快照），符合「本小時／當日仍進行中」的預期。

### 2. 同一時間快照（2026-12-16T08:05:58Z）

以 API server service proxy 對同一支 OpenCost API 取樣（結果與 port-forward 相同；第一次 port-forward 連線在約 2 分鐘後出現 `lost connection to pod`，因此輔助掃描改用 `kubectl get --raw .../services/opencost:9003/proxy/...`）：

```
1h   rows=151 ns=22 total=$0.022160 window=08:00Z..09:00Z
2h   rows=168 ns=22 total=$0.145820 window=07:00Z..09:00Z
3h   rows=0   ns=0  total=$0.000000  body={"code": 200, "data": [{}]}
24h  rows=0   ns=0  total=$0.000000  body={"code": 200, "data": [{}]}
today rows=175 ns=25 total=$0.170210 window=00:00Z..24:00Z
```

### 3. 邊界與變體測試（皆 HTTP 200）

- `window=3h`、`4h`、`6h`、`12h`、`24h`、`48h`：全部 0 列、25 bytes 空結果。
- `window=24h&resolution=1h`、`window=24h&accumulate=true`、`window=24h&resolution=300`：全部相同空結果，排除參數造成差異。
- 分鐘級 window（`110m`、`120m`、`125m`、`130m`、`135m`、`140m`、`119m`）多回空結果或非 JSON 錯誤頁；OpenCost 以整點桶計算相對窗口，本次有效邊界落在 `1h`／`2h`，`3h` 起即空。`1h59m` 回應非 JSON，未納入結論。

### 4. 為何 24h 是空的（觀察＋判定）

- OpenCost 設定：`COLLECTOR_DATA_SOURCE_ENABLED=true`、`COLLECTOR_RESOLUTION_10M_RETENTION=36`、`1H_RETENTION=49`、`1D_RETENTION=15`；pod 無任何資料持久化 volume（僅 UI nginx config 與 service account token）。
- `PROMETHEUS_SERVER_ENDPOINT` 指向 `http://prometheus-server.prometheus-system.svc.cluster.local:80`，但叢集內實際 Prometheus service 是 `monitoring/kube-prometheus-stack-prometheus:9090`（`kubectl get svc -A` 無 `prometheus-server`、無 `prometheus-system` namespace）。此設定無法作為 24h 歷史的備援來源。
- 後端實際資料時間：OpenCost pod 06:04:18Z 建立、容器 07:21:15Z 重啟；Prometheus `prometheus_tsdb_head_min_time` 換算為 **2026-12-16T06:45:52Z**。也就是整個叢集可查歷史僅約 1.3–2 小時。
- 對照窗口邊界：`2h` 起始 07:00Z（晚於資料起點）→ 有資料；`3h` 起始 06:00Z（早於 06:04Z／06:45Z）→ 空；`24h` 起始前一日 09:00Z（遠早於資料起點）→ 空。此模式與「窗口涵蓋不到完整歷史即回空」一致。【推測】OpenCost 對小時桶要求完整覆蓋才輸出；`today` 仍能回傳資料的內部裁剪邏輯未進一步確認。

## 三、可重跑指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl get pods -n opencost
kubectl port-forward -n opencost svc/opencost 19003:9003 &
PF=$!
sleep 2
curl -sS -D - "http://localhost:19003/allocation?window=24h"
curl -sS "http://localhost:19003/allocation?window=1h"  | python3 -m json.tool | head
curl -sS "http://localhost:19003/allocation?window=2h"  | python3 -m json.tool | head
curl -sS "http://localhost:19003/allocation?window=today"
kill $PF
```

輔助（不開 port-forward，等價 API）：

```bash
kubectl get --raw "/api/v1/namespaces/opencost/services/opencost:9003/proxy/allocation?window=24h"
```

預期（2026-12-16 16:05 CST 當時）：`24h` 為 `{"code":200,"data":[{}]}`；`1h` 約 149–151 列；`2h` 約 168 列；`today` 約 173–175 列。

## 四、未解決事項

1. **BL-071 尚未完成最終驗收**：需要真的取得 24h 視窗的列數與成本。以目前狀態，最快需等 OpenCost 蒐集器連續運行滿 24 小時（最早約 **2026-12-17 06:04 UTC／14:04 CST**，且期間不能再重啟），或補上可回溯 24 小時的 Prometheus 資料源與持久化儲存後重測。
2. **`PROMETHEUS_SERVER_ENDPOINT` 疑似設定錯誤**：指向不存在的 `prometheus-server.prometheus-system`，實際 service 為 `monitoring/kube-prometheus-stack-prometheus`；即使修正，Prometheus 目前最舊樣本僅到 06:45:52Z，仍不足以回答 24h。此項屬設定變更，不在本包唯讀範圍，未動。
3. **OpenCost 無持久化 volume**：容器重啟（本次 07:21Z 已重啟）會使蒐集器資料重新累積；要穩定量測 24h，建議配置 PVC 或改接長期 Prometheus。
4. **EH 的「1h 1 列」無法重現**：本次 1h 為 149–151 列。若保留該觀察，建議在 BACKLOG 註明「恢復後短暫狀態、16:05 CST 已恢復正常」；本包依範圍限制未改 `docs/BACKLOG.md`。
5. **`today` 窗口口徑**：回應標示 00:00–24:00Z，實際只含 06:04Z 之後資料（成本 $0.170210）；不可拿來當完整單日成本。
