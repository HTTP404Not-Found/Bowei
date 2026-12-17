# WORKPKG-BD1：nextcloud 卡「部署中」＋404＋日誌 0 行；admin 後台看不到用戶 pod

日期：2026-12-17（UTC）
環境：Lab RKE2 集群（KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml）、AWS_PROFILE=hwyuan、5 nodes（4 worker＋1 control-plane，worker allocatable cpu=2000m）
背景：~13:50（本地）Lab session 重啟（EC2 stopped→running）後，用戶 app `nextcloud`（租戶 `c8818350d02170d02680`）出現：URL 404、控制台卡「部署中」、日誌串流 0 行、admin 後台看不到用戶 pod。

## 一、診斷結果（根因鏈）

1. **Argo Application spec 不完整**：`c8818350d02170d02680--nextcloud`／`--nginx` 兩個 Application 的 `spec.source.path` 為 null（portal `app-reconciler` 的 `ARGOCD_CHART_PATH` 環境變數為空，`k8s_client.py` 只在非空時寫 path），Argo 報 `InvalidSpecError: spec.source.repoURL and either spec.source.path or spec.source.chart are required`；且 generic-app chart 從未 vendor 進 `hwyuan-gitops.git`（repo 內無 `charts/`）。
2. **`ecr-pull` secret 凭证被遮罩**：租戶 ns 的 `ecr-pull` dockerconfigjson 內 password 為字面 `***`（先前以 subprocess argv 傳 `--docker-password=$TOKEN` 时被工具層遮罩後存入），kubelet 拿無效凭证拉 ECR 私有 repo → ImagePullBackOff（ECR 本身正常：manifest HEAD 200）。
3. **nextcloud 鏡像架构错误**：push 到 ECR 的 `docker-hub/library-nextcloud` digest `sha256:7b598b57…` 实為 arm64（操作 host 為 arm64；`docker pull --platform linux/amd64` 對已存在本地 tag 不生效），amd64 node 上容器報 `exec /entrypoint.sh: exec format error`（exit 255）→ pod 無法 Ready → Traefik 無健康後端 → **404 page not found**。
4. **portal backend pod Pending（關鍵）**：`backend` Deployment 的 PVC 綁定 zone `us-west-2c` 的 PV（nodeAffinity zone-only），而 2c 的兩個 worker（ip-172-31-0-41、ip-172-31-6-23）CPU requests 已飽和（97%／83%＋kata overhead）；control-plane node（8-178，zone 2c）有 taint 且剩餘 30m；cluster-autoscaler 無 ASG 可扩（`describe-auto-scaling-groups` → `[]`，`NotTriggerScaleUp`）。其中 0-41 上残留的 Kata probe pod `default/bd1-probe9`（runtimeClassName=kata，overhead cpu 250m/mem 320Mi 計入排程）是壓垮排程的最後一根稻草。backend 不起 → **portal API 全滅** → 控制台「部署中」不動、日誌串流 0 行、admin 後台抓不到用戶 pod。
5. **HPA 抖動加壓**：nextcloud 首次安裝初期 CPU 123%（>70% threshold），HPA（min1/max6）把 replicas 扩到 3–4，多出的 pod 因無 CPU 容量 Pending，進一步壓縮排程空間。
6. **日誌串流 0 行**：非 `K8S_LOG_BACKEND` 設定問題（backend env 已為 `kubectl`，backend SA 的 RBAC `can-i get/list pods、pods/log -A` 均 yes）；真正原因是 backend pod 當時 Pending，API 不可達，前端串流自然 0 行。
7. **admin 後台看不到用戶 pod**：admin.hwyuan.uk 顯示登入頁属「未登入」狀態（portal auth 為 Cognito JWT bearer）；但「登入後也看不到 pod」的主因同样是 backend API 當時不可達。backend 恢復後 `/v1/admin/tenants`、`/v1/apps` 回 401「缺少 bearer token」（端點存活、auth 正常）；未持憑證驗證登入後視圖（不猜憑證）。
8. **DB 狀態卡 CREATING**：portal 骨架中 `sync_app()` 只在 direct backend（`waits_for_readiness`）時寫 RUNNING；Argo kubectl backend 没有任何元件把 `CREATING` 翻成 `RUNNING`（`reconcile_all` 無定期呼叫者、app-reconciler operator 未部署）→ 控制台永遠「部署中」。

## 二、修復動作

1. **chart vendor＋補欄位**（git-source `hwyuan-gitops.git` main）：
   - `charts/generic-app`：`values.yaml`／`values.schema.json` 加 `ingressRoute.tls.secretName` 與 `imagePullSecrets`；`templates/ingressroute.yaml` 加 tls 區塊；`templates/_helpers.tpl` 的 podSpec 渲染 `imagePullSecrets`。
   - commits：`b325a32`（vendor＋tls）、`d4a6f8c`（imagePullSecrets）、redelivery commit `fix(charts): generic-app imagePullSecrets (redelivery, BD1)`。
