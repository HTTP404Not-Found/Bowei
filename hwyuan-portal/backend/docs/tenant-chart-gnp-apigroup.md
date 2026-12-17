# Tenant chart Calico GNP apiGroup 探測／注入（BL-061）

`app/services/tenant_chart.py` 是 portal-api 側把 tenant chart 的
`calicoGlobalPolicy.apiGroup` 選擇寫進部署參數的模組。chart 側的可配置欄位見
`docs/WORKPKG-ED.md`（`hwyuan-charts/charts/tenant/values.yaml`）。

## 為什麼需要

tenant chart 的 GlobalNetworkPolicy 模板使用 `calicoGlobalPolicy.apiGroup` 作為
`apiVersion`：

| 叢集類型 | CRD group | apiVersion |
|---|---|---|
| rke2-canal（canal 內嵌 Calico CRD，本叢集） | `crd.projectcalico.org` | `crd.projectcalico.org/v1` |
| 標準 Calico（Tigera operator／Calico API server） | `projectcalico.org` | `projectcalico.org/v3` |

若在 canal 叢集用預設值 `projectcalico.org/v3`，`helm install` 會在 build manifest
階段失敗（`no matches for kind "GlobalNetworkPolicy" in version "projectcalico.org/v3"`，
見 `docs/WORKPKG-CD.md` 缺陷 A）。因此部署前要先決定 apiGroup 並注入 chart。

## 決策優先序

| 順位 | 來源 | 說明 | `decision.source` |
|---|---|---|---|
| 1 | `override` 參數 | `canal`／`calico`／完整 apiVersion；非法值拋 `ValueError` | `config` |
| 2 | 環境變數 `TENANT_GNP_API_GROUP` | 同 override 格式 | `config` |
| 3 | 叢集探測 | 唯讀 `kubectl get crd -o json`，找 kind=`GlobalNetworkPolicy` 的 CRD，取 `spec.group`＋第一個 `served` version | `probe` |
| 4 | 回落 chart 預設 | 僅 `strict=False`；apiGroup=`projectcalico.org/v3` | `fallback` |

同一次探測若同時存在兩種 CRD，偏好 `projectcalico.org/*`（標準 Calico），其次
`crd.projectcalico.org/*`（canal）。`strict=True` 時探測失敗直接拋 `GnpProbeError`，
部署路徑建議開啟，避免靜默注入錯誤 apiVersion。

## 使用方式

```python
from app.services import tenant_chart

argv, decision = tenant_chart.prepare_tenant_chart_command(
    tenant="alice",
    chart_path="/srv/charts/tenant",
    tier="shared",
    namespace="default",
    strict=True,
)
# argv 內含：--set tenant=alice --set tier=shared \
#             --set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1
# decision.to_dict() 可寫入 AuditLog（建議 action: tenant.chart.render）
```

走 values 物件（Argo CD／values.yaml）：

```python
values = tenant_chart.tenant_chart_values(
    "alice",
    api_group=decision.api_group,
    tier="shared",
    base_values={"calicoGlobalPolicy": {"enabled": True}},
)
```

只組 helm 參數片段：

```python
tenant_chart.build_gnp_helm_args("canal")
# ["--set", "calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1"]
```

## 運維自檢（唯讀）

```bash
cd hwyuan-portal/backend
KUBECONFIG=... .venv/bin/python -m app.services.tenant_chart
KUBECONFIG=... .venv/bin/python -m app.services.tenant_chart --helm-args
.venv/bin/python -m app.services.tenant_chart --override canal --helm-args
```

## 環境變數

| 變數 | 用途 | 預設 |
|---|---|---|
| `TENANT_GNP_API_GROUP` | 覆寫 apiGroup（`canal`／`calico`／完整 apiVersion）；空＝自動探測 | 空 |
| `KUBECONFIG` | 探測用 kubeconfig（或程式端傳 `kubeconfig=`） | kubectl 預設 |
| `KUBECTL_BIN` | CLI 使用的 kubectl | `kubectl` |

探測只執行 `kubectl get crd -o json`，不建立或修改任何叢集資源，也不需要任何金鑰；
執行身分需有 list CRD 權限（見 `docs/WORKPKG-GC.md` 未解決事項）。

## 測試

```bash
cd hwyuan-portal/backend
.venv/bin/python -m pytest tests/test_workpkg_gc.py -q
```

`tests/test_workpkg_gc.py` 覆蓋：別名正規化與非法值、canal／calico CRD JSON 探測、
served version 選取、雙 CRD 偏好、override／env 優先序、`strict` 行為、helm 參數與
values 注入；環境有 `helm` 與 tenant chart 時另做真實 `helm template` 算繪驗證。
