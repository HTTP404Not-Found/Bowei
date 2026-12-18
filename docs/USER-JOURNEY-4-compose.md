# 用戶視角走查 4 — Compose 部署全流程實測（包 PC1）

- **日期**：2026-12-18（Asia/Taipei）；實測窗口 04:30–04:46 CST ＝ 2026-12-17 20:30–20:46 UTC
- **入口**：https://console.hwyuan.uk/compose（正式站）
- **身分**：真實租戶。Cognito token 池 SRP 即時取得（作法同 `backend/tests/e2e_full.py::get_tenant_token`；`test@example.com` → tenant `56b7e7f0885d40f0ba95e94e6f2afbc1`、顯示名 `28e123b0`、namespace `t-test`）。JWT 只存記憶體（浏览器 sessionStorage），**未寫入任何檔案**。
- **叢集**：`KUBECONFIG=lab/kubeconfig.yaml`（SSM tunnel）。测试中途 tunnel 断线一次（`127.0.0.1:16443 refused`），以 `lab/ssm-k8s-tunnel.sh restart` 恢复，不影响测试结果。
- **測試資源**：堆疊 `pc1-webcache`（nginx:alpine ＋ redis:alpine，含 volumes／ports／depends_on）。**測完已刪除**，集群端無殘留（見 §6）。
- 未測範圍：堆疊列表「編輯」（diff／update）按鈕、`.env` 環境變數區、堆疊「匯出」。

## 結論摘要

1. **平台側編排全部正確**：格式驗證 → 映像查詢 → 轉換報告 → 建立（202 非同步）→ 映像鏡像進 ECR（含合規 digest）→ ArgoCD apply → ClusterIP Service → 健康等待逾時 **fail-loud** 標記 error → audit 鏈完整 → 刪除時 ArgoCD app／svc／pods 全部清干净。
2. **Happy path（RUNNING → 服務互連）在此環境無法驗證**：共享池 KATA 節點**沒有 ASG**，cluster-autoscaler 無 expansion 選項、無法擴容；唯一 2 台帶 `kvm=true` 標籤的節點 CPU 已 85–87% → 新 pod 永久 Pending → 堆疊 4 分 10 秒後 error。與 PU2 同根因（共享池容量滿），**本次定位到結構性根因：`aws autoscaling describe-auto-scaling-groups` 回空（無 ASG），autoscaler 無東西可擴**。
3. **P1**：compose 的 volumes（含 named volume）與 command／env **不會渲染進集群**（無 PVC），且轉換報告與 UI **完全沒有警告**——用戶視角是「我写了 volumes，部署後不存在，沒有任何提示」。
4. **P2×4＋Observation**：前端最終訊息被覆蓋（永遠顯示「已建立（pending）」）、UI 輪詢上限 150s＜後端 240s、列表時間戳顯示裸 UTC、頁面文案承諾對外網址但堆疊部署無 Ingress。

## 測試用 compose

```yaml
services:
  web:
    image: nginx:alpine
    ports:
      - "8080:80"
    volumes:
      - web-content:/usr/share/nginx/html
    depends_on:
      - cache
  cache:
    image: redis:alpine
    ports:
      - "6379:6379"
    volumes:
      - redis-data:/data
volumes:
  web-content:
  redis-data:
```

堆疊名稱：`pc1-webcache`（刻意不含 blocked 欄位：build／volumes_from／external_*／include／extends）。

## 步驟表（預期 → 實際 → 證據 → 評級）

