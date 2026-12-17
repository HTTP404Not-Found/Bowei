# hwyuan-portal 部署（RKE2 / Learner Lab 簡化版）

backend（FastAPI, port 8000）＋ frontend（Next.js, port 3000），frontend 以 **NodePort 30090** 對外。

## 檔案

| 檔案 | 內容 |
|---|---|
| `backend.yaml` | Namespace `hwyuan-portal` + backend Deployment(1 副本, 8000, ClusterIP) + Service |
| `frontend.yaml` | frontend Deployment(1 副本, 3000) + Service NodePort 30090 |

## 路徑 A：build 後 push 到 registry（正式）

在任一節點（或本機，需 arm64 或 buildx）：

```bash
cd /home/ubuntu/hwyuan/hwyuan-portal

# 本機非 arm64 節點時用 buildx 跨架構
docker buildx build --platform linux/arm64 \
  -t <REGISTRY>/hwyuan-portal-backend:latest ./backend

docker buildx build --platform linux/arm64 \
  -t <REGISTRY>/hwyuan-portal-frontend:latest ./frontend

# 例：ECR
# aws ecr create-repository --repository-name hwyuan-portal-backend
# docker tag ... <acct>.dkr.ecr.<region>.amazonaws.com/hwyuan-portal-backend:latest
# aws ecr get-login-password | docker login --username AWS --password-stdin <acct>.dkr.ecr.<region>.amazonaws.com
docker push <REGISTRY>/hwyuan-portal-backend:latest
docker push <REGISTRY>/hwyuan-portal-frontend:latest
```

然後把 `backend.yaml` / `frontend.yaml` 內的 `image:` 改成 `<REGISTRY>/...`，再：

```bash
kubectl apply -f deploy/backend.yaml
kubectl apply -f deploy/frontend.yaml
kubectl -n hwyuan-portal rollout status deploy/backend deploy/frontend
```

> 若 registry 需要認證，先建 pull secret：
> `kubectl -n hwyuan-portal create secret docker-registry regcred ...`，
> 並在兩個 Deployment 的 `spec.template.spec` 加上 `imagePullSecrets: [{name: regcred}]`（【推定】目前 manifests 未含，因 Lab registry 尚未定案）。

## 路徑 B：k3s/RKE2 內建 containerd 直接吃本地 image（Lab 核取項目）

RKE2 節點上的 containerd 可直接 import tar，避免 registry：

```bash
# 在節點上 build（或本機 build 後 scp 過去）
docker save hwyuan-portal-backend:latest | sudo zstd -c | sudo ctr -n k8s.io images import -
docker save hwyuan-portal-frontend:latest | sudo zstd -c | sudo ctr -n k8s.io images import -
```

manifest 已用 `imagePullPolicy: IfNotPresent` + `:latest`，本地有 image 就不會去 pull。
（不確定：Learner Lab 是否允許在節點上跑 docker；若不行，改用路徑 A 的 public registry。）

## Apply 順序與驗證

```bash
kubectl apply -f deploy/backend.yaml      # 含 Namespace，先建
kubectl apply -f deploy/frontend.yaml
kubectl -n hwyuan-portal get pods,svc
# frontend 對外：http://<任一節點 IP>:30090
```

## Lab 環境限制（相對原計畫的簡化）

- **無公開網域、無 ACM**：原計畫 console.hwyuan.uk → ALB → Traefik 在 Learner Lab 不可行；改 NodePort 30090 直接對外。
- backend 不對外：僅 ClusterIP，供 frontend 於叢集內呼叫（`BACKEND_URL` 已指向 `backend.hwyuan-portal.svc.cluster.local:8000`）。注意：frontend 目前仍以 `lib/mock-data.ts` 顯示資料，尚未串接 backend；此 env 為預留。
- DATABASE_URL 未定案：backend 預設落回映像內 SQLite（`sqlite:///./dev.db`），重啟會遺失資料；正式環境應改 PostgreSQL 並以 Secret 注入（manifest 內已留註解位置）。
- Cognito 相關 env（`COGNITO_REGION` 等）未填：不確定 Lab 是否要有實際驗證，留空時 backend 以預設值執行。

## YAML 驗證

`python3 -c "import yaml,sys; [list(yaml.safe_load_all(open(f))) for f in sys.argv[1:]]" deploy/*.yaml`
詳見 `VERIFY.md`。