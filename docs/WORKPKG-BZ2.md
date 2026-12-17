# WORKPKG-BZ2｜P0/P1 後端安全：刪除 topup 路由＋X-Test-Sub 預設拒絕

> 2026-12-17。後端碼 `hwyuan-portal/backend`；部署走 GitOps（`platform/portal/backend.yaml` digest 釘選 → git-daemon repo main → ArgoCD `platform-portal` 同步）。
> 關聯：金流正式路徑見 `WORKPKG-Z.md`（checkout＋webhook，commit 1.47）；backend image 交付流程沿用 `WORKPKG-BR1.md`／`WORKPKG-BG1.md` 模式。

## 1. 問題定義（review 結論）

### P0：`POST /v1/billing/topup` 任意金額入帳
- `app/routers/billing.py` 的 topup 路由是「直接入帳 stub」：`tenant.wallet.balance_cents += body.amount_cents`，**没有服務商驗章、没有上限、没有冪等**。
- `app/schemas.py` 的 `TopupRequest` 仅限制 `amount_cents: int = Field(ge=1)`——任何持有效租戶 token（或在非 production 環境持任意 `X-Test-Sub`）的呼叫者可把錢包加到任意金額。
- 正式入帳路徑早已存在且安全：`POST /v1/billing/checkout`（建立結帳）→ `POST /v1/billing/webhook`（服務商驗章＋冪等入帳，見 WORKPKG-Z）。topup stub 属多餘的金流偽造面。

### P1：`X-Test-Sub` 預設接受（的身分偽造面）
- `app/auth.py` `get_principal()`：Cognito 未配置（`credentials is None`）且無 ALB token 时，只要 `APP_ENV != "production"` 就接受 `X-Test-Sub` 標頭作为租戶身分。
- **預設 `APP_ENV=development`**（`app/config.py` L28）→ 任何非 production 部署（含本機 dev、忘了設 APP_ENV 的環境、lab 若 override 成 development）中，**無 token 即可偽造任意租戶**（讀餘額、下單、退款都過）。
- WebSocket 路徑（`app/routers/streams.py`）同样委托 `get_principal`，一并受本修正保护。

## 2. 決策與修法

### P0 選擇：**直接刪除路由**（而非「production 才 404」）
理由：
1. topup stub 在**任何環境**都不是合法金流路徑——dev/test 需要入帳時走 checkout＋mock provider 即可（`MockProvider` 沙箱已覆盖）；保留「非 production 可用」等于保留偽造面，且 lab/dev 與 production 行为不一致會掩盖問題。
2. 删除後 FastAPI 無此路由 → **所有環境、所有請求形态一律 404**，不洩露端點存在性，也无需任何環境分支逻辑。
3. 前端影响：`frontend/src/app/(console)/billing/page.tsx` 的儲值按钮呼叫 topup，删除後会收到 404 錯誤——**需跟進迁移到 checkout 流程**（見 §7 待办）。本包范围為後端安全，不动前端。

### P1：預設拒絕＋雙重開關
`get_principal()` fallback 改為：
1. `APP_ENV == "production"` → **永不接受** `X-Test-Sub`（即使开了開關），401。
2. 非 production 也需**明確** `ALLOW_TEST_SUB=1`（只认值 `"1"`，`true`/`yes`/空值一律拒絕）才接受；未开启 → 401「缺少bearer token」。
3. 開關開啟且非 production 时，行为同旧版（读 `X-Test-Sub` 作 sub）。

测试套件影響：既有測試以 `X-Test-Sub` 模拟租戶 → `tests/conftest.py` 新增 autouse fixture 显式 `ALLOW_TEST_SUB=1`（等价于測試環境声明允许）；拒絕行为的測試自行 `monkeypatch.delenv`。

## 3. 改动檔案（`hwyuan-portal/backend/`）

| 档案 | 改动 |
|---|---|
| `app/routers/billing.py` | **删除** `POST /topup` 路由＋`TopupRequest` import；模块 docstring 记载删除理由与替代路徑 |
| `app/schemas.py` | **删除** `TopupRequest`（仅 billing.py 使用）；留 tombstone 註解 |
| `app/auth.py` | `get_principal()` fallback：production 永不接受；非 production 需 `ALLOW_TEST_SUB=1`；docstring 更新 |
| `app/routers/streams.py` | WS docstring 更新（X-Test-Sub 由 get_principal 守衛，預設拒絕）——逻辑無改动（共用 get_principal） |
| `tests/conftest.py` | 新增 autouse `_allow_test_sub` fixture（`ALLOW_TEST_SUB=1`） |
| `tests/test_misc.py` | `test_billing_balance`：topup 断言从 200 改为 404 |
| `tests/test_workpkg_bz2.py` | **新增** 10 条回归測試（下） |

