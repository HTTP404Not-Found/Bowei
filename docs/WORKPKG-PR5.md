# WORKPKG-PR5 — Compose volumes 靜默缺口修正（USER-JOURNEY-4 P1-2）

日期：2026-12-18
範圍：`hwyuan-portal/backend`（6 檔）＋新測試 1 檔。**chart 未改**（generic-app 本就支援 volumes）。
禁區遵守：未碰 `apps.py` create/delete、`admin.py`、`PortEditor.tsx`。

## 背景（症状）

`docs/USER-JOURNEY-4-compose.md` P1-2 實測：貼入含 volumes 的 compose（web=nginx:alpine
挂载 `web-content:/usr/share/nginx/html`、cache=redis:alpine 挂载 `redis-data:/data`）→
建立堆疊 → **volumes 沒有渲染進集群**（Deployment 沒 mount、沒有 PVC/emptyDir），
**也沒有任何警告**。definition 裡看得到頂層 named volumes，集群裡什麼都沒有。

## 根因（五層斷鏈，全在 portal 後端；chart 本身已支援）

1. **`services/compose_convert.py`**：服務層 `volumes:` 挂载完全未解析——`_entries()`
   對 volumes 零條目，`convert_compose_advanced()` 的服務迴圈忽略 `spec["volumes"]`。
   頂層 named volumes 會進 definition，但**挂载路徑（mount path）在任何層都不存在**。
2. **`schemas.py` `StackServiceIn`**：無 volumes 欄位——商店式 services 輸入與
   `PATCH :update` 在 schema 層丢挂载（compose 輸入路徑走 converted dict，不经此模型，
   但轉換層根本沒產生挂载）。
3. **`services/stack_deploy.py` `build_spec()`**：values 写死 `persistent: False`、
   無 `volumes` 鍵 → chart 收到 `volumes: []`。
4. **`services/argocd_kubectl.py` `_helm_parameters()`**：零 volumes 參數映射——與 CW1
   修過的 command/env 同類 bug。**生產 backend＝kubectl**
   （`platform/portal/backend.yaml:138`），這是必改主路徑。
5. **`routers/stacks.py` `export_compose()`**：compose.yaml 匯出不還原服務層挂载
   （round-trip 丢失，匯出再匯入挂载消失）。

次要：`services/direct_deploy.py` direct 路徑（回退用）無任何 volume 處理。

Chart 端能力盤點（**已支援，无需改动**）：

- `values.schema.json`：`volumes[]` items required `path`（pattern `^/`）＋`type`
  （enum `emptyDir|persistent`），另有 `name`／`size`／`storageClass`／`readOnly`，
  `additionalProperties: false`。
- `persistent` → StatefulSet＋volumeClaimTemplates（PVC，RWO，預設 storageClass
  `ebs-gp3`、size `10Gi`）；`emptyDir` → Deployment＋volumeMounts。
- `generic-app.volName`（BUG-IE-1）：卷名 slug 化。

## 修正設計（映射規則）

| compose 写法 | 映射 | 報告條目 |
|---|---|---|
| named volume（`data:/data`、`{type: volume, source, target}`） | `persistent` → StatefulSet＋PVC（size 取頂層宣告，默认 1024MB→`1Gi`） | `mapped`（已對應） |
| host path bind（`/x:/y`、`./x:/y`、`../`、`~/`、Windows `C:\x`、`{type: bind}`） | `emptyDir`＋標注：平台不挂载 hostPath，主機資料不會帶入容器 | `adjusted` |
| anonymous volume（只有 target，`/data`） | `emptyDir`＋標注：暫時性儲存，重啟即失 | `noted` |
| `tmpfs`／`npipe` | 丢棄＋明確警告（請改用 named volume 或 host path） | `noted` |
| 无效路径（target 不以 `/` 開頭） | 丢棄＋明確警告 | `noted` |

實作要点：

- 新函式 `compose_convert.parse_service_volumes(name, spec, top_volumes)`：解析
  short／long syntax、Windows 磁碟機路徑、`:ro`／`:rw` mode；回傳
  `(volumes, entries)`。volume 條目形體
  `{name, path, type, size_mb, read_only, source}`；`source` 保留供匯出 round-trip。
- `validate_compose`／`convert_compose_advanced`／簡易 `POST /v1/stacks:convert`
  三條路徑全部接通——每筆挂载都產生轉換條目，**绝不靜默**。
