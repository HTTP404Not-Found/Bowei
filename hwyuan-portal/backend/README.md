# hwyuan-portal backend

FastAPI 後端骨架，對應 `hwyuan-cloud-plan` tasks 1.31、1.32、1.33、1.38、1.39。
计划文件位置：`hwyuan-plan/hwyuan-cloud-plan-v0.11/docs/`（tasks.md、architecture.md、ui-plan.md）。

## 結構

```
app/
  main.py          # FastAPI entry（create_app + lifespan）
  config.py        # 環境變數設定（無任何硬編碼密鑰）
  db.py            # SQLAlchemy engine / session
  models.py        # 1.32 全部資料表
  schemas.py       # Pydantic request/response
  auth.py          # Cognito JWT 驗證 dependency（1.31）
  middleware.py    # 每 IP／每租戶限流（1.31）
  routers/         # health、tenants、apps、catalog、registries、
                   # subdomains、billing、abuse、admin
  services/
    tenants.py     # 租戶建立流程（1.33）
    subdomains.py  # 子網域驗證與分配（1.39）
alembic/           # migration 骨架（URL 取自 DATABASE_URL）
tests/             # pytest（sqlite in-memory）
```

## 啟動方式

```bash
cd /home/ubuntu/hwyuan/hwyuan-portal/backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 本地开发（无 Cognito 时，用 X-Test-Sub header 模拟身份；
# 生产环境必须设 APP_ENV=production 并配置 COGNITO_*）
DATABASE_URL=sqlite:///./dev.db .venv/bin/uvicorn app.main:app --reload --port 8000

# 测试
.venv/bin/python -m pytest -q
```

## 环境变数

| 变数 | 用途 | 预设 |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy 连线（生产用 RDS PostgreSQL） | `sqlite:///./dev.db` |
| `COGNITO_REGION` / `COGNITO_USER_POOL_ID` / `COGNITO_AUDIENCE` | JWT 验证 | 空（未配置时回 503） |
| `OPERATOR_GROUP` | `/v1/admin/*` 所需的 Cognito 群组 | `operators` |
| `RATE_LIMIT_PER_IP_PER_MINUTE` | 每 IP 限流 | 120 |
| `RATE_LIMIT_PER_TENANT_PER_MINUTE` | 每租户限流 | 600 |
| `SUBDOMAIN_RELEASE_DAYS` | 子网域回收期天数 | 30（计划标注[待确认]） |
| `SSE_HEARTBEAT_SECONDS` | SSE 事件串流心跳间隔（1.43d） | 20 |
| `PRICE_CPU_CORE_HOUR_CENTS` | 1.53 费用预览：每 CPU core 每小时（【推定】placeholder） | 2 |
| `PRICE_MEMORY_GB_HOUR_CENTS` | 1.53 费用预览：每 GB RAM 每小时（【推定】placeholder） | 1 |
| `HOURS_PER_MONTH` | 1.53 费用预览：每月小时数（【推定】） | 730 |
| `APP_ENV` | `production` 时停用 X-Test-Sub 测试身份 | `development` |
| `TENANT_GNP_API_GROUP` | tenant chart 的 `calicoGlobalPolicy.apiGroup`（`canal`／`calico`／完整 apiVersion）；空＝探測叢集 CRD（BL-061，见 `docs/tenant-chart-gnp-apigroup.md`） | 空（自动探测） |

**没有任何密码、金钥、token 写在程式码里**；凭据一律经环境变数或
AWS Secrets Manager（registry 只存 `secret_ref`）。

## Alembic

```bash
DATABASE_URL=... .venv/bin/alembic revision --autogenerate -m "init"
DATABASE_URL=... .venv/bin/alembic upgrade head
```

骨架阶段 startup 会直接 `create_all`；上线前改用 migration。初始 revision 已生成：
`alembic/versions/bdc3ee42025f_initial_schema_tasks_1_31_1_43d_1_53_1_.py`（13 張表）。

## 子网域规则（architecture.md 〈介面定義 1〉）

- 格式 `<應用>-<用戶>.apps.hwyuan.uk`；用戶名 `[a-z0-9]{3,20}` 不得含 `-`
- 应用名 `[a-z0-9-]`、不得以 `-` 开头/结尾、不得含 `--`；整标签 ≤ 63 字元
- 保留字（www、api、console、admin、mail 等）拒绝
- DB unique index 保证唯一；冲突自动加 `-2`、`-3` 后缀
- 应用删除后进入回收期（默认 30 天），期满才可被他人使用