### `tests/test_workpkg_bz2.py` 覆盖
- P0：持租戶 token 打 topup → 404；無 token → 401/404；openapi 路徑表無 `/v1/billing/topup`；balance／checkout 正常路由不受影响（200、可建單、餘額不变動）。
- P1：預設（無開關）X-Test-Sub → 401；無 token 無標頭 → 401（不回退）；`ALLOW_TEST_SUB=1` 非 production → 200；开关值只认 `"1"`（`true`/`yes`/`0`/空/`TRUE` 均 401）；production＋`ALLOW_TEST_SUB=1` → 仍 401；production 無开关 → 401。

## 4. pytest

- `tests/test_workpkg_bz2.py`＋`test_misc.py`＋`test_workpkg_z.py`：全过。
- **全套**：`879 passed, 1 failed`（880 总）。
  - 唯一失败 `tests/test_seed_demo.py::test_seed_is_idempotent`（`apps_updated==2` 预期 0）：**与 BZ2 无关**——并行包 WORKPKG-BZ8 于 19:26 修改 `scripts/seed_demo.py` 新增 volumes backfill 分支，其判断 `not (app.run_options or {}).get("volumes")` 对 `volumes: []`（falsy 空列表）恒真 → 每次 seed 都「更新」2 个 app。该测试只 import `app.db`／`app.models`／`seed_demo`，BZ2 未触碰这些档案。建议 BZ8 自行修正为 `"volumes" not in (app.run_options or {})` 或同步更新测试。

## 5. 构建与部署（GitOps）

- Image：`hwyuan-portal-backend:bz2-20261217-r1`，`docker build --platform linux/amd64` → ECR push。
  - **Index digest（钉选用）**：`sha256:f567292836219563319227151a76c6c501624658ec063e06b66cd40ede69b8bc`
  - amd64 manifest：`sha256:5ae77d482a0bc2bd06388d6742a44e2e3bcd30741fdabaf5f9c90d1a0b934d5a`
- GitOps：先读 git-daemon pod 内最新 main（`3b655af`，BR1）→ 在 pod 内 clone 上改 `platform/portal/backend.yaml` image digest（前值 `6bc719f4…`＝BR1）→ commit **`85750e0`** → push main（pod 内本地 path push，非 daemon 外部 push）。
- ArgoCD `platform-portal`：Synced/Healthy @ `85750e0`；backend Deployment rollout 完成。
  - 新 pod：`backend-8668f84d5d-5lss4`，imageID `…hwyuan-portal-backend@sha256:f5672928…`。
- 本地 `hwyuan-gitops/platform/portal/backend.yaml` 镜像档已同步为 main 内容（原本落后两个版本：93812efd→6bc719f4→f5672928）。

## 6. 验证（部署后实测）

### Pod 内（`backend-8668f84d5d-5lss4`，APP_ENV=production）
| 请求 | 预期 | 实测 |
|---|---|---|
| `GET /health` | 200 | ✅ 200 |
| `GET /v1/plans`（公开） | 200 | ✅ 200 |
| `POST /v1/billing/topup` 無 token | 404/401 | ✅ **404** |
| `POST /v1/billing/topup` ＋X-Test-Sub | 404/401 | ✅ **404** |
| `POST /v1/billing/topup` ＋假 Bearer | 404/401 | ✅ **404** |
| `GET /v1/billing/balance` 無 token | 401 | ✅ 401（auth 守卫不回退） |
| `GET /v1/billing/balance` ＋X-Test-Sub（production） | 401 | ✅ 401（production 永不接受） |
| `POST /v1/billing/checkout` ＋假 Bearer | 401 | ✅ 401（路由存在、auth 生效——正常路由不受影响） |

### 公网（`https://console.hwyuan.uk`）
- `POST /v1/billing/topup`（無 token／＋X-Test-Sub）→ ✅ 404
- `GET /v1/billing/balance` 無 token → ✅ 401

### pytest 侧
- production 下 openapi.json 本身 404（`DOCS_ENABLED` 随 APP_ENV，既有行为）；路由删除在 openapi 的断言由 dev 模式测试 `test_topup_not_in_openapi` 覆盖（pytest 通过）。
- 「租戶 token 打 topup → 404」在 production 无法用真 Cognito token 演示（需真实账号），但路由已删除 → **任何请求形态都 404**（上表三种形态实测），等价成立。

## 7. 待办／备注
1. **前端 billing 頁儲值按钮**仍呼叫 topup → 删除後会 404。跟進：迁移到 `POST /v1/billing/checkout`（拿 `checkout_url` 導向結帳頁），或移除按钮。属前端包范围。
2. **本機 dev／测试脚本**若依赖 `X-Test-Sub`，现在需显式 `ALLOW_TEST_SUB=1`（且 APP_ENV 非 production）。`docs/api-guide.md`、`FRONTEND-ROUTES.md` 等文件中 X-Test-Sub 的说明可顺带更新（未动，避免与并行包冲突）。
3. `test_seed_demo` 失败属并行包 WORKPKG-BZ8 的 seed 改动（§4），非本包范围。
4. 本包未动 `deploy/backend.yaml`、`deploy/lab-override/backend.yaml` 本地快照（chart 默认值无 topup/X-Test-Sub 相关项，无需变更）。