| # | 步驟 | 預期 | 實際 | 證據 | 評級 |
|---|------|------|------|------|------|
| 1 | 注入 JWT 開 `/compose` | 登入態、編輯器可用 | ✅ 正常。Nav 顯示 `28e123b0`＋登出；頁面含堆疊名稱／compose 編輯區／.env 區／三顆按鈕／映像區／「我的堆疊」表 | 登入後截圖；`GET /v1/stacks` 200 | PASS |
| 2 | 貼上兩服務 compose＋命名 | 編輯器收納、無缺變數警告 | ✅ 295 字元收納；預填範例的 `${DB_PASSWORD}` 缺變數警告消失 | 截圖 | PASS |
| 3 | 「只驗證格式」 | 格式驗證報告 | ✅「格式正確，可以轉換。」 | Notice；`POST /v1/stacks:validate` 200 | PASS |
| 4 | 映像查詢表 | 每映像自動查 digest／size／arch／port | ✅ 2/2 confirmed：web＝nginx:alpine `sha256:25a0ee122bb0…` 27.5 MiB、多架構（amd64/arm64/…）、80 (HTTP)；cache＝redis:alpine `sha256:7c001f908c1f…` 43.3 MiB、6379（不對外） | 截圖（映像表） | PASS |
| 5 | 「檢查並轉換」 | 轉換預覽＋按鈕啟用 | ✅ 預覽表：web 1 副本 0.25 vCPU 256 MiB 對外 80 (HTTP)；cache 1 副本 0.25 vCPU 256 MiB 6379 不對外；「建立堆疊」啟用 | 截圖（預覽表） | PASS |
| 6 | 「建立堆疊」 | 202、背景部署、UI 顯示進度 | ✅ 04:34:29 CST 按下 →「✓ 堆疊已建立，背景部署中（id：`cb7c9d60e1a44ab78eb5e943520fa4b6`，任務：`21531c2532bd46b0b6b0060fd901a09f`）」。audit：`stack.create`→`deploy_started`→`image_mirrored` nginx（+2.7s）→`image_mirrored` redis（+7.8s）。鏡像成功：`…dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:e898ec4b…`、`library-redis@sha256:42243387…` | API 202 回應；DB audit 鏈 | PASS（平台側） |
| 7 | 等 RUNNING | pod Running、堆疊 running | ❌ **未達 RUNNING**。04:38:39 UTC（建立後 **4 分 10 秒**）`status=error`、deployment `failed`、error＝「部署健康等待過時（240s）：health 未達 Healthy」。根因見下節 | `GET /v1/stacks/{id}`、`GET …/deployments`；kubectl describe pod | **P1-1（環境）** |
| 8 | kubectl 驗證 | 服務跑起、互連、volumes、對外網址 | pods：2 Deployment（0/1）＋2 pod **Pending**（node=none）；svc：ClusterIP 已建（web 10.43.129.206:80、cache 10.43.39.4:6379）、endpoints `<none>`；**volumes 未渲染**（definition 有 web-content/redis-data persistent=true 1024MB，集群無 PVC）；無 ConfigMap、無 NetworkPolicy；**無 Ingress／NodePort**；互連**無法測**（無 ready endpoint） | kubectl get/describe；§附錄 | P1-2／P2-4 |
| 9 | 「我的堆疊」列表 | 狀態同步 | ✅ `pc1-webcache｜2｜失敗｜2026-12-17 20:38`（狀態正確；時間戳為裸 UTC，見 P2-3） | 截圖 | PASS（附 P2） |
| 10 | 刪除堆疊 | 刪除＋集群清理 | ✅「已刪除堆疊「pc1-webcache」。」列表移除；20 秒後 ArgoCD app×2、svc、pods、deploy 全部消失；audit `stack.delete {apps_deleted:[web,cache], app_delete_error:"", deployments_cancelled:0}` | UI Notice；kubectl；DB audit | PASS |

## 根因鏈（為什麼到不了 RUNNING）

