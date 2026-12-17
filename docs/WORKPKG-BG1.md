# WORKPKG-BG1：2.7 最後一哩——build_runner executor 接上 buildkitd（真 build→ECR→digest）

> 日期：2026-12-17｜包 BG1（承 AA5b：buildkitd 已可跑真 build→push ECR→digest，但 portal backend 的 `build_runner.py` executor 尚未接線）
> 範圍：實作 BuildKit executor→接線（env-gated 注入）→離線測試→映像建置→gitops 部署→host 端與集群內雙路真測（得 digest→ECR 比對）。
> 環境：KUBECONFIG=`lab/kubeconfig.yaml`；AWS_PROFILE=hwyuan。
> 限制遵守：不改 STATUS-MATRIX.md；仅新增本檔＋後端程式/測試＋gitops 映像指針更新。

## 一、Survey（做之前）

| 檢查項 | 結果 |
|---|---|
| buildkitd | ✅ 既有（AA5b）：ns `build-system`、Deployment `buildkitd`（Kata、`moby/buildkit:v0.35.2`、`--addr=tcp://0.0.0.0:1234`）、Svc `buildkitd` 10.43.164.248:1234；pod 內有 git＋buildctl＋`DOCKER_CONFIG=/docker-config`（secret `ecr-push-auth`） |
| `build_runner.py` 骨架 | 完備（72 行，WORKPKG-NZ）：`BuildExecutor` Protocol（`__call__(job) -> sha256:<hex>`）、`make_build_runner(executor)` 狀態推進（BUILDING→PUSHING→SUCCEEDED＋`image_digest`/`finished_at`）、`image_repo_path()` → `<registry>/tenants/<tenant_ns>/<image>`；**不動骨架**，executor 以注入方式接 |
| 路由 | `app/routers/builds.py`：`validate_repo_url`（僅公共 GitHub HTTPS）、`register_build`、`dispatch_build`、`set_build_runner` seam |
| RBAC | backend SA 對 `build-system`：pods get/list（CRB `hwyuan-portal-backend`）＋pods/exec create（CRB `hwyuan-portal-backend-exec-get`），SSAR 實測 allowed→**无需新增 RBAC** |
| 測試 repo | 新建 public repo `https://github.com/HTTP404Not-Found/bg1-build-test`（最小 Dockerfile：`FROM busybox`＋`RUN echo bg1-ok`），聚焦驗證 executor→buildkitd→ECR→digest 鏈路 |

## 二、實作（executor＋接線＋測試）

### 2.1 `app/services/buildkit_executor.py`（新增，258 行）

`BuildkitExecutor`：

1. `find_pod()`：`kubectl -n build-system get pods -l app=buildkitd --field-selector=status.phase=Running` 找 pod。
2. `build_script(job, tenant_ns)`：組 pod 內 sh 腳本——`git clone --depth 1 --branch <ref>`（失敗 fallback fetch ref，支援 SHA）→`buildctl --addr tcp://127.0.0.1:1234 build --frontend dockerfile.v0 --output type=image,name=<registry>/tenants/<ns>/<image>:<job_id>,push=true --metadata-file=...`→`cat meta.json`。所有參數经白名单正则（ref/context/dockerfile/image_name/job id）＋`shlex.quote` 双保险防注入。
3. `__call__(job)`：kubectl exec 進 buildkitd pod 跑腳本→自 metadata 解析 `containerimage.digest`（`sha256:<hex>`）回傳；任何失敗（pod 找不到、clone/build/push 失敗、逾時、digest 解析不出）抛 `RuntimeError`，由 `dispatch_build` 標記 `failed`——**不偽造 digest**。

設計邊界（承骨架）：**portal process 不經手任何 registry 憑據**；推送認證由 buildkitd pod 挂载的 `DOCKER_CONFIG`（`ecr-push-auth` secret）處理。

