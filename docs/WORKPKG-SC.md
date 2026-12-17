# WORKPKG-SC｜介紹網站「服務狀態」動態化（cloud.hwyuan.uk/status）

> 2026-12-17 02:52 CST 完成。任務：把 hwyuan-site（cloud.hwyuan.uk）的靜態狀態頁
> 改為動態——每 5 分鐘自動檢查端點健康並更新頁面（含時間戳）。
> 結果：**已上線並通過驗證**——`curl http://cloud.hwyuan.uk/status` 回 200，
> 內容為 27 端點即時結果（≥23 要求），時間戳隨排程每 5 分鐘推進
> （實測 02:44:09 → 02:45:01 → 02:50:05 UTC+08:00）。

## 1. 做法（選定：CronJob ＋ ConfigMap，服務器端渲染）

- ns `site-demo` 新增 **CronJob `hwyuan-status-check`**（`*/5 * * * *`，
  timeZone Asia/Taipei）：跑 `python:3.12-alpine`（集群已驗證可拉 Docker Hub、
  節點全 amd64），執行 `tools/status_cron.py`。
- `status_cron.py` 叫用既有 `status_check.py` 的 `check_all()`／`summarize()`
  探測全部端點，渲染三份產物後，用 Pod 的 ServiceAccount token 走 in-cluster
  Kubernetes API（strategic-merge patch）**只寫 ConfigMap `hwyuan-site` 的三個按鍵**：
  `status.html`（網站設計語言的動態頁）、`status-report.html`（報告頁）、
  `status-report.json`（機器可讀）。
- 既有 nginx 直接服務 ConfigMap 挂载內容——**無 JavaScript、無外部資源、
  無新增 server**，完整保留 CSP（style-src 'self'）與 deploy.yml check job 約束。
- 干净 URL：新增 Traefik Middleware `site-status-rewrite`
  （`replacePathRegex ^/status$ → /status.html`），IngressRoute
  `hwyuan-site-cloud` 加第一條路由 `Host(cloud.hwyuan.uk) && Path(/status)` 套用之；
  原全站路由不動。
- 不選「小 server 即時渲染」：每次請求都探測 27 端點會拖慢回應、且需自建鏡像
  與新的 Service/Ingress 面；CronJob 方案改動最小、nginx 與靜態架構原封不動。

## 2. 檔案變更

**repo（hwyuan-site/）**
- 新增 `tools/status_cron.py`（CronJob 入口：探測→渲染→patch ConfigMap；
  `--render-only DIR` 可本機演練不碰 API）。
- 修改 `tools/status_check.py`：
  - `_NODES` 更新為目前 5 節點公網 IP（**權威值 `aws ec2 describe-instances`，
    2026-12-17**）：control 44.248.230.50、worker-1 52.24.195.66、
    worker-2 54.245.205.148、worker-3 34.212.121.155、worker-kvm 16.148.22.70。
    端點數因此由 23 擴為 **27**（5 網域＋5×4 NodePort＋2 LB 直連，與
    docs/FINAL-URLS.md 之 WORKPKG-MP 註記一致）。舊 IP 已失效（Lab 重設後
    公網 IP 重新指派），這也是本包勘查時發現並修復的首要問題。
  - `render_html()` 新增可選的 `footer_note` 參數（未提供時行為與舊版完全相同）；
    報告頁端點數改動態 `len(results)`。
- 修改 `site/assets/site.css`：新增 `.dot--warn`（#9a6700）／`.dot--down`（#cf222e）
  狀態燈變體（色值與 status-report.css 之 `.st-degraded`／`.st-down` 一致）。
- `site/status.html` **不改**：保留為静态設計基準（S3/CloudFront 路徑用）；
  集群 ConfigMap 內的 `status.html` 由 CronJob 每 5 分鐘覆寫為動態版。

**集群（ns site-demo，manifests 存 `lab/site-status/`）**
- `rbac.yaml`：SA `site-status-checker` ＋ Role/RoleBinding `site-status-patch-cm`
  （僅 `configmaps` `resourceNames: [hwyuan-site]` 的 get/patch/update——最小權限）。