1. **nodeSelector 由 Kyverno 注入**：Deployment／ReplicaSet 模板**沒有** nodeSelector（實測 jsonpath 為空），但 pod 有 4 個 selector：`kata-deploy.katacontainers.io/default=true`、`katacontainers.io/kata-runtime=true`、`node-restriction.kubernetes.io/kvm=true`、`node-restriction.kubernetes.io/pool=shared`。來源＝Kyverno **MutatingPolicy `shared-pool-mutate-cel`**（CEL，8h 前建立，READY），在 pod admission 時注入——租戶工作负载被強制導向 KATA 節點。
2. **節點現況**：5 台 worker 全部 `pool=shared`＋`kata=true`，但只有 2 台有 `kvm=true`（ip-172-31-10-44、ip-172-31-6-23），且 CPU requests 已 85%（1700m/2000m）與 86%（1725m/2000m）→ 排 250m 的 pod 報 `Insufficient cpu`；另 3 台缺 kvm 標籤 → selector 不符；control-plane 有 taint。
3. **autoscaler 無法擴容**：事件 `NotTriggerScaleUp: pod didn't trigger scale-up`＋「couldn't find a matching Node with passing predicates」＋「**No expansion options**」。實測 `aws autoscaling describe-auto-scaling-groups`（us-west-2，profile hwyuan）回 **`AutoScalingGroups: []`——帳號內沒有任何 ASG**，autoscaler 無節點群可擴。節點疑似手動／腳本.launch（近期有 2 台新節點：3h59m、36h）。
4. **結果**：pod 永久 Pending → ArgoCD health 永不 Healthy → 後端 `STACK_DEPLOY_READY_TIMEOUT_S=240`（stack_deploy.py L50）逾時 → `_fail` fail-loud：`Stack.status=error`、`Deployment.status=failed`、error 訊息清楚。
5. 與 PU2 記錄（「共享池容量滿、autoscaler No expansion options」）同根因；PU2 未深挖到「無 ASG」這一層。

**觀察**：錯誤路徑本身是健康的——平台沒有默默掛著，而是在 240s 內給出明確錯誤並落 audit。若容量恢復，happy path 預期耗時 ≈ 映像鏡像（實測 8s，兩映像應已在 ECR）＋ apply ＋ rollout。

## 問題清單

| 級 | 問題 | 證據／位置 | 影響與建議 |
|----|------|-----------|-----------|
| **P1-1** | 共享池 KATA 節點無 ASG → autoscaler「No expansion options」、kvm 節點 CPU 飽和 → **所有租戶新工作负载（含 compose 堆疊）必然 Pending**；compose 全流程 happy path 在此環境無法驗證 | autoscaler 日誌；`describe-auto-scaling-groups` 回空；describe pod `FailedScheduling 0/6 nodes` | 基礎設施缺口：要嘛建 ASG／節點群讓 autoscaler 可擴，要嘛扩容 kvm 節點。與 PU2 同源，建議列 infra 追蹤 |
| **P1-2** | compose 的 named volumes（本例 web-content/redis-data，persistent=true 1024MB）**不渲染進集群**（無 PVC）；command／env 保留在 definition 也不渲染。轉換報告與 UI **零警告** | `stack_deploy.py` docstring 自述「persistent: true 的 volume 也尚未接 PVC（stack 部署一律 persistent=False）」；kubectl 無 PVC；convert-advanced entries 無 volume 提示 | 用戶視角＝靜默落空（写了 volumes、部署後不存在、無提示）。雖是 code 已声明的已知限制，但**缺乏用戶側警告**，建議至少在轉換報告標注「volumes 不會部署」 |
| P2-1 | `handleCreate` 輪詢結束後**無條件覆蓋**最終訊息為「✓ 堆疊已建立（id：…，狀態：${created.status}）」，而 `created.status` 是 202 回應的 `pending` → 用戶永远看到「已建立（pending）」，看不到輪詢結果（仍在進行／部署失敗） | `frontend/app/compose/page.tsx` **L436**（code 级证据；本次实測中頁面在輪詢完成前被重載，最終訊息未直接截到） | 改為只在輪詢結果存在時顯示、或顯示輪詢終態 |
| P2-2 | UI 輪詢上限 **150s**（page.tsx L422 `Date.now() + 150_000`）＜後端健康等待 **240s**（stack_deploy.py L50）→ UI 一定先放棄，永远赶不上後端判定失敗的時刻 | 兩程式碼常數 | 對齊（UI ≥ 後端 timeout）或 UI 改為顯示「部署中」＋手動重新整理 |
| P2-3 | 「我的堆疊」時間戳顯示**裸 UTC**（`2026-12-17 20:38`，當地實為 12-18 04:38），無時區換算／標注 | 列表 vs API `updated_at=20:38:39Z` | 转本地時區或標注 UTC |
| P2-4 | 頁面文案「每個對外服務的網址會是 `服務-my-stack-帳號.apps.hwyuan.uk`」與實際不符：堆疊部署 `build_spec` 的 `subdomain=None`（寫死）、**無 Ingress／NodePort**，對外網址不存在 | compose/page.tsx 文案；`stack_deploy.py` `subdomain: None`；kubectl 無 ingress | 文案移除或實作堆疊 ingress（目前堆疊無法對外） |
| P2-5 | Kyverno 背景掃描（kyverno-scan）對租戶 app pod 持續報 `PolicyViolation: policy shared-pool-mutate-cel/ fail … no such key: app.kubernetes.io/name`／「mutation is not applied」——租戶 pod 缺 `app.kubernetes.io/name` 標籤導致 CEL 評估錯誤。admission 時的 mutation 实际有套用（pod 确有 nodeSelector），屬**掃描噪音**不阻部署 | pod events；`kubectl get mutatingpolicies` | 修 CEL policy 的標籤假設，或補標籤來源，減少事件噪音 |

