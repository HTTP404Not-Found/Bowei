# 工作包 JE：1.37a docker-run-parser 前端精靈整合＋host 參數自動改派專屬節點（2026-12-16）

> 任務：STATUS-MATRIX 1.37a 備註「前端精靈整合與 host 參數自動改派專屬節點未做」→ 本包完成 hwyuan-portal 前端部署精靈與 hwyuan-operators/docker-run-parser（＋dispatch-engine）的解析／派送決策整合，並回填 STATUS-MATRIX。
> 範圍：`hwyuan-portal/`（backend＋frontend）、`hwyuan-operators/docker-run-parser/STATUS.md`（只追加註記，未改程式碼）、`STATUS-MATRIX.md` 1.37a 列、本檔。
> 環境限制：無真叢集、不呼叫 aws／kubectl；解析與派送決策為純本地邏輯（`shlex`／`dataclasses`／`typing`），鏡像移植後保持無網路呼叫、無子行程。
> 部署邊界：portal backend 不得跨 repo import operators 套件（`app_reconciler.py` docstring 明訂）→ 採**鏡像副本＋docstring 標註＋parity 一致性測試**。
> 追加規則：不得刪除或搬移任何檔案（鏡像僅用 `cp` 新增副本，operators 原檔保留）；同一步驟失敗 3 次即停手。
> 全域規則：繁體中文臺灣用字；不寫入金鑰、密碼、權杖。

## 一、執行步驟與結果

### ① 盤點（完成）
- `hwyuan-operators/docker-run-parser/parser.py`（347 行）：`parse_docker_run()`、`RunOptions` dataclass、`_DOCKER_SOCK_PATHS`；docker run 指令 → 結構化 run_options（38 欄）＋`host_level`／`docker_socket`／`dedicated_reasons`／`warnings` 標註。30 測試通過。
- `hwyuan-operators/dispatch-engine/engine.py`（214 行）：`decide()`／`decide_dict()`；節點池 `shared`／`dedicated-x86`／`dedicated-gpu`／`dedicated-arm64`／`dedicated-windows-2022`／`reject`；Docker Schema 1 → 拒絕；host 層級參數（`--network host`、`--privileged`、宿主路徑 bind mount、`cap_add` 等）→ 自動改派專屬節點；`--gpus` → dedicated-gpu。52 測試通過。
- 前端現況（WORKPKG-AF 交付）：`lib/docker-run.ts` 前端本地解析（提示層）、`app/deploy/DeployWizard.tsx` 步驟 4 解析按鈕、步驟 5 `POST /v1/apps`。缺：後端權威解析／派送決策、精靈顯示決策結果、建立應用時攜帶原始指令。

### ② Backend：鏡像移植（完成）
- `cp` 兩檔至 `hwyuan-portal/backend/app/services/`（新增副本，原檔不動）：
  - `docker_run_parser.py`（鏡像 `docker-run-parser/parser.py`）
  - `dispatch_engine.py`（鏡像 `dispatch-engine/engine.py`）
- 兩檔 docstring 加「【工作包 JE 鏡像】…修改請兩處同步」標註，一致性由 ⑤ parity 測試把關。

### ③ Backend：API（完成）
- `app/schemas.py`：
  - `AppCreate` 新增 `docker_run_command: str | None = None`。
  - 新增 `DockerRunParseRequest`（`command: str`＋`image_info: dict | None`）與 `DockerRunParseOut`（`run_options: dict`、`dispatch: dict`、`assumed_image: bool = False`）。
- 新增 `app/routers/docker_run.py`：
  - `POST /v1/docker-run/parse` — 解析 docker run 指令＋計算派送決策（`parse()` → `decide_dict()`）；未提供 `image_info` 時以 `DEFAULT_IMAGE_INFO = {"os": "linux", "architectures": ["linux/amd64"], "schema_version": 2}` 假設並回 `assumed_image=true`。
  - `decide_dispatch_for_app(command, os)` — parse 端點與 `create_app` 共用同一權威決策路徑。
