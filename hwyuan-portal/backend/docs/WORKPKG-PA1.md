# WORKPKG-PA1｜階段 A–後端：PortSpec schema＋埠驗證＋PATCH 驗證＋GET /ports

日期：2026-12-18　範圍：`app-custom-ports-plan.md` 階段 A 第 1、2、4、5 項（第 3 項 Chart 由 PA2 已完成，`argocd_kubectl.py` 本包未動）。

## 做了什麼

### 1. PortSpec schema（`app/schemas.py`）
- 新增 `PortSpec`：`name`（可選）、`container_port`（`AliasChoices("container_port","containerPort","port")`，ge=1/le=65535）、`protocol: Literal["TCP","UDP"]="TCP"`、`expose: Literal["http","tcp","udp","none"]="none"`。
- `before` validator 正規化大小寫（`"udp"`→`"UDP"`、`"HTTP"`→`"http"`；未知協定回落 TCP，與 PA2 chart 寬容一致）。實測教訓：pydantic 2.14.4 smart-union 下 `list[int | PortSpec]` 收 dict 時 `Literal` 不會自动大小寫不敏感，故必须 this validator。
- `model_serializer` 同時输出 `containerPort` 與 `port` 兩個 key——`argocd_kubectl._helm_parameters` 读前者、`template_ports.resolve_primary_port` 读後者，缺一側主埠判定就会回落。
- `RunOptions.ports` 改 `list[int | PortSpec]`：舊資料 `[80]` 寫入、序列化、舊精靈全部照舊（int 成员 dump 後仍是 int，`test_apps.py` 既有等值断言未动）。

### 2. `app/services/port_validation.py`（新檔）
`validate_ports(ports, max_external_ports=None, *, primary_port, plan_id, tenant_plan_id)`，失敗升 `PortValidationError(ValueError)`，`errors` 为 `{"path","message"}` 清單（欄位路徑如 `run_options.ports[1]`）。規則：
1. 範圍 1–65535（int／PortSpec／dict  alike）
2. 重複 `(container_port, protocol)`（80/TCP 與 80/UDP 可共存）
3. 保留埠 `template_ports.SSH_PORTS`（22）不可 `expose=http`、不可 `primary_port`
4. 最多 1 個 HTTP 暴露：显式 `expose=http` ＋ int 主埠（部署端会標它 http，用 `resolve_primary_port` 判定）合計 ≤1
5. `expose=tcp/udp` 数量 ≤ 方案 `max_external_ports`：解析順序 `run_options["plan"]` → `tenant.plan_id` → `DEFAULT_PLAN_ID`（shared-mini=0，与 `quotas.resolve_plan_id` 同語意；DB UUID 不在 plans.yaml 时自然回落）。int 埠不計对外配額（部署端標為集群內 tcp）。
- 另提供 `normalize_port`／`ports_differ`（供稽核 diff）／`resolve_max_external_ports`。

### 3. `app/routers/apps.py`
- **PATCH `/v1/apps/{id}`**：`run_options is not None` 区块先 `validate_ports`（422，`detail={"message","errors":[{path,message}]}`，不部分生效——验证失败时 DB 保留旧值）再 `model_dump()` 写库。`changed_fields` 记 `ports`（经 `ports_differ` 判定实际变化）；稽核 `detail["ports"]={"before","after"}` 塞进**同一笔** `app.update` AuditLog（`test_workpkg_co.py` 的 `.one()` 断言不受影响）。
- **新增 `GET /v1/apps/{id}/ports`**（插在 `/{app_id}/events` 前）：回 `configured`（run_options.ports，权威）＋`primary_port`＋`effective`（kubectl 唯讀 Service ports 与 IngressRoute routes/entryPoints；资源名 `app_reconciler.application_name`、namespace `tenant.namespace`）。kubectl 不存在／rc≠0／逾时／无权限一律 graceful：`available=false`＋`error` 描述，不 5xx。

### 4. 測試
- `tests/test_port_validation.py`（新，22 支）：schema（int 相容、三种 key、大小寫正規化、sctp 回落、双 key dump、混用）＋驗證（範圍、缺埠、重複、同埠异協定、SSH、双 http、int 主埠冲突、配额、方案解析、helper）。
- `tests/test_apps.py` 補 9 支：PATCH 合法 dict spec／舊 int／超范围 422 不生效／重複 422／双 http 422／SSH-http 422／超額 422／稽核 diff／GET /ports graceful。

## 改了哪些檔
| 檔案 | 動作 |
|---|---|
| `app/schemas.py` | 新增 `PortSpec`；`RunOptions.ports` → `list[int \| PortSpec]`；imports 加 `AliasChoices/model_serializer/model_validator` |
| `app/services/port_validation.py` | **新檔**（驗證＋方案配额解析） |
| `app/routers/apps.py` | PATCH 验证＋`changed_fields`/稽核 diff；新增 `GET /{app_id}/ports`＋`_kubectl_port_status` |
| `tests/test_port_validation.py` | **新檔**（22 支） |
| `tests/test_apps.py` | 補 9 支 |
| `docs/WORKPKG-PA1.md` | 本檔 |

**未动**：`app/services/argocd_kubectl.py`（PA2 領域）、Chart、前端、AWS/Terraform/集群。

## 驗證結果
- `pytest tests/test_port_validation.py tests/test_apps.py` → **44 passed**
- 全量 `pytest tests/` → **1054 passed**（85.9s，零失敗；含 PA2 的 `test_workpkg_pa2.py` 与 `test_workpkg_co.py` 稽核断言，无回归）

## 備註／給后续包
- `expose` 預設 `"none"`（集群內）：与 PA2 `argocd_kubectl` 中 dict 未填 expose 时 `or "http"` 的语义不同——新 API 要求显式填写，文件记明。
- 建立应用（POST）目前未跑同一验证（本包范围仅 PATCH）；若要对称，可在 `create_app` 的 `run_options_dict` 组裝处同样呼叫 `validate_ports`。
- 阶段 B（对外 TCP/UDP、tcp-gateway、NLB、VAP 例外）不在本包；`max_external_ports` 解析已就位，PA-B 接上即可。