# WORKPKG-CF1｜n8n 部署失敗分析（不是 CPU）＋通用 Docker Hub 鏡像補強

日期：2026-12-17（Asia/Taipei）
範圍：hwyuan portal（FastAPI backend＋ArgoCD＋RKE2）
關聯：CB1（容量／排程，並發處理中）、CG1、CH1、CI1、CE1

---

## TL;DR（直接回答「是不是 CPU/RAM 不夠？」）

**不是。前两次的 n8n 部署失敗與 CPU/RAM 無關**，根因是「映像名稱解析」與「mirror 寫錯 digest」兩個軟體缺陷；
**容量不足是第三層、独立的問題**，只影響最後的 pod 排程階段（目前 `n8nio/n8n` 的 e2e 部署正卡在这一层，由 CB1 处理）。

| 層 | 失敗 app | 根因 | 性質 |
|---|---|---|---|
| 1 | `d64e2fcb…`（image=`n8n`） | `docker.io/library/n8n` 不存在＋host 未正規化 → registry handshake 失敗 → 未 mirror | **鏡像問題，非容量** |
| 2 | `955059aa…`（image=`n8nio/n8n`） | mirror 成功但写回 **config blob digest**（`83282846…`）而非 manifest digest（`94a60f09…`）→ 部署引用不存在的 digest | **mirror 缺陷，非容量** |
| 3 | `09e8b57e…`（cf1-n8n-e2e，本次修复后新建） | 镜像/ArgoCD 全部通过，pod 卡 `Pending`：唯一符合 KVM+shared 条件的节点 m8i CPU 不足 | **容量（CB1 处理中）** |

---

## 1. 失敗完整鏈（證據）

### 第 1 層：短名 `n8n` → 鏡像解析失敗

1. 使用者填 `n8n` → 旧版 `parse_image_ref()` 保留 `docker.io` 作為 registry host。
2. `_token_for()` 打 `https://docker.io/v2/` → **302 導向 `https://www.docker.com/v2/` → 200 HTML**（實測）。
   回來的不是 registry 的 Bearer challenge，而是網頁 HTML。
3. `app/services/image_registry.py:163` 判定「registry 認証 handshake 失敗」（HTTP 200 非 401）→ 抛 `RegistryUpstreamError` → **mirror 从未发生**。
4. audit：`app.image_unavailable`（13:01:09）→ app status=ERROR。
5. 就算 host 正確，`registry-1.docker.io/v2/library/n8n/manifests/latest` 也回 **401**（實測）——`library/n8n` 根本不存在。
   n8n 官方 repo 是 **`n8nio/n8n`**（Docker Hub search：1396 stars／301,409,952 pulls）。
6. ArgoCD app `c8818350d02170d02680--n8n` 因 manifest 未生成/不合法 → OutOfSync/Degraded（Kyverno `tenant-images` 政策要求 ECR digest 引用，無有效 digest 無法 apply）。

**結論：與 CPU/RAM 完全無關，是「映像不存在＋host 未正規化」。**

### 第 2 層：`n8nio/n8n` mirror 成功但 digest 寫錯

1. mirror 走 BuildKit 成功（368,352,238 B），但 `image_mirror.py` 用全域 `_DIGEST_RE.search()` 從 buildkit metadata 抓 digest。
2. metadata 裡同時存在兩個 digest：
   - **manifest digest** `sha256:94a60f099e72…`（ECR 實際存在的）
   - **config blob digest** `sha256:83282846b7e4…`（`manifest.config.digest`，實測兩者關係）
3. 旧代码抓到 **config digest** 写回 DB/manifest → 部署引用 `…/docker-hub/n8nio-n8n@sha256:83282846…` → ECR 内不存在该 digest → pod/Argo 失敗（app `955059aa…` status=ERROR）。

**結論：mirror 缺陷，與容量無關。**

### 第 3 層：容量／排程（CF1 修复后仍會遇到，CB1 處理中）

本次以修复后的 backend 新建 e2e app `cf1-n8n-e2e`（id `09e8b57e…`，image=`n8nio/n8n`）：

- ✅ mirror 成功：audit `app.image_mirrored`（15:25:30）写回 **正确的 manifest digest**：
  `{"from": "n8nio/n8n", "to": "175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/n8nio-n8n@sha256:94a60f099e721646986d3995d3181f6efbd6959ac1556f48e2d6b4489facd171"}`
- ✅ Kyverno `tenant-images` 通過、✅ ArgoCD app `test--cf1-n8n-e2e` **Synced**／Progressing。
- ❌ pod `test--cf1-n8n-e2e-9bd49547-42qbt` 卡 **Pending 13+ 分鐘**：

