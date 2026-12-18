# WORKPKG-QE1｜砍掉 status 頁 24 個 NodePort 探測（31→7 對外端點）

日期：2026-12-18（台北）｜執行者：QE1 sub-agent｜KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
範圍：只掂 `hwyuan-site/tools/status_check.py`、`status_cron.py`、`site/status*` 三檔、cm `hwyuan-status-tools`／`hwyuan-site`；QB1（1+2+3 重組）等 in-flight 包嘅嘢一律冇碰。

## 結果摘要

| 項目 | 動作 | 結果 |
|---|---|---|
| NodePort 探測 | 移除 `_NODEPORTS`＋6 節點×4 埠迴圈（24 筆，每筆 timeout 15s） | ✅ ENDPOINTS 只剩 7 個對外端點 |
| expect_down 機制 | 移除 `expect_down`／`STATE_BY_DESIGN`／`by_design` 計數（唯一用途就係 NodePort） | ✅ 已清，summarize／渲染同步更新 |
| 節點 IP 解析 | 移除 `_NODES_FALLBACK`／`resolve_nodes()`／`_NODES`／AWS 查詢變數（唯一用途係 NodePort URL） | ✅ 已清；Lab 重啟（含新節點 ip-172-31-5-33）不会再影響狀態頁 |
| 未用 import | `os`、`subprocess`（status_check）、`re`（status_cron） | ✅ 已清，py_compile OK |
| 部署 | cm `site-demo/hwyuan-status-tools` 更新＋手動 job `qe1-manual-run` | ✅ Complete；job 有 TTL 600，驗證後已删 |
| repo 同步 | `site/status.html`／`status-report.html`／`status-report.json` 由 cm 回寫 | ✅ endpoint_count=7、0 個 NodePort 行 |
| Live | `https://cloud.hwyuan.uk/status` | ✅ 200，7 條，見下 |

## 移除原因（點解有意義冇）

1. **WORKPKG-BZ4**（2026-12-17）已 revoke 節點 SG 嘅 0.0.0.0/0→30080/30081/30082/30090 inbound——外部探測全數 timeout，PF1 只係改標「⚪ 如設計（不對外）」，探測本身只剩烧 24×15s。
2. **WORKPKG-QA1** 已删 `demo` namespace——30080（demo/nginx）、30081（demo/whoami）嘅目標根本唔存在。
3. Lab session 重啟會重新指派節點 IP（QB1 重組期間又有新節點 ip-172-31-5-33 加入）——`_NODES_FALLBACK` 硬編碼必過時，而呢啲 IP 而家唯一用途就係 NodePort 探測，一併移除。

## 保留嘅 7 個端點（FINAL-URLS §2＋§4）

1. console（https://console.hwyuan.uk/，200）
2. console /api/（308 如設計）
3. admin（302 Cognito OAuth 如設計）
4. whoami.apps HTTPS（200）
5. whoami.apps HTTP（301 轉址如設計）
6. ALB DNS 直連（403 如設計）
7. NLB DNS 直連（404 如設計）

## 改了哪些檔

repo：`/home/ubuntu/hwyuan/hwyuan-site`（呢個 repo 無 git，純檔案改動）

1. `tools/status_check.py` — 移除上述 NodePort／expect_down／resolve_nodes 區塊；docstring、ENDPOINTS 註解、`probe()`、`summarize()`、`render_text()`、`_STATE_CLASS`、`render_html()` 頁尾、exit-code 註解全部同步；頁尾加一句「WORKPKG-QE1：已移除 24 個 NodePort 探測……僅保留 7 個對外端點」作歷史說明。
2. `tools/status_cron.py` — 必須跟改：引用咗被删符號（`status_check.STATE_BY_DESIGN`、`_NODEPORT_RE`、`summary['by_design']`），唔改 CronJob 會爆；移除 `_NODEPORT_RE` 名稱拆解分支、`dot--muted` 分支、「關於本頁」嘅 resolve_nodes 句子；docstring 更新。
3. `site/status.html`、`site/status-report.html`、`site/status-report.json` — 由 cm `hwyuan-site` 回寫（沿用 PF1 基線做法），舊版 24 行 NodePort 全部消失。

Cluster live（非檔案）：

- cm `site-demo/hwyuan-status-tools` — 兩鍵（status_check.py／status_cron.py）以新檔更新（`kubectl create cm --dry-run | kubectl apply`）。
- cm `site-demo/hwyuan-site` — 由 CronJob 自動寫入（每 5 分鐘），而家係 7 端點內容。

## 驗證（全部通過）

| 項目 | 結果 |
|---|---|
| `py_compile` 兩腳本 | ✅ OK；grep 無殘留代碼引用（只剩註解歷史說明） |
| 本機 `status_cron.py --render-only` | ✅ 7 端點全綠／如設計，0.9s 完成（舊版 ~50s） |
| 手動 job `qe1-manual-run`（13:22） | ✅ Complete；log 顯示 7 端點；job 已删（TTL 600 自帶） |
| cm `hwyuan-site` status-report.json | ✅ `endpoint_count=7`、summary `健康 2／如設計 5／非預期 0／不可達 0`、**0 個 NodePort 行**、max 延遲 143ms（冇 24×15s timeout） |
| 13:25 排程 CronJob 自動 run | ✅ 同样 `endpoint_count=7`（cron 路徑端到端確認） |
| `curl https://cloud.hwyuan.uk/status` | ✅ 200；分組只剩「網域端點」「LB 直連」；總結「健康 2／如設計 5／非預期 0／不可達 0（共 7 個對外端點）」；最近檢查 13:25:01 |
| `curl .../status-report.json` | ✅ `endpoint_count=7` |
| repo `site/` 三檔 vs cm | ✅ 一致（diff 只差 timestamp／time_ms） |

## 遗留與觀察

- `.dot--muted`（site.css）／`.st-bydesign`（status-report.css）而家無端點會用到——CSS 檔冇删（超出本包範圍），留待日后統一清理；無害。
- 狀態頁 HTML 頁尾各留一句「已移除 NodePort 探測」說明，係刻意嘅歷史註記（延續本 project 誠實化路線），唔係殘留。
- `hwyuan-site` repo 無 git，改動只喺檔案層；cm `hwyuan-status-tools` 係唯一 cluster 內權威（CronJob 掛載來源），兩邊已同步。
- 新節點 ip-172-31-5-33（QB1 重組加入）對狀態頁零影響——resolve_nodes／fallback 已全删，狀態頁唔再依賴任何節點 IP。