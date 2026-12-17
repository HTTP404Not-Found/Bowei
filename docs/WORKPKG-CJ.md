# WORKPKG-CJ — 2.22 plan-controller：plans.yaml → ResourceQuota 自動套用機制

> 產生：2026-12-16｜依據：`plan/docs/tasks.md` 2.22（變更方案時自動套用）、`docs/ops/plans-and-quotas.md`（§3 ResourceQuota 模板、§4 LimitRange 模板、§6 自動套用流程）、`hwyuan-portal/backend/data/plans.yaml`（含工作包 Z 之 `volume_max_size_gib`，唯讀）。
> 範圍聲明：只寫 `hwyuan-operators/plan-controller/`（新目錄）與本檔。**未寫 backend**（正在被其他工作包修改）、未改任何既有檔、未刪除或搬移任何檔案、未寫入任何金鑰、未連真實 K8s 叢集（apply 模式預設 dry-run，kubectl 執行器以可注入 runner 隔離測試）。

## 一、交付內容

| 檔案 | 說明 |
|---|---|
| `hwyuan-operators/plan-controller/plan_controller.py` | controller 腳本（Python，無第三方依賴除 PyYAML）：讀 plans.yaml → 驗證 → render／patch／apply 三模式 |
| `hwyuan-operators/plan-controller/tests/test_plan_controller.py` | **32 個 pytest 測試，全過**（0.23s） |
| `hwyuan-operators/plan-controller/pyproject.toml` | pytest pythonpath 設定（沿用 `app-reconciler/` 慣例，從 hwyuan-operators/ 根執行 pytest 亦可 import） |

## 二、設計

### 2.1 三种模式（全部預設不動叢集）

| 模式 | 行為 |
|---|---|
| `render` | 把 6 方案各渲染成 ResourceQuota＋LimitRange YAML（stdout 或 `--out-dir`；共 12 個物件），物件名 `plan-quota`／`plan-limits`、標籤 `platform.hwyuan.uk/plan: <plan-id>`（對齊 ops 文件 §3／§4 模板） |
| `patch` | 對單一方案＋namespace 產生 kubectl strategic-merge patch payload（JSON）與指令提示，只印不執行 |
| `apply` | 對租戶 namespace 套用：`--namespaces t-a,t-b` 或 `--discover`（kubectl 找 `t-*`）；**未加 `--execute` 為 dry-run**（只列 payload 與指令）；執行時先 patch 既有 ResourceQuota，`NotFound` 則 fallback 到 apply 完整 manifest（ResourceQuota＋LimitRange） |

### 2.2 欄位映射（plans.yaml → ResourceQuota hard）

`requests_cpu→requests.cpu`、`requests/limits_memory_mib→requests/limits.memory`（可整除 1024 轉 Gi，否則保留 Mi）、`services_nodeports→services.nodeports`（=對外埠上限）、`services_loadbalancers→services.loadbalancers`（驗證必須為 0）、`requests_storage_gib→requests.storage`、`requests_nvidia_com_gpu→requests.nvidia.com/gpu`（仅 dedicated-gpu）、pods／services／persistentvolumeclaims 直映射。LimitRange 由 `limits.container`／`limits.pod` 渲染（defaultRequest／default／max／min）。

### 2.3 驗證規則（load 後、套用前强制）

- 6 方案 id 唯一、tier ∈ {shared, dedicated}、quota 必填欄位齐備。
- `services_loadbalancers` 必須 0（租戶不得自建 LB）。
- requests ≤ limits（CPU 支援 `500m` 格式比較、記憶體以 MiB）。
- 信任分級：`shared-mini` 免驗證且 nodeports=0；其余方案 `requires_verification` 必須 true；未驗證共享方案不得開對外埠。
- 錯誤一律 `PlanError`，CLI 回 exit code 2（可被 CI／cron 當 gate）。

### 2.4 與文件的差異【不確定】

- namespace 前綴：任务指定 `t-*`，但 `docs/ops/plans-and-quotas.md` 範例寫 `tenant-<租戶>`。本元件以 `--prefix`（預設 `t-`）參數化，**實際前綴待 owner 定案**。
- 方案代號：plans.yaml 用 `dedicated-linux/gpu/win2022`，文件用 `ded-*`（ops 文件 §7 已標記此不一致）；本元件以 plans.yaml 為準，代號原樣透傳。
- GPU 數（`nvidia.com/gpu: 1`）與所有配額數值仍為【推定】，待 3.10 成本模型與 benchmark。

## 三、測試證據

```
cd hwyuan-operators/plan-controller && pytest tests/ -q
→ 32 passed in 0.23s
```

測試涵蓋：真實 plans.yaml 載入（6 方案）與驗證通過、7 類驗證拒絕（LB≠0、requests>limits CPU／記憶體、shared-mini 規則×2、dedicated 需驗證、未知 tier、缺 quota）、單位轉換（MiB→Gi／保留 Mi）、GPU 鍵仅 dedicated-gpu、manifest shape、YAML round-trip、patch payload JSON、discover 前綴過濾與失敗、apply dry-run 不觸碰 runner、execute patch 成功路徑、NotFound→apply fallback 路徑（含 LimitRange）、CLI 五個進程內案例（render stdout／out-dir 12 檔、未知方案 exit 2、apply 缺參數 exit 2、dry-run 列 payload、坏路徑 exit 2）。

CLI 實測（真 plans.yaml）：`render` 輸出 dedicated-gpu hard 值與 ops 文件 §2 表一致（16/32 CPU、60/120 GiB、pods 40、nodeports 20、storage 500Gi、gpu 1）；`patch --plan dedicated-gpu` payload 正确。

## 四、未解決事項（移交）

1. **未接線到實際叢集**：`--discover`／`--execute` 需 Lab 叢集憑證；本包全程 dry-run＋假 runner，未在真叢集驗證 patch fallback 行為。
2. **租戶方案來源**：ops 文件 §6 假設 DB `tenants.plan` 欄位，但 backend `models.py` 無此欄位（WORKPKG-Q §七已記，pending-decisions B5）。本元件目前以 CLI 參數指定方案，**「偵測 DB 變更→自動套用」的 reconciler 迴圈未做**（需先定 DB 欄位，且不得寫 backend）。
3. **降級現用量檢查**（§6.4：降級前先檢查現用量、提示縮容）未實作——需讀叢集實際用量（`kubectl describe resourcequota`），属下一輪。
4. namespace 前綴（`t-` vs `tenant-`）與方案代號統一，待 owner 定案。
5. 所有配額／價格數值【推定】，待 3.10。
6. 本包未執行 git commit（repo 無 .git，沿 WORKPKG-Q §五.8 做法）。