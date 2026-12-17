# hwyuan-portal

hwyuan 平台的入口網站：FastAPI 後端＋Next.js 前端，對應 `hwyuan-cloud-plan` tasks 1.31–1.33、1.38、1.39。
提供租戶建立、應用部署、目錄／registry、子網域、計費、檢舉等操作的 UI 與 API。

## 元件清單

| 元件 | 路徑 | 技術 | 內容 |
|---|---|---|---|
| Backend | `backend/` | Python 3.12+、FastAPI、SQLAlchemy 2、Alembic | Cognito JWT 驗證、每 IP／每租戶限流、租戶／應用／目錄等 API |
| Frontend | `frontend/` | Next.js 15、React 19、TypeScript 5 | 入口網站 UI（app router：login、admin、apps、billing、deploy） |
| Deploy | `deploy/` | Kubernetes YAML | backend（8000, ClusterIP）＋ frontend（NodePort 30090），含 `lab-override/` |

### Backend 結構（`backend/app/`）

- `main.py` — FastAPI entry（create_app + lifespan）
- `config.py` — 環境變數設定（無任何硬編碼密鑰）
- `db.py` — SQLAlchemy engine／session
- `models.py` — 全部資料表（1.32）
- `schemas.py` — Pydantic request／response
- `auth.py`、`cognito_jwt.py` — Cognito JWT 驗證 dependency（1.31）
- `middleware.py` — 每 IP／每租戶限流（1.31）
- `routers/` — health、tenants、apps、catalog、registries、subdomains、billing、abuse、admin、account、events、stacks、streams
- `services/` — tenants（租戶建立流程 1.33）、subdomains（子網域驗證與分配 1.39）
- `alembic/` — migration（URL 取自 `DATABASE_URL`）

## 目錄結構

```
hwyuan-portal/
├── backend/
│   ├── app/                  # FastAPI 應用（routers/、services/）
│   ├── alembic/  alembic.ini # DB migration
│   ├── tests/                # pytest（sqlite in-memory）
│   ├── scripts/  docs/  data/
│   ├── Dockerfile  pyproject.toml  requirements.txt
│   └── STATUS*.md / VERIFY-*.md
├── frontend/
│   ├── app/  components/  lib/
│   ├── Dockerfile  package.json  tsconfig.json  next.config.mjs
│   └── STATUS.md / VERIFY*.md
├── deploy/
│   ├── backend.yaml          # Namespace + backend Deployment/Service
│   ├── frontend.yaml         # frontend Deployment/Service（NodePort 30090）
│   ├── lab-override/
│   └── README.md
└── .github/workflows/ci.yml
```

## 測試方式

1. **Backend**：`cd backend && pip install -e ".[dev]" && pytest`（sqlite in-memory，不需真實 DB／Cognito）。
2. **本地啟動**：`DATABASE_URL=sqlite:///./dev.db uvicorn app.main:app --reload --port 8000`；無 Cognito 時以 `X-Test-Sub` header 模擬身份，production 必須設 `APP_ENV=production` 並配置 `COGNITO_*`。
3. **Frontend**：`npm ci && npm run build`；型別檢查 `npm run typecheck`（`tsc --noEmit`）；開發 `npm run dev`。
4. **CI**：`.github/workflows/ci.yml` — backend job（Python 3.12 pytest）＋ frontend job（Node 20，`npm ci && npm run build`）。

## 部署

- 見 `deploy/README.md`：路徑 A 為 buildx 跨架構 build 後 push 到 registry（正式）；
  路徑 B 為 lab cluster 直接套用 YAML，frontend 以 NodePort 30090 對外。
- 本 repo 不含任何金鑰；Cognito 與 registry 設定全部走環境變數。
