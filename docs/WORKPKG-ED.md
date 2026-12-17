# WORKPKG-ED：1.19a GNP apiGroup 可配置（canal=v1／calico=v3）＋helm unittest

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 ED）
> 範圍：`hwyuan-charts/charts/tenant/`（values.yaml、templates/globalnetworkpolicy.yaml、tests/tenant_test.yaml）＋本檔（新檔）
> 關聯：`docs/WORKPKG-BZ.md` 新发现 ①（apiVersion 與 lab 集群 CRD 群組不匹配）、`docs/WORKPKG-BX.md` T4–T7（使用 crd.projectcalico.org/v1）
> 衝突檢查：`docs/WORKPKG-CD.md` 不存在（檢查時 2026-12-16 15:2x），無檔案層衝突；模板僅改 apiVersion 一行＋新增註解，未改模板檔名。

## 1. 結論

1. **GNP apiVersion 已改為可配置**：新增 `calicoGlobalPolicy.apiGroup` values 欄位，
   預設 `projectcalico.org/v3`（標準 Calico）；canal 環境（rke2-canal 的 CRD 服务於
   `crd.projectcalico.org/v1`，見 WORKPKG-BZ §1.2）由部署流程（portal-api／values 注入）
   設為 `crd.projectcalico.org/v1`。模板留空（null）時以 `default` 过滤器回落預設值。
2. **helm unittest 全過**：24 passed／24 total（原 21＋新增 3：預設值、canal 覆寫、null 回落）。
3. **算繪實測**：
   - `--set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1` → `apiVersion: crd.projectcalico.org/v1` ✅
   - 預設 → `apiVersion: projectcalico.org/v3` ✅
   - `helm lint` 通過。
4. **向後相容**：未設 apiGroup 時行為與原模板完全一致（既有部署不受影響）；
   未刪除或搬移任何檔案，僅新增內容。

## 2. 變更明細

| 檔案 | 變更 |
|---|---|
| `charts/tenant/values.yaml` | `calicoGlobalPolicy` 下新增 `apiGroup: projectcalico.org/v3`（含 canal 說明註解） |
| `charts/tenant/templates/globalnetworkpolicy.yaml` | `apiVersion:` 一行改為 `{{ .Values.calicoGlobalPolicy.apiGroup \| default "projectcalico.org/v3" }}`＋兩行註解；其餘（名稱、order、types、namespaceSelector、egress deny 清單、Allow 基準）未動 |
| `charts/tenant/tests/tenant_test.yaml` | 新增 3 個測試案例（apiGroup 預設／canal 覆寫／null 回落）；原有測試未改 |

## 3. 證據

```
$ helm unittest charts/tenant
Charts:      1 passed, 1 total
Tests:       24 passed, 24 total        # 修改前基線：21 passed

$ helm template t tenant --set tenant=canal-lab \
    --set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1 \
    -s templates/globalnetworkpolicy.yaml | grep apiVersion
apiVersion: crd.projectcalico.org/v1

$ helm template t tenant --set tenant=std -s templates/globalnetworkpolicy.yaml | grep apiVersion
apiVersion: projectcalico.org/v3

$ helm lint charts/tenant --set tenant=alice
1 chart(s) linted, 0 chart(s) failed
```

新增測試案例（tests/tenant_test.yaml）：
- 「GNP apiVersion 預設為 projectcalico.org/v3（標準 Calico）」
- 「GNP apiVersion 可設為 crd.projectcalico.org/v1（canal 環境，WORKPKG-BZ 新发现 ①）」
- 「calicoGlobalPolicy.apiGroup 留空（null）時回落預設 projectcalico.org/v3」

## 4. 未解決事項

1. **portal-api 注入未實作**：本包只完成 chart 側可配置机制；「部署流程依集群 CRD 群組探测／
   注入 apiGroup」属 portal-api 侧工作（BZ §6 建议 1 的另一半），未在本包範圍。
2. **真 Calico 集群未實測**：canal 側 apiVersion 已由 BZ Phase A 実測（crd.projectcalico.org/v1
   生效）；`projectcalico.org/v3` 為標準 Calico 文義，本包仅做算繪验证【推定：未在真 Calico 集群跑】。
3. **cluster-scope 探测可选项**：若未来想免注入自动探测（读集群 CRD `spec.group`），需 helm hook 或
   portal-api 查询，超出本包範圍；目前以显式 values 注入为准。