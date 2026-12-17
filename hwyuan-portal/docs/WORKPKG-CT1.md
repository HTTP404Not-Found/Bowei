# WORKPKG-CT1：build push 失敗「ECR repo 不存在」→ push 前冪等預建 repo

日期：2026-12-18
狀態：程式碼完成、離線測試全綠（963 passed）；缺漏 ECR repo 已手工補建＋**真 build 重試成功實測**；
CT1 映像（`ct1-20261218`）已 push ECR＋gitops 已提交推送（commit `7634d40`），rollout 見 §五

## 一、問題

使用者對 repo `https://github.com/HTTP404Not-Found/HTTP404Not-Found.github.io`
（ref `main`、dockerfile `docker/Dockerfile`）发起建置，job
`2d5dc7a64be14f2eaea6311ab78c46f8`（租戶 namespace `t-c8818350d02170d02680`）失敗：

```
建置失敗：buildkitd 建置失敗（rc=1）：
 > exporting to image:
error: failed to solve: failed to push 175827184138.dkr.ecr.us-west-2.amazonaws.com/
tenants/t-c8818350d02170d02680/app:2d5dc7a64be14f2eaea6311ab78c46f8: unknown:
The repository with name 'tenants/t-c8818350d02170d02680/app' does not exist
in the registry with id '175827184138'
```

## 二、根因分析

1. **ECR 沒有自動建 repo 的機制。** buildkitd（buildkit_executor BG1）只跑
   `buildctl build --output type=image,push=true`；push 目標
   `tenants/<租戶 ns>/<image_name>`（`build_runner.image_repo_path`）從沒被
   `describe`／`create` 過。ECR 預設**不允許 push 時自動建 repo**
   （`repositoryCreationPolicy` 未開），repo 不存在 → push 直接失败。
2. **既有先例早就補過這一步，只是 BuildKit 路徑漏接。** BO1/IM 的
   `image_mirror._ensure_ecr_repository()`（boto3 `create_repository` 冪等；
   backend SA/IRSA 已有 ECR 權限——BO1 實測）只用在 app 映像鏡像
   （`docker-hub/*`），BG1 建置路徑完全沒有對應的 ensure。
3. 與 CI1（Dockerfile 缺失）同屬「build 鏈前端缺防呆」：錯誤本身是 fail-loud
   的，但使用者只能看到裸 ECR 訊息、且重試永遠失敗（repo 永遠不會被建起來）。

## 三、修法

### 3.1 立即止血（AWS 側）

手工補建缺漏的 repo（冪等；describe→不存在才 create）：

```bash
AWS_PROFILE=hwyuan aws ecr create-repository \
  --repository-name tenants/t-c8818350d02170d02680/app --region us-west-2
# → 175827184138.dkr.ecr.us-west-2.amazonaws.com/tenants/t-c8818350d02170d02680/app
```

### 3.2 程式碼（`app/services/buildkit_executor.py`）

`BuildkitExecutor` 新增 **`ecr_ensurer` seam**（與既有 `runner`／`namespace_resolver`
注入模式一致），在 `__call__` _resolve namespace 之後、`find_pod`／buildctl 之前：

```python
repo_uri = image_repo_path(job, tenant_namespace, self.registry)
self._ensure_repo_best_effort(repo_uri)   # best-effort，失敗只 warning
```

- 預設 ensurer `_ensure_ecr_repo_default()`：**延遲 import 重用
  `image_mirror._ensure_ecr_repository`**（同一個 boto3 冪等 create，
  RepositoryExists／暫時性失敗由它吞掉；不另寫第二份 ECR 呼叫）。
- **best-effort 不阻斷**：ensurer 抛例外只记 warning log——repo 真的建不起來時，
  後續 buildctl push 照樣 fail-loud 給出同一根因的 ECR 錯誤，不偽造成功、
  也不因預建的暫時性失敗（網路抖動）誤殺其實能成功的建置。
- 不改 `build_script`／buildctl 參數：push 目標路徑同一個 `image_repo_path`，
  ensure 與 push 命中同一 repo，無漂移。

## 四、測試（`tests/test_workpkg_ct1.py`，13 條，離線零集群）

| 覆蓋 | 案例 |
|---|---|
| 呼叫＋路徑 | ensurer 收到 `<registry>/tenants/<ns>/app`；自訂 registry／image_name 正確 |
| 順序 | ensurer 先於任何 kubectl 呼叫（共享 log 驗證 `log[0]==ensure:…`） |
| 不阻斷 | ensurer 抛錯 → 建置照常回 digest＋warning log |
| 預設路徑 | 預設 ensurer 委派 `image_mirror._ensure_ecr_repository`（monkeypatch 驗證） |
| boto3 契約 | 假 boto3：`create_repository(repositoryName="tenants/t-x/app")`（host 剝掉） |
| 冪等 | RepositoryExists 抛錯 → 吞掉、建置成功 |
| 邊界 | namespace 為空 → 不呼叫 ensurer（先 raise） |
| 整合 | `dispatch_build` → SUCCEEDED＋digest＋ensure 路徑正確 |

回归：`tests/` 全套 **963 passed**（含 BG1／BO1／IM／BZ7／CI1／CQ1 對
`_ensure_ecr_repository` 的既有 monkeypatch——延遲 import 呼叫时間點取模組屬性，
patch 仍生效）。

## 五、部署＋驗證

1. **映像**：`docker buildx --platform linux/amd64` → ECR
   `hwyuan-portal-backend:ct1-20261218`，
   digest `sha256:67b9bf5b6af01a1b84a51cef77aaf66af305cd56470d529a663e94da83f94195`。
2. **gitops**：`platform/portal/backend.yaml` image 改釘新 digest →
   commit `7634d40` push `hwyuan-gitops`（ArgoCD `platform-portal` auto-sync）。
3. **真 build 重試（止血驗證，CT1 映像部署前即成立）**：§3.1 補建 repo 後，
   同參數重試 → job `a7a70d54d59a4c97932484337e151b2a` **SUCCEEDED**，
   digest `sha256:2b62b88e…`；ECR `list-images` 實查該 tag 存在
   （production DB `/data/app.db`＋`aws ecr list-images` 雙證）。
   → 證明根因就是「repo 不存在」，補建即愈；CT1 程式碼确保**未来**新租戶／
   新 image_name 不再踩同一坑。
4. **Rollout（lab 02:13 到期前完成）**：ArgoCD auto-sync 收 `7634d40` →
   `deploy/backend` 換新 digest → `backend-6d6c647965-vbkgz` Running 1/1；
   pod 內實查：`/health` ok、`BuildkitExecutor.__init__` 有 `ecr_ensurer` seam、
   `__call__` 已接 `_ensure_repo_best_effort` → **CT1 程式碼已上線**。
   未来新租戶／新 image_name 的 build 会在 push 前自动 ensure repo，
   无需任何手工步骤。

## 六、涉及檔案

- `backend/app/services/buildkit_executor.py`：logger＋`_ensure_ecr_repo_default`＋
  `ecr_ensurer` seam＋`_ensure_repo_best_effort`＋`__call__` 接入＋模組 docstring。
- `backend/tests/test_workpkg_ct1.py`：新增（13 條）。
- `hwyuan-gitops/platform/portal/backend.yaml`：image digest → `67b9bf5b…`。
- AWS：`tenants/t-c8818350d02170d02680/app` repo 补建（止血）。
