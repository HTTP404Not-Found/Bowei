# WORKPKG-CS1：app 卡 image_mirrored 之後無事件——deploy state machine 通用缺口

日期：2026-12-18（01:57–02:07 Asia/Taipei）
環境：hwyuan lab（KUBECONFIG=lab/kubeconfig.yaml）
案例 app：`nginx`／`nginx-c8818350d02170d02680-4.apps.hwyuan.uk`（id `7eab933c…`，plan shared-mini）

## 現象

audit 時間線：17:51 `app.create` → 17:51 `app.update(rebalance)` → 17:52 `app.image_mirrored`
→ **之後完全無事件**（十小時級別停滯）。DB 狀態卡 `CREATING`；但 URL 实际已回 200
（舊 ReplicaSet 的 pod 还在服務）。

## 根因（三層）

1. **State machine 缺口（通用缺陷，主因）**——`app/jobs/app_deploy_sync.py` 的
   `_writeback` 只有兩條轉移路徑：
   - `healthy`（無 error condition 且 health=Healthy）且狀態 ∈ {CREATING, ERROR} → RUNNING
   - `bad`（有 error condition 或 health=Degraded）→ ERROR；CH1 補丁：若 live 仍有
     ready 副本则维持／標回 RUNNING

   ArgoCD health 是 **Progressing**（不 Healthy、不 Degraded、無 error condition）時
   **三條路徑全部不命中** → `_writeback` 回 False、狀態不动、零 audit。app 就这样
   无声卡在 CREATING，時間線停在 `app.image_mirrored`。排程器本身有在跑
   （`APP_DEPLOY_SYNC_ENABLED=true`，手動 `--once`：`applied=3 running=0`——
   證明「會跑但不會轉」），且其 INFO log 被 uvicorn logging 配置壓掉，無從觀察。

2. **Rollout 永不完成（本案例觸發條件）**——shared-mini 請求 `500m` CPU；集群唯一
   符合 pod nodeSelector（`pool=shared`＋`kvm`＋`kata-runtime`＋`default` 四標籤）的
   節點只有 `ip-172-31-10-44`（空餘 385m）與 `ip-172-31-6-23`（空餘 475m），都塞不下
   500m → 新 RS pod 永久 `Pending/FailedScheduling` → Deployment 永远 Progressing。
   17:55:49 有人（疑似 rebalance 流程或他工作包）把 deployment 直套成 `100m`，
   17:56:12 ArgoCD self-heal 又拉回 App spec 的 `500m`（雙寫者打架）；rolling update
   卡在中間（maxUnavailable=0：新 500m RS 不 Ready，旧 100m RS 不縮），health 永遠
   回不了 Healthy。100m 的舊 RS pod 反而排上排、Ready、对外服務 → URL 200。

3. **可观察性**——排程器每輪 log 是 INFO，prod pod 看不到；image_mirrored 之後到
   終態之間零事件，使用者無任何線索。

## 修正（通用）

`app/jobs/app_deploy_sync.py`：

- `_writeback` 新增第三條路徑：狀態 ∈ {CREATING, ERROR} 且「不 healthy 也不 bad」
  （Progressing／Unknown／Missing）時：
  - `_live_ready(app)`（readyReplicas ≥ 1，CH1 既有 helper）→ **RUNNING**＋audit
    `app.status_running`（detail 記 `note: "progressing but live ready"`）；
  - 否則 → **`app.deploy_stalled`** audit（sync／health／reason 摘要），每 app 節流
    10 分鐘（`_stall_notified`＋`STALL_NOTIFY_INTERVAL_SECONDS=600`），不再零事件、
    也不每輪洗 audit。
- `run_once` summary 增加 `stalled` 計數並進 log 行。

測試：新增 `tests/test_workpkg_cs1.py` 5 例——Progressing＋live-ready→RUNNING、
Progressing＋無 ready→stalled audit、節流去重、STOPPED 不碰、Unknown health 同路徑。

## 驗證

- `pytest tests/test_workpkg_cs1.py tests/test_workpkg_bo1.py`：**22 passed**
  （5 新＋17 既有 BO1 回归，無退化）。
- 叢集實測（backend pod 內 runtime 套 patched 模块跑 `run_once`）：
  `{"checked": 6, "applied": 3, "running": 1, "errored": 2, "stalled": 1}`。
  - 案例 app：`CREATING → RUNNING`，audit `app.status_running {health: Progressing,
    note: progressing but live ready}`；`curl https://nginx-…-4.apps.hwyuan.uk/` → **200**。
  - 通用路徑同時命中另一隻同症状 app：`ubuntu-…-2`（CREATING＋Progressing＋無 ready
    副本）→ 得到 `app.deploy_stalled` audit，不再無聲。

## 部署狀態／遗留

- Repo 修正＋測試已完成；**prod pod 非 root，`/app` 不可寫**，本次採 runtime module
  載入驗證（`kubectl exec`＋importlib），pod 重啟即失效——正式生效需 rebuild backend
  image＋rollout（lab 將到期，未完成；code 已入 repo，下次部署自動帶上）。
- 遗留（建議后续工作包）：
  1. **容量／雙寫者**：shared-mini 500m 塞不下 kata 節點；rebalance 應把降版資源寫进
     ArgoCD Application spec（單一寫者），避免 portal kubectl 直套 vs ArgoCD self-heal
     互踩（17:55/17:56 的 100m↔500m 拉锯）。或放寬 nodeSelector／扩容节点池。
  2. **日誌**：讓 `app.jobs.*` 的 INFO 在 prod 可见（uvicorn log_config），排程器可观察。
  3. 釐清 17:55:49 把 deployment 套成 100m 的来源（rebalance 流程或他工作包手工操作）。
  4. 案例 app 的 500m 新 RS 仍 Pending（環境容量問題，非 code 問題）；旧 RS 持续服務，
     不影響可用性。