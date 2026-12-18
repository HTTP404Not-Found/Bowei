# WORKPKG-PA2：protocol 下傳＋chart 探針／多埠 unittest（階段 A 第 3、6 項）

日期：2026-12-18　範圍：`app-custom-ports-plan.md` 階段 A 第 3、6 項。
来源：計畫文件；本包**未**改 schemas.py／routers/apps.py（PA1 負責）、未動集群／AWS。

## 1. 做了什麼

### 1.1 `hwyuan-portal/backend/app/services/argocd_kubectl.py`（`_helm_parameters`）

- **protocol 下傳**：dict port 的 `protocol` 映射為 helm 參數 `ports[i].protocol`
  （舊寫死 `TCP` → UDP 埠經 chart 渲染成 TCP，Service／NetworkPolicy 失效）。
  - 大寫正規化（`udp`→`UDP`）；非 `TCP|UDP` 的未知協定回落 `TCP`（chart
    `values.schema.json` 只收 TCP|UDP，不送非法值）。
  - int 形式（舊資料）固定 `TCP`，向下相容。
- **名稱規則穩定**（避免 Service port name 同名衝突）：
  - HTTP 主埠（int 路徑由 `resolve_primary_port` 決定，或 dict `expose: http`）→ `http`。
  - 其餘 → `port-<containerPort>-<proto小寫>`（如 `port-22-tcp`、`port-53-udp`）。
    舊規則 `port-<n>`（int）與「dict 未填 name 一律 `http`」都會撞名：
    同埠號 TCP/UDP（如 53）、多個未命名 dict 埠。
  - 显式 `name` 照用；撞名時加數字後綴（`metrics-2`），不 silently 改使用者名稱。

### 1.2 Chart（兩份同步：`hwyuan-charts` 源＋`hwyuan-gitops` ArgoCD 用）

- **探針檢查結論：沒有绑死舊埠**。`deployment.yaml`／`_helpers.tpl` 的
  readiness／startup probe 全部由 `healthcheck`（image HEALTHCHECK 轉 exec 指令）
  產生，chart 不渲染任何 httpGet／tcpSocket、不引用任何 port 值；containerPort
  区块（`_helpers.tpl` L277–283）已用 `.protocol | default "TCP"` 透傳協定。
  故探針无需改版；换埠只滾動 containerPort／Service，探針不受影響。
- **Service 多埠**：既有模板已逐埠渲染 `name/port/targetPort/protocol` ✓。
- **IngressRoute**：只取 `expose: http` 的埠（以 name 引用）✓。
- **NetworkPolicy**：`expose: tcp/udp` 逐埠渲染，protocol 透傳 ✓。
- 两份 chart 的既有差異（gitops 版多 BZ3 共享池強制 `runtimeClassName: kata`）
  与本包无关，未触碰；本包新增档两份内容完全一致。
- **新增 `tests/ports_sync_test.yaml`**（两份相同）：
  - 换埠后（80→8080 http＋80 tcp＋5353 UDP）：Service 三埠與協定、
    IngressRoute 只引用 `http`、NetworkPolicy tcp/udp 各埠、Deployment
    containerPort＋protocol、無 readinessProbe（healthcheck 未設）。
  - 旧形态（80 http）对照基准 suite。

## 2. 改了哪些檔

| 檔 | 動作 |
|----|------|
| `hwyuan-portal/backend/app/services/argocd_kubectl.py` | protocol 下傳＋名稱規則（§1.1） |
| `hwyuan-portal/backend/tests/test_workpkg_pa2.py` | 新增：UDP／protocol 映射／名稱穩定／撞名去重／回規（11 案例） |
| `hwyuan-portal/backend/tests/test_workpkg_bq1.py` | helm 路徑 3 处断言 `port-22`→`port-22-tcp`（direct_deploy 路徑未改、断言不动） |
| `hwyuan-charts/charts/generic-app/tests/ports_sync_test.yaml` | 新增 helm unittest（2 suites／6 案例） |
| `hwyuan-gitops/charts/generic-app/tests/ports_sync_test.yaml` | 同上（與源份一致） |
| `docs/WORKPKG-PA2.md` | 本文件 |

## 3. 驗證結果（全通過）

1. **helm unittest（兩份）**：`helm unittest .` → charts 18 suites 全 PASS
   （源 65 tests、gitops 66 tests，含新增 ports_sync 案例；snapshot 5 passed）。
2. **helm template**：`ports=[{80,tcp},{8080,http}]`＋hostname →
   - Service：`port-80-tcp:80`＋`http:8080`（targetPort 同值）✓
   - IngressRoute：`services[0].port: http` → 經 Service 名映射指向 **8080** ✓
   - NetworkPolicy：仅 80/tcp（8080 為 http 不入 NP）✓
   - 两份 chart 渲染結果一致 ✓
3. **pytest**：`test_workpkg_pa2＋bq1＋bo1＋cw1＋nz＋apps` 109 passed；
   全量 `pytest -q`（除 e2e_full）**991 passed**。

## 4. 边界与待办

- dict port 從 API 送入仍需 PA1 解除 `schemas.py` 的 int-only 限制；本包先把
  映射層（argocd_kubectl→chart）打通，PA1 落地後 UDP 即全鏈生效。
- `direct_deploy.py`（非 ArgoCD 路徑）的名稱規則（`port-<n>`）未改——不在本包
  範圍；如需一致可另開工作包。
- 换埠會滾動重啟 Pod（plan §5 風險），UI 提示由 PA 前端包處理。