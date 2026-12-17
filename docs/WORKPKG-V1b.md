# WORKPKG-V1b：POST /v1/apps 真部署驗證（接續 V1）

日期：2026-12-17（Asia/Taipei）
範圍：只動 apps / direct_deploy 相關（V4 terminal、V5 invites、W3 admin 未觸碰）
結果：**端到端全過** — POST /v1/apps（真 Cognito token）→ Deployment/Service/IngressRoute 真建立 → pod Running → curl URL 200（真 nginx welcome page）→ GET logs 200 → DELETE 204 → 資源真清除。

---

## 1. 現況診斷（V1 留下的缺口）

V1 已改 `direct_deploy.py` / `k8s_app_ops.py` / `app_reconciler.py` / `k8s_exec.py`，程式碼本身正確（md5 核對：running image `sha256:7ef5ebe5…` 已含全部 V1 程式碼，**无需重建後端映像**）。但 POST /v1/apps 只寫 DB、pod 起不來，缺口有三層：

| # | 根因 | 修法 |
|---|------|------|
| 1 | backend pod 缺 `ARGOCD_BACKEND=direct` env → app_reconciler 走 memory backend，根本不 deploy | gitops `platform/portal/backend.yaml` 加 env |
| 2 | ClusterRole `hwyuan-portal-backend` 缺 namespaces/services/ingressroutes/deployments-create 權限 → kubectl apply 被 RBAC 拒 | gitops `platform/portal/rbac.yaml` 補最小權限 |
| 3 | ALB webhook `mservice.elbv2.k8s.aws` caBundle 過舊（x509 unknown authority）→ **所有 Service 建立被阻斷** | gitops `platform/alb-controller/manifests.yaml` caBundle 對齊 `kube-system/aws-load-balancer-tls` 現行憑證 |

另外發現**測試映像本身不可用**（這是 E2E 一直失敗的第四層原因）：

- `docker-hub/library-nginx@sha256:b7f3d86d…`（2.2MB）：amd64 但係 busybox stub，`cmd=["sh"]` 無 tty 立即 exit 0 → CrashLoopBackOff（`t-test/demo-nginx` restartCount=27 實測）。集群內靠 `command` 覆蓋成 `sleep 3600` 才活（`rz-pvc-check`、`t-ua9--wave/web`）。
- `docker-hub/library-nginx@sha256:63ffc0d1…`（21.8MB）：真 nginx 但 **arm64**，所有節點皆 amd64 → exec format 跑不起來（E2E run #3「pod never ready」根因）。
- Docker Hub 可拉（`docker pull --platform linux/amd64 nginx:alpine` 成功；先前 `manifest inspect` 失敗具誤導性）。

## 2. 修法與變更清單

### gitops repo（`lab/rc4-git/work`，push 路徑：bundle → git-daemon pod fetch → ArgoCD Synced）

| commit | 內容 |
|--------|------|
| `cd9f799` | backend.yaml `+ARGOCD_BACKEND: "direct"`；rbac.yaml `+namespaces(get/list/create)`、`+services(get/list/create/update/patch/delete)`、`+traefik.io/ingressroutes(全)`、`deployments+create` |
| `81ab741` | alb-controller manifests.yaml 全部 caBundle 對齊現行 serving cert（指紋 10fcc6bb） |
| `6dc01dc` | rbac.yaml `deployments+delete`（sync_app 的 delete 路徑需要；否則 kubectl delete 被 RBAC 拒且 direct_deploy 未檢查 rc → 靜默殘留） |

ArgoCD `platform-portal` 已 Synced；live ClusterRole 實測 deployments verbs 含 delete。

### ECR 新映像（push）

- `docker-hub/library-nginx:v1b-nginx-amd64` → **`sha256:fce2b71d84902b403d4049ba71a7d04131a6f22e9d3229bca6bbd9e9bb367b3e`**
- 來源：Docker Hub `nginx:alpine`（amd64，真 nginx，`cmd=["nginx","-g","daemon off;"]`）
- 本機 qemu 冒煙測試：`curl :28080 → HTTP 200` ✓；ECR 上以 OCI single manifest 存在（index digest `25a0ee12…` 未上傳，引用必須用 `fce2b71d…`）
- 符合 VAP `tenant-image-source` regex（`docker-hub/` 前綴 + digest 格式）

### portal 工作樹（`hwyuan-portal/backend/`，非 git repo，未 commit——與 V1 慣例一致）

