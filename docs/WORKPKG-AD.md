# WORKPKG-AD：tenant chart tier 標籤 ＋ generic-app Windows 排程（toleration／nodeSelector）

日期：2026-12-16。範圍：`hwyuan-charts/charts/tenant/`、`hwyuan-charts/charts/generic-app/`。
背景缺口來源：`hwyuan-gitops/docs/WORKPKG-F.md`（接口層唯一實質缺口：`platform.hwyuan.uk/tier` 標籤無產出方）；`plan/docs/tasks.md` 2.19（generic-app Windows 模式）。

## 結論

- **tenant chart**：新增 `tier` value（預設 `shared`），`tenant.labels` 範本產出 `platform.hwyuan.uk/tier` 標籤；`shared` 與 `dedicated` 均產出。dedicated-mutate／dedicated-validate 准入政策的 `namespaceSelector: tier=dedicated` 錨定與 VAP tier 變數（讀 `labels['platform.hwyuan.uk/tier']`）自此有 repo 內的標籤來源。
- **generic-app chart**：新增可設 `nodeSelector`／`tolerations`；`os: windows` 時自動附加 `os=windows NoSchedule` 預設 toleration（使用者已自帶同值 toleration 則不重複附加，自訂值保留）；`os: windows` ＋ `runOptions.dockerSocket: true` 時算繪失敗（2.19 DoD：Windows 模式不產生 dind）。
- helm lint、helm unittest 全過；helm template 实测確認。

## 逐項變更

### 1. tenant chart（任務 1.19 缺口修補）

| 檔案 | 變更 |
|---|---|
| `charts/tenant/values.yaml` | 新增 `tier: shared`（shared \| dedicated；由部署流程／portal-api 注入） |
| `charts/tenant/templates/_helpers.tpl` | `tenant.labels` 新增 `platform.hwyuan.uk/tier: {{ .Values.tier \| quote }}` |
| `charts/tenant/tests/tenant_test.yaml` | 既有 2 個全標籤 equal 測試補上 tier 標籤；新增 3 個測試 |

新增測試（3）：
1. tier 預設 shared，Namespace 產出 `platform.hwyuan.uk/tier: shared`
2. `tier: dedicated` 時 Namespace 產出 `platform.hwyuan.uk/tier: dedicated`
3. tier 標籤同樣出現在 ResourceQuota（`tenant.labels` 為共用範本，Namespace／ResourceQuota／LimitRange／NetworkPolicy／GNP 一致產出）

### 2. generic-app chart（任務 2.19）

| 檔案 | 變更 |
|---|---|
| `charts/generic-app/values.yaml` | 新增 `nodeSelector: {}`、`tolerations: []`（含範例註解） |
| `charts/generic-app/values.schema.json` | 新增 `nodeSelector`（object）、`tolerations`（array，item 欄位含 key/operator/value/effect/tolerationSeconds）；schema 為 `additionalProperties: false`，不加會挡(values) |
| `charts/generic-app/templates/_helpers.tpl` | `generic-app.podSpec`：透傳 `nodeSelector`；tolerations 邏輯——`os: windows` 時若無 `os=windows` 項則附加 `{key: os, operator: Equal, value: windows, effect: NoSchedule}`；新增 windows＋dockerSocket 的 `fail` 守衛 |
| `charts/generic-app/tests/windows_test.yaml` | **新檔**，9 個測試 |

新增測試（9）：
1. `os: windows` → `spec.template.spec.os.name: windows` ＋ 預設 `runtimeClassName: windows-2022`
2. `runtimeClassName` 可覆寫
3. `os: windows` 預設附加 `os=windows NoSchedule` toleration
4. 自訂 tolerations 保留 ＋ 預設 os toleration 仍附加
5. 自帶 `os=windows` toleration 時不重複附加（equal 全清單）
6. `nodeSelector` 透傳 Pod spec
7. linux 模式無自訂值時不渲染 `tolerations`（不誤加 windows 預設）
8. windows＋dockerSocket → `failedTemplate`（不產生 dind）
9. windows＋privileged → `failedTemplate`（沿用 1.21 防呆）

## 驗證證據

環境：helm v4.3.3（`$HOME/.local/bin`）＋ helm-unittest plugin。

```
helm lint charts/tenant charts/generic-app charts/stack   → 3 chart(s) linted, 0 failed（exit 0）
helm unittest charts/tenant     → 21 passed（原 18 ＋ 新 3）
helm unittest charts/generic-app → 29 passed（原 20 ＋ 新 9；快照 5 passed，未受影響）
helm unittest charts/stack      → 14 passed（未改動，回歸確認）
```

helm template 实测：
- `helm template t1 charts/tenant --set tenant=alice --set tier=dedicated` → Namespace／ResourceQuota labels 含 `platform.hwyuan.uk/tier: "dedicated"`
- `helm template w1 charts/generic-app -f examples/windows.yaml` → `os.name: windows`、`runtimeClassName: "windows-2022"`、`tolerations: [os=windows NoSchedule]`
- `helm template w2 --set os=windows --set runOptions.dockerSocket=true` → exit 1，錯誤訊息為 windows＋dind 守衛

新測試總數 12（≥4 門檻）。

## 未解決事項

- `tier` 值的實際注入方（portal-api）不在本 repo，本工作包只確保 chart 端產出標籤與默认值；portal-api 端注入邏輯【不確定】是否已接上（hwyuan-gitops 不在可寫範圍）。
- generic-app `os: windows` 的健康檢查：现有 HEALTHCHECK→probe 邏輯以 `/bin/sh -c` 實作 CMD-SHELL，Windows 容器無 /bin/sh；2.19 DoD 的「健康檢查」在 windows 模式下的探針形式【不確定】是否需另行設計（本工作包未改動 probe 邏輯，僅補排程與 dind 守衛）。
- windows 模式下 `examples/windows.yaml` 未加 `nodeSelector`（k8s 排 tolleration 已足够錨定 taint；nodeSelector 為可选加值，未強制）。