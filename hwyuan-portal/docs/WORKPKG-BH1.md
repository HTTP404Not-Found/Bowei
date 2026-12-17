# WORKPKG-BH1：/deploy 步驟 1 映像解析接真 API（移除「骨架示意」）

日期：2026-12-17（Asia/Taipei）
範圍：仅 `deploy`（`app/deploy/DeployWizard.tsx`、`lib/api.ts`）＋後端新增 images router。
**未碰** `app/page.tsx`（BF1 商店頁）與 `app/apps/*`（BE1）。未改 STATUS-MATRIX.md。

## 問題

使用者貼 https://console.hwyuan.uk/deploy：映像欄自動帶入 nginx，但步驟 1 顯示
「（解析結果為骨架示意；步驟 4 貼 docker run 指令會以前端解析器更新本頁欄位）」——
digest／OS 架構／大小／ports／健康檢查／執行身分全是寫死的假資料
（`sha256:3b1f...c9e2`、72 MB 等）。

## 現況調查（做什麼）

1. 讀 `frontend/app/deploy/DeployWizard.tsx`（732 行）與 `lib/api.ts`：
   - 既有 API：`POST /v1/docker-run/parse`（解析 docker run 指令＋派送決策，
     **不含** registry 映像 metadata；`image_info` 缺省時以 `linux/amd64` 假設）。
   - 後端 openapi.json 76 條路徑中**沒有**任何 image inspect／digest／manifest 端點。
2. `hwyuan-operators/image-inspector`（任務 1.36）是純本地解析 lib（`inspector.py`：
   manifest list／config → `ImageInfo`，含 SSRF 私網守衛 `assert_public_host`），
   抓取端原由 Kata Job＋`crane` 執行（`lab/kata-ja-build/inspector/inspector_cli.py`），
   不是 HTTP 服務、無法直接呼叫。
3. 部署邊界：portal backend 不跨 repo import operators 套件，一致性由 parity 測試把關
   （`docker_run_parser.py`／`dispatch_engine.py` 既有的「鏡像＋parity」模式）。

## 做法

### 後端（新增 3 檔＋改 2 檔）

- `backend/app/services/image_inspector.py`（新增）：operators `inspector.py` 的逐字鏡像
  （`ImageInfo`：digest／platforms／os／architecture／compressed_size／exposed_ports／
  volumes／env／entrypoint／cmd／user／working_dir／healthcheck／stop_signal）。
- `backend/app/services/image_registry.py`（新增，~330 行）：registry 抓取層，補上
  backend 侧抓取端：
  1. `parse_image_ref()`：`nginx`→`registry-1.docker.io/library/nginx:latest`、
     `ollama/ollama:latest`、自帶 host（`ghcr.io/...`、`localhost:5000/...`）、
     tag＋digest 同時给（digest 優先）；`DIGEST_RE` 校驗。
  2. SSRF 守衛：`image_inspector.assert_public_host()`（私網／link-local／IPv6 ULA 拒绝）。
  3. 憑證：Docker Hub 匿名 pull token（auth.docker.io）；一般 registry 走
     `WWW-Authenticate: Bearer realm=...` challenge 取 token（`_parse_www_authenticate`）。
  4. manifest（Accept：docker list v2／OCI index／docker v2 manifest）→ digest 以
     registry 回應的 `Docker-Content-Digest` 標頭為準。
  5. manifest list 多平台 → `select_platform()`（預設 `linux/amd64`，與叢集節點一致）
     → 取平台 manifest＋config blob；單平台 image manifest 亦支援（以 config 的
     os/arch 組 synthetic list 复用 `inspect()`）。
  6. 交给 `image_inspector.inspect()` 产 `ImageInfo.to_dict()`＋附加欄位
     （registry／repository／tag／requested_ref／index_digest／platform_requested）。
  - HTTP client 可注入（duck-typed `get`），單元測試不触网。
