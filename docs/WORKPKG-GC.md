# WORKPKG-GC：BL-061 — portal-api 側 GNP apiGroup 探測／注入

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 GC）
> 範圍：`hwyuan-portal/backend/`（新增 service、測試、設計文件、README 環境變數列）＋本檔（新檔）
> 關聯：`docs/WORKPKG-ED.md`（chart 側 `calicoGlobalPolicy.apiGroup` 可配置機制）、`docs/WORKPKG-CD.md`（缺陷 A：canal 叢集只有 `crd.projectcalico.org/v1`）、`docs/BACKLOG.md` BL-061
> 檔案規則：未刪除或搬移任何檔案；僅新增檔案與最小幅度新增內容。

## 1. 結論

1. **portal-api 側探測＋注入已實作**：新增 `hwyuan-portal/backend/app/services/tenant_chart.py`，
   提供「探測叢集 GlobalNetworkPolicy CRD → 決定 apiGroup（canal=`crd.projectcalico.org/v1`／
   calico=`projectcalico.org/v3`）→ 組出 tenant chart 的 helm 召喚參數或 values」完整介面：
   - `probe_gnp_api_group()`：唯讀執行 `kubectl get crd -o json`，解析 CRD 的 `spec.group`
     與 served versions，得出實際 apiVersion（不寫死叢集類型）。
   - `resolve_gnp_api_group()`：決策優先序 `override` → 環境變數 `TENANT_GNP_API_GROUP` →
     叢集探測 → 回落 chart 預設 `projectcalico.org/v3`；`strict=True` 時探測失敗直接拋錯，
     避免在 canal 叢集靜默注入 v3 而重演 WORKPKG-CD 缺陷 A。
   - `prepare_tenant_chart_command()`：單一入口，回傳 `(helm argv, decision)`；decision
     （apiGroup／source／detail）可寫入 audit log。
   - `tenant_chart_helm_command()`／`tenant_chart_values()`：把 apiGroup 寫進
     `--set calicoGlobalPolicy.apiGroup=...` 或 nested values（供 Argo CD／values.yaml 路徑）。
   - CLI：`python -m app.services.tenant_chart`（唯讀自檢；`--helm-args` 只印 helm 參數）。
2. **本叢集（rke2-canal）實測命中**：CLI 探測回傳
   `{"apiGroup": "crd.projectcalico.org/v1", "source": "probe"}`；以同一決策直接執行
   `helm template`，GlobalNetworkPolicy 渲染為 `apiVersion: crd.projectcalico.org/v1`
   （其餘資源 `v1`／`networking.k8s.io/v1` 不變）。
3. **標準 Calico 路徑有測試覆蓋**：fake CRD（`spec.group=projectcalico.org`、served v3）
   探測回 `projectcalico.org/v3`；`--override calico`／`TENANT_GNP_API_GROUP=calico`
   亦注入 `projectcalico.org/v3`，並經 helm 算繪驗證。
4. **測試**：新增 `tests/test_workpkg_gc.py` 31 tests 全過（含 2 個真實 helm 算繪案例）；
   全套 `pytest -q` 341 passed。
5. **不改既有行為**：未改動任何既有 router／service 邏輯；本包是新增模組與文件，現有
   portal-api 啟動與 API 行為不變。

## 2. 設計摘要

### 2.1 決策優先序

| 順位 | 來源 | 條件 | `source` | 結果 |
|---|---|---|---|---|
| 1 | 呼叫端 `override` 參數 | 非空 | `config` | 正規化後採用（`canal`／`calico`／完整 apiVersion） |
| 2 | 環境變數 `TENANT_GNP_API_GROUP` | 非空 | `config` | 同上 |
| 3 | 叢集 CRD 探測 | `kubectl get crd -o json` 找到 kind=GlobalNetworkPolicy | `probe` | 取 CRD `spec.group`＋第一個 served version |
| 4 | 回落 chart 預設 | 探測失敗且 `strict=False` | `fallback` | `projectcalico.org/v3`（detail 記錯誤原因） |
| — | `strict=True` 且探測失敗 | — | — | 拋 `GnpProbeError` |

- 非法設定值（空字串以外的不合法 apiVersion／別名）**fail-fast** 拋 `ValueError`，
  不會把壞值塞進 helm `--set`。
- 同時存在兩種 CRD 時偏好 `projectcalico.org/*`（標準 Calico／operator 叢集），
  其次 `crd.projectcalico.org/*`（canal）；同一 CRD 只取 `served=true` 的 version。
- 探測只讀（`get crd`），不建立／修改任何叢集資源，也不含任何金鑰。

### 2.2 呼叫端用法

```python
from app.services import tenant_chart

argv, decision = tenant_chart.prepare_tenant_chart_command(
    tenant="alice",
    chart_path="/srv/charts/tenant",
    tier="shared",
    namespace="default",
    strict=True,            # 部署路徑建議開啟：探測失敗不靜默回落
    kubeconfig=None,        # 或由環境 KUBECONFIG 提供
)
# argv: ["helm", "upgrade", "--install", "tenant-alice", "/srv/charts/tenant",
#        "--namespace", "default", "--set", "tenant=alice",
#        "--set", "tier=shared",
#        "--set", "calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1"]
```

走 values 物件的路徑（如 Argo CD Application）：

```python
values = tenant_chart.tenant_chart_values(
    "alice",
    api_group=decision.api_group,   # 或 "canal" / "calico"
    tier="shared",
    base_values={"resourceQuota": {"hard": {"pods": "20"}}},
)
# values["calicoGlobalPolicy"]["apiGroup"] == "crd.projectcalico.org/v1"
```

