# WORKPKG-QR1｜Kata sandbox 殘留成因＋刪 pod 流程檢討＋網址釋放實況（唯讀分析，2026-12-18）

> 用戶三問：「為什麼會殘留這麼多？是不是刪除 pod 的流程有問題？網址好像一直都沒有釋放？」
> 本工作包**純唯讀**：冇改任何叢集／DB／代碼狀態。證據全部係 SSM 唯讀指令、kubectl get、sqlite SELECT、HTTP GET。

## 一句結論

1. **真正既孤兒 kata sandbox 而家得 1 個**（10-44 嘅 `8a581f03…`，即 QF1 發現那個）；「殘留多」嘅觀感主要來自 crictl 入面 **21 個 NotReady 舊 sandbox 記錄**（重啟／節點重啟遺留，無 qemu 行程佔資源）。
2. **刪 pod 流程有問題，但唔係孤兒嘅唯一成因**：根因係 kata sandbox 壞咗（network EBUSY）→ 正常删除卡 Terminating → force delete 將 API 物件移除、但 node 層 shim/qemu 清唔到 → 永久洩漏。Force delete 令問題「隱蔽＋永久」。
3. **網址有釋放**（status=IN_RECOVERY、released_at 有記錄、IngressRoute 已删、舊網址 404）；「一直冇釋放」嘅觀感係因為**部署中嘅 backend 仍然行 30 天回收期**（QS1 嘅 default 30→0 修正**未 build／未部署**），所以 31 個已删 label 要到 2027-01 先可重用。

---

## 1. Kata 殘留普查（三台 KVM，2026-12-18 ~06:00 UTC，SSM 唯讀）

### 1.1 行程／sandbox 對照（qemu 行程數 ＝ Ready kata sandbox 數，即無「行程走咗但記錄留低」以外嘅黑洞）

| 節點 | qemu/kata shim | 對應 pod | 孤兒？ |
|---|---|---|---|
| 10-44 | `8a581f03…` | `…n8nio-69bd446bbf-qh4hp`（**API 已無此 pod**） | **✗ 孤兒**（qemu 1056M＋shim，05:08 起） |
| 10-44 | `f6ab758d…` | ubuntu4-l5vg6（Running） | .live |
| 10-44 | `be03fa9f…` | my-stack-redis-vxqgg（Running） | .live |
| 6-23 | `4a92e67b…` | buildkitd-4lgvp（Running） | .live |
| 6-23 | `f40d807b…` | ubuntu5-p7rfz（Running） | .live |
| 5-33 | `ec709682…` | ubuntu3-44z29（Running） | .live |

- **孤兒总数＝1**（10-44 `8a581f03…`）。`FailedKillPod` 事件由 05:17:07Z 持續到 05:59:15Z（x13＋x9＝22 次，`DeadlineExceeded`），**仍在循环**。
- `/run/vc/sbs/`：5-33 只有一自己嘅 live sandbox；`/run/kata-containers/` 只有 `shared` → 目錄層面无额外 stale state。

### 1.2 「殘留多」嘅真正來源：crictl NotReady 舊記錄

| 節點 | crictl sandbox 總數 | Ready | **NotReady（舊記錄）** |
|---|---|---|---|
| 10-44 | 28 | 20 | **8** |
| 6-23 | 24 | 13 | **11** |
| 5-33 | 16 | 14 | **2** |

- 21 個 NotReady 記錄絕大部分係 **~8 小時前**（約 12-17 晚，containerd/節點重啟前後）daemonset／pod 重建時嘅舊 attempt（例如 promtail attempt 9 NotReady、attempt 10 Ready）。呢啲係 **stale CRI 記錄**：sandbox 已停、**無 qemu 行程**、唔佔 VM 資源，但令 `crictl pods` 睇落「殘留好多」。
- 加上 1 個真孤兒 VM（10-44，佔 1056M `/dev/shm`＋2 vCPU）→ 用户觀感「殘留多」。

## 2. 點解會咗（時間線＋機制）

事件時序（全部由 K8s events 實測，UTC）：

| 時間 | 事件 |
|---|---|
| 05:05:35 | `8gdc4`（n8nio 舊 RS）scheduled @10-44 → 05:08:27 被 kill |
| 05:08:27 | `qh4hp` scheduled @10-44；sandbox `8a581f03` 建立 |
| 05:08:39–05:14:04 | **7× Failed**：`failed to create containerd task … set up the network before start vm … tun set iff: EBUSY: Device or resource busy`；**BackOff x15**（CrashLoop） |
| 05:14:43／05:15:07 | 用戶按兩次「重啟」→ 兩個新 RS → pod Pending（KVM CPU 飽和，QF1 已查） |
| ~05:15–05:17 | 正常删除卡 Terminating（deletionTimestamp 過咗幾分鐘仍 Running）→ QF1 force delete → **API 物件消失** |
| 05:17:07→05:59:15+ | `FailedKillPod … DeadlineExceeded` x22 **持續**：kubelet 想清 sandbox、kata shim 無回應 |