| 檔 | 变更 |
|----|------|
| `app/services/subdomains.py` | 新增 `_as_naive_utc()`；`_label_available()` / `is_reusable()` 比較前正規化。**修生产回归**：DELETE app 後同名 POST → SQLite naive `recoverable_at` × aware `datetime.now(timezone.utc)` → `TypeError` → 500 |
| `app/services/direct_deploy.py` | `delete()` 检查 rc：非 0 抛 `DeployError`（原本静默失败 → 资源残留且无 audit） |
| `tests/test_subdomains.py` | 新增 `test_label_available_handles_naive_db_roundtrip`（naive/aware 回归测试） |

⚠️ 以上三檔修复**尚未 rebuild 進後端映像**（running image `7ef5ebe5` 不含）；E2E 之所以全過是因为用了新 app name（不撞 IN_RECOVERY label）＋ RBAC 已補 delete。下次建映像時一併帶入。

### E2E 腳本

`~/.hermes/profiles/mian/cache/scratch/v1b_e2e.py`：真 Cognito SRP token（僅記憶體、不落盤）→ POST → 等 pod → IngressRoute → curl（traefik PF :18443 + `--resolve`）→ logs → DELETE → 清理验证。IMAGE 已指到 `fce2b71d…`，APP_NAME=`v1b-e2e-b`。

## 3. 端到端驗證結果（2026-12-17 00:22 UTC）

```
STEP1 Cognito SRP: OK（token 仅記憶體）
STEP2 POST /v1/apps: HTTP 201 (1s)  app_id=14bd3081… status=running subdomain=v1b-e2e-b-test.apps.hwyuan.uk
STEP3 pod phase: Running
STEP4 IngressRoute match: Host(`v1b-e2e-b-test.apps.hwyuan.uk`)
STEP5 curl via traefik (:18443): HTTP 200  body: <!DOCTYPE html> … Welcome to nginx! …
STEP6 GET /v1/apps/<id>/logs: HTTP 200 count=18（含 nginx access log "GET / HTTP/1.1" 200）
STEP7 DELETE /v1/apps/<id>: HTTP 204
STEP8 cleanup: deploy_gone=True ingressroute_gone=True
E2E-EXIT=0
```

pytest：**781 passed**（47.77s，含新回归测试；修复前 768 passed 基线）。

## 4. 残留注记

- DB 留两笔 soft-deleted 测试 app：`v1b-e2e`（ERROR，run #2 产物）、`v1b-e2e-b`（RUNNING→已删）；subdomain `v1b-e2e-test` / `v1b-e2e-b-test` 状态 IN_RECOVERY 至 **2027-01-16**（30 天冷卻，设计如此；期间同名 label 不可用，`_label_available` 会顺延为 `-2`）。
- `t-test/demo-nginx` CrashLoopBackOff **非本次产物**（他人的 stub 映像测试 deployment），未动。
- gitops 上另有 `a22e7b8`（WORKPKG-W7b，metrics-server/kyverno/ApplicationSet）叠在本包 commit 之上，档案无交集。
- `apps.hwyuan.uk` 无 DNS、traefik LB EXTERNAL-IP pending → 外部验证须 `--resolve` 或 NodePort 30879/30091；本验证走 traefik port-forward :18443。

## 5. 回报（三段）

**做了什麼**：诊断 POST /v1/apps 四层缺口（env/RBAC/ALB webhook caBundle/测试映像架构与内容）→ 修 gitops 三笔并 ArgoCD 同步 → 从 Docker Hub 拉 amd64 nginx:alpine 冒烟测试后 push 进 ECR（`fce2b71d…`）→ 修 subdomains naive/aware TypeError 与 direct_deploy.delete 静默失败（含回归测试）→ 真 token 端到端验证全过（201→Running→200→logs→204→资源清除）。

**改了哪些档**：gitops `platform/portal/backend.yaml`、`platform/portal/rbac.yaml`、`platform/alb-controller/manifests.yaml`（commits cd9f799/81ab741/6dc01dc，已 Synced）；portal 工作树 `app/services/subdomains.py`、`app/services/direct_deploy.py`、`tests/test_subdomains.py`（未 commit，待下次 rebuild）；ECR 新增 `docker-hub/library-nginx@sha256:fce2b71d…`；scratch `v1b_e2e.py`、`ecr_inspect.py`；本文档。

**是否通过验证**：**是**。POST /v1/apps → pod Running → IngressRoute → curl URL 200（真 nginx page）→ GET logs 200 → DELETE 后 deploy/ingressroute 全数清除（deploy_gone=True、ingressroute_gone=True）；pytest 781 passed。