- 服務挂载引用但頂層未宣告的 named volume（compose 允許隱式宣告）一併收進頂層
  `definition.volumes`——否則刪除防護（persistent volume 確認）與 UI 看不到它們。
- `stack_deploy.chart_volumes()`：definition mounts → chart `volumes[]`；卷名經
  DNS label 消毒＋去重（chart 直接以 `name` 作为 PVC 名）；`size_mb`→`1Gi`/`<n>Mi`。
  `build_spec` 的 `persistent` 由 volumes 推導（不再是写死 False）。
- `argocd_kubectl._helm_parameters`：`volumes[i].path/.type/.name/.size/.storageClass/
  .readOnly` 陣列語法（沿 `ports[i].*`／`command[i]` 慣例）；无效 type 降为 emptyDir、
  非 `/` 路徑跳過（chart schema 要求）。
- `direct_deploy.build_manifests`：emptyDir 渲染 Pod `volumes`＋`volumeMounts`
  （卷名沿 volName 慣例）；**persistent → `DeployError` fail-loud**（指向
  `ARGOCD_BACKEND=kubectl`），绝不靜默丢。
- `export_compose`：服务层挂载匯出为 `source:path[:ro]`（anonymous→`path`），
  compose.yaml round-trip 不丢。
- **前端无需改动**：`app/compose/page.tsx` 的 `STATUS_LABEL` 已含 `mapped: '已對應'`，
  分組渲染已含 mapped；警告條目（adjusted/noted）不挡住建堆疊（只有 blocked 挡）。

## 改动檔案

| 檔 | 改动 |
|---|---|
| `backend/app/services/compose_convert.py` | 新 `parse_service_volumes()`＋`_size_mb_to_chart()`；`_entries`／`validate_compose`／`convert_compose_advanced` 接通；頂層 volumes 收隱式宣告；docstring 更新 |
| `backend/app/schemas.py` | 新 `StackServiceVolumeIn`（path pattern `^/`、type enum）；`StackServiceIn.volumes` 欄位 |
| `backend/app/services/stack_deploy.py` | 新 `chart_volumes()`＋`_chart_size()`；`build_spec` 传 volumes、`persistent` 推導；docstring 已知限制更新 |
| `backend/app/services/argocd_kubectl.py` | `_helm_parameters` 加 `volumes[i].*` 映射（主路徑） |
| `backend/app/routers/stacks.py` | 簡易 convert 端點加服務 volumes；`export_compose` 加挂载匯出 |
| `backend/app/services/direct_deploy.py` | emptyDir 渲染 volumes/volumeMounts；persistent `DeployError` fail-loud |
| `backend/tests/test_workpkg_pr5.py` | **新檔**：18 個測試（解析／轉換／chart values／helm 參數／direct／API round-trip） |

## 驗證

- `pytest tests/test_workpkg_pr5.py`：**18 passed**。
- 全量後端 suite `pytest tests/`：**1131 passed**（無回归；含 test_stacks／
  test_compose_advanced_wpv／test_workpkg_bz7／cw1／bo1）。
- helm template smoke（persistent＋emptyDir 混合，PC1 compose 等效參數）：
  渲染出 `StatefulSet`＋`volumeClaimTemplates`（`storage: 1Gi`、RWO）＋
  `mountPath: /usr/share/nginx/html`（PVC）＋`mountPath: /data`（`emptyDir: {}`）✓。
- chart helm-unittest（chart 未改，确认仍綠）：20 suites／**73 passed**／5 snapshots。
- 禁區確認：`apps.py`、`admin.py`、`PortEditor.tsx` 零改动。

## 遗留／后续

- compose `command`／`env` 仍未渲染進集群（CW1 修了 helm 參數層，但 `build_spec`
  的 `run_options` 只放 ports）——屬另一包，不在 PR5 範圍。
- host path bind mount 降級為 emptyDir＋`adjusted` 標注（多租戶隔离策略：平台不
  挂载 hostPath）；若未来要真 hostPath，需節點層設計。
- `direct` backend（回退路徑）不支援 PVC／StatefulSet，persistent volume 直接
  fail-loud 并指向 kubectl backend——这是刻意的（fail-loud 優先於靜默）。
- P1-2 的使用者故事验证（真实集群建堆疊→看 PVC／mount）需部署後实测；本包以
  離線測試＋helm template smoke 验证到 chart 渲染层。
