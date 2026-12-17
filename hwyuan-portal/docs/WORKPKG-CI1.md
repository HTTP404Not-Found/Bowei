# WORKPKG-CI1：foodmon build 失敗（找不到 Dockerfile）分析＋錯誤訊息改善

日期：2026-12-17
狀態：程式碼完成、離線測試全綠（899 passed）、真 pod 驗證通過；映像重建部署見 §六

## 一、問題

使用者（租戶）對 repo `https://github.com/HTTP404Not-Found/foodmon`（ref `main`）发起建置，
job `aa49a814…` 失敗，錯誤訊息：

```
建置失敗：buildkitd 建置失敗（pod buildkitd-58f5f59d89-4lgvp、rc=1）：
#1 [internal] load build definition from Dockerfile
error: failed to solve: failed to read dockerfile: open Dockerfile: no such file or directory
```

## 二、根因分析

1. **repo 本身沒有 Dockerfile（任何層級都沒有）。**
   用 GitHub tree API（`git/trees/main?recursive=1`）全樹搜尋 `dockerfile`：0 筆。
   foodmon 是純前端 Vite + TypeScript + Preact 專案（README：「部署：把 `dist/` 放到任何
   靜態、HTTPS 主機即可」），根目錄只有 `docs/ e2e/ public/ scripts/ src/`、
   `package.json`、`index.html`、`vite.config*.ts` 等——**不是容器化專案，沒有可 build 的 Dockerfile**。
2. **使用者表單欄位維持預設**：production DB（pod 內 `/data/app.db`）查得該 job
   `context='.'`、`dockerfile=None`。平台 `BuildCreate` schema（`app/schemas.py:559`）
   已有 `context`／`dockerfile` 欄位，前端也有帶入（`routers/builds.py:57-58`），
   executor 腳本會組 `--local context= --local dockerfile=`＋`--opt filename=`
   （`buildkit_executor.build_script`）——**机制本身正確**，支援子目錄 context 與自訂 dockerfile 路徑。
3. **問題只在錯誤訊息不友善**：repo 根沒有 Dockerfile、使用者又沒填 dockerfile 時，
   buildkitd 回的是裸訊息「open Dockerfile: no such file or directory」，
   使用者看不出「這是 repo 沒有 Dockerfile」還是「路徑填錯」，也不知道要去表單填什麼。
   同型錯誤在 `octocat/Hello-World`（b57dacf5）等歷史 job 反覆出現，佐證是常見使用者失誤路徑。

**結論：不是平台 bug，是「repo 無 Dockerfile ＋ 使用者未指定路徑」時缺少清楚的引導。**
foodmon 若要上平台，正確做法是：(a) 在 repo 加 Dockerfile（例如多階段 nginx 打包 `dist/`），
或 (b) 平台改用静态部署路径而非 image build。CI1 处理 (b) 之外的体验：让失败訊息自己说清楚。

## 三、改了什麼

### `backend/app/services/buildkit_executor.py`

1. **`build_script` 加前測（precheck）**：clone 完成、`cd` 到 context 之後、`buildctl` 之前，
   檢查目标 Dockerfile（`dockerfile` 欄位值，預設 `Dockerfile`）是否存在。
   不存在 → 直接輸出友善錯誤（`ERROR_DOCKERFILE_MISSING` 标记＋引导文字）＋
   **repo 顶层文件树（`ls -1 $W/src`）与 context 目录内容（各前 30 项）**，`exit 3`，
   不再让 buildkit 丢裸错误。
2. **`__call__` 错误映射**：stderr/stdout 含 `ERROR_DOCKERFILE_MISSING` 或
   `failed to read dockerfile` 时，抛出的 RuntimeError 改为：
   「找不到 Dockerfile。可能原因：repo 根目錄沒有 Dockerfile，或未在表單 dockerfile 欄位
   指定子路徑。詳細資訊：…」并滤掉 buildkit 的 `#1/#2…` 进度行、只留真正的错误行（末 20 行）。
   其他失败维持原格式（`buildkitd 建置失敗（pod …、rc=…）：tail`），不破坏既有行为。

