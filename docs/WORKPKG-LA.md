# WORKPKG-LA — 任務 2.25 実作：狀態頁健康檢查工具（讀 FINAL-URLS 23 端點）

> 日期：2026-12-16｜依據：STATUS-MATRIX.md 第 2.25 列（SLA、支援與狀態頁）、`docs/ops/sla-and-status.md`（草稿 v0.1-draft）、`docs/FINAL-URLS.md`（23 端點量測總表）。
> 限制遵守：僅新增檔案，未刪除或搬移任何檔案；未改 STATUS-MATRIX.md、docs/INDEX.md、`sla-and-status.md` 本文、`site/status.html`；未執行任何 AWS／叢集／apply 操作；未寫入任何金鑰。

## 一、結論

| 項目 | 狀態 | 證據 |
|---|---|---|
| 狀態頁健康檢查 script | 🟢 完成 | `hwyuan-site/tools/status_check.py`（純標準庫、無金鑰、唯讀探測） |
| 陽春 HTML 狀態報告 | 🟢 完成 | `hwyuan-site/site/status-report.html`（實跑産生之静态快照，內嵌樣式、noindex）＋ `status-report.json`（機器可讀結果） |
| 23 端點實測 | 🟢 全數健康 | 2026-12-16 17:38 CST 實跑：23/23 🟢（健康 23、非預期 0、不可達 0），exit code 0 |
| SLA 數字拍板 | ⚪ 未做（不在本包範圍） | `sla-and-status.md` 之 SLA 比例、支援時限仍為【推定】，待 owner 拍板（pending-decisions A 類） |
| `status.hwyuan.uk` 正式網域／CloudFront | ⚪ 未做 | Learner Lab 無法建 CloudFront（decisions.md 既有結論）；本包以 repo 内静态報告＋可重跑 script 替代 |

## 二、做了什麼

### 1. 新增 `hwyuan-site/tools/status_check.py`

- 端點清單：`docs/FINAL-URLS.md` 之 **23 個**——§2 網域端點 5 個（#1–#5）＋§3 NodePort 16 組（4 節點 × 30080/30081/30082/30090）＋§4 LB DNS 直連 2 個（#22–#23）。
- 「預期狀態碼」直接沿用 FINAL-URLS 的量測結論（如設計行為不算故障）：
  - console `/api/` → **308**（導向無尾斜線）；admin → **302**（Cognito OAuth）；HTTP whoami → **301**（HTTPS 轉址）；NLB DNS 直連 → **404**（無 SNI/Host 匹配之預設回應）。
  - 其餘 → 200。實際代碼符合預期判 🟢；可達但非預期判 🟡 Degraded；連線失敗判 🔴 Down。
- 實作細節：Python 3 標準庫（urllib＋ThreadPoolExecutor，預設 8 並行）；不跟隨轉址（取第一跳）；connect timeout 5s／max 15s；TLS 驗證关闭（對應 FINAL-URLS 之 `curl -sk`）；User-Agent 標明 `hwyuan-status-check/1.0 (WORKPKG-LA)`。
- 輸出：stdout 表格＋`--json-out`（JSON）＋`--html-out`（獨立 HTML，內嵌樣式、不依賴 site.css）；exit code 0／1／2 分別對應全健康／有非預期／有不可達，可直接接排程告警。
- 用法：`python3 hwyuan-site/tools/status_check.py --json-out … --html-out …`；節點公網 IP 於 Lab 重設後變動時，只需更新 script 頂部 `_NODES` 清單（註解已標明）。

### 2. 新增 `hwyuan-site/site/status-report.html` ＋ `status-report.json`（實跑産物）

- 2026-12-16 17:38 CST 實跑結果：**23/23 🟢 Operational**。代表性量測：console 200（651ms）、admin 302（566ms）、whoami.apps HTTPS 200（743ms）、ALB 直連 200、NLB 直連 404（如設計）、16 組 NodePort 全 200（348–396ms）。
- 定位為**静态快照報告**（頁尾已標明非即時監控）；要更新即重跑 script 覆寫同兩檔。

### 3. 與既有 2.25 産物的關係（未改動任何既有檔）

| 既有檔案 | 本包處理 |
|---|---|
| `docs/ops/sla-and-status.md`（草稿，含 §5 狀態頁設計、§6 實作現況） | 未改本文。§6 表「公開狀態頁 ❌ 無實作」之差距，本包以「repo 内可重跑健康檢查＋静态報告」補上最小可行版；正式 `status.hwyuan.uk`＋訂閱仍待拍板 |
| `hwyuan-site/site/status.html`（靜態示範頁） | 未改。其元件清單為示意；本包報告為**實測**數據，互補不衝突 |
| `docs/FINAL-URLS.md` | 未改。本包端點清單、預期代碼全部對照該檔 |

## 三、證據（實跑輸出摘要）

```
hwyuan Cloud 端點健康檢查 — 2026-12-16 17:38:29 UTC+08:00
總結：🟢 Operational（全數健康或如設計）（23 端點：健康 23、非預期 0、不可達 0）
  1  🟢 200  651ms  console                        https://console.hwyuan.uk/
  2  🟢 308  646ms  console /api/                  https://console.hwyuan.uk/api/
  3  🟢 302  566ms  admin                          https://admin.hwyuan.uk/
  4  🟢 200  743ms  whoami.apps (HTTPS)            https://whoami.apps.hwyuan.uk/
  5  🟢 301  550ms  whoami.apps (HTTP)             http://whoami.apps.hwyuan.uk/
 22  🟢 200  558ms  ALB DNS 直連
 23  🟢 404  629ms  NLB DNS 直連（如設計）
 16 組 NodePort（4 節點 ×4 埠）全 🟢 200（348–396ms）
exit=0
```

完整結果見 `hwyuan-site/site/status-report.json` 與 `status-report.html`。

## 四、未解決事項（移交）

1. **SLA 數字**：99.5%／99.9% 目標與補償比例仍【推定】，需 owner 拍板後回填 `sla-and-status.md` §2（pending-decisions A 類）。
2. **正式狀態頁網域**：`status.hwyuan.uk`＋CloudFront／Cloudflare Pages 架構待 Lab 外正式環境驗證；本包報告可先作為 contents 來源。
3. **即時監控**：script 為手動／排程重跑模式；每分鐘 blackbox 探測與 Traefik 指標（sla-and-status.md §2.2 設計）待 A10 拍板後接入。
4. **訂閱通知**：RSS／email 訂閱【待實作】，不在本包範圍。
5. **Lab IP 飄動**：NodePort 公網 IP 於 Lab 重設後會變（FINAL-URLS 註記已載）；重設後需同步更新 `status_check.py` `_NODES` 再重跑。
6. **部署整合**：`status-report.html`／`.json` 是否隨 hwyuan-site CI（NodePort :30082）上船、或另建排程定時重跑（cron／GitHub Actions），待與 site 部署工作包协调。