# FRONTEND-REDEPLOY — frontend 映像重建／部署 runbook（2026-12-16，WORKPKG-CP）

環境：`AWS_PROFILE=hwyuan`、`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`、ns `hwyuan-portal`、ECR repo `hwyuan-portal-frontend`（account 175827184138，us-west-2）。本機 aarch64、叢集節點 amd64 → 必須用 buildx 交叉建置。

## 標準流程

```bash
export AWS_PROFILE=hwyuan KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
REG=175827184138.dkr.ecr.us-west-2.amazonaws.com
TAG=lab-amd64-v4   # 每次遞增，避免与旧 digest 混淆

# 0) 确认前端原始码已静止（无 agent 正在编辑）
find /home/ubuntu/hwyuan/hwyuan-portal/frontend \( -path '*node_modules*' -o -path '*.next*' \) -prune -o -type f -newermt '-20 minutes' -print

# 1) ECR login（即时凭證，勿落地密码）
aws ecr get-login-password --region us-west-2 | docker login --username AWS --password-stdin $REG

# 2) build（linux/amd64）
cd /home/ubuntu/hwyuan/hwyuan-portal/frontend
docker buildx build --platform linux/amd64 -t $REG/hwyuan-portal-frontend:$TAG --load .

# 3) push
docker push $REG/hwyuan-portal-frontend:$TAG
DIGEST=$(aws ecr describe-images --repository-name hwyuan-portal-frontend \
  --image-ids imageTag=$TAG --query 'imageDetails[0].imageDigest' --output text)

# 4) set image + rollout
kubectl set image deploy/frontend frontend=$REG/hwyuan-portal-frontend@$DIGEST -n hwyuan-portal
kubectl rollout status deploy/frontend -n hwyuan-portal --timeout=180s

# 5) 验证
kubectl get pods -n hwyuan-portal -l app=frontend
for p in / /compose /billing /login /apps; do
  echo "$p $(curl -s -o /dev/null -w '%{http_code}' https://console.hwyuan.uk$p)"
done
```

## 已知坑（本次实际遇到）

1. **`docker push` 首次 403**：STS 凭證过期 → 重新执行步骤 1 的 login 再 push 即可。
2. **`kubectl set image` 被 Kyverno webhook 挡**（`vpol.validate.kyverno.svc-fail … no endpoints available for service "kyverno-svc"`）：多为 admission-controller 重启瞬间的暂时现象；先 `kubectl get endpoints kyverno-svc -n kyverno` 确认有 endpoints 再重试（同一操作累计失败 3 次即停手回报）。
3. **新 pod ErrImagePull，ECR 回 explicit deny `policy/voc-cancel-cred`**：`ecr-pull` secret 内嵌 STS 凭證被 voclabs 轮替撤销。重建：

   ```bash
   kubectl create secret docker-registry ecr-pull -n hwyuan-portal \
     --docker-server=$REG --docker-username=AWS \
     --docker-password="$(aws ecr get-login-password --region us-west-2)" \
     --dry-run=client -o yaml | kubectl apply -f -
   kubectl delete pod <卡住的 frontend pod> -n hwyuan-portal   # 触发重拉
   ```

   注意：backend deployment 也用同一 `ecr-pull`；此 secret 失效时 backend 新 pod 同样会拉取失败。
4. **旧 pod 以 `Completed` 残留**：先前实验遗留，不删除（规则），不影响 RS 收敛（旧 RS desired=0）。
5. Dockerfile 已内建 `rm -rf node_modules && npm ci`，宿主机 node_modules 被 COPY 进来也不会导致平台不符；build 约 10–12 分钟（QEMU 模拟 amd64）。

## 当前状态（2026-12-16 15:27）

- deployment image：`$REG/hwyuan-portal-frontend@sha256:3ce528d5490a5d2395855420679ebc4dc8f94f669e001bac10f67308da8e75d5`（tag `lab-amd64-v3`）。
- pod：`frontend-666c7f8c7-t8hbw` Running 1/1；console.hwyuan.uk `/`、`/compose`、`/billing`、`/login`、`/apps`、`/admin` 全 200。
- 详细报告：`docs/WORKPKG-CP.md`。