## 刪除與清理（實測）

- UI「刪除」→ `window.confirm`（含持久化 volume 時文案提示資料一併刪除）→「已刪除堆疊「pc1-webcache」。」→ 列表移除。
- 前端正確帶 `confirm_persistent_volumes=true`（`page.tsx` L476 `deleteStack(stack.id, hasPersistent)`）——否則後端會回 409。
- 集群端 20 秒後驗證：ArgoCD `test--pc1-webcache-web/-cache` 已刪、svc／pods／deploy 全無殘留。
- audit：`stack.delete`（detail 含 apps_deleted×2、app_delete_error 空、deployments_cancelled=0）。
- **生命週期閉環干净**：建立→部署→失敗→刪除，無孤兒資源。

## 附錄：關鍵證據

**API（建立後）**
```
POST /v1/stacks → 202 {"id":"cb7c9d60…","deployment_id":"21531c25…","status":"pending",…}
GET  /v1/stacks/cb7c9d60… → status=error；definition.services 映像已換成 ECR digest
GET  /v1/stacks/cb7c9d60…/deployments → status=failed, error="部署健康等待過時（240s）：health 未達 Healthy", services[web,cache] 均 applied
```

**Audit 鏈（DB 直讀，UTC）**
```
20:34:29.799 stack.create        actor 28e123b0-… services:2 source:services
20:34:29.808 stack.deploy_started
20:34:32.502 stack.image_mirrored nginx:alpine → …/library-nginx@sha256:e898ec4b…
20:34:37.577 stack.image_mirrored redis:alpine → …/library-redis@sha256:42243387…
20:38:39.098 stack.deploy_failed error=部署健康等待過時（240s）：health 未達 Healthy
20:45:16.890 stack.delete        apps_deleted=[test--pc1-webcache-web, test--pc1-webcache-cache]
```

**kubectl（失敗時）**
```
pod test--pc1-webcache-web-6df5988f9d-q5s4g  0/1 Pending 0 3m48s
FailedScheduling: 0/6 nodes are available: 1 untolerated taint, 2 Insufficient cpu,
                  3 didn't match node affinity/selector
endpoints test--pc1-webcache-web/-cache: <none>
deploy test--pc1-webcache-web: nodeSelector=(空)  ← pod 的 selector 由 admission 注入
nodes: ip-172-31-10-44 cpu 1700m/2000m (85%)、ip-172-31-6-23 1725m/2000m (86%)，其餘 3 台無 kvm 標籤
cluster-autoscaler: "No expansion options" / "couldn't find a matching Node with passing predicates"
aws autoscaling describe-auto-scaling-groups → AutoScalingGroups: []
```

**通過項目**：格式驗證、映像查詢（2/2 confirmed）、轉換報告、建立 202、映像鏡像（ECR＋digest）、ArgoCD apply、ClusterIP svc、fail-loud 錯誤、audit 完整性、列表狀態同步、刪除清理。
**未通過／未測**：RUNNING、服務互連（環境阻擋）；volumes／對外網址（功能缺口）；「編輯」diff／update、.env 區、匯出（本包未測）。