**機制拆解（回答「force delete 係咪跳過 kubelet cleanup」）：**

- Force delete（`--force --grace-period=0 --wait=false`）**冇跳過** kubelet cleanup——kubelet 其實一直try（先至有連串 FailedKillPod 事件）。問題係：
  1. sandbox 本身已壞（container 7 次起唔嚟，network `EBUSY`——同 QF1 那個「network with unattached endpoints is already registered」係同類 node 層網絡殘留）；
  2. `KillPodSandbox` 對住呢個壞 sandbox 永远 timeout（DeadlineExceeded）；
  3. API 物件一删，**冇任何機制會再嘗試節點層清理、亦冇人报警**→ shim＋qemu 永久留低。
- 即係：**force delete 唔係孤兒嘅製造者，係孤兒嘅「永久化＋隱蔽化」者**。正常删除（不 force）至少會令 pod 卡 Terminating、肉眼可见；force 之后 API 乾干净净，殘留只剩落節點入面。
- **CrashLoop 有份助長**：每次 container 重試都撞 `EBUSY`（節點殘留網絡狀態），失敗嘅 sandbox 又留落更多殘留 → 惡性循環。qh4hp 一個 pod 就叠咗 7 次 Failed＋15 次 BackOff。

## 3. 刪 pod 流程有沒有問題？（代碼審計，唯讀）

### 3.1 現行流程

- `routers/apps.py delete_app`（L1132+）：DB 標 `deleted_at` → `release_subdomain` → commit → `app_reconciler.sync_app(delete)`（ArgoCD cascade 删 Deployment 等，**graceful**）→ 紧接着 `force_delete_app_pods()`（best-effort）。
- `k8s_app_ops.build_force_delete_app_pods_command`：`kubectl delete pod <names…> --force --grace-period=0 --wait=false`——**直接從 API 移除、完全唔等 kubelet/containerd teardown**。
- `services/pod_cleanup.py`（PX1，CronJob `pod-cleanup */30 * * * *`）規則 3：卡 Terminating >10 分鐘嘅 pod 都係用**同一個 force delete pattern** 删。

### 3.2 問題點

1. **Force delete 同 Argo graceful delete  races**：sync_app 已話 Argo 會 cascade 删（正常有 30s grace）；backend 即時補刀 force，喺 sandbox 健康時多余、喺 sandbox 壞時（本 case）就製造永久 node 層洩漏。
2. **兩條路都只睇 API 層**：delete_app 同 pod-cleanup 都係 `kubectl delete pod`，**完全唔碰節點層 kata sandbox**；清完 API 物件後，如果 kubelet teardown 失败，冇任何補救／偵測。
3. **pod-cleanup 規則 3 會放大問題**：每 30 分鐘將「卡 Terminating >10 分鐘」嘅 pod force 删——對 kata 坏 sandbox 嚟講，呢個係量產孤兒嘅机器（同 qh4hp 一样：API 干净、qemu 永久留低）。
4. **FailedKillPod DeadlineExceeded 無 alert**：事件由 05:17 刷到而家，冇任何人知。

### 3.3 建議（**未執行**，待裁決）

1. **delete_app 改「先 graceful、force 只作 fallback」**：先等 Argo cascade／正常 delete 完成（例如等 pod 消失或最多 N 秒），先至 force；或者 force 之前先 check pod 有冇 finalizer／terminationGracePeriod 已過。最起碼：force 之后**記低 pod uid＋節點**，供節點層核對。
2. **節點層孤兒掃描**（DaemonSet 或每節點 CronJob）：對照 `ps`（qemu/kata shim）vs `crictl pods` vs API——sandbox 對應嘅 pod 已不存在／sandbox NotReady 超時 → 按 QF1 步驟清（`ctr task kill/rm` → kill shim → 清 `/run/kata/<id>`）。**唔好** restart containerd（波及成節點）。
3. **根因治理**：kata `tun set iff: EBUSY`／「network already registered」係 node 層網絡殘留——需要清 stale network state 或升級 kata runtime-rs，否则新 sandbox 繼續踩雷（qh4hp 就係咁 CrashLoop 7 次）。
4. **監控**：對 `FailedKillPod`＋`DeadlineExceeded` 事件加 alert（而家係静默循环）。
5. **pod-cleanup 規則 3**：force 删卡 Terminating pod 時，對 kata runtimeclass 嘅 pod 應额外做節點層驗證（或起碼標記「可能留孤兒」）。
6. **即清現存孤兒**：10-44 `8a581f03…`（双重确认属死 pod：API 物件已删＋FailedKillPod 指向同一 uid `52532ce1-…`），按 QF1 步驟清理——**留待用戶批准**。

## 4. 網址釋放（subdomain）實況

### 4.1 DB 實測（backend pod `/data/app.db`，唯讀 SELECT）

