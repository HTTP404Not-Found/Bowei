# WORKPKG-PA3：階段 A–前端（PortEditor＋/apps/[id] 連接埠區塊＋DeployWizard 整合）

- 日期：2026-12-18
- 來源：`attachments/app-custom-ports-plan.md` 階段 A 第 7–9 項
- 狀態：**部分完成**（第 7、9 項完成；第 8 項 `/apps/[id]` 連接埠區塊**未落地**，見「未完成」）
- 驗證：`npx tsc --noEmit` 通過（exit 0）

## 做了什麼

### 1. 共用連接埠編輯器 `components/PortEditor.tsx`（阶段 A 第 7 項）✅
- 受控元件：`ports: PortSpec[]`＋`primaryPort: number | null` 由呼叫端持有，
  `onChange(ports, primaryPort)` 回傳；驗證即時跑 `validatePortSpecs()`。
- 表格欄位：主埠單選（radio）、容器埠（number）、協定（TCP/UDP）、
  對外型態（only-cluster／http／tcp／udp）、刪除。
- 規則沿用 `lib/port-policy.ts`（HTTP 主埠候選、SSH_PORTS、selectPrimaryPort 語義）：
  - SSH 埠不能設為 HTTP 主埠（radio 停用＋提示）。
  - 對外型態選 `http` 會同步設為主埠、其他 http 列降為 only-cluster。
  - 刪除主埠 → primaryPort 清空。
  - 新增埠預設＝建議埠中未使用者，否則 8080。
- 對外 TCP／UDP 选项标注「（階段 B）」＋提示「尚未開放」（阶段 B 需先决策，见计划 §3）。
- `maxExternalPorts`（方案上限）即时显示对外埠计数并参与验证。
- 导出 `initialSpecsFromExposed(exposedPorts)`：映像 ExposedPorts → 初始 PortSpec
  （主埠→http、其余 only-cluster、協定一律 TCP），保留 BQ1 语义。
- 样式集中在 `app/globals.css`（`.port-editor__*`、`.ports-status__endpoints`），
  元件内无 inline style。

### 2. `/apps/[id]/page.tsx`「連接埠」區塊（阶段 A 第 8 项）❌ 未落地
- **实际状态**：grep 确认 page.tsx 仍只有旧显示
  `['連接埠', ports.length ? ports.join('、') : '不對外']`（L864），
  无 PortEditor 挂载、无 PATCH 储存、无生效状态轮询、无 422 栏位讯息显示。
- 前置建设已备好（见下），待补作：
  - `PortsPanel`（仿 `AutoScalingPanel`／`saveAutoScaling` 模式）：
    `portsToSpecs(app.run_options.ports, primary_port)` 初始化 → PortEditor →
    `updateApp(id, { run_options: { ...merged, ports, primary_port } })` → `load()`。
  - **PATCH 语义注意**：后端 `update_app` 以 `body.run_options.model_dump()`
    **整包覆写** run_options → 前端必须先 merge 既有 env/volumes/command/stdin/tty/args，
    否则会洗掉其他设定。
  - 储存后轮询 `fetchApp` 至 `status === 'running'`；`fetchAppPorts`（GET /v1/apps/{id}/ports）
    显示生效状态与外部网址（端点 PA1 在建，404 时降级显示）。
  - 422 栏位讯息：`ApiError.fields`（已实作）逐栏显示。

### 3. `DeployWizard.tsx` 整合（阶段 A 第 9 项）✅
- 步骤 1「連接埠」KV 列：BQ1 的单一 radio 换成 PortEditor（同一元件）。
- `runImageInspect` 成功 → `initialSpecsFromExposed()` 初始化 specs＋primaryPort；
  失败 → 清空。
