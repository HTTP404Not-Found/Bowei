# WORKPKG-BQ1 — gitea 範本 ports 修正＋通用主埠選擇（image config ExposedPorts 動態解析）

日期：2026-12-17
狀態：**程式碼＋測試完成（863 passed／typecheck 0 errors）；部署受阻**（AWS Academy lab session 凭据被撤銷，見 §5）

---

## 1. 問題

- `/deploy` Wizard 對 gitea 顯示 `80/tcp → HTTP`（硬編碼 fallback），非真實埠。
- `templates.yaml` 的 gitea 寫 `ports: 3000 + 222`；但 `gitea/gitea:latest` 真 image config
  `ExposedPorts = {22/tcp, 3000/tcp}`（222 是官方 docker-compose 的 **host 端**映射，非容器埠）。
- 平台主埠取 `ports[0]`，而 `image_mirror` 回填的 ports 為升序 → gitea `ports[0]=22`（SSH）
  → 會把 SSH 當 HTTP 對外（direct 路徑 Service/IngressRoute、helm 路徑 chart IngressRoute 皆受影響）。
- 36 個範本逐一對真 image 校對：25 個一致、8 個 ports 不符、3 個 image 死引用（404/401）。

## 2. 原則（使用者指定，實作核心）

1. **通用做法，無 per-image 特例**：ports 一律由 image config（`ExposedPorts`）動態取得；
   `templates.yaml` 的 ports 只是 **fallback**（建議值）。
2. **主埠選擇規則通用**：HTTP 候選優先（80, 8080, 8000, 3000, 8081, 443, 8443）→
   否則升序第一個非 SSH 埠 → 只剩 SSH 時回傳 `None`，部署端 **fail-loud 報錯**，不默默挑 SSH。
3. inspect 失敗（私有/不存在）→ 明確標示 `ports_source=template_fallback`＋`ports_error`，
   **不**默默用 80 顯示。

## 3. 變更

### 3.1 後端

| 檔案 | 變更 |
|---|---|
| `backend/app/services/template_ports.py` | **新增**。通用 ports 解析模組：`parse_exposed_ports()`（解析 ExposedPorts dict → 排序去重）、`select_primary_port()`（通用主埠規則，見 §2）、`resolve_primary_port()`（使用者覆寫：僅接受「在 ports 內且非 SSH」的整数值，否則忽略回落通用規則）、`resolve_image_ports()`（呼叫既有 `image_registry.inspect_image`＋成功快取 3600s／失敗負快取 900s＋fallback）、`enrich_template()/enrich_templates()`（批次 ThreadPoolExecutor，預設 10 workers）、`reset_cache()`。**无任何 image 特例分支**。 |
| `backend/app/schemas.py` | `RunOptions` 新增 `primary_port: int \| None = None`（向後兼容；None＝後端通用規則計算）。 |
| `backend/app/routers/catalog.py` | `GET /v1/catalog/templates` 與 `/{id}` 接線動態解析：回傳增加 `resolved_ports`／`ports_source`（`image_config`｜`template_fallback`）／`ports_error`／`primary_port`；新增 query `resolve_ports=false` 可只回静态欄位。静态 `ports`（yaml）保留為 fallback。404 語義不变。 |
| `backend/app/services/direct_deploy.py` | `build_manifests()`：主埠改用 `resolve_primary_port(ports, run_options.primary_port)`；只剩 SSH → `DeployError`（fail-loud）；Service 渲染**全部**真 ports，主埠名 `http`、其餘 `port-<n>`（名稱唯一）；IngressRoute 指向名 `http` 的 Service port → 實際路由到 HTTP 主埠而非 SSH；重複埠去重；Deployment 容器照列全部 ports（原本已是）。 |
| `backend/app/services/argocd_kubectl.py` | `_helm_parameters()`：int ports 主埠 `name=http, expose=http`，其餘 `name=port-<n>, expose=tcp`（chart `values.schema.json` enum 已允許，**無需改 chart**）；service/interactive 模式只剩 SSH → `KubectlError`（job/cronjob 無对外 HTTP 需求→不報錯）；**BO1 語義保留**：dict port 原样透传 name/expose、空 ports fallback `[80]`。 |
| `backend/data/templates.yaml` | 降為 fallback 並修正：**gitea 222→22**（SSH desc 保留）；8 個 ports 不符範本同步真 image（nginx/apache/traefik 去多餘 443/8080、caddy 補 2019、mysql 補 33060、cassandra/rabbitmq 補內部埠、gitea）；3 個死引用換成实測可解析映像並同步 ports：`elasticsearch:8`→`elasticsearch:8.19.26`、`bitnami/kafka:4`→`bitnamilegacy/kafka:4.0.0-debian-12-r10`、`minio/minio:latest`→`bitnamilegacy/minio:latest`。共 11 個範本更新；`get_catalog()` 驗證全 36 範本 ports 合法。 |

### 3.2 前端

