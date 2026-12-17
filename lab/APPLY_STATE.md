# APPLY_STATE — RKE2 部署執行記錄（2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

## 最终狀態：全部通過

### 1. post-bootstrap（demo namespace）
- `bash /home/ubuntu/hwyuan/lab/post-bootstrap.sh` exit 0
- nginx 3/3 Running、whoami 2/2 Running
- 外部 curl（4 個 node public IP × 30080/30081，共 8 個）全 OK：
  - 44.247.27.229:30080/30081 OK
  - 184.35.35.55:30080/30081 OK
  - 44.243.34.0:30080/30081 OK
  - 34.221.146.47:30080/30081 OK

### 2. SG 規則（sg-0a0ded879f15b2787）
- 已新增 ingress tcp 30081（sgr-0397b48b11220551e）、tcp 30090（sgr-0835ef03c8c6d3dc1），0.0.0.0/0

### 3. portal 部署（hwyuan-portal namespace）
- backend：`175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend@sha256:0de471fa9504f6200b3f0b83dee122b61fd2866a73b7498c880a995309057223`（tag lab-amd64，linux/amd64，65.6MB）→ **1/1 Running**
- frontend：`…-frontend@sha256:9ad6ce466b2f70fb889bf7088007c52854a958e59e606c73d87256e676153f7f`（tag lab-slim，Next.js standalone，linux/amd64，131.7MB）→ **1/1 Running**
- imagePullSecret `ecr-pull` 已建立（hwyuan-portal ns）
- 外部驗證：
  - `curl http://<4 個 node IP>:30090/` → 全 **200**，回應为 Next.js zh-Hant HTML
  - backend `/health`（port-forward）→ `{"status":"ok","version":"0.1.0"} [200]`
  - backend 無 `/` 路由（404，正常，Service 為 ClusterIP 不對外）

### 4. 關鍵排障記錄
1. **ECR `latest` 鏡像為 arm64**，節點全 amd64 → `no match for platform in manifest`。解法：交叉建置 amd64 镜像（後端 pip `--platform manylinux x86_64`、前端 standalone build + x64-musl 原生套件替換），推新 tag `lab-amd64`/`lab-slim`，未動 `latest`。
2. **節點根碟僅 6.8G**，frontend 旧镜像（159MB 壓縮、解壓 ~500MB）反复 pull→disk eviction 恶性循环，4 台 DiskPressure=True。解法：
   - `crictl rmi --prune` 清 containerd 无用镜像（4 台，SSM RunShellScript）
   - frontend 改用 Next.js `output: 'standalone'` 精简镜像（131.7MB，解压后 ~110MB）
   - DiskPressure：worker 3 台已解除；control plane（ip-172-31-8-178）仍 True（87%，949M 空餘），但 pod 均排程於 worker，不影響服務
3. **backend.yaml env 语法错误**（`APP_ENV` 无 value、`DATABASE_URL` 重复 value 键致实际值为 `"production"`）→ backend crash。已修正为 `APP_ENV=production` + `DATABASE_URL=sqlite:////tmp/dev.db`。
4. qemu binfmt 损坏无法跑 amd64 容器 → 改纯交叉建置（Dockerfile 零 RUN）。

### 5. 修改档案
- `/home/ubuntu/hwyuan/hwyuan-portal/deploy/lab-override/backend.yaml`（image digest、env 修正）
- `/home/ubuntu/hwyuan/hwyuan-portal/deploy/lab-override/frontend.yaml`（image digest → lab-slim）
- 本檔（新建）
- 未修改 DEPLOY_STATE.md、IMAGES.md 及其他既有档；未删除任何叢集/AWS/ECR 资源

### 6. 残留（不影响验收）
- 大量 Evicted/Completed/Error 历史 pod 记录（disk-pressure 事件遗留），未删除（遵守「不得删除任何资源」）
- control plane 节点 DiskPressure=True（87% 使用率），建议后续扩容根碟或清 apt cache（115M/台）