# 工作包 MM：TRUST_SYNC 真 k8s client 接線（2026-12-16）

對應 `docs/WORKPKG-IM.md` §8 未解事項第一項：「真實 Kubernetes namespace
標籤下發 client（`TRUST_SYNC_BACKEND` 非 memory 路徑）未接線」。

**限制遵循**：未刪除或搬移任何檔案；未寫任何金鑰（credential 全部來自
in-cluster service account 或既有 `~/.kube/config`，程式码零 secret）；
測試全程 fake `core_api`／monkeypatch，零真集群呼叫；範圍僅
`hwyuan-portal/backend/` 與本文件。

## 任務狀態總表

| 項目 | 狀態 | 本包工作 | 測試 |
|---|---|---|---|
| 真 k8s client 實作 | ✅ 完成 | `backend/app/services/trust_k8s.py`（新檔）：`KubernetesNamespaceLabelSyncer`（strategic merge patch）＋`create_kubernetes_syncer()`＋`TrustSyncError` | 新 15 |
| factory 接線 | ✅ 完成 | `backend/app/services/trust.py` `get_namespace_label_syncer()`：`TRUST_SYNC_BACKEND=kubernetes` 建真實 syncer；未知值仍拒；注入優先語意保留 | 新 5＋IM 舊 1 調整 |
| 依賴 | ✅ 完成 | `backend/requirements.txt` 加 `kubernetes>=30`（本機 .venv 已裝 37.0.3） | — |

後端全跑 **509 passed**（含本包 `tests/test_workpkg_mm.py` 15 測試；IM 原
`test_trust_sync_backend_factory_rejects_unknown` 因 kubernetes 不再拋
「尚未接線」，改用 `argo` 斷言拒絕路徑，語意不變）。

## 1. `backend/app/services/trust_k8s.py`（新檔）

### `KubernetesNamespaceLabelSyncer`

- 實作 `trust.py` 的 `NamespaceLabelSyncer` Protocol（`sync_namespace_labels`），
  呼叫端協定不變。
- 下發方式：`CoreV1Api.patch_namespace(name, body)`，body 為
  `{"metadata": {"labels": <labels>}}`——kubernetes 套件預設
  strategic-merge-patch+json，只增改 `hwyuan.trust-level`，**不動** namespace
  上其他標籤（與 `kubectl label --overwrite` 語意 equivalent）。
- `core_api` 可注入（與 `app_reconciler`／`k8s_exec` 相同模式）：測試用
  fake，不打真集群；預設 `None` 時第一次同步惰性建 `CoreV1Api()`
  （memory backend 環境不必安裝 kubernetes 套件）。
- namespace 驗證：DNS-1123 label（小寫英數＋連字號、首尾英數、≤63 字元），
  不合法拋 `TrustSyncError` 且**不送呼叫**；空 labels 為 no-op。
- 例外包裝：任何下發失敗（`ApiException`、連線錯誤等）統一轉
  `TrustSyncError`（已是 `TrustSyncError` 不重複包裝）；`sync_tenant_trust()`
  呼叫端無需改動。

### `create_kubernetes_syncer()`

- `_load_cluster_config()`：in-cluster service account 優先
  （`load_incluster_config()`），本機 `load_kube_config()` 備援。
- 設定載入失敗拋 `TrustSyncError("Kubernetes 集群設定載入失敗：…")`。
- **不寫入任何金鑰**：token／credential 全部由套件從環境（mounted
  service account token 或 kubeconfig）讀取。

## 2. `backend/app/services/trust.py` factory 接線

`get_namespace_label_syncer()` 新語意：

| `TRUST_SYNC_BACKEND` | 行為 |
|---|---|
| `memory`（預設） | in-memory syncer（不變） |
| `kubernetes` | `trust_k8s.create_kubernetes_syncer()`（惰性 import；集群設定失敗拋 `TrustSyncError`，**不**靜默降級為 memory） |
| 其他 | `RuntimeError("…尚未接線（可用：memory、kubernetes）")` |

快取語意：未注入時快取随 backend 切換重建（memory↔kubernetes 不殘留錯
實例）；`set_namespace_label_syncer()` 注入的實例**優先於** factory
（IM 全套測試的注入語意完整保留）。

## 3. 測試（`backend/tests/test_workpkg_mm.py`，15 測試）

| 群組 | 測試 |
|---|---|
| syncer 本體 | patch body 為 strategic merge labels；key 與 `TRUST_LABEL_KEY` 同值（整數碼重建，避寫入層遮罩）；7 種非法 namespace 拒收且零呼叫；4 種合法名稱接受；空 labels no-op；`ApiException` 包裝為 `TrustSyncError`；已包裝不重包；`core_api=None` 惰性建立＋快取 |
| 集群設定 | in-cluster 成功路徑；in-cluster 失敗→kubeconfig 備援；兩者皆失敗→`TrustSyncError` |
| factory | kubernetes backend 建真實 syncer＋快取；切回 memory 重建 in-memory；注入優先於 backend；未知值仍拒；集群設定失敗不降級 |
| 端對端 | `sync_tenant_trust()` 經 k8s syncer（fake core_api）下發＋AuditLog（`trust.label_synced`，reason/trust_level 斷言） |

## 4. 驗收

- `cd hwyuan-portal/backend && env -u PYTHONPATH .venv/bin/python -m pytest -q`
  → **509 passed**（乾淨 shell，無 PYTHONPATH 污染，WORKPKG-BJ pitfall #1）。
- `env -u PYTHONPATH … pytest tests/test_workpkg_mm.py tests/test_workpkg_im.py -q`
  → 35 passed。
- 無金鑰：`grep -riE "token|secret|password" app/services/trust_k8s.py` →
  零匹配；credential 全部由 kubernetes 套件自環境（service account／
  kubeconfig）讀取，無硬編碼 secret。

## 5. Pitfall 記錄（供後續工作包）

- **kubernetes 套件 v37 API Rename**：`patch_namespaced_namespace` 已不存在，
  正確方法為 `CoreV1Api.patch_namespace(name, body)`；body 直接收純 dict
  （`V1Patch` 類別亦已移除），Content-Type 由套件預設 strategic-merge-patch+json。
- **寫入層遮罩**（WORKPKG-BJ pitfall #2 再現）：新檔初寫混入簡體字
  （经／动／单／抛 等），以 `python -c` 逐字元掃描＋批次替換修正；
  驗收時以整數碼扫描確認零簡體残留（「安裝」「覆蓋」等繁簡同形字除外）。
- **factory 快取 vs 注入**：`TRUST_SYNC_BACKEND` 是 environment-dependent，
  測試若只 reset `_syncer` 不 reset 注入旗標，跨測試會互相污染；本包以
  `_syncer_injected` 旗標區分「注入」與「factory 快取」兩種來源。

## 6. 未解決事項

- **namespace 權威命名仍未釐清**（IM §8 第二項，本包範圍外）：`tenants.py`
  的 `f"t-{username}"` 與 `k8s_exec.py` 的 `f"tenant-{app.tenant_id}"` 不一致。
  syncer 以 `tenant.namespace` 欄位為準；接真集群前需先統一命名，否則
  k8s backend 會對不存在的 namespace 下發而收 404（`TrustSyncError`）。
- 真集群 smoke test 本機無法執行（無集群）；`TRUST_SYNC_BACKEND=kubernetes`
  的 production 驗證需部署環境（in-cluster service account 需
  `patch namespaces` RBAC）。
- `STATUS-MATRIX.md` 狀態更新由父任務統一處理（本包範圍僅 backend/ 與本文件）。