# Demo Guide — 如何展示 hwyuan 平台（RKE2 4 節點 @ AWS Learner Lab）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

更新：2026-12-16。來源依據：`lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/SITE-STATE.md`、`lab/IMG-COMPAT.md`、`lab/VAP-TEST.md`、`lab/COGNITO-TEST.md`、`lab/CHART-TEST.md`、`lab/RDS-STATE.md`、`lab/AWS_RESOURCES.md`、`hwyuan-gitops/KYVERNO-CLI-TESTS.md`、`hwyuan-operators/image-inspector/VERIFY.md`。

## 1. 架構一覽

```
                  AWS us-west-2（帳號 175827184138）
┌──────────────────────────────────────────────────────────────┐
│  RKE2 v1.37.3+rke2r1（4 × t3.large，Ubuntu 24.04）            │
│                                                              │
│  control  44.247.27.229  (ip-172-31-8-178)  etcd/control    │
│  worker-1 184.35.35.55   (ip-172-31-38-199)                 │
│  worker-2 44.243.34.0    (ip-172-31-30-184)                 │
│  worker-3 34.221.146.47  (ip-172-31-0-41)                   │
│                                                              │
│  Namespaces / 服務：                                          │
│   demo          nginx(NodePort 30080) + whoami(NodePort 30081)│
│   site-demo     hwyuan-site 靜態站 (NodePort 30082)          │
│   hwyuan-portal frontend(NodePort 30090) + backend(ClusterIP)│
│                                                              │
│  外部服務：ECR（鏡像）、Cognito（租戶認證）、RDS PostgreSQL、   │
│           S3 artifacts、SNS alerts                            │
└──────────────────────────────────────────────────────────────┘
```

- 每個服務都可以用「任一節點公網 IP」存取（NodePort 在全部 4 台節點上都能回應）。
- 4 個節點公網 IP：`44.247.27.229`、`184.35.35.55`、`44.243.34.0`、`34.221.146.47`（來源：DEPLOY_STATE.md EC2 表）。

## 2. 瀏覽器 / curl URL 清單

| URL | 內容 | 來源 |
|---|---|---|
| `http://44.247.27.229:30080/` | demo namespace nginx 歡迎頁 | APPLY_STATE.md（4 IP × 30080 全 OK） |
| `http://184.35.35.55:30080/` | 同上（worker-1） | APPLY_STATE.md |
| `http://44.243.34.0:30080/` | 同上（worker-2） | APPLY_STATE.md |
| `http://34.221.146.47:30080/` | 同上（worker-3） | APPLY_STATE.md |
| `http://44.247.27.229:30081/` | whoami 服務（顯示節點/Pod 資訊） | APPLY_STATE.md |
| `http://44.247.27.229:30082/` | hwyuan Cloud 靜態網站首頁 | SITE-STATE.md（`/` → 200） |
| `http://44.247.27.229:30082/architecture.html` | 平台架構圖頁 | SITE-STATE.md（200，23014 bytes） |
| `http://44.247.27.229:30090/` | portal frontend（Next.js，zh-Hant） | APPLY_STATE.md（4 IP × 30090 全 200） |

快速驗證指令（任一 URL 通用）：

```bash
curl -sS -o /dev/null -w "%{http_code}\n" http://44.247.27.229:30080/
for ip in 44.247.27.229 184.35.35.55 44.243.34.0 34.221.146.47; do
  curl -sS -o /dev/null -m 15 -w "$ip -> %{http_code}\n" http://$ip:30082/
done
```

注意：backend 只有 ClusterIP，不對外；要展示 backend `/health` 用 port-forward（見下）。

## 3. kubectl 常用指令

所有 kubectl 指令前先設定：

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
```

（來源：DEPLOY_STATE.md「kubeconfig」節；該檔含 client token，chmod 600，勿外流。）

```bash
# 節點狀態（應看到 4 台 Ready）
kubectl get nodes -o wide

# 各 namespace 工作負載
kubectl get pods -n demo -o wide
kubectl get pods -n site-demo -o wide
kubectl get pods -n hwyuan-portal -o wide

# Service / NodePort
kubectl get svc -A | grep NodePort

# 事件（ DiskPressure / eviction 線索）
kubectl get events -n site-demo --sort-by=.lastTimestamp | tail

# 節點DiskPressure 檢查（DiskPressure=True 會導致 eviction）
kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.conditions[?(@.type=="DiskPressure")].status}{"\n"}{end}'

