# WORKPKG-CU1｜建置成功後「以此映像部署」入口＋/deploy 解析 ECR 私有映像

日期：2026-12-18（Asia/Taipei）
狀態：**code 完成＋離線測試通過；Lab 驗證受環境阻斷**（Lab session 於 02:13 到期，
且账号 SCP `o-j299z53bua/p-pxy0frpr` 已開始 explicit deny ECR 讀取——見下方「Lab 驗證」）。

## 使用者回報

Build 成功（`HTTP404Not-Found/HTTP404Not-Found.github.io` · `main` · `image_name=app`，
18:04 完成）但在 `/builds` 頁找不到方便入口把這個映像拿去部署：

1. `/builds` 詳情 Dialog 只用純文字顯示 `image_digest`，没有「以此映像部署」按钮。
2. `/deploy` 已支援 `?image=`（CV1），但 `/v1/images/inspect` 對 **ECR 私有映像**
   （`175827184138.dkr.ecr.us-west-2.amazonaws.com/tenants/<ns>/<image>@sha256:…`）
   會走匿名 Bearer handshake → ECR 必回 401 → 被 BP1 映射成 404「找不到映像或需登入」。

## 修改

### 後端

1. **`app/services/image_registry.py`（ECR 支援）**
   - `ECR_HOST_RE`／`is_ecr_host(host)`：识别 `<12码账号>.dkr.ecr.<region>.amazonaws.com`。
   - `_ecr_basic_auth(host, token_provider=…, now=…)`：ECR 凭据，三层来源：
     1. `ECR_DOCKERCONFIG_PATH`（預設 `/docker-config/config.json`）挂载的
        dockerconfigjson——Lab 用 `ecr-pull` secret（`ecr-secret-refresh` cronjob
        每 6h 刷新；Lab IAM/SCP deny `ecr:GetAuthorizationToken`，boto3 路径不可用）；
     2. `boto3.client('ecr').get_authorization_token()`（正式环境 node/SA 权限）；
     3. `token_provider` 注入（离線測試 seam）。
     程序内快取 10 分鐘（`_ECR_BASIC_CACHE`）。
   - `_dockerconfig_auth(host, path)`：讀 dockerconfigjson 的 `auths[host].auth`
     （或 username/password）→ `Basic <b64>` 标头值。
   - `inspect_image(…, ecr_token_provider=None)`：ECR host **跳過匿名 Bearer
     handshake**，直接用 Basic auth 打 `/v2/<repo>/manifests/…` 與 `/v2/<repo>/blobs/…`。
   - `_get_manifest`／`_get_blob_json` 新增 `authorization=` 参数（給定時優先於 Bearer）。
   - SSRF 守衛：ECR host 已由正則限定為 AWS 域名，且集群内经 VPC endpoint 可能解析到
     私网位址 → **ECR host 跳過 `assert_public_host`**；其他 host 维持原守衛。

2. **`app/schemas.py`**：`BuildOut` 新增 `image_uri: str | None = None`。

3. **`app/routers/builds.py`**：新增 `_build_out(job, tenant)` helper——成功且已锁定
   digest 时计算 `image_uri = <ecr_host>/tenants/<tenant.namespace>/<image_name>@<digest>`
   （registry 取 `image_mirror.ecr_host()`，即 env `BUILD_ECR_REGISTRY` 或預設 Lab ECR）。
   `create_build`／`list_builds`／`get_build`／`cancel_build` 回傳改用此 helper。

4. **`deploy/lab-override/backend.yaml`**：backend Deployment 挂载 `ecr-pull` secret
   到 `/docker-config`（readOnly）——让 pod 内 inspect 走 secret 凭据而非 boto3。
   （gitops 真來源 `hwyuan-gitops/platform/portal/backend.yaml` 同步快照需另行套用最。）

### 前端

5. **`lib/api.ts`**：`ApiBuild` 新增 `image_uri?: string | null`。

6. **`app/builds/page.tsx`**：
   - `deployHref(b)`：`status === 'succeeded'` 時回 `/deploy?image=<encodeURIComponent(image_uri || image_name)>`
     （digest 已钉选；旧后端无 `image_uri` 时退回 `image_name`，用户仍需自贴完整 URI）。
   - 列表 actions 栏：成功 job 显示「**以此映像部署**」链接（`<Link>` → `/deploy?image=…`）。
   - 详情 Dialog：新增「映像引用」列（完整 ECR URI）＋底部「以此映像部署」按钮。
   - `/deploy` 无需改动：`DeployWizard` 挂载时已自动 `runImageInspect(initialImage)`
     （CV1 后 `?image=` 有值即预填＋解析），后端 ECR 支援到位后步骤 1 即通。