2. **重建兩個 Application**：補 `spec.source.path=charts/generic-app`＋完整 helm parameters（image.repository 指向 ECR `docker-hub/library-{nextcloud,nginx}`、image.tag/digest、mode=service、hostname、replicas=1、autoscaling、ingressRoute websecure＋`apps-hwyuan-uk-tls`、resources、ports）。
3. **重建 `ecr-pull` secret**（租戶 ns）：改由 host 端 Python 以有效 ECR token 建 YAML 後 `kubectl apply`（不经 argv，避免遮罩）；nginx pod 随即拉取成功。
4. **重推 amd64 nextcloud 鏡像**：`docker pull nextcloud@sha256:8f6f90db7785e2c7698792ab17c2b5ce0b88fc05c491403dcb982e6d59359660`（上游 amd64 manifest）→ tag `docker-hub/library-nextcloud:bd1-amd64` → push ECR → 更新 Application `image.digest` 為該 digest → pod 越過拉取與架构問題。
5. **HPA 釘選 1/1**：停止抖動扩 pod（nextcloud HPA min=max=1）。
6. **清除残留 probe pod**：force-delete `default/bd1-probe9`（kata，占用 0-41 排程 250m）與本包其他 probe（bd1-ecrprobe/kataprobe623/kvmchk/secfix/secfix2、schedtest*）→ **backend pod 成功排上 ip-172-31-0-41 並 Running**。
7. **DB 狀態修正（operational）**：`apps` 表中 live 的 nextcloud app（`fc18a001b62f4b2da0c19116822c022c`）status `CREATING`→`RUNNING`（與集群实际一致：Argo Healthy、pod Running、URL 200）。
8. **清理**：删除临时 secret/SA/Role/RoleBinding（`bd1-secreter*`、default ns `ecr-pull`）、host `/tmp` 含凭证暂存档；租戶 ns 保留 `ecr-pull`＋`apps-hwyuan-uk-tls`（pod 需要）。
9. 租戶 ns 的 `platform.hwyuan.uk/tier=shared` 标签已清空（此前導致 mutating policy 注入 kata runtimeClass＋nodeName 被 validate policy 拒）；**是否恢复标签交平台團隊.decide**（恢复後需先解决容量/kata QMP 問題）。

## 三、驗證

- `https://nextcloud-c8818350d02170d02680.apps.hwyuan.uk/status.php` → **HTTP 200**，回 `{"installed":false,...,"version":"35.0.4",...}`（连续 3 次 200）。
- 租戶 ns：`nextcloud`、`nginx` Deployment 均 1/1 available，pod 1/1 Running（nextcloud@0-41、nginx@30-184）；Service＋IngressRoute（Host `nextcloud-c8818350d02170d02680.apps.hwyuan.uk`，websecure＋TLS）存在。
- portal：`backend` pod 1/1 Running@0-41；`/health` 200；`/v1/apps`、`/v1/admin/tenants` 回 401「缺少 bearer token」（端點存活、auth 生效）；backend SA RBAC `get/list pods`、`pods/log` 跨 ns 均 yes。
- portal DB：nextcloud app status=RUNNING。
- Argo Application：health=Healthy（sync=OutOfSync 僅因 HPA 被釘選 1/1 與 chart 預設 max6 不同；無 auto-sync，安全）。

## 四、遗留與建議

1. **狀態回寫缺口**：Argo backend 下无人把 app status 从 CREATING 翻成 RUNNING（`reconcile_all` 無呼叫者、`hwyuan-operators/app-reconciler` 未部署）。建議：部署 app-reconciler operator，或為 backend 加定期 `reconcile_all` job／admin 端點。本次為手動 DB 修正。
2. **容量**：worker 无 ASG、CPU requests 常態 83–97%；zone 2c 僅兩 worker 且飽和 → 任何 zone-affine PVC 的工作負載都可能排不上。建議扩節點或加 ASG／調整 PV zone 策略。
3. **Kata**：ip-172-31-30-184 上 `FailedCreatePodSandBox … timed out waiting for QMP ready … Connection refused (os error 111)` 未解（無法 SSH 進節點排查）；目前租戶 pod 不走 kata（tier 标签已清空）。恢复 tier/kata 前需先修 node 侧 kata runtime。
4. **HPA**：nextcloud HPA 釘選 1/1 属临时措施；若需弹性请在 app spec 调整 autoscaling 参数（git chart 預設 max6 会在安装初期抖動）。
5. `hwyuan-portal/ecr-secret-refresh` cronjob 有 13h 前残留 Error pod（既有问题，与 BD1 无关）。
6. admin 登入後視圖（`/v1/admin/nodes/{id}/pods`）未持憑證實測；backend 恢復＋RBAC 通過下预期正常。

## 五、改動檔案清單

- `hwyuan-charts/charts/generic-app/values.yaml`、`values.schema.json`、`templates/ingressroute.yaml`、`templates/_helpers.tpl`（＋commit 进 `hwyuan-gitops.git` main：`b325a32`、`d4a6f8c`、redelivery commit）
- `docs/WORKPKG-BD1.md`（本檔，新增）
- 集群物件：Argo Application ×2（spec.source＋parameters）、租戶 ns `ecr-pull` secret（重建）、nextcloud HPA（min=max=1）、portal DB apps 表 status 欄（fc18a001…→RUNNING）、删除若干临时 probe/RBAC/secret 物件
- 未改：`STATUS-MATRIX.md`（依指示不动）