- `app/main.py`：import `docker_run`＋`include_router(docker_run.router)`。⚠ 與 sibling subagent（sa-9-ca3ce761）同檔並行修改，已 grep 確認兩處註冊存活；FastAPI 0.168.1 路由表頂層為 `_IncludedRouter`，路徑經 `original_router` 遞迴確認 `/v1/docker-run/parse` 已註冊。

### ④ Backend：create_app 權威改派（完成）
- `app/routers/apps.py` `create_app`：
  - 收 `docker_run_command` 時呼叫 `decide_dispatch_for_app()`。
  - 決策 `status == "rejected"`（如 Docker Schema 1）→ `HTTPException(422, "派送決策拒絕：…")`。
  - 否則於 `run_options.model_dump()` **之後**注入四鍵：`dispatch`（完整決策）、`host_level`（bool）、`gpu_required`（bool）、`dedicated_reasons`（list）→ 不改 `RunOptions` schema、**無需 migration**，`test_apps.py` 精確相等斷言不受影響。
  - AuditLog detail 加 `dispatch_pool`／`dispatch_status`（改派留痕）。

### ⑤ 測試（完成）
- 新增 `backend/tests/test_docker_run.py`（27 測試）三段：
  1. `POST /v1/docker-run/parse`：鑑權、各 host 參數 → 節點池改派、schema 1 拒絕、無映像不 crashes。
  2. `POST /v1/apps` 帶 `docker_run_command` → `run_options["dispatch"]` 權威決策＋audit；rejected → 422。
  3. **parity**：`importlib.util.spec_from_file_location` 載入 operators 原檔（`/home/ubuntu/hwyuan/hwyuan-operators/`）與 backend 鏡像，比對「相同輸入→相同輸出」（operators 目錄不存在時 skip）。注意：dataclass 模組需先註冊 `sys.modules`，否則 `exec_module` 拋 `AttributeError: 'NoneType' object has no attribute '__dict__'`（已修）。
- 實測行為驗證（`python -c`）：`--network host`＋`/etc` bind mount → `dedicated-x86`；`--gpus all` → `dedicated-gpu`；一般指令 → `shared`；`/var/run/docker.sock` → `shared`＋dind sidecar note；schema 1 → `reject`「平台支援已淘汰，拒絕部署」。
- **結果**：`tests/test_docker_run.py` → 27 passed；backend 全套 `pytest tests/` → **464 passed**。

### ⑥ Frontend：精靈整合（完成）
- `lib/api.ts`：
  - `AppCreatePayload` 加 `docker_run_command?: string`。
  - 新增 `DispatchDecision`／`DockerRunParseOut` 型別與 `parseDockerRunCommand()`（`POST /v1/docker-run/parse`）。
- `app/deploy/DeployWizard.tsx`：
  - 步驟 4「解析」→ 前端本地解析後**同步送後端取權威派送決策**；後端不可用（未登入／離線）時退回前端 hostLevel 提示，不擋流程。
  - 步驟 4 新增後端決策顯示框：節點池標籤＋狀態（ok／coming_soon／rejected）＋原因＋備註；rejected 紅字示警「此指令無法部署」。
  - 步驟 1「派送結果」與步驟 5「執行位置」由硬編「共享節點池（Kata microVM）」改為吃 `dispatch.pool`（`POOL_LABELS` 中文映射；無決策時保留原預設）。
  - 步驟 5 `handleDeploy()` 攜帶 `docker_run_command`（後端權威改派；決策被拒絕時 422 顯示於 submitError）。
- `lib/docker-run.ts`：檔頭註解更新（權威解析改由後端提供，本檔保留為離線／未登入即時預覽）。
- **結果**：`npx tsc --noEmit` → exit 0；`npm run build` → exit 0（Next.js 15.1.6，`/deploy` 8.73 kB）。