```
0/5 nodes are available: 1 Insufficient cpu, 1 node(s) had untolerated taint(s),
3 node(s) didn't match Pod's node affinity/selector. preemption: … Not helpful.
Warning  NotTriggerScaleUp  pod didn't trigger scale-up: (reason 為空)
```

容量細節（實測）：

- pod nodeSelector：`node-restriction.kubernetes.io/pool=shared`＋`kvm=true`＋`kata-deploy.katacontainers.io/default=true`＋`runtimeClassName=kata`
  → **5 節點中只有 m8i（`ip-172-31-6-23`，m8i.large 2 vCPU）同時符合**。其余 3 個 shared 節點無 kvm 標籤（affinity mismatch）、control plane 有 taint。
- **kata RuntimeClass `podFixed` overhead = cpu 250m／memory 320Mi** → pod 有效 requests = 250m（app）＋250m（overhead）＝ **500m cpu**。
- m8i `Allocated resources` cpu ≈ **1489m／2000m（74%+）**，剩餘 ~511m，對 500m 有效請求已無安全餘裕 → scheduler 判 `Insufficient cpu`。
- `NotTriggerScaleUp`（理由為空）→ shared pool 無可用擴容路徑（ASG 查詢無輸出，可能無 ASG 或已達上限）。
- 同節點還有其他 tenant pod 排隊：`test--bz7e2e2-web`（64m，ImagePullBackOff）、`by1-porttest`×2、`rz-pvc-check` 等 → shared KVM 節點確已飽和。
- 使用者側症狀：`https://cf1-n8n-e2e-test.apps.hwyuan.uk/` → ALB **503「no available server」**（DNS/路由正常，後端 pod 未起）。
  截圖：`docs/cf1-n8n-url-503.png`

**結論：这一层才是「CPU 不夠」，但它是独立於前两层的第三层問題，且属 CB1 範圍。**

---

## 2. 通用補強（查詢式，無硬碼 alias）

設計原則：**适用于所有 Docker Hub 鏡像**（official library、org repo、private），不為 n8n 開特例。

### 2.1 host 正規化（`image_registry.py`）

- 新增 `DOCKER_HUB_ALIASES = {"docker.io", "index.docker.io", "registry.hub.docker.com"}`。
- `parse_image_ref()`：alias host → `registry-1.docker.io`；單段 repo 自動補 `library/`（official images）。
- 效果：`n8n`、`docker.io/n8n`、`library/n8n` 全部正規化為 `registry-1.docker.io/library/n8n:latest` → 打對 endpoint → 得到真正的 401/404（不再是 200 HTML）。

### 2.2 查詢式建議（新檔 `app/services/image_suggest.py`，107 行）

- **复用既有 Docker Hub search client**（`catalog.get_search_client()` → `dockerhub.search()`，即 `/v1/catalog/search` 同源），**零硬碼對照表**。
- `suggestion_hint(image)`：僅對 Docker Hub registry 觸發；取 search 結果前 2 名（`MAX_SUGGESTIONS=2`）；best-effort，任何失敗回空字串（不影響主流程）。
- 功能開關 `APP_IMAGE_SUGGEST_ENABLED`（預設開）；測試環境由 conftest autouse 关闭 → **測試零網路**。
- 排序依 Docker Hub 官方 search（stars/pulls 加权），official 镜像自然排前。

### 2.3 錯誤訊息附加建議

- `routers/images.py` 404／401 分支、`image_mirror.py` `ensure_ecr_image_for()` except 分支：
  原錯誤文案 **附加**（不取代）「（你是不是要找：n8nio/n8n、mcp/n8n？）」→ 既有測試的子字串斷言不破。
- 前端零修改：`DeployWizard.tsx:419` 原样呈现後端 `detail`。

### 2.4 mirror digest 按鍵解析（`image_mirror.py`）

- 新增 `_META_DIGEST_RE`：只抓 metadata 中 `"containerimage.digest"` 鍵的值（manifest digest），不再被 config blob digest 干扰；保留 `_DIGEST_RE.fullmatch()` 校验。

---

## 3. 驗證結果

### 3.1 單元／回歸測試（全綠）

- CF1 新測試 `tests/test_workpkg_cf1.py`：**18/18 passed**（host 正規化、digest 按鍵、建議邏輯、路由 detail 附加）。
- 回歸：84/84 passed；**全量：923/923 passed**（43.28s）。

### 3.2 live pod smoke test（修復后映像 `cf1-20261217-r2`＝`sha256:e5cac62e…`）