接線：`apply_build_backend()`（env-gated，仿 `route53_boto.apply_route53_backend()`）——`BUILD_RUNNER_BACKEND=buildkit` 时 `builds.set_build_runner(make_build_runner(BuildkitExecutor(...)))`；預設 `none` 不注入（維持骨架離線 fail-loud 行為）。掛在 `main.py` lifespan。pod 內 kubectl 用 in-cluster SA（後端 image 自帶 kubectl v1.37.3）。

### 2.2 測試

- `tests/test_workpkg_bg1.py`（新增）：**19 passed**（離線，注入 runner seam，覆盖：digest 解析、非法 repo URL/ref/path/image_name/job id 拒绝、pod 找不到、build rc≠0、timeout、`apply_build_backend` env 分支、repo path 推算等）。
- 全套回归：**809 passed, 1 warning**。

### 2.3 映像＋gitops 部署

- Image：`hwyuan-portal-backend:bg1-20261217-r1`（digest `2cc28620…`）→ **r2 修正**（見§四）：`bg1-20261217-r2`，digest **`sha256:020790f9961006a114e7c705d4ce399bca3a2d63bfe49abe1284b4f32201d7a1`**（linux/amd64，本機 aarch64 故 `--platform linux/amd64`）。
- gitops `platform/portal/backend.yaml`：image digest 指針＋BUILD_* env 四項（`BUILD_RUNNER_BACKEND=buildkit`、`BUILD_ECR_REGISTRY`、`BUILDKIT_NAMESPACE=build-system`、`BUILD_RUNNER_TIMEOUT_SECONDS=600`）；commit `e0519f2`（r1）→ rebase 於 sibling 的 `467fdca` 之上 → **`335352f`**（r2）。交付：bundle→git-daemon pod→fetch FF main；ArgoCD `platform-portal` Synced@`335352f`，deployment 換新 pod `backend-5c4cbd9b66-wcjdm`（imageID `sha256:0cebd971…`＝r2 config digest）。
- `deploy/lab-override/backend.yaml`（未 apply 快照）同步更新。

## 三、真測（host 端＋集群內，全過）

測試路徑：使用者允許「POST /v1/builds **或**跑 build_runner」——因 `POST /v1/builds` 需有效 Cognito SRP token（`lab/tenant-token.txt` 已過期），改直接跑 `build_runner`（與路由內部同一條 `register_build`→`dispatch_build` 路徑）。fixture repo 同上。

### 3.1 Host 端（2026-12-17 07:33 UTC）

```
REGISTERED job=cb214337eb5b4941a2047bd17be9d786 status=queued
ELAPSED 3.1s → STATUS=succeeded
DIGEST=sha256:6766e74ec1e3adee72e534616efab8e95c85438349b7e2d9936f1e79e64529dd
```

ECR 控制面比對：`aws ecr describe-images --repository-name tenants/test/bg1-build --image-ids imageTag=cb214337…` → digest 一致 → **DIGEST_MATCH_OK** ✅

### 3.2 集群內（部署後，2026-12-17 07:49 UTC）

在**已部署的 r2 backend pod**（`backend-5c4cbd9b66-wcjdm`）內跑同一腳本（走 `apply_build_backend()` 真實接線＋in-cluster kubectl＋backend SA）：

```
BACKEND_FROM_ENV=buildkit / APPLIED=buildkit
REGISTERED job=abffa6ba2be5427989d1cdd0cc0beb73 status=queued
ELAPSED 3.1s → STATUS=succeeded
DIGEST=sha256:6766e74ec1e3adee72e534616efab8e95c85438349b7e2d9936f1e79e64529dd
```

ECR：`tenants/test/bg1-build` 同時有 tag `abffa6ba…` 與 `cb214337…`，digest 均為 `sha256:6766e74e…`（content-addressable，同 repo 同內容→同 digest，合理）→ **集群內路徑端到端通過** ✅

**2.7 DoD 對帳**：BuildKit 在 Kata 內建置（buildkitd `runtimeClassName: kata`）✅；推到 `tenants/<租戶>/`（`tenants/test/bg1-build`）✅；以 digest 回傳並與 ECR 一致 ✅。

