# WORKPKG-BD — stack chart LimitRange 巢狀結構 bug 修復＋helm unittest 回規（2026-12-16）

> 承接 WORKPKG-AW「集群端發現的問題 A」：`templates/limitrange.yaml` 把巢狀
> `{requests, limits}` 整包 toYaml 塞進 LimitRange 的 `default:`／`defaultRequest:` 欄位，
> 但 LimitRange API schema 要的是 **flat 資源標量**（`cpu: "1"`、`memory: 1Gi`）。
> 後果：用預設 values 直接 `helm install` 在 server-side apply 報錯
> `.spec.limits[0].default.limits: expected any scalar, got &{map[...]}`，**install 直接失敗**。
> helm unittest 測不到，因為它只做 template 渲染，不送 API server 驗證 schema。

## 結論

| 項目 | 結果 |
|---|---|
| 重現（helm template 看輸出形狀） | ✅ 預設 values 渲染出巢狀 `default.limits.cpu`／`default.requests.*`（bug 確認） |
| 模板修復 | ✅ `values.yaml` 改為 flat 標量；`limitrange.yaml` 改用新 helper `stack.flatResource` 展平 |
| 向後相容 | ✅ 舊版巢狀 `{requests, limits}` 寫法仍可用（模板 defensively 展平） |
| helm unittest 回規断言 | ✅ 新增 `tests/stack_bd_test.yaml`（5 case） |
| helm lint | ✅ exit 0 |
| helm unittest | ✅ 3 suites／26 tests 全過（含既有 21 條，無回退） |

## 修改內容

### 1. `charts/stack/values.yaml`
`limitRange.default`／`defaultRequest` 從巢狀改為 flat 標量：

```yaml
limitRange:
  enabled: true
  default:               # → spec.limits[].default（容器預設上限）
    cpu: "1"
    memory: 1Gi
  defaultRequest:        # → spec.limits[].defaultRequest（容器預設請求）
    cpu: 100m
    memory: 128Mi
```

### 2. `charts/stack/templates/_helpers.tpl`（新增 helper）
`stack.flatResource`：輸入 `(dict "res" <map> "prefer" "limits"|"requests")`，輸出 flat YAML：
- 有巢狀的 `.prefer` 鍵 → 取該巢狀 map（`default` prefer `limits`、`defaultRequest` prefer `requests`）
- 無 prefer 鍵但只有一個巢狀 map → 取該巢狀 map
- flat 標量 → 直接輸出，並**剔除值為 null 的鍵**（helm 深合并殘留，即 AW 繞法必須顯式 `requests: null` 的原因；現在模板自動處理）

### 3. `charts/stack/templates/limitrange.yaml`
`default:`／`defaultRequest:` 從 `toYaml .` 改為經 `stack.flatResource` 展平後輸出。

### 4. `charts/stack/tests/stack_bd_test.yaml`（新檔，5 case）
1. 預設值為 flat 標量：`spec.limits[0].default.cpu == "1"`、`default.memory == 1Gi`、`defaultRequest.cpu == 100m`、`defaultRequest.memory == 128Mi`
2. **API schema 回規**：`default.requests`／`default.limits`／`defaultRequest.requests`／`defaultRequest.limits` 必須為 null（巢狀鍵不得出現）
3. 舊版巢狀寫法向後相容：巢狀 `{requests, limits}` 被展平（default 取 limits、defaultRequest 取 requests）
4. AW 绕法形状（flat＋`requests: null` 深合并殘留）：null 殘留鍵被剔除、值正確
5. `limitRange.enabled=false` 時不產生文件

### 5. `charts/stack/README.md`
`limitRange.default`／`defaultRequest` 欄位說明更新為 flat 標量語義＋巢狀禁令註記。

## 證據

```
$ helm lint . --set tenant=alice --set stack=blog
1 chart(s) linted, 0 chart(s) failed          # exit 0

$ helm unittest .
Test Suites: 3 passed, 3 total
Tests:       26 passed, 26 total
```

修復後 `helm template` 的 LimitRange 輸出（預設 values）：

```yaml
spec:
  limits:
    - type: Container
      default:
        cpu: "1"
        memory: 1Gi
      defaultRequest:
        cpu: 100m
        memory: 128Mi
```

三種輸入形狀實測（皆輸出 flat 標量）：
- 預設 flat values ✅
- 舊版巢狀 `{requests:{cpu:250m,...}, limits:{cpu:"2",...}}` → 展平為 `default: {cpu: "2", memory: 2Gi}` ✅
- AW 繞法（flat＋`requests: null`／`limits: null`）→ null 剔除、不殘留 ✅

## 未解決事項／后续建议

1. **本機無可送 API 的驗證路徑**：unittest 與 lint 仍屬渲染層；AW 建議的
   「`helm template | kubectl apply --dry-run=server`」schema 驗證需在健康集群上補跑一次
   （建議納入下次 WORKPKG 集群端驗收，用預設 values 直接 install 驗）。
2. WORKPKG-AW 問題 B（VAP `tenant-image-source` 佔位符）、C（`dependencyWait.image` 佔位）、
   D（CNI 無 GNP enforcement）不在本包范围，维持 OPEN。
3. gitops 端若有 pin 舊巢狀 values 的 release，升級時模板向後相容可無痛過渡，但建議同步改 flat。

## 范围確認

- 只動 `hwyuan-charts/charts/stack/`（templates、values、tests、README）＋本檔；未觸碰 hwyuan-gitops（BC 範圍）。
- 無金鑰、無對外動作。
