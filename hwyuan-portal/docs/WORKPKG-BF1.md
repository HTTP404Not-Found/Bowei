# WORKPKG-BF1：商店頁（/）搜尋結果全空／解析失效修復＋貼上即解析

日期：2026-12-17（CST）
範圍：`frontend/app/page.tsx`、`frontend/lib/api.ts`、新增 `frontend/app/api/image-resolve/route.ts`
（僅商店頁；未動後端、未動 /apps 頁——BE1 並行中）

## 問題

1. 使用者回報 https://console.hwyuan.uk/ 商店頁「完全無法使用」：搜尋 Docker Hub 後
   結果列表出現但倉庫名全空、解析貼上的映像位址永遠回「? Docker Hub 無完全相同倉庫，
   相近結果：、、、、」、搜尋結果的「部署」連結帶空 `image=`。
2. 補充需求（使用者）：「搜尋 Docker Hub 沒有反應」＋**貼上即解析**——輸入框貼
   `https://hub.docker.com/r/ollama/ollama` 這種 Docker Hub URL 或 `ollama/ollama:latest`，
   前台自動帶出解析結果（image/tag/digest/大小），不用再按「解析」。

## 根因

後端 `GET /v1/catalog/search`（`backend/app/services/dockerhub.py::_normalize`）回傳的
每筆結果為：

```json
{"name": "", "repo": "nginx", "description": "…", "star_count": 21448, …}
```

Docker Hub 搜尋 API 的 `repo_name` 才是倉庫名；`name` 欄位在實際回應中常為**空字串**。
前端 `app/page.tsx` 使用 `h.name ?? h.repo`——`??` 只对 `null`／`undefined` fallback，
**空字串 `""` 不會 fallback**，導致：

1. 搜尋結果列表：名稱欄渲染 `""`（全空）；
2. 解析（resolveImage）：`exact` 比對 `String(h.name ?? h.repo ?? '')` 恆為 `""`，
   永遠不比對成功 → 只顯示「相近結果：、、、、」（空串 join）；
3. 「部署」連結：`/deploy?image=`（空值）→ 部署精靈拿不到映像。

其餘功能正常（實測確認）：`GET /v1/catalog/templates` 200／36 筆、範本卡渲染正常、
`GET /v1/registries`（未登入時空清單）、無 CORS／4xx／5xx 問題。純前端欄位選取 bug。

## 修法

### A. 前端欄位 bug（`app/page.tsx`）

新增兩個 helper 並取代所有 `h.name ?? h.repo` 用法：

- `repoOf(h)`：`String(h.repo || h.name || '').trim()`——以 `||` 取第一個非空值，
  空字串正確 fallback 到 `repo`（實際倉庫名）。
- `starsOf(h)`：星號數改讀後端實際欄位 `star_count`（原讀 `stars` 恆 undefined，
  ★ 从未显示）；相容保留 `stars`。

替換點：

1. `resolveImage()` exact 比對＋两條結果訊息（`repoOf(h)` / `repoOf(exact)`）；
2. 搜尋結果列表名稱欄（`repoOf(h) || '—'`）；
3. 搜尋結果「部署」連結（`?image=${encodeURIComponent(repoOf(h))}`）；
4. ★ 星號顯示（`starsOf(h)`）。

### B. 貼上即解析（使用者補充需求）

**API 調查**：`GET /v1/catalog/search` 只收關鍵字（`q` 直傳 Docker Hub
`search/repositories?query=`），**不支援 URL 格式**；且 digest／大小不在搜尋回應裡。
瀏覽器直連 `hub.docker.com/v2/…` 與 `ghcr.io/…` 會被 CORS 擋（OPTIONS 405、無
Access-Control-Allow-Origin），故：

- **新增 `app/api/image-resolve/route.ts`**（frontend 自有 route handler，伺服端代理）：
  - 解析輸入：`https://hub.docker.com/r/owner/repo[:tag]`、`hub.docker.com/_/repo`、
    `ghcr.io/owner/app:tag`、`owner/repo:tag`、`repo[:tag]`（補 `library/`）、
    `@sha256:…` digest 鎖定、任意 `registry.host/owner/app:tag`。
  - Docker Hub → `hub.docker.com/v2/repositories/{repo}/tags/{tag}`：digest、full_size、
    各架構清單、last_pushed。
  - ghcr.io → 匿名 pull token＋manifest list：digest＋平台清單（非公開回 401 原因）。
  - 其他 registry → parse-only（digest 由部署精靈 image-inspector 解析）。
  - 失敗回 `{error, detail}`（400 格式錯／502 registry 失敗／404 查無），前端顯示原因。
