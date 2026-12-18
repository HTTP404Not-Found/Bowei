# WORKPKG-QY1：compose 堆疊端到端流程（UI→API→DB→worker→k8s）

唯讀整理（2026-12-18 程式碼現況）。路徑相對於 `hwyuan-portal/`；chart 在 `hwyuan-charts/`。

## 1. 上傳／驗證（UI）
- UI＝`frontend/app/compose/page.tsx`：貼上 compose JSON→`parseCompose()`；「僅驗證」`POST /v1/stacks:validate`（L351）；建立前先 `POST /v1/stacks:convert-advanced`，有 blocked 條目→拒绝建立（handleCreate L396-412）。UI 送出的是轉換後的 `services`＋`volumes`（L413-417），非原始 compose。
- 轉換規則 `backend/app/services/compose_convert.py`：`convert_compose_advanced()` L286；blocked＝`build:`/`volumes_from`/外部 secrets・configs・networks/include/extends（L31-39）→ValueError→400（stacks.py L152-156）。
- ports：host 埠丢弃、只留容器埠（`ports` 最後一段，L316-321；報告「host 埠由平台 ingress 接管」L251-259）。
- env：list/dict 皆正規化為 dict（L303-305）；depends_on→list＋condition map（L306-315）；healthcheck 保留為平台探測（L232-240）。
- volumes（`parse_service_volumes()` L53-192）：named→`persistent`（StatefulSet＋PVC）；host path→`emptyDir`＋adjusted；anonymous→`emptyDir`；tmpfs/npipe→丢棄＋noted；隱式 named volume 補進頂層（L347-365）。
- replicas＝`deploy.replicas` 或 `scale`（預設 1，L331-335）；cpu 250m／mem 256MB 固定（L336-337）。

## 2. 建立（API→DB）
- `backend/app/routers/stacks.py` `POST /v1/stacks` L137：寫 `Stack(status=pending)`（L171-177）＋`StackDeployment(status=pending)`（L179-183）＋audit→commit→`stack_deploy.enqueue_deployment()`（L199）→回 202＋`deployment_id`（L200-203）。
- `_validate_services()` L73-83：服務名不可重複、depends_on 必须指向存在服務。
- 重部署 `POST /{id}:deploy` L231：stack→pending＋新 StackDeployment(pending)→enqueue（L240-257）。
- UI 每 3s 輪詢 `GET /v1/stacks/{id}`（page.tsx L423-431，上限 150s）；任務明細 `GET /{id}/deployments`（stacks.py L264-276）。

## 3. 部署 worker（API 程序內執行緒池，無獨立進程／週期 loop）
- `stack_deploy.py`：`_get_executor()` L63-69（預設 2 執行緒，`STACK_DEPLOY_WORKERS` L56）；`enqueue_deployment()` L435 submit `run_deployment()` L389（獨立 Session；只吃 `pending`，冪等跳過 L398；例外最後防線→failed「worker 內部錯誤」L408-430）。
- `deploy_stack()` L241：`deployment=deploying`＋audit（L269-284）→ per-service（L288-331）：
  1. 映像合規 `image_mirror.ensure_ecr_image_for()`（image_mirror.py L206）：已 ECR digest→no-op；否則 inspect 取 digest→buildkit 鏡像到 ECR repo `docker-hub/<repo>`（L72-81）；未開 `APP_IMAGE_MIRROR_ENABLED`→fail-loud（L252-256）；結果寫回 definition（stack_deploy L303）。
  2. ports：container_ports 缺時用映像 EXPOSE 回填（L304-313）。
  3. `build_spec()` L136：application 名＝`<tenant_username>--<stack>-<service>`（L83-87，DNS 消毒 L78-80）；values：mode=service、ports、cpu/mem、volumes（`chart_volumes()` L101：persistent 帶 size）、namespace=`t-<tenant>`、**subdomain=None（L161）**。
  4. `client.apply(spec)`（L319）：`get_argocd_client()`（app_reconciler.py L223；`ARGOCD_BACKEND`＝memory/kubectl/direct）。
- k8s 端 `argocd_kubectl.py`：`build_manifest()` L492 組 ArgoCD Application（`ARGOCD_REPO_URL`/`CHART_PATH` 缺→KubectlError L494-505）→helm 參數 `_helm_parameters()` L119+：replicas/cpu・mem request-limit 拆分（L160-177）、ports（service 模式預設 80 L183；主埠選 HTTP 非 SSH，全 SSH→KubectlError L205-217）、`volumes[i].*`→chart generic-app；destination ns＝`t-<tenant>`（`--` 前段解析，L486-490）→`kubectl apply`（L555+）。
- chart 渲染（`hwyuan-charts/charts/generic-app`）：persistent→StatefulSet＋volumeClaimTemplates，storageClass 預設 **gp3**（templates/statefulset.yaml L37、pvc.yaml L15）；hostname 空→**IngressRoute 不渲染**（templates/ingressroute.yaml L9）→stack 服務目前無對外 URL（subdomain=None；商店 app 才是 `<subdomain>.apps.hwyuan.uk`、其余 http 埠 `<port>-<subdomain>`，argocd_kubectl L262-277）。

## 4. 健康等待→終態
- `wait_for_applications()` L166：每 5s 輪詢（`STACK_DEPLOY_POLL_INTERVAL_S` L58）、上限 240s（`STACK_DEPLOY_READY_TIMEOUT_S` L57）；任一 Application Degraded→立即 fail（L187-195）；全部 Healthy→成功（L196-197）。
- 成功：`StackDeployment=succeeded`＋`Stack=running`＋audit（L349-368）。失敗：`_fail()` L215→`StackDeployment=failed`＋error（≤500 字）、`Stack=error`＋audit `stack.deploy_failed`。
- 注意：`app/jobs/app_deploy_sync.py`（45s 排程，L57；`APP_DEPLOY_SYNC_ENABLED` 預設關）是商店 App 的 mirror→reconcile→狀態回寫迴圈，**不**消費 StackDeployment；stack 只有上述執行緒池。

## 5. 重試／刪除／crash recovery
- 重試：`POST /{id}:deploy` 開新任務（不重用舊列）；apply 為冪等 upsert，重跑收斂。
- 刪除 `DELETE /{id}` stacks.py L468-509：含持久卷须 `confirm_persistent_volumes=true` 否则 409（L483-488）；best-effort 删叢集 Application（stack_deploy L374-386）；pending/deploying 任務→failed「Stack 已刪除」（L495-504）；軟刪除 `deleted_at`＋status=deleted（L506-507）。
- 啟動 recovery：`main.py` L122-128→`recover_pending_deployments()`（stack_deploy L440-462）：pending/deploying 重新入列（deploying 先重置 pending）。

## 6. 失敗最常見位置
- compose 含 `build:`→400 blocked（compose_convert L202-210，指引用 `POST /v1/builds`）。
- 映像解析失敗／非 ECR 且未開自動鏡像→ImageUnavailableError→failed（image_mirror L233-256）。
- 集群無 gp3 StorageClass→PVC Pending→health Degraded／逾時（chart 預設 gp3）。
- 節點 CPU 額滿（tenant shared pool 2000m/node，argocd_kubectl L166-170 註解）→pod Pending→240s 逾時「部署健康等待逾時」（stack_deploy L198-200）。
- `ARGOCD_REPO_URL`/`ARGOCD_CHART_PATH` 未設→KubectlError（argocd_kubectl L494-505）。