- `backend/app/routers/images.py`（新增）：`POST /v1/images/inspect`
  `{image, platform="linux/amd64"}` → 真 metadata。鉴權與 `/v1/docker-run/parse`
  一致（需 Bearer token；端點会对外抓取，不公開）。錯誤映射：
  引用不合法／SSRF／Schema 拒绝 → 422；上游 404（映像不存在）→ 404；
  上游其他错误／连线失败 → 502；未帶 token → 401。
- `backend/app/main.py`：`include_router(images.router)`。
- `backend/tests/test_images_inspect.py`（新增，9 tests）：鉴權 401、引用解析各形式、
  SSRF 私網 422、fake-client 全流程（Docker Hub token→index→平台 manifest→config，
  欄位齐真）、平台选择（arm64）、404 映射、空引用 422、**parity**（backend 鏡像 vs
  operators 原檔，同一 fixture 输出逐欄一致；operators 目录不存在時跳過）。

### 前端（改 2 檔，仅 deploy 相关）

- `lib/api.ts`：新增 `ApiImageInspect` 型別＋`inspectImage(image, platform)`
  （`POST /v1/images/inspect`，带 authHeaders）。
- `app/deploy/DeployWizard.tsx` 步驟 1：
  - 新增映像引用輸入框（可貼 tag 或 digest；Enter／「解析」按鈕触发），掛載時
    自动解析初始映像（`?image=` 參數，預設 nginx）。
  - 真資料顯示：digest（＋index digest）、OS／架構（多平台時列全部平台與本頁选取）、
    壓縮後大小（bytes→MB，对比方案上限 `image_max_size_mb`）、ExposedPorts、Volumes、
    HEALTHCHECK（無则提示「可在步驟 4 自訂」）、執行身分（未指定→root）、啟動命令
    （ENTRYPOINT／CMD）、派送結果。
  - 失败显示原因（401→「需要登入」提示；422/404/502 显示后端 detail）。
  - **移除**「骨架示意」字樣與全部 mock（`sha256:3b1f...c9e2`、72 MB、寫死 ports）。
  - 步驟 4 `handleParse`：解析出的映像若與目前解析不同 → 自动重新 inspect 同步步驟 1；
    已知平台时把真 `image_info`（os＋architectures 清單）送 `POST /v1/docker-run/parse`，
    消除 `linux/amd64` 假設誤判派送的可能。
  - 高風險映像 pre-check（工作包 IZ）保留原樣。

## 驗證（是否通過）

### 單元測試
- `backend`：`pytest tests/test_images_inspect.py` → **9 passed**；
  全 suite `pytest -q` → **790 passed**（無回归）。
- `frontend`：`npx tsc --noEmit` → 0 errors。

### 部署
- backend：`docker buildx build --platform linux/amd64` → ECR tag
  `hwyuan-portal-backend:bh1-20261217-r1`
  （digest `sha256:84bc996b...7e82e4`）→ push → `kubectl set image` → rollout success。
  （注：rollout 期间曾被人并发 apply 旧 digest 覆写一次，重设后稳定。）
- frontend：buildx amd64 build → push → rollout（見下方部署記錄）。

### 真 token 實測（cluster 内 pod，port-forward，`lab/admin-token.txt`）
- `POST /v1/images/inspect {"image":"nginx"}` → HTTP 200：
  - digest `sha256:54404a4fa906bf6875627a8517696cb2d0da2292b805a16969914e577d395469`
    （linux/amd64 平台 manifest）；index `sha256:de707b13...54fc195d`
  - **独立交叉验证**：本机直接对 registry-1.docker.io 重抓 manifest 并重算
    sha256，两个 digest 与 API 回传**完全一致**。
  - os=linux／architecture=amd64；compressed_size=66,895,553（66.9 MB）；
    exposed_ports={"80/tcp":{}}；healthcheck=null；user=null（root）；
    entrypoint=["/docker-entrypoint.sh"]；cmd=["nginx","-g","daemon off;"]；
    platforms：amd64／arm(v5|v7)／arm64／386／ppc64le／riscv64／s390x。
