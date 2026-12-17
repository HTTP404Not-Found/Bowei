# BACKEND-REDEPLOY：後端映像重建與部署操作手冊（2026-12-16，工作包 CN 實測歸檔）

適用：hwyuan-portal/backend（FastAPI，python:3.12-slim）→ ECR `hwyuan-portal-backend` → ns `hwyuan-portal` deployment `backend`。

## 環境
- 本機 aarch64、叢集節點 amd64 → **必須** `--platform linux/amd64`。
- `export AWS_PROFILE=hwyuan`（逾期時先跑 awslab-sync）。
- `export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`。
- ECR repo：`175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend`。
- backend 目錄無 git；版本以 ECR tag 序（`lab-amd64`、`lab-amd64-v2`、…）追踪。

## 標準流程（2026-12-16 實測全綠）

```bash
# 0) 前置：確認沒有子代理正在改 backend（近 15–20 分鐘內無檔案改動才build）
ls -lt /home/ubuntu/hwyuan/hwyuan-portal/backend/app/routers | head

# 1) ECR login（token 12h 過期，每次重建前重新取得，勿落地密碼）
export AWS_PROFILE=hwyuan
aws ecr get-login-password --region us-west-2 \
  | docker login --username AWS --password-stdin 175827184138.dkr.ecr.us-west-2.amazonaws.com

# 2) 交叉建置（tag 依序遞增，例：lab-amd64-v3）
cd /home/ubuntu/hwyuan/hwyuan-portal/backend
docker buildx build --platform linux/amd64 \
  -t 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:lab-amd64-v3 --load .

# 3) push
docker push 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:lab-amd64-v3
# 記錄輸出最後一行的 digest（sha256:…）

# 4) 更新 deployment（用 digest 釘選，避免 tag 漂移）
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl set image deploy/backend \
  backend=175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend@sha256:<digest> \
  -n hwyuan-portal
kubectl rollout status deploy/backend -n hwyuan-portal --timeout=180s

# 5) 煙霧測試
kubectl get pods -n hwyuan-portal -l app=backend   # 新 pod 應 Running 1/1
kubectl port-forward -n hwyuan-portal svc/backend 18000:8000 &   # 測完記得砍掉
curl -s http://127.0.0.1:18000/health               # 期望 200 {"status":"ok",...}
curl -s http://127.0.0.1:18000/openapi.json | python3 -c \
  "import json,sys; print('\n'.join(sorted(json.load(sys.stdin)['paths'])))"
# 新路由（/v1/usage/summary、/v1/apps/{id}/domains、/v1/quotas/*、/v1/builds、
# /v1/stacks*、/v1/apps/{id}/logs、/v1/apps/{id}/attach、
# /v1/account/verification/phone/*、/v1/catalog/*）未帶 token 應回 401「缺少bearer token」；
# 回 404 才是路由沒掛上。
```

## 已知要點／坑
- **ecr-pull secret 12h 過期**（WORKPKG-AB 修過）：pod 若 ImagePullBackOff，先重建 secret：
  `kubectl create secret docker-registry ecr-pull -n hwyuan-portal --docker-server=175827184138.dkr.ecr.us-west-2.amazonaws.com --docker-username=AWS --docker-password="$(aws ecr get-login-password --region us-west-2)" --dry-run=client -o yaml | kubectl apply -f -`
- pip layer 有快取時 build 很快；requirements.txt 變動才會重裝（本機 amd64 模擬下約數分鐘）。
- 舊 ReplicaSet 偶有 `Completed` 狀態殘留 pod，不影響 rollout 收斂，可忽略或另行清理。
- port-forward 用完必須關閉（背景程序）。