# backend health（ClusterIP，需 port-forward）
kubectl -n hwyuan-portal port-forward svc/<backend-service> 8080:80 &
curl -sS http://127.0.0.1:8080/health   # {"status":"ok","version":"0.1.0"}

# 資源用量（metrics-server 已運行）
kubectl top pods -A
```

## 4. 測試指令

### 4.1 Helm chart（generic-app）

來源：CHART-TEST.md。在 `hwyuan-charts/charts/generic-app/` 下：

```bash
helm template cert-demo . -f /tmp/cert-demo-values.yaml -n cert-demo
```

注意（CHART-TEST.md 實測發現）：
- chart 產出無 namespace 欄位，apply 時需加 `-n <namespace>`。
- `hostname` 含點會導致 pod spec 被 API server 拒絕（Bug 1），需先移除渲染出的 `hostname:` 行。
- `examples/basic.yaml` 的 healthcheck 用 wget，nginx:latest（debian）無 wget，改 `curl -fsS`（Bug 2）。

### 4.2 Kyverno 政策測試（CLI）

來源：KYVERNO-CLI-TESTS.md。在 `hwyuan-gitops/policies/kyverno/` 下（CLI：`~/.local/bin/kyverno`，v1.19.2；不可用 v1.20，因已移除 legacy `kyverno.io/v1` 支援）：

```bash
kyverno test tests/shared-pool-validate/ --remove-color
kyverno test tests/shared-pool-mutate/   --remove-color
kyverno test tests/dedicated-mutate/     --remove-color
kyverno test tests/dedicated-validate/   --remove-color
kyverno test tests/tenant-images/        --remove-color
```

預期：5 個目錄全數通過（8+3+2+3+4 = 20 tests passed / 0 failed）。

### 4.3 Python 測試（image-inspector operator）

來源：image-inspector/VERIFY.md：

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators/image-inspector
python3 -m pytest test_inspector.py -v
```

預期：45 passed（Python 3.14.9 / pytest 9.2.0 環境）。

### 4.4 Cognito SRP 認證測試

來源：COGNITO-TEST.md：

```bash
cd /home/ubuntu/hwyuan/lab/cognito-test
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
.venv/bin/python create_user.py   # 建/重設測試使用者（密碼隨機、不顯示）
.venv/bin/python srp_auth.py      # SRP 登入 + JWKS 驗章
```

## 5. 注意事項

1. **DiskPressure**：4 節點根碟僅約 7.2GB，長期在 eviction 閾值附近抖動（SITE-STATE.md、APPLY_STATE.md）。DiskPressure=True 時 kubelet 會 reject/evict pod，deployment 可能反覆重建；展示前先用 §3 的指令確認節點狀態，並避免在集群上跑無限迴圈壓測（CHART-TEST.md 事故教訓）。
2. **replicas**：site-demo 目前 replicas=1（DiskPressure 抖動時降的）；穩定後可改回 2：`kubectl -n site-demo scale deploy hwyuan-site --replicas=2`（SITE-STATE.md）。
3. **計費（AWS Learner Lab）**：4 台 t3.large EC2 + RDS db.t3.micro（≈$0.017/hr + 20GB gp2）+ NAT/頻寬等都在計費（RDS-STATE.md）。展示完若不需要，可由使用者決定是否執行 `teardown-shared.sh`（AWS_RESOURCES.md，尚未執行）；本叢集資源（EC2/ECR/Cognito）不要無故刪除。
4. **kubeconfig 機敏**：`lab/kubeconfig.yaml` 含 cluster CA 與 client token，chmod 600，勿提交到 git、勿外流（DEPLOY_STATE.md）。
5. **VAP 現況**：`tenant-runtimeclass-and-nodes` 已生效（可展示違規 Pod 被拒，見 VAP-TEST.md §3）；另外 3 個 VAP 的 CEL 尚待修正，其 Binding 為孤兒資源、無 effect。
6. **Kyverno 集群內 webhook**：若 cluster 內 Kyverno controller 故障（fail 模式、無 endpoints），所有 create/patch/delete 會回 InternalError（IMG-COMPAT.md 記錄過此事故）；展示寫入類操作前先確認 Kyverno pod 健康。
7. **Evicted 殘留**：`img-compat` 等 namespace 有歷史 Evicted pod 殘骸，屬 disk-pressure 事件遺留，不影響展示；如需清理，修復 Kyverno 後 `kubectl delete ns img-compat`。
8. **不寫金鑰**：本文件與所有 lab 文件一律不含密碼/token 明文；Cognito 測試密碼為隨機產生、不顯示。