```
parse_image_ref('docker.io/library/n8n:latest') → ('registry-1.docker.io', 'library/n8n', 'latest', None)
parse_image_ref('n8n')                          → ('registry-1.docker.io', 'library/n8n', 'latest', None)
suggestion_hint('n8n')  → 你是不是要找：n8nio/n8n、mcp/n8n？
suggestion_hint('nginx') → 你是不是要找：nginx、ubuntu/nginx？
suggestion_hint('ghcr.io/foo/bar') → ''（非 Docker Hub 不触发）
```

### 3.3 生产端到端（真 Cognito SRP token → `POST /v1/apps`）

**反例（短名不存在的鏡像）**：image=`n8n` → app `8c825dcb…` → audit：

```
app.image_unavailable: {"error": "映像 n8n 無法解析：registry 錯誤 HTTP 401：需要認證或拒絕存取（公開映像請確認引用正確）（你是不是要找：n8nio/n8n、mcp/n8n？）"}
```

✅ host 正規化生效（401 而非 200 handshake 失敗）＋ ✅ 查詢式建議附加成功。

**正例（`n8nio/n8n`）**：app `09e8b57e…`（cf1-n8n-e2e）：

- ✅ `app.image_mirrored` 写回正确 manifest digest `94a60f09…`（第 2 層缺陷修復實證）
- ✅ Kyverno `tenant-images` 通過、ArgoCD `test--cf1-n8n-e2e` **Synced**
- ❌ pod Pending（第 3 層容量，CB1 處理中）→ URL 503「no available server」（截圖 `docs/cf1-n8n-url-503.png`）

**判定：镜像链路（resolve→mirror→digest→apply→sync）已全程打通；剩餘唯一阻塞為集群容量，非本包程式問題。**

### 3.4 部署收斂路徑（重要維運發現）

- ArgoCD app `platform-portal` 具 `syncPolicy.automated={prune:true, selfHeal:true}`，image digest 以 **git 為權威**（`hwyuan-gitops/platform/portal/backend.yaml:74`）。
- 直接 `kubectl set image` 会被 selfHeal 回滚（本次实測被覆盖 3 次）。
- **正確做法**：改 gitops repo digest → commit → push → `kubectl annotate app platform-portal argocd.argoproj.io/refresh=hard`。
- 已執行：commit **`046fa39`**（digest → `e5cac62e…`）→ live pod `backend-6897dd99c5-27qsf` 確認含全部 CF1 修改。

---

## 4. 改动檔案清單

**backend（`/home/ubuntu/hwyuan/hwyuan-portal/backend/`）**
- `app/services/image_registry.py` — patch×2：`DOCKER_HUB_ALIASES`＋`parse_image_ref()` host 正規化
- `app/services/image_mirror.py` — patch×4：`_META_DIGEST_RE`、digest 按鍵解析、`ensure_ecr_image_for` 附加建議
- `app/routers/images.py` — patch×2：404/401 detail 附加建議
- `app/services/image_suggest.py` — **新增**（107 行，查詢式建議）
- `tests/conftest.py` — patch×1：autouse 关闭建議網路
- `tests/test_workpkg_cf1.py` — **新增**（249 行，18 項測試）

**gitops（`/home/ubuntu/hwyuan/hwyuan-gitops/`）**
- `platform/portal/backend.yaml` — line 74 image digest → `sha256:e5cac62e…`（commit `046fa39`，已 push）

**docs**
- `docs/WORKPKG-CF1.md` — 本文件
- `docs/cf1-n8n-url-503.png` — 容量阻塞截圖證據

**ECR**
- `hwyuan-portal-backend:cf1-20261217`（`be40b825…`）、`cf1-20261217-r2`（`e5cac62e…`，live）

---

## 5. 遗留问题／建议（给 CB1／后续）

1. **shared pool 容量**：唯一 KVM 节点 m8i（2 vCPU）已 74%+；kata overhead 250m/pod 使 tenant 默认 250m 请求实际吃 500m。建议：扩容 shared pool、或调降 tenant 默认 requests、或在 quota 计算中计入 kata overhead。
2. **`NotTriggerScaleUp` 理由为空**：cluster-autoscaler 未给出任何 group 评估原因 → 检查 shared pool 节点群是否无 ASG／已达 max／标签不匹配 tenant pod 的 nodeSelector。
3. **Kyverno `shared-pool-mutate-cel/` mutation 失败**（`mutation is not applied`，PolicyViolation Warning）：与 n8n2 同款，建议 CD1/CB1 一并检查该 mutate 政策。
4. 建议功能可考虑在 UI 上把「你是不是要找…」做成可点击建议（目前为纯文字，前端零修改原则下不实作）。
5. e2e 残留 app：`cf1-n8n-e2e`（09e8b57e…，等容量）、`cf1-n8n-bad`（8c825dcb…，ERROR，作为建议功能实证保留）；port-forward 已关闭。