### 2.3 環境變數

| 變數 | 用途 | 預設 |
|---|---|---|
| `TENANT_GNP_API_GROUP` | 手動覆寫 apiGroup（`canal`／`calico`／完整 apiVersion）；未設時自動探測 | 空（自動探測） |
| `KUBECONFIG` | 探測用 kubeconfig 路徑（或呼叫端傳 `kubeconfig=`） | kubectl 預設 |
| `KUBECTL_BIN` | CLI 使用的 kubectl 執行檔 | `kubectl` |

### 2.4 變更明細

| 檔案 | 變更 |
|---|---|
| `hwyuan-portal/backend/app/services/tenant_chart.py` | **新增**：探測／決策／helm 參數／values／CLI（無外部依賴，僅標準庫） |
| `hwyuan-portal/backend/tests/test_workpkg_gc.py` | **新增**：31 tests（正規化、CRD 探測、優先序、strict、helm 參數、values、真實算繪） |
| `hwyuan-portal/backend/docs/tenant-chart-gnp-apigroup.md` | **新增**：呼叫端整合設計文件 |
| `hwyuan-portal/backend/README.md` | 新增 `TENANT_GNP_API_GROUP` 環境變數列（一行） |
| `docs/WORKPKG-GC.md` | **新增**：本工作包報告 |

## 3. 證據

### 3.1 本叢集（canal）即時探測＋helm 參數

```
$ cd hwyuan-portal/backend
$ KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml .venv/bin/python -m app.services.tenant_chart
{
  "apiGroup": "crd.projectcalico.org/v1",
  "source": "probe",
  "detail": "由叢集 CRD 探測（crd.projectcalico.org/v1）"
}

$ KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml .venv/bin/python -m app.services.tenant_chart --helm-args
--set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1
```

### 3.2 探測→注入→實際算繪（strict 模式，無 override）

```
decision: {'apiGroup': 'crd.projectcalico.org/v1', 'source': 'probe', 'detail': '由叢集 CRD 探測（crd.projectcalico.org/v1）'}
argv: helm template tenant-gc-e2e /home/ubuntu/hwyuan/hwyuan-charts/charts/tenant \
      --namespace default --set tenant=gc-e2e --set tier=shared \
      --set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1
helm rc: 0
apiVersions rendered: ['apiVersion: crd.projectcalico.org/v1',
                       'apiVersion: networking.k8s.io/v1',
                       'apiVersion: v1']
```

### 3.3 測試

```
$ cd hwyuan-portal/backend && .venv/bin/python -m pytest tests/test_workpkg_gc.py -q
31 passed, 1 warning in 0.24s
  （含 test_real_chart_render_uses_injected_api_group：canal→crd.projectcalico.org/v1、
    calico→projectcalico.org/v3 兩次真實 helm template）

$ .venv/bin/python -m pytest -q
341 passed, 1 warning in 20.16s
```

測試覆蓋：canal／calico 別名與非法值 fail-fast；CRD JSON 解析（served version、
非 GNP CRD 忽略、壞 JSON、無 CRD）；雙 CRD 偏好 projectcalico.org；override／env
優先且不呼叫 kubectl；strict 拋錯與非 strict 回落；helm `--set` 組裝（upgrade／
template、tier、extra_args、namespace）；values deep-copy 不污染 base；CLI 輸出。

### 3.4 實作檔案

- `hwyuan-portal/backend/app/services/tenant_chart.py`（新增，約 400 行含 docstring）
- `hwyuan-portal/backend/tests/test_workpkg_gc.py`（新增，31 tests）
- `hwyuan-portal/backend/docs/tenant-chart-gnp-apigroup.md`（新增）
- `hwyuan-portal/backend/README.md`（僅新增一列環境變數）
- `docs/WORKPKG-GC.md`（本檔）

## 4. 未解決事項

1. **portal-api 尚無實際 helm 部署租戶 chart 的呼叫路徑**：現行 backend 沒有呼叫 helm 的
   部署流程（租戶 chart 目前由 GitOps／人工 helm 指令部署）。本包已備妥 `prepare_tenant_chart_command()`／
   `tenant_chart_values()` 作為接線入口；實際 deployment 路徑接上時直接呼叫即可，
   【建議】以 `strict=True` 並把 decision 寫入 AuditLog。此接線屬後續整合工作。
2. **真 Calico（projectcalico.org/v3）叢集未實測**：v3 路徑僅以 fake CRD、override 與
   `helm template` 算繪驗證【推定：標準 Calico operator 叢集行為一致】，本叢集為 canal
   無法實測 v3 端。
3. **探測 RBAC 未納入 deploy manifest**：`kubectl get crd` 需要 cluster-scope list CRD 權限
   （或從外部以 kubeconfig 執行）。本包未改 `hwyuan-portal/deploy` 的 ServiceAccount／
   RBAC；若 portal-api pod 無此權限，探測會失敗並依 `strict` 決定拋錯或回落。接線時
   需確認部署身分權限或提供 kubeconfig。
4. **探測無快取**：每次呼叫會執行一次 `kubectl get crd`（逾時預設 15s）。高頻部署情境
   可在呼叫端快取 decision；本包未加。
5. **未新增 HTTP 診斷端點**：目前以 service API＋CLI 自檢為主；若需 admin 端點
   （例如 `GET /v1/admin/tenant-chart/gnp-api-group`）可另開小包（需處理 kubectl
   在 request path 的逾時與權限）。
6. **BL-061 其餘部分**（dedicated tier 集群實測 BLOCKED、真 Calico 集群量測）非本包
   範圍，仍列於 `docs/BACKLOG.md`。
