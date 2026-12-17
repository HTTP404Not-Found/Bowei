# VERIFY — hwyuan-portal deploy YAML 驗證

執行指令（2026-12-16）：

```bash
cd /home/ubuntu/hwyuan/hwyuan-portal
python3 - <<'EOF'
import yaml
for f in ['deploy/backend.yaml','deploy/frontend.yaml']:
    docs = list(yaml.safe_load_all(open(f)))
    print(f, '->', [(d.get('kind'), d.get('metadata',{}).get('name')) for d in docs if d])
print('YAML OK')
EOF
```

實際輸出：

```
deploy/backend.yaml -> [('Namespace', 'hwyuan-portal'), ('Deployment', 'backend'), ('Service', 'backend')]
deploy/frontend.yaml -> [('Deployment', 'frontend'), ('Service', 'frontend')]
YAML OK
```

## 重點檢查

- `deploy/backend.yaml`：Namespace `hwyuan-portal`、Deployment 1 副本、containerPort 8000、`APP_ENV=production`、Service type ClusterIP port 8000 ✅
- `deploy/frontend.yaml`：Deployment 1 副本、containerPort 3000、Service type NodePort `nodePort: 30090` ✅
- 兩個 Dockerfile 存在：`backend/Dockerfile`（python:3.12-slim、uvicorn 0.0.0.0:8000、非 root uid 10001）、`frontend/Dockerfile`（node:22-alpine multi-stage、npm ci + next build、next start -p 3000、USER node）✅
- 未修改 backend/frontend 其他既有檔案（僅新增兩個 Dockerfile）✅