- **双格式送出（不回归）**：
  - 使用者未改动（`portsCustomized === false`）→ 维持 BQ1 旧格式
    `ports: int[]`（ExposedPorts 权威 → docker run -p 解析 fallback）。
  - 使用者改动过 → `ports: PortSpec[]`（dict，PA1 后端契约；后端未落地时 422
    显示于 submitError）＋`primary_port`。
  - 送出前 `validatePortSpecs()` 把关，有错误挡下并显示。
- `primary_port` 判定改为 `sentPorts.some(...)`（相容 int 与 dict 两种格式）。
- CV1 守卫未动：「平台不会预填任何映像」文案、`disabled={step===1 && !hasImage}`、
  部署按钮 `!deployImage.trim()` 条件全部保留。

## 改了哪些檔

| 档案 | 变更 |
|---|---|
| `components/PortEditor.tsx` | **新建**（247 行）：共用受控编辑器＋`initialSpecsFromExposed()` |
| `lib/port-policy.ts` | 追加 WORKPKG-PA3 段落（43→约 186 行）：`PortProtocol`／`PortExpose`／`PortSpec`／`RunOptionPort`／`PORT_PROTOCOLS`／`PORT_EXPOSES`／`PORT_EXPOSE_LABELS`／`isPortSpec`／`portContainerPort`／`toPortSpec`／`portsToSpecs`／`formatPortLabel`／`PortIssue`／`validatePortSpecs` |
| `lib/api.ts` | `RunOptionPort` 转出；`ApiError.fields`＋422 detail 数组解析；`ApiApp.run_options.ports`／`AppCreatePayload.run_options.ports` 扩为 `RunOptionPort[]`；新增 `ApiAppPortsStatus`＋`fetchAppPorts()`（GET /v1/apps/{id}/ports，PA1 契约预定义） |
| `app/globals.css` | 新增 `.port-editor__*`／`.ports-status__endpoints` 样式区 |
| `app/deploy/DeployWizard.tsx` | PortEditor 整合（import、`portSpecs`／`portsCustomized` state、inspect 初始化、handleDeploy 双格式＋验证把关、步骤 1 UI 替换） |
| `app/apps/[id]/page.tsx` | **未改**（第 8 项待补） |

## 契约与型别（PA1 后端在建，前端先定义）

- `RunOptionPort = number | PortSpec`；`PortSpec = { name, container_port, protocol, expose }`。
- `GET /v1/apps/{id}/ports` → `ApiAppPortsStatus`（宽松可选栏位：`desired`／
  `service_ports`／`ingressroute`／`external_endpoints`／`synced`／`updated_at`／`note`）；
  PA1 定案后若有出入，仅需调整此 interface。
- `POST/PATCH /v1/apps` 的 `run_options.ports` 接受 int[] 或 PortSpec[]（混合）。
  **现行后端 `RunOptions.ports: list[int]`** → 送 dict 会 422，属预期（PA1 落地前）。

## 验证

- `npx tsc --noEmit`：通过（exit 0，无错误）。
- 未执行 `npm test`（本包无新增测试档；port-policy 规则沿用既有）。
- 未部署、未改后端档（遵守「不要改 lib/api.ts 以外的后端档」）。

## 未完成／注意事项

1. **第 8 项（/apps/[id] 连接埠区块）未落地**——需补 `PortsPanel`＋PATCH 储存＋
   轮询＋422 显示；注意 run_options 整包覆写语义（先 merge）。
2. PA1 后端（`RunOptions.ports` 收 PortSpec、GET /ports 端点）落地前，
   DeployWizard 自订 ports 与 /apps/[id] 储存会收到 422（前端已如实显示）。
3. 阶段 B（对外 TCP/UDP、NLB、Terraform）需先决策；VAP 禁止租户 ns 建 NodePort
   （WORKPKG-IW／JP 未解决）为阻塞点。
4. 改 port 会滚动重启应用（计划 §5），UI 上线时需在储存按钮附近提示。
5. 重新部署、改 AWS 资源、改 Terraform 均需用户核准（计划 §6）。