### 測試

7. **`tests/test_images_inspect.py`** 新增 5 个 CU1 测试（第 7 节）：
   - `test_ecr_host_detection`（含大小写、非 ECR host 拒绝）
   - `test_ecr_ref_parses_to_ecr_host`
   - `test_ecr_inspect_uses_basic_auth`（fake client＋注入 provider：不打
     auth.docker.io、manifest/blob 全带 `Basic ` 标头、digest/os/arch 解析正确）
   - `test_ecr_basic_auth_header_format`（Basic base64 格式＋10 分钟快取＋TTL 过期重取）
   - `test_ecr_manifest_404_maps_404`（路由层 ECR 404 → HTTP 404「找不到映像」）

## Lab 驗證（部分受阻，如实记录）

- **凭据路径实测通过**：用 `ecr-pull` secret 的 Basic auth 直接打真实 ECR：
  - `GET /v2/`（带 Basic）→ **200**；（不带）→ 401（`WWW-Authenticate: Basic realm=…`）
    ——证实 ECR 接受 Basic auth、匿名必 401（即原本 inspect 必失败的路径）。
  - `GET /v2/tenants/t-hf-test/app/manifests/sha256:63ffc0d1…`（带 Basic）→
    **403 DENIED**：`LabRole … not authorized to perform: ecr:BatchGetImage … explicit
    deny in a service control policy: o-j299z53bua/p-pxy0frpr`。
  - `hwyuan-portal-backend/tags/list` 同样被 SCP deny（`ecr:ListImages`）。
  - 结论：**账号层 SCP 回收**（与 `lab/ALB-AUTH-TEST2.md` 记载的回收 SCP 一致），
    非本包代码问题。Lab session 02:13 到期后 kube API 亦 TLS handshake timeout。
- **離線測試全數通過**：`pytest tests/test_images_inspect.py tests/test_builds_wpv.py`
  → **28 passed**（含 5 个新 CU1 测试）；`npx tsc --noEmit`（frontend）→ 无错误。
- **未能在 Lab 端到端实跑**（`/deploy?image=<ECR URI>` → 步骤 1 解析 200 → 部署）：
  SCP deny 使 manifest 拉取在 Lab 内不可行；恢复后验证步骤：
  1. 套用 `deploy/lab-override/backend.yaml`（挂载 ecr-pull）→ backend rollout；
  2. `GET /v1/builds` 确认成功 job 带 `image_uri`；
  3. 开 `/builds` →「以此映像部署」→ `/deploy?image=…` 步骤 1 应解析 200；
  4. 若 SCP 仍 deny ECR 读 → inspect 会回 404「找不到映像或需登入」，属环境限制。
- 注意：使用者 18:04 那次 build 的 tenant namespace（`t-hf-test` 或 `test`）未及核对
  ——ECR 两仓各有 digest（`63ffc0d1…`／`b7f3d86d…`）。`image_uri` 由后端按
  `tenant.namespace` 组出，不依赖此核对。

## 设计边界

- 不在 URL／前端暴露任何 AWS 凭据；ECR 凭据只在 backend pod 内（挂载 secret 或
  boto3），与 `buildkit_executor.py`「portal process 不经手 registry 凭据」一致。
- `image_uri` 形如 `<ecr_host>/tenants/<ns>/<image>@sha256:<64hex>`，与集群 VAP
  `tenant-image-source` 准入形（ECR digest ref）一致——部署端直接可用。
- 前端退回逻辑（无 `image_uri` 时用 `image_name`）保证旧后端不破。

## 涉及檔案

| 档案 | 变更 |
|---|---|
| `backend/app/services/image_registry.py` | ECR Basic auth（secret／boto3／注入三层）、SSRF 豁免 ECR host、`authorization=` 贯穿 manifest/blob 抓取 |
| `backend/app/schemas.py` | `BuildOut.image_uri` |
| `backend/app/routers/builds.py` | `_build_out()` 计算 `image_uri`；4 个端点改用 |
| `backend/tests/test_images_inspect.py` | ＋5 个 ECR 测试 |
| `deploy/lab-override/backend.yaml` | 挂载 `ecr-pull` secret → `/docker-config` |
| `frontend/lib/api.ts` | `ApiBuild.image_uri` |
| `frontend/app/builds/page.tsx` | 「以此映像部署」链接（列表＋详情 Dialog）、「映像引用」列 |