# 工作包 IR：1.43c＋1.41 前端接真 API（營運節點數字、重新平衡、商店頁）

日期：2026-12-16
範圍：`hwyuan-portal/frontend/`（lib/api.ts、app/admin/page.tsx、app/page.tsx、app/deploy/DeployWizard.tsx）＋本文件。
约束：不得刪除或搬移任何檔案；同一步驟失敗 3 次即停手；不寫金鑰；繁體中文台灣用字。

## 背景（勘查結果）

後端（1.54 之後）已具备的能力，前端先前未接：

| 後端端點／欄位 | 先前前端狀態 |
|---|---|
| `NodeOut.cpu_used_millicores`／`memory_used_mb`／`pod_count` | `ApiNode` 型別無此三欄位；admin 頁 KPI 卡與節點卡显示「示意」數字（矩陣記「數字未接 kubectl」） |
| `POST /v1/admin/nodes/{id}:cordon`／`:uncordon`／`:drain` | 節點卡「封鎖／排空」按钮无 onClick（死按钮）；api.ts 无对应 client |
| `RebalanceRequest.action`（plan/execute/pause/resume）＋`threshold_percent`；`RebalanceOut.threshold_percent`／`paused` | `rebalance()` 只送 `{asg_name, reason}`；面板无 action／門檻；「暫停自動搬移」按钮 disabled（佔位） |
| `GET /v1/catalog/templates?category=` | 商店頁分類篩選在前端做，未用後端參數 |
| `GET /v1/registries`（`RegistryOut`：id/name/registry_host/secret_ref） | 商店頁與部署精靈的「私有憑證」下拉硬編碼 `registry-alice`；api.ts 完全無 registries client |

注意：後端 `NodeOut` 的用量欄位由 production 叢集同步（schemas.py 預設 0）；本機無 Lab 後端可實測真數字，前端以「API 模式顯示後端值、mock 模式標示意」處理。

## 改动明细

### 1. `lib/api.ts`
- `ApiNode` 新增选用栏位：`cpu_used_millicores?`／`memory_used_mb?`／`pod_count?`（旧后端未回传时前端以 0 预设，向后兼容）。
- 新增 `cordonNode()`／`uncordonNode()`／`drainNode()`（POST `/v1/admin/nodes/{id}:cordon|:uncordon|:drain`，带 Bearer token）。
- `rebalance()` 改为收 `ApiRebalanceRequest`（`action?: 'plan'|'execute'|'pause'|'resume'`、`threshold_percent?: number`）；`ApiRebalanceResult` 新增 `threshold_percent?`／`paused?`。
- 新增 `ApiRegistry` 型别与 `fetchRegistries()`（GET `/v1/registries`）。

### 2. `app/admin/page.tsx`（1.43c）
- **KPI 卡接真数字**：API 模式下以 `NodeOut` 用量栏位加总计算「容器（Pod）N 個」「CPU 用量 X%（已用／容量 vCPU）」「記憶體用量 Y%」；mock 模式保留示意值并加「（示意）」标记。
- **节点卡接真数字＋操作**：API 模式改以节点物件渲染（每节点显示 CPU／記憶體用量百分比与绝对值、pod_count、非 active 状态提示）；「封鎖（cordon）」「解除封鎖（uncordon）」「排空（drain）」按钮依节点状态显示并接真端点（drain 有 confirm 确认）；操作就地更新节点状态，错误以红色横条显示。mock 模式按钮停用并注记「需後端 API 连线」。
- **重新平衡面板**：新增 action 下拉（plan／execute／pause／resume）与門檻（%）输入（1–100）；结果区显示回报的 `threshold_percent` 与 `paused`；新增「自動搬移状态」行。
- **「暫停自動搬移」按钮**：由 disabled 佔位改为接 `rebalance({action: pause|resume})`（依最近回报的 paused 状态切换），暂停时按钮变色并显示「自動搬移已暫停（點擊恢復）」。
- 页首资料来源注记改为「資料來源：GET /v1/admin/nodes」。

### 3. `app/page.tsx`（1.41 商店頁）
- **分类筛选走後端**：`fetchCatalogTemplates({category})`（useEffect 依赖 category，切换分类重新请求）；mock fallback 时保留前端过滤。
- **私有凭证下拉接真 API**：`fetchRegistries()` best-effort 载入住户 registry 清单（显示 name＋registry_host）；未登入或失败时仅显示「無」。
- 部署链接带 `&registry=<id>` 参数（部署精灵预设选中）。

### 4. `app/deploy/DeployWizard.tsx`
- 步骤 4「私有 registry 憑證」下拉由硬编码 `registry-alice` 改为 `fetchRegistries()` 真实清单；支援 `?registry=` 查询参数预选。
- 步骤 5 确认页新增「私有憑證」行（显示 name／registry_host／secret_ref；不显示、不储存明文 credential，并注明明文由调用端转送 Secrets Manager）。
- `createApp` payload 不变（后端 `AppCreate` 无 registry 栏位，凭证选择目前为前端状态，见未解决事项）。

## 验收

- `npx tsc --noEmit`：exit 0。
- `npm run build`：exit 0，11 个路由（/ 4.57kB、/admin 6.89kB、/deploy 7.9kB 等），无警告。
  - 注：第一次 build 因 sibling agent 并发 build 造成 `.next` 目录 ENOENT 冲突失败；清除 `.next` 重跑即通过（未达 3 次失败停手门槛）。

## 未解决事项（交接）

1. **用量数字真实性**：`NodeOut` 用量栏位由后端同步丛集资料；本机无 Lab 后端，未能实测 kubectl 真数字上画。部署到 Lab 后应以 `kubectl top nodes`／`kubectl get pods -A` 抽查 admin 页数字一致。
2. **createApp 不带 registry**：后端 `AppCreate` schema 无 registry／secret_ref 栏位；商店／部署精灵的凭证选择不会随 POST /v1/apps 送出。需后端加栏位（或走 image-importer 独立流程）才能真正生效——属后端工作包范围。
3. **SSE 重连上限**：沿用 WORKPKG-M 已知限制（重连上限后需手动重启串流）。
4. **控制节点区**（RKE2 server 卡片）仍为静态示意文字，后端无对应端点。
5. **ASG 静态表**：仍为示意（真资料以「查詢」按钮 GET 结果显示），沿用 WORKPKG-M 交接。