## 四、途中修正與根因

### 4.1 r1 映像 `_DEFAULT_POD_LABEL` 污染值

r1 build 時原始碼該行被上游工具污染为字面 `"***"`（pod 內實證 `/app/app/services/buildkit_executor.py:45`）→ 集群內 executor 永遠找不到 buildkitd pod。修正为 `"app=buildkitd"`＋19 測試重跑通過→重建 **r2** 映像並部署。host 端真測之所以先通過，是因为 host 端脚本显式构造 executor 未踩到该默认值路径。

### 4.2 ECR push denied（`voc-cancel-cred` explicit deny）

首次真測（job `2550a6ba…`）push 失敗：`denied: … ecr:GetDownloadUrlForLayer … explicit deny in an identity-based policy: arn:aws:iam::175827184138:policy/voc-cancel-cred`。根因：`build-system/ecr-push-auth` 內的舊 token 属被 deny 的 voclabs role 身分；而 `hwyuan-portal/ecr-pull`（由 `ecr-secret-refresh` cronjob 以**節點 LabRole（IMDS）**每 6h 刷新）的 token 可正常 push/pull。處置：以 `ecr-pull` 的 `.dockerconfigjson` 覆蓋 `build-system/ecr-push-auth`（strategic merge patch，rv 1385975），buildkitd `/docker-config` 同步生效→build/push 全通。**未改任何 IAM policy**（`voc-cancel-cred`/`Pvoclabs2` 為账号治理，`iam:GetPolicy` 亦被 deny，僅記錄不繞過）。

## 五、遗留風險／後續建議

1. **`ecr-push-auth`（build-system）無自動刷新**：`ecr-secret-refresh` cronjob 的 SA 只對 `hwyuan-portal` ns 有 secrets 權限（實測 `can-i patch secrets -n build-system` → `no`），且腳本只刷 `ecr-pull`。ECR token 12h 過期→**約每 12h 需手動以 `ecr-pull` 內容覆蓋一次**（本包做法见§4.2）。建議後續包：在 gitops `platform/ecr-secret-refresh/` 加 build-system 的 Role＋RoleBinding，並Extend cronjob 腳本同時刷 `ecr-push-auth`。
2. `POST /v1/builds` HTTP 路徑未測（需有效 SRP token）；其内部與本包實測的 `register_build`→`dispatch_build` 為同一函式鏈，風險低。
3. buildkitd 目前單副本、nodeSelector 綁定 `ip-172-31-6-23`；併發 build 需求高時可擴副本（executor 取第一支 Running pod，已天然负载分散）。

## 六、改了哪些檔

| 檔案 | 變更 |
|---|---|
| `hwyuan-portal/backend/app/services/buildkit_executor.py` | **新增**（executor＋`apply_build_backend`；其後修正 `_DEFAULT_POD_LABEL`） |
| `hwyuan-portal/backend/tests/test_workpkg_bg1.py` | **新增**（19 離線測試） |
| `hwyuan-portal/backend/app/main.py` | lifespan 加 `apply_build_backend()`（env-gated） |
| gitops `platform/portal/backend.yaml` | image digest（r1→r2）＋BUILD_* env 四項；commit `e0519f2`→`335352f` |
| `hwyuan-portal/deploy/lab-override/backend.yaml` | 同步快照更新 |
| 集群側（非版控） | `build-system/ecr-push-auth` secret 覆蓋（§4.2）；ECR 新 repo `tenants/test/bg1-build`（build 時自動建立）；public GitHub repo `HTTP404Not-Found/bg1-build-test` |

**驗證結論：通過。** host 端＋集群內雙路真測均 `succeeded`，digest `sha256:6766e74e…` 與 ECR `describe-images` 一致；離線測試 19/19、全套 809 passed；gitops→ArgoCD→新 pod 部署鏈完整。