### ⑦ 狀態回填（完成）
- `STATUS-MATRIX.md` 1.37a：部分 → **完成**，備註加【WORKPKG-JE】整合證據。
- `hwyuan-operators/docker-run-parser/STATUS.md`「未做」節：首項（部署精靈前端整合）加 ~~刪除線~~＋【WORKPKG-JE】已整合註記（未改程式碼、未刪檔）。

## 二、修改檔案清單

| 檔案 | 動作 |
|---|---|
| `hwyuan-portal/backend/app/services/docker_run_parser.py` | 新增（鏡像副本＋JE docstring） |
| `hwyuan-portal/backend/app/services/dispatch_engine.py` | 新增（鏡像副本＋JE docstring） |
| `hwyuan-portal/backend/app/schemas.py` | 修改（`AppCreate.docker_run_command`、`DockerRunParseRequest`／`Out`） |
| `hwyuan-portal/backend/app/routers/docker_run.py` | 新增（`POST /v1/docker-run/parse`＋`decide_dispatch_for_app`） |
| `hwyuan-portal/backend/app/main.py` | 修改（import＋include_router；與 sibling 並行，已驗證存活） |
| `hwyuan-portal/backend/app/routers/apps.py` | 修改（create_app 權威改派＋422＋audit detail） |
| `hwyuan-portal/backend/tests/test_docker_run.py` | 新增（27 測試，含 parity） |
| `hwyuan-portal/frontend/lib/api.ts` | 修改（`DispatchDecision`／`DockerRunParseOut`／`parseDockerRunCommand`／`docker_run_command`） |
| `hwyuan-portal/frontend/app/deploy/DeployWizard.tsx` | 修改（步驟 1／4／5 整合後端決策） |
| `hwyuan-portal/frontend/lib/docker-run.ts` | 修改（檔頭註解） |
| `STATUS-MATRIX.md` | 修改（1.37a 部分→完成） |
| `hwyuan-operators/docker-run-parser/STATUS.md` | 修改（未做項加 JE 註記） |
| `docs/WORKPKG-JE.md` | 新增（本檔） |

operators 原檔（`docker-run-parser/parser.py`、`dispatch-engine/engine.py`）**未修改**。

## 三、驗收對照

- [x] tsc 過：`npx tsc --noEmit` exit 0
- [x] build 過：`npm run build` exit 0
- [x] pytest 過：`tests/test_docker_run.py` 27 passed；全套 464 passed
- [x] WORKPKG-JE.md：本檔
- [x] host 參數自動改派專屬節點：後端權威（`decide_dispatch_for_app`）＋前端顯示＋`run_options["dispatch"]` 留痕＋audit
- [x] 前端精靈整合：步驟 1／4／5 吃後端決策；離線退回前端提示
- [x] 不寫金鑰：本檔與程式碼無任何憑據內容
- [x] 未刪除／搬移檔案：僅新增與追加修改

## 四、未解決事項（移交）

1. **真叢集派送未接**：決策結果目前寫入 `run_options["dispatch"]`（JSON 留痕），Argo／集群端實際節點指派屬 1.37（維持「部分」，真叢集接入未做）。
2. **runOptions → K8s values 渲染**：下游 `compose-converter`／介面定義 4 的渲染層未做（parsers STATUS 原列未做項，屬其他任務）。
3. **`--user` 使用者名稱轉 UID**：【待實測】，屬下游 securityContext 渲染。
4. **parity 測試路徑**：硬編 `/home/ubuntu/hwyuan/hwyuan-operators/`，CI 環境若無 operators repo 會 skip（設計如此，非缺陷）。
5. **鏡像同步紀律**：operators 原檔更新時需手動同步鏡像（docstring 已標註；parity 測試會抓到不一致）。
6. **前端 E2E**：本包未跑 Playwright（無後端＋集群環境）；tsc／build 已覆蓋型別與編譯層。