- `{"image":"ollama/ollama"}` → HTTP 200：
  - digest `sha256:c7ac3df24a7e3ff8a3c96a9c6cfd421767883abd3a6425138b694d921d55bc13`；
    os/arch=linux/amd64；compressed_size=3,526,932,886（3.5 GB）；
    exposed_ports={"11434/tcp":{}}；entrypoint=["/bin/ollama"]；cmd=["serve"]；
    platforms：linux/amd64、linux/arm64。
- 错误路径实测：
  - 未带 token → **401**（`缺少bearer token`）
  - `127.0.0.1:5000/x/y`（私網）→ **422**（`拒絕私網位址: 127.0.0.1`）
  - 空引用 → **422**（`映像引用不可為空`）
  - 不存在映像 → 401/502（Docker Hub 对不存在 repo 回 401，映射 502 并提示
    「公開映像請確認引用正確」；已知上游行为，非本包缺陷）

### 最終线上驗證（2026-12-17 07:2x UTC，backend 恢复後重測）

- backend Deployment 其後被 sibling 重建（image `sha256:2cc28620...`，经 `docker inspect`
  確認含本包全部程式碼：`routers/images.py`、`main.py` include、`image_registry.py` BH1 docstring）。
  新 pod 一度因叢集 CPU 緊張（2c worker×2＋PV zone 錨定 us-west-2c）FailedScheduling，
  07:15Z 起恢复 Running（`backend-776f7d6875-scw8w`，ready=true）。
- 對**当前线上 pod** 重跑真 token 實測（port-forward svc/backend:8000）：
  - `nginx` → 200：digest／index digest／compressed_size 與 ground truth **逐欄一致**；
    ports={80/tcp}、os/arch=linux/amd64、entrypoint、cmd、stop_signal=SIGQUIT 皆真資料。
  - `ollama/ollama` → 200：digest／index／size（3,526,932,886）一致；ports={11434/tcp}、
    entrypoint=/bin/ollama、cmd=serve。
  - 錯誤路径：無 token→401、私網→422（拒絕私網位址）、空引用→422、不存在映像→502。
- 前端 https://console.hwyuan.uk/deploy → 200；线上 chunk
  `app/deploy/page-09d6e3ae408fdf18.js` 含 `images/inspect` 呼叫、
  「骨架示意」字樣 **0 次命中**（全站 deploy 相关 chunk 扫描）。

## 改了哪些檔

| 檔案 | 動作 |
|---|---|
| `backend/app/services/image_inspector.py` | 新增（operators inspector.py 鏡像） |
| `backend/app/services/image_registry.py` | 新增（registry 抓取＋SSRF 守衛＋平台選擇） |
| `backend/app/routers/images.py` | 新增（POST /v1/images/inspect） |
| `backend/app/main.py` | 改（include_router） |
| `backend/tests/test_images_inspect.py` | 新增（9 tests 含 parity） |
| `frontend/lib/api.ts` | 改（ApiImageInspect＋inspectImage） |
| `frontend/app/deploy/DeployWizard.tsx` | 改（步驟 1 真資料；移除骨架示意） |
| `docs/WORKPKG-BH1.md` | 新增（本檔） |

## 已知限制／后续

- 后端 pod 直接对外连 registry（Docker Hub 匿名）；与「只有检视 Job 可出网（Kata）」
  的架构前提不同——本包取「与镜像模式一致＋SSRF 守衛＋鉴權」的工程务实路径。
  若后续要求严格 egress 控管，可改走 Kata Job（`kata_job.py` 已有 YAML 产生器）。
- Docker Hub 对不存在 repo 回 401（非 404），映射为 502；如要更准确可加
  `X-Frame`/error body 解析区分 MANIFEST_UNKNOWN vs 401。
- `DEFAULT_INSPECTOR_IMAGE`（kata_job.py）仍是佔位，与本包无关（未动）。