- `subdomains` 表：**ACTIVE 2**（gitea-…-3、ubuntu4）、**IN_RECOVERY 31**。
- 已删 app 全部有釋放記錄，例如：
  - `n8nio-c8818350d02170d02680`：status=IN_RECOVERY、`released_at=2026-12-18 05:38:45`、`recoverable_at=2027-01-17 05:38:45`
  - `app3-…`：released 05:56:32、recoverable 2027-01-17
  - 31 個 IN_RECOVERY 嘅 recoverable_at 全部喺 **2027-01-15～01-17**（＝+30 天）。

### 4.2 API 實測

- `GET /v1/subdomains/check/n8nio-c8818350d02170d02680` → `200 {"available":false,"reason":"子網域已被使用或仍在回收期內"}`（app3 label 同样）。
- **判：唔係「冇釋放」，係「30 天回收期」**——释放逻辑行咗（status/released_at 啱），但 `recoverable_at` 未過 → `_label_available()` 回 False → label 不可重用。

### 4.3 根因：QS1 修正未部署（決定性證據）

- 源碼 `config.py`（本地 working tree）：`subdomain_release_days` default **0**（WORKPKG-QS1，2026-12-18，「刪 app 後網址即刻釋放」）。
- **部署中嘅 image**（`hwyuan-portal-backend@sha256:428669ca…`＝qf1-20261218，gitops commit `d18b68b`）：入 pod 實測 `settings.subdomain_release_days = 30`、`config.py` 無任何 QS1 注釋 → **QS1 改動未 build、未 push gitops**。Pod env 亦無設 `SUBDOMAIN_RELEASE_DAYS`。
- 所以用户而家删 app，網址照計 30 天回收期——觀感「一直冇釋放」完全成立。

### 4.4 IngressRoute／舊網址 HTTP

- IngressRoute 有跟 Argo app delete 除去：tenant ns 而家**只剩 `…--gitea`**（n8nio／nextcloud／nginx 等嘅 IngressRoute 全部冇咗）。
- DNS wildcard 仍解析（`n8nio-c8818….apps.hwyuan.uk` → 54.149.126.20／32.184.216.21），但 traefik 無路由 → **HTTP 404 "404 page not found"**。即係：舊網址已經死咗、唔會 serving 舊內容；路由層乾淨。
- （對照：現存 gitea 網址回 503，因為 gitea pod 而家 Pending——属容量問題，同本工作包无关。）

### 4.5 ⚠ QS1 缺口（部署前必須知）

QS1 只改咗 `release_subdomain()` 嘅** future 計算**（新释放嘅 recoverable_at=now）。**现有 31 個 IN_RECOVERY row 嘅 `recoverable_at` 仍然係 2027-01-15～17**——即使 QS1 部署咗，`_label_available()` 對呢啲舊 row 都係「回收期未過→不可用」。要真正即時释放，需要一個 data fix（將 IN_RECOVERY 且 app 已删嘅 row 嘅 recoverable_at 設為 now／或 status 轉可重用）。呢個缺口而家代碼入面未處理。

## 5. 建議行動清單（全部未執行）

| # | 行動 | 層 | 優先 |
|---|---|---|---|
| 1 | 清 10-44 孤兒 sandbox `8a581f03…`（QF1 步驟，双重确认属死 pod） | 節點 | 高（用户已問） |
| 2 | 部署 QS1（build＋gitops digest）＋**加 data fix 清 31 個旧 IN_RECOVERY row** | 後端 | 高（用户三問之三） |
| 3 | delete_app／pod-cleanup：graceful 優先、force 作 fallback＋節點層核對 | 後端代碼 | 中 |
| 4 | 節點層孤兒 sandbox 掃描（qemu/shim vs crictl vs API） | 集群 | 中 |
| 5 | kata EBUSY／network 殘留根因治理（清 stale network／升級 runtime-rs） | 節點/kata | 中 |
| 6 | FailedKillPod DeadlineExceeded alert | 監控 | 低 |

## 6. 驗證 Checklist

- [x] 三台 KVM 普查：qemu/shim 行程、`/run/vc/sbs`、`/run/kata`、crictl pods/ps（SSM 唯讀，Success x3）
- [x] 孤兒對照：qemu 3/2/1 vs live pod 全部配對；孤兒＝1（10-44 `8a581f03`）；NotReady 旧記錄 8/11/2＝21
- [x] 時間線：Failed x7（EBUSY）→ BackOff x15 → force delete → FailedKillPod x22（05:17→05:59+ 仍持续）
- [x] 代碼審計：`delete_app`／`build_force_delete_app_pods_command`／`pod_cleanup` 規則 3 全部 force-delete pattern，無節點層清理
- [x] 網址：DB 31 IN_RECOVERY（recoverable 2027-01）＋ check API available=false ＋ 部署中 image `release_days=30`（QS1 未部署）＋ IngressRoute 已删＋舊網址 404
- [x] 全程唯讀：零改動（kubectl get/exec 只讀指令、sqlite SELECT、HTTP GET、SSM 只讀脚本）