### `backend/tests/test_workpkg_ci1.py`（新增，7 个测试）

- 前测存在且在 `buildctl` 之前；引导文字含「dockerfile 欄位」。
- 自定义 `context=sub/dir`＋`dockerfile=docker/Dockerfile` 时前测与 `--opt filename=` 都用该路径。
- 模拟 foodmon 实际遇到的 buildkit 裸错误 → 转成「找不到 Dockerfile」友善讯息，进度行被滤掉。
- `ERROR_DOCKERFILE_MISSING` 输出 → 错误里带 repo 顶层文件树（使用者可据此判断该填什么路径）。
- 回归保护：非 Dockerfile 失败（push denied）维持原「建置失敗…tail」格式；成功路径 digest 解析不变。

## 四、驗證

### 4.1 離線測試（本機 `.venv`，python 3.14）

```
tests/test_workpkg_ci1.py + tests/test_workpkg_bg1.py：25 passed
全套 tests/（ignore e2e_full.py）：899 passed, 1 warning
```

### 4.2 真 pod 驗證（buildkitd-58f5f59d89-4lgvp，build-system ns）

用 production job 的真实参数（foodmon、main、context='.'、dockerfile=None）組出实际脚本，
`kubectl exec` 进真 buildkitd pod 跑：

```
ERROR_DOCKERFILE_MISSING: 在 context「.」找不到 Dockerfile（Dockerfile）。
請在建置表單的 dockerfile 欄位指定正確路徑（相對於 context，例如 docker/Dockerfile），
或確認 repo 內含 Dockerfile。
--- repo 顶层文件（/tmp/bg1-…/src）---
README.md / docs / e2e / index.html / package-lock.json / package.json /
public / scripts / src / tsconfig.json / vite.config.https.ts / vite.config.ts / vitest.config.ts
--- context 目录内容 ---
（同上）
command terminated with exit code 3   → RC=3
```

前测触发、引导文字与文件树都正确输出，且不再执行 buildctl。**验证通过。**

### 4.3 「有 Dockerfile 在子路径」的正向验证

repo 全树无 Dockerfile（§二.1），故无法用 foodmon 本身验证 dockerfile 栏位重建成功；
改以单元测试覆盖（§三：`context=sub/dir`＋`dockerfile=docker/Dockerfile` 的脚本组装），
且 production DB 里 `docker-library/hello-world`＋`context=amd64` 的 job（3825ca3c）
早已 SUCCEEDED，证明 context 子路径机制在真环境可用。

## 五、使用者侧建议（foodmon）

- foodmon 是纯前端 PWA，平台 image build 路径需要 Dockerfile。两个选项：
  1. repo 加 Dockerfile（例：`node:22 build → nginx:alpine serve dist/`），推送后重填表单即可 build；
  2. 或走平台的静态部署／compose 路径（若适用），不需容器映像。
- 新的错误讯息会直接列出 repo 顶层文件，使用者可立即判断「repo 没有 Dockerfile」或改填 dockerfile 路径。

## 六、部署状态（已完成）

- ECR tag `ci1-20261217`、digest `sha256:11a41c89…63c003`（linux/amd64，含 CE1 `ce1-20261217` 全部变更——md5 diff 确认与 CE1 映像只差 `buildkit_executor.py`）。
- gitops commit `d1c490e`（`platform/portal/backend.yaml` image digest 钉选）→ ArgoCD `platform-portal` Synced/Healthy → rollout 完成，pod `backend-55c664b97-j2k9z` Running 1/1。
- 煙霧測試：`/health` → `{"status":"ok"}`；`/v1/builds` 无 token → 401（路由正常）。
- **生产 pod 内端到端验证**：在 backend pod 里以 foodmon 真实参数跑 `BuildkitExecutor` 完整路径（find_pod→script→错误映射），抛出的错误为：
  「找不到 Dockerfile。可能原因：repo 根目錄沒有 Dockerfile，或未在表單 dockerfile 欄位指定子路徑。詳細資訊：…（context 目录内容树）」——**验证通过**。
- 既有失败 job（`aa49a814…`）不会自动重跑；使用者重新发起建置即会看到新讯息。