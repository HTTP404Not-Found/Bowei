# WORKPKG-BB3：status 頁紅燈修復（_NODES→ConfigMap→CronJob→27/27 🟢）

日期：2026-12-17（CST）｜承接：BB1（status_check.py 加入 `resolve_nodes()` 動態查詢＋更新備援 IP）、BB2（中斷未完成）

## 背景與根因

1. **Lab 於 2026-12-17 13:41:25 重啟**（新 session、新 creds），5 台 EC2 全數重新指派公網 IP：

   | 節點 | 舊 IP（13:41 前） | 新 IP（AWS 權威值） |
   |---|---|---|
   | hwyuan-control | 34.221.244.62 | **54.190.12.23** |
   | hwyuan-worker-1 | 44.255.175.198 | **54.191.103.83** |
   | hwyuan-worker-2 | 52.24.253.196 | **54.69.142.54** |
   | hwyuan-worker-3 | 35.93.57.123 | **44.255.2.47** |
   | hwyuan-worker-kvm | 35.88.204.144 | **44.247.107.141** |

2. **根因**：CronJob `hwyuan-status-check` 的 Pod 使用 `python:3.12-alpine`，**內無 AWS CLI**，`status_check.resolve_nodes()` 的动态查詢一律失敗、退回 `_NODES_FALLBACK` 硬編碼值。repo 與 ConfigMap `hwyuan-status-tools` 當下的備援值仍是 13:41 前的舊 IP → 13:45 排程輪探測 20 個 NodePort 端點全部超時，狀態頁轉紅（🔴 Outage：健康 7／不可達 20）。

3. **附帶观察（假綠）**：13:36 那輪報告顯示 27/27 🟢，但探測的是舊 IP——當時舊實例尚未終止所以仍回應 200；13:41 重啟後舊 IP 立即失效。該輪「綠燈」是過場假象，不构成反證。

## 處置

1. **更新 `hwyuan-site/tools/status_check.py`**：
   - `_NODES_FALLBACK` 五筆改為上表新 IP（以 `aws ec2 describe-instances --region us-west-2`（AWS_PROFILE=hwyuan）之 Name tag→PublicIpAddress 為準）。
   - 保留 BB1 的 `resolve_nodes()` 動態查詢設計：本機（有 CLI＋creds）走動態查詢實測成功；僅 Pod 內走備援。
   - 同步更新兩处註解（標明 BB3 於 Lab 重啟後再更新備援值）。
2. **重生成 `lab/site-status/tools-configmap.yaml`**：以 PyYAML（literal block 樣式）由 `tools/status_check.py`＋`tools/status_cron.py` 重建，round-trip 驗證 data 與來源檔位元組一致；檔頭註記「Lab 重啟換 IP 後必須重新同步本檔」。
3. **同步叢集**：`kubectl apply -f lab/site-status/tools-configmap.yaml` → `configmap/hwyuan-status-tools configured`；叢集內確認新 fallback IP 已生效。
4. **觸發一輪**：`kubectl create job hwyuan-status-check-bb3-134853 --from=cronjob/hwyuan-status-check -n site-demo`，約 1 分鐘完成，將 `status.html`／`status-report.html`／`status-report.json` 寫回 ConfigMap `hwyuan-site`（13:48:56），nginx 直接服務、無 JavaScript。

## 驗證結果（全數通過）

- **Job 日志總結**：`🟢 Operational（全數健康或如設計）（27 端點：健康 27、非預期 0、不可達 0）`，20 個 NodePort 全 200（新 IP）。
- **`curl http://cloud.hwyuan.uk/status`** → HTTP 200；頁面顯示「Operational｜最近檢查：2026-12-17 13:48:56 UTC+08:00｜健康 27／非預期 0／不可達 0」，`dot--down` 元素 0 個。
- **`curl http://cloud.hwyuan.uk/status-report.json`** → timestamp 13:48:56；NodePort IP 集合＝{54.190.12.23, 54.191.103.83, 54.69.142.54, 44.255.2.47, 44.247.107.141}（全為新值）；27 項狀態全為 🟢（健康／如設計）。
- 後續 `*/5` 排程輪將使用新備援 IP，預期維持綠燈（13:50 後排程輪可佐證）。
- **排程輪實證**：13:50:00 排程輪（job `hwyuan-status-check-29958110`，8 秒完成）寫入 13:50:04 報告，同样 🟢 27/27；`curl http://cloud.hwyuan.uk/status` 顯示「健康 27／非預期 0／不可達 0」。紅燈修复穩定生效。

## 改动檔案

| 檔案 | 改动 |
|---|---|
| `hwyuan-site/tools/status_check.py` | `_NODES_FALLBACK` 换新 IP＋2 处註解 |
| `lab/site-status/tools-configmap.yaml` | 由 tools/ 兩檔重生成（含檔頭註記） |
| `docs/WORKPKG-BB3.md` | 本文件 |

叢集側：`configmap/hwyuan-status-tools`（apply）、`configmap/hwyuan-site`（Job 寫回三鍵）、一次性 Job `hwyuan-status-check-bb3-134853`（已觸發完成）。未改 `STATUS-MATRIX.md`。

## 備註與後續建議

- **每次 Lab 重啟（IP 變動）都需重跑本流程**：更新 `_NODES_FALLBACK` → 重生成並 apply `tools-configmap.yaml` → 触发一轮 Job。Pod 內無 AWS CLI，動態查詢在 Pod 中永遠失效，備援值是唯一可靠來源。
- 可選改善（未執行）：让 CronJob 改從 Kubernetes API 讀取 Node 的 ExternalIP（`site-status-checker` SA 需加 nodes 讀取權限），或注入环境变量，即可免每次手工同步；当前以手工同步为准。
- 本環境非 git repo（`hwyuan-site/` 與 `hwyuan/` 無 `.git`），產出以磁碟檔案為準，無 commit 动作。