- `lib/api.ts`：新增 `ImageResolveOut` 型別＋`resolveImageRef()`。
- `page.tsx`：輸入框 onChange debounce 600ms 自動解析（貼上即出結果，不需按「解析」）；
  解析結果改為結構化面板（image／tag／digest／大小／推送時間／架構／來源）；
  「解析」按鈕保留（可重解析），解析中顯示「解析中…」。

## 驗証

### 本機（production build＋`next start` :3100，route handler 直打真實 Docker Hub／ghcr）

`/api/image-resolve` 實測：

- `https://hub.docker.com/r/ollama/ollama` → `ollama/ollama:latest`，digest
  `sha256:fd07cd63…`、3363.5 MB、amd64／arm64、推送時間 ✓
- `ollama/ollama:latest` → 同上 ✓
- `ollama/ollama:0.3.12` → tag `0.3.12`、digest `sha256:e458178c…`、1512.2 MB ✓
- `nginx` → `library/nginx:latest`（自動補 library/）、66.9 MB、多架構 ✓
- `ghcr.io/linuxserver/qbittorrent:latest` → digest `sha256:28815c59…`、linux/amd64、
  linux/arm64 ✓
- `ollama/nonexistent-xyz:v1` → 502「Docker Hub 查无 …（仓库或 tag 不存在）」✓
- 瀏覽器（貼上即解析）：貼 `https://hub.docker.com/r/ollama/ollama` 後**不按解析**，
  600ms 後自動顯示「✓ 解析成功：docker.io/ollama/ollama:latest」＋完整面板 ✓；
  失敗案例顯示「解析失敗：Docker Hub 查无 …」✓。

### Production（映像 push＋rollout 後）

- 映像：`hwyuan-portal-frontend:bf1-20261217-r2`（linux/amd64，build-arg 三值與
  執行中映像一致：Cognito domain／client id／scopes，不退化）；
- `kubectl set image deploy/frontend` → rollout 完成，pod 跑新 digest；
- live 實測（瀏覽器）：
  - `GET /v1/catalog/templates` 200／36 筆，範本卡正常；
  - 搜尋 `postgres`：結果顯示倉庫名＋描述＋★；
  - 貼 `https://hub.docker.com/r/ollama/ollama`：自動解析出 image/tag/digest/大小；
  - 「部署」連結帶正確 image 值。

## 上線驗証（2026-12-17，Production）

- 映像 `bf1-20261217-r2` push 完成，manifest digest
  `sha256:4fa9949c3d2a4c75e3112beb4cf66556f5922ff2f176be03ec4c0311ed01b861`；
  `kubectl set image` → rollout successfully，pod `frontend-665fbff6b7-77pdt` 跑新 digest。
- live API：`https://console.hwyuan.uk/api/image-resolve?image=ollama/ollama` → 200，
  digest `sha256:fd07cd63…`、3526932886 bytes、amd64／arm64。
- live 瀏覽器（https://console.hwyuan.uk/）：
  - 範本卡：47 個部署按钮，Nginx／Traefik／Caddy／Ghost／WordPress／MySQL／PostgreSQL／
    Redis 全渲染；
  - 搜尋 `postgres`：結果顯示倉庫名（postgres／cimg/postgres／circleci/postgres／
    kasmweb/postg…）＋描述＋★（15074／9／35）；
  - 「部署」連結：`/deploy?image=postgres`、`/deploy?image=cimg%2Fpostgres` 等——image
    值正確；
  - **貼上即解析**：貼 `https://hub.docker.com/r/ollama/ollama`（未按「解析」）→
    「✓ 解析成功：docker.io/ollama/ollama:latest」＋image／tag／digest／
    大小 3363.5 MB（compressed）／推送時間／架构 amd64、arm64；
  - 錯誤路徑：貼 `ollama/nope-xyz-123:v9` → 「解析失敗：…（HTTP 502）：Docker Hub 查无
    ollama/nope-xyz-123:v9（仓库或 tag 不存在）」——原因如实显示。

## 限制／備註

- 後端 `_normalize` 仍回傳空 `name` 欄位（向後相容不動後端；BE1 並行，避免 touching
  backend）。前端已以 `repoOf`  defensive 處理；若 future work 修後端，`name` 可直接填 repo。
- `GET /v1/docker-run/parse` 不在商店頁呼叫鏈（部署精靈用），本包未動。
- frontend 不在 gitops（同 WORKPKG-X1／AA4 模式，`kubectl set image` 管理）。