| 檔案 | 變更 |
|---|---|
| `frontend/lib/port-policy.ts` | **新增**。後端通用規則的前端鏡像（同一候選序＋SSH 排除＋`selectPrimaryPort()`），供 Wizard 預選主埠；有 parity 測試防 drift。 |
| `frontend/app/deploy/DeployWizard.tsx` | 步驟 1 顯示 inspect 解析出的**全部 ports**，預設選中通用規則主埠；移除硬編碼 `'80/tcp → HTTP'` → 解析失败明確標示「未解析」（`ports_source=template_fallback` 時顯示原因）；步驟 4 摘要顯示主埠；`run_options.primary_port` 帶入建立 payload（多 port 時使用者可選）。 |
| `frontend/lib/api.ts` | `CatalogTemplate` 型別補 `resolved_ports/ports_source/ports_error/primary_port`；`AppCreatePayload.run_options` 補 `primary_port`。 |
| `frontend/app/page.tsx` | 範本詳情顯示埠解析狀態（image_config／template_fallback＋error 提示）。 |

### 3.3 測試

- `backend/tests/test_workpkg_bq1.py`（**新增，29 tests**）：通用主埠規則（HTTP 候選優先／非 SSH 回落／SSH-only→None／覆寫語義）、ExposedPorts 解析、快取＋負快取＋fallback 明確標示、enrich 不污染原物件、direct manifests（gitea [22,3000]→Service `http=3000`＋`port-22`、IngressRoute 走 http、SSH-only→DeployError、去重、無 subdomain）、helm parameters（主埠 http／其餘 tcp、SSH-only service→KubectlError、job 模式放行、BO1 回規）、RunOptions schema、catalog router 端點接線（真实 enrich 路徑＋resolve_ports toggle＋404）、templates.yaml fallback 忠實度（gitea 22/3000、死引用替換、全範本 ports 合法）、前端↔後端規則 parity。全部離線（monkeypatch fake inspect／TestClient）。
- `backend/tests/test_catalog_router.py`：新增 autouse 離線 guard（避免動態解析打真 registry）。
- `backend/tests/test_apps.py`、`test_docker_run.py`：run_options 斷言補 `primary_port: None`（新欄位，向後兼容）。

## 4. 驗證結果

- `pytest -q`（全 suite）：**863 passed, 0 failed**（基準 790 → +29 BQ1 ＋ BO1/BP1 平行工作包新增）。
- `npm run typecheck`（`tsc --noEmit`）：**0 errors**。
- `test_workpkg_bq1.py`：29/29 passed（含 gitea 情境：主埠＝3000 非 SSH 22）。
- templates.yaml：`get_catalog()` 載入 36 範本全數合法；gitea `ports=[{22,tcp,SSH},{3000,tcp}]`。

## 5. 部署（受阻）與恢复步驟

**2026-12-17 17:55 實測**：AWS Academy lab session 已終止——所有 AWS API 呼叫被
`voc-cancel-cred` identity policy **explicit deny**（`ssm:StartSession`、`ecr:DescribeRepositories` 均拒绝）；
`awslab-sync` 只重寫本地过期 creds，無法恢复權限。K8s API 兩條路徑皆不可達：
SSM tunnel（`lab/ssm-k8s-tunnel.sh`）被 deny；公網 6443 已自 SG 移除（RC2）。
→ **image 無法 push、deploy 無法 set image**。恢复需经 AWS Academy 入口重開 Lab session（人工）。

凭据恢复後執行：

```bash
export AWS_PROFILE=hwyuan
cd /home/ubuntu/hwyuan/hwyuan-portal
ECR=175827184138.dkr.ecr.us-west-2.amazonaws.com
TAG=bq1-20261217-r1

# tunnel
/home/ubuntu/hwyuan/lab/ssm-k8s-tunnel.sh start

aws ecr get-login-password | docker login --username AWS --password-stdin $ECR
docker buildx build --platform linux/amd64 -t $ECR/hwyuan-portal-backend:$TAG ./backend --push
docker buildx build --platform linux/amd64 -t $ECR/hwyuan-portal-frontend:$TAG ./frontend --push

export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl -n hwyuan-portal set image deploy/backend backend=$ECR/hwyuan-portal-backend:$TAG
kubectl -n hwyuan-portal set image deploy/frontend frontend=$ECR/hwyuan-portal-frontend:$TAG
kubectl -n hwyuan-portal rollout status deploy/backend deploy/frontend
```

注意：`Dockerfile` 含 `COPY data ./data` → **templates.yaml 修正需重建 backend image** 才会生效。

## 6. 部署後驗收清单

1. `curl -H "Authorization: Bearer $(cat ~/hwyuan/lab/admin-token.txt)" <backend>/v1/catalog/templates/gitea`
   → `ports_source=image_config`、`resolved_ports=[22,3000]`、`primary_port=3000`、`ports_error=null`。
   （若 pod 無外網 egress → 應見 `template_fallback`＋`ports_error` 明確標示，**不得**是默默 80。）
2. `https://console.hwyuan.uk/deploy` 選 gitea → 步驟 1 顯示 `22/tcp、3000/tcp`，預設主埠 **3000**。
3. 部署一個 gitea app → `kubectl -n <tenant> get svc` 見 `http:3000`＋`port-22:22`；
   IngressRoute 路由到 3000（Web UI 可達），SSH 埠不對外。
4. 只剩 SSH 的映像部署 → API 回 4xx/5xx 明確錯誤（DeployError/KubectlError 語義），不产生 SSH 對外的 manifest。
