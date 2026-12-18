# WORKPKG-QV1 定位探測（唯讀，2026-12-18 17:37 台北 / 09:37 UTC）

## 1.「已經建置映像」字串來源
- 精確字串「已經建置映像」全 repo grep 無命中（frontend/backend/docs 皆無）→ 屬使用者轉述【不確定】。最接近候選：
- `frontend/lib/event-message.ts:19` — `app.image_mirrored` →「映像已同步至 ECR」（應用詳情「事件與設定」頁籤顯示；`app/apps/[id]/page.tsx:13` import）。注意：labels 表無任何 `stack.*` 條目，堆疊事件會顯示原始 type。
- `frontend/app/builds/page.tsx:28-35` — 建置狀態標籤（排隊中/建置中/推送中/完成/失敗/已取消）；:46-55 succeeded 後給「以此映像部署」入口。
- `frontend/components/AppState.tsx:5` — app status `creating` →「部署中」。

## 2. 部署流程推進機制（定位）
- 建立闸門：`backend/app/routers/apps.py:53-63` `_sync_to_argo_allowed` — image 非 ECR+digest 時不送 Argo，等 job。
- Pass A mirror：`backend/app/services/image_mirror.py:212,289` — mirror 到 ECR、寫回 `app.image`、audit `app.image_mirrored`。
- 推進者：`backend/app/jobs/app_deploy_sync.py`（`main.py:105-107` 啟動背景排程，預設 45s 一輪）；Pass B 偵測漂移再 sync；`app_reconciler` 回寫 status。
- 卡住偵測：同檔 :246-275 `_note_stalled` → audit `app.deploy_stalled`（「部署卡住」，event-message.ts:18）；:249 註解記載同款實測症狀「卡 CREATING，時間線停在 image_mirrored」。

## 3. 現場狀態（tenant 9d7f21a0…；DB 為 kubectl cp 之唯讀副本）
- 最新 app「app」(`e618d1ab…`，09:29:12 建立)→ 09:29:21 即 `RUNNING`（audit `app.status_running`）；單應用路徑正常，未卡。build_jobs「app」05:39 SUCCEEDED（digest 2b62b88e…，與 app3 共用）。
- 真正卡住的是 compose 堆疊「my-stack」(deployment `05d42a33…`)：09:30:42 `stack.deploy_started` → 3×`stack.image_mirrored`(09:30:45-50) → 09:34:55 `stack.deploy_failed`「部署健康等待逾時（240s）：health 未達 Healthy」。
- 根因 a：cache(redis) 與 db(mariadb) pod 均 `Unschedulable` —「0/6 nodes … 3 Insufficient cpu」（節點 CPU 資源不足）。
- 根因 b：db PVC `ProvisioningFailed: storageclass "ebs-gp3" not found`（集群僅有 efs-cb-sc、gp3(default)）；「ebs-gp3」字串 repo 原始碼無來源【不確定】。
- 現場變動中：09:37:10 db StatefulSet/PVC 被重建（新 PVC sc=gp3，但 09:37:08 仍重现 ebs-gp3 事件）→ 有他人/平行工作包正在操作，非本探測所為。
- 另見 ubuntu4/5 持續 `PolicyViolation` warning（shared-pool-mutate-cel mutation not applied、租戶 Pod 不得設定 nodeName）。

## 4. 指令錯誤（依停止條件記錄；皆可恢复、已繞過繼續）
- `kubectl exec backend -- sqlite3 /data/app.db ".tables"` → `OCI runtime exec failed: exec: "sqlite3": executable file not found in $PATH`；改 `kubectl cp` 至 scratch + 本機 python sqlite3。
- 首次查 `audit_logs WHERE app_id=…` → `sqlite3.OperationalError: no such column: app_id`（實際欄位為 `target`）；改正後重查成功。