- `tools-configmap.yaml`：ConfigMap `hwyuan-status-tools`（status_check.py＋status_cron.py）。
- `cronjob.yaml`：CronJob `hwyuan-status-check`（hardening：runAsNonRoot 65534、
  readOnlyRootFilesystem、drop ALL caps、seccomp RuntimeDefault、memory 128Mi limit、
  activeDeadlineSeconds 240、backoffLimit 1、Forbid 並行）。
- `middleware.yaml`：Middleware `site-status-rewrite`。
- `ingressroute-cloud.yaml`：更新版 IngressRoute（新增 /status 路由）。
- 另 patch 既有 ConfigMap `hwyuan-site`：`assets__site.css` 鍵（新狀態燈 class）
  與 `status.html`／`status-report.html`／`status-report.json` 三鍵（由 CronJob 持續更新）。

## 3. 驗證紀錄（2026-12-17，全部實測）

| 項目 | 結果 |
|---|---|
| 手動 Job `hwyuan-status-manual-1` | 4s 完成，27/27 🟢，CM 已更新（02:44:09） |
| 排程 Job（02:45、02:50 兩輪） | Complete，4–9s/輪 |
| `curl http://cloud.hwyuan.uk/status` | **200**，13045 bytes，`<title>服務狀態｜hwyuan Cloud</title>` |
| 時間戳推進 | 02:44:09 → 02:45:01 → **02:50:05**（隨排程更新 ✓） |
| 端點數 | **27**（≥23 ✓）：網域 5＋NodePort 20（5 節點×4 埠）＋LB 直連 2，全 🟢 |
| `/status-report.html`、`/status-report.json` | 200；JSON 含 timestamp/summary/results |
| 既有頁面 | `/`、`/architecture.html` 仍 200（不受影響） |
| 合規 grep（產物頁） | `<script`／`<style`／` style=`／外部 css/js 引用：**0 命中** |
| 本機演練 | `status_cron.py --render-only` 27/27 🟢（exit 0） |

## 4. 維運注意

- **Lab 重設後**：節點公網 IP 會再變動。修復步驟：
  1. `aws ec2 describe-instances` 查新 IP → 更新 `tools/status_check.py` `_NODES`；
  2. 重建工具 ConfigMap：`kubectl -n site-demo create configmap hwyuan-status-tools --from-file=... --dry-run=client -o yaml | kubectl apply -f -`；
  3. 等下一輪排程（或手動 `kubectl -n site-demo create job TEST --from=cronjob/hwyuan-status-check`）。
- 頁面時間戳落後實際探測時間最多約 1–2 分鐘（ConfigMap→nginx 的 kubelet 同步延遲），屬正常。
- CronJob 失敗時：`kubectl -n site-demo get jobs/events`；Job 保留 2 成功／3 失敗歷史（TTL 600s）。
- 回滚：`kubectl delete cronjob hwyuan-status-check middleware site-status-rewrite -n site-demo`、
  套用原始 `lab/site/ingress.yaml`（无 /status 路由）、把 CM 三鍵 patch 回静态内容
  （`status_check.py --html-out/--json-out` 産生後 patch）。repo 侧還原三個修改檔即可。
- 未做（超出本包範圍）：HTTPS `cloud.hwyuan.uk` 仍無真憑證（TRAEFIK DEFAULT CERT）；
  `status.hwyuan.uk` 正式網域；SLA 數字（owner 拍板項，見 docs/ops/sla-and-status.md）。

## 5. 安全聲明

- 无金鑰：CronJob 用 Pod 自帶 SA token＋cluster CA；RBAC 僅限單一 ConfigMap 的
  get/patch/update。
- 唯讀探測：不寫入 repo 既有檔案、不動叢集其他資源、不做任何對外變更動作
  （與 status_check.py 原則一致）；探測不健康也照常寫入（狀態頁職責是呈現真相），
  Job exit code 只代表「寫入成功」。