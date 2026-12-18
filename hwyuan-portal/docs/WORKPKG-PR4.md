# WORKPKG-PR4｜`/v1/images/inspect` ECR 支援根因修正（P1-1）

> **狀態**：✅ 完成（2026-12-18）。程式修正＋镜像重建＋gitops 部署＋Lab 真 HTTP 驗證全數通過；
> backend 全場測試 **1113 passed**。
> **來源**：`hwyuan/docs/USER-JOURNEY-5-builds.md` **P1-1**——「以此映像部署」第 1 步對平台自建於 ECR
> 的映像呼叫 `POST /v1/images/inspect` 回「找不到映像或需登入」，但映像確實在 ECR（digest 比對一致）。
> 連帶效應：埠探測失效（詳情頁「不對外」）、ECR 引用被前端標為「公開映像」。

---

## 一、根因（與走查初判的差異）

走查文件（USER-JOURNEY-5）初判根因是「`images.py:75` 以匿名 Registry API 探测，ECR 一律 401」。
**实际上 WORKPKG-CU1 已实作 ECR 认证路径**（`image_registry.py`：ECR host 跳过匿名 Bearer handshake、
改用平台自己的授权 token 走 Basic auth；pod 内 grep 确认 CU1 代码在运行镜像里）。真正的根因有二：

1. **代码缺陷（主因）：boto3 token 双重编码。**
   `_ecr_basic_auth()` 的 boto3 路径把 `get_authorization_token()` 回传的
   `authorizationToken` **再 base64 编码一次**。该栏位本身已是 `base64("AWS:<password>")`，
   双重编码后 ECR 回 **401 "Not Authorized"**。
   Lab 实测：pod 内取 token → 双重编码 header → `GET /v2/` **401**；解码后单次编码 → **200**。
   `images.py` 再把上游 401/403 映射成 404「找不到映像或需登入」→ 用户看到的误导讯息。
   单元测试没抓到：seam `token_provider` 回传的是**未编码**原文（`AWS:***`），
   与 boto3 实际回传的**已编码**形式不一致。

2. **部署缺口（次因）：gitops 真来源缺 `ecr-pull` 挂载。**
   `deploy/lab-override/backend.yaml`（CU1 快照）有 `ecr-pull` secret → `/docker-config` 挂载，
   但 ArgoCD 实际消费的 `hwyuan-gitops/platform/portal/backend.yaml` **没有** →
   pod 内 `/docker-config` 不存在 → dockerconfig 路径静默退回 boto3 路径 → 踩中缺陷 1。
   另外：k8s secret volume 挂载 dockerconfigjson 时档名是 **`.dockerconfigjson`**（secret key 名），
   不是代码预设的 `config.json`——即使挂载也对不到档名。

## 二、修正内容

### 1. `backend/app/services/image_registry.py`

- **`_ecr_basic_auth()` boto3 路径**：`authorizationToken` 先 `base64.b64decode` 还原成
  `AWS:<token>` 原文，再与 `token_provider` seam 统一走单次编码（decode 失败则视为已是原文，维持原样）。
- **`_dockerconfig_auth()`**：候选档名扩为 `[<path>, <dir>/.dockerconfigjson]`——
  secret 挂载产生的 `.dockerconfigjson` 与惯例的 `config.json` 都试，避免挂载了 secret
  却因档名不符静默退回 boto3。

平台快取 prefix（`docker-hub/…`）与租户 repo 同属 ECR host，`is_ecr_host()` 一并覆盖，无需额外改动。
非 ECR 公开映像路径完全未动（SSRF 守卫、匿名 Bearer handshake 照旧）。

### 2. `backend/tests/test_images_inspect.py`

- 新增 `test_ecr_boto3_token_single_encoded`：mock boto3 回传**已编码**的 `authorizationToken`，
  断言产出的 Basic header 解码后就是 `AWS:<token>` 原文（单次编码）——直接锁住本根因。

### 3. `hwyuan-gitops/platform/portal/backend.yaml`（commit `6d10923`，已 push）

- image → `hwyuan-portal-backend:pr4-20261218-r1@sha256:447118e4b2a7f3f4323fa455391500057fa90763f2e3ada4198161a6028bd656`
  （buildx linux/amd64 → ECR，digest 取 `describe-images`）。
- 补 `ecr-pull` secret 挂载：`volumeMounts /docker-config`（readOnly）＋ `volumes ecr-pull`
  （对齐 lab-override 快照；secret 由 `ecr-secret-refresh` cronjob 每 6h 刷新）。
- `deploy/lab-override/backend.yaml` 快照同步换新 digest。

未碰：`admin.py`、`apps.py` create/delete、`PortEditor.tsx`、`images.py` 路由（401/403→404 映射保留——
根因修掉后 ECR 不再回 401；真 404 语义不变）。

## 三、验证（Lab 实测，2026-12-18）

部署：ArgoCD `platform-portal` sync @ `6d10923` → 新 pod `backend-547fc997d5-rqcwl` Running，
`/docker-config/.dockerconfigjson` 已挂载。

**离线测试**：`test_images_inspect.py` 23 passed（含新回归测试）；backend 全场 **1113 passed**。

**真 HTTP 端对端**（port-forward svc/backend:8000，Cognito admin token）：

| 案例 | 结果 |
|---|---|
| `tenants/t-test/pb1-nginx@sha256:27eac913…`（build 产出、走查同一 digest） | **HTTP 200**：digest 相符、amd64/linux、size 28504681、`exposed_ports {80/tcp}` |
| `docker-hub/library-nginx:v1b-nginx-amd64`（平台快取 prefix＋tag ref） | **HTTP 200**：digest `sha256:fce2b71d…`、tag 正确 |
| `nginx:alpine`（非 ECR 公开映像照旧） | **HTTP 200**：走 `registry-1.docker.io`，digest 与 ECR 镜像一致（同一上游） |
| 不存在 digest（全 0） | **HTTP 404**「找不到映像」——语义正确（真不存在，不再是 401 误导） |

连带效应（USER-JOURNEY-5 记载）：inspect 回正确 `exposed_ports` 后，部署精靈步骤 1 的埠探测
与「公开／私有映像」判定即恢复正确资料源；前端未改（其逻辑本就依 inspect 回应渲染）。

## 四、遗留／注意

- `images.py` 的 401/403→404 映射未动：对**租戶自己的第三方私有 registry**（非平台 ECR）仍可能
  出现「存在但无凭据 → 报找不到」。属预期语义（平台不代持租戶第三方凭据），如要走查建议的
  「至少区分存在但无法探测」，需另开工作包评估 boto3 `describe-images` 仅适用于平台 ECR。
- Lab SCP 曾明确 deny `ecr:GetAuthorizationToken`／`ecr:BatchGetImage`（WORKPKG-CU1 记录）；
  本次实测 backend SA 已可取 token 且 manifest 读取 200——deny 已解除或不覆盖此 SA。
  若未来 SCP 再收紧，`ecr-pull` secret 挂载路径（cronjob 由外部刷新）仍是备用凭据来源。
- SSM tunnel（`lab/ssm-k8s-tunnel.sh`）验证中途断线一次，`restart` 恢复，不影响结果。
