# WORKPKG-BN1：第二個 nextcloud app（…-2）URL 404 page not found；狀態「執行中」與實際不符

日期：2026-12-17（UTC）
環境：Lab RKE2 集群（KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml）、AWS_PROFILE=hwyuan
背景：BD1 之後，用戶把舊 nextcloud app（`10852071…`，06:25 刪除）重建為新 app `fc18a001b62f4b2da0c19116822c022c`（06:27 建立），平台配發子域名 `nextcloud-c8818350d02170d02680-2.apps.hwyuan.uk`（舊子域名記錄處 IN_RECOVERY 未完全釋放，故配 `-2` 後綴）。用戶開 `https://nextcloud-c8818350d02170d02680-2.apps.hwyuan.uk` → **404 page not found**（19 bytes，Traefik router 未命中），主控台狀態卻顯示「執行中」。image 為 `docker.io/library/nextcloud:latest`。

## 一、診斷結果（根因鏈）

1. **「執行中」是 DB 手動寫的，app 從未實際部署**：audit log 显示 06:27:15 `app.terminal.attach` 失敗 `PodNotFoundError`（ ns 內無任何帶 `hwyuan.uk/app-id=fc18a001…` 標籤的 pod）；集群中也没有任何属于 fc18a001 的資源。RUNNING 是 BD1 於 07:20:57 手动写入 DB（BD1 記錄二.7）——BD1 當時驗證的是**舊 URL**（200，孤兒資源在服務），但 fc18a001 配發的 URL 是 **-2**，從未有任何 IngressRoute 路由它。
2. **根因 A｜資源名稱衝突**：`application_name = <tenant.username>--<app.name>`（`app_reconciler.py` L264）。舊 app（同名 `nextcloud`）刪除時只刪了 ArgoCD Application，**集群資源（Deployment／Service／IngressRoute／HPA，Helm 標籤）沒有被 prune，成為孤兒**；同名新 app 重用了同一個 Application 名 `c8818350d02170d02680--nextcloud`，两代 app 的期望狀態疊在同一組資源上。
3. **根因 B｜reconciler 不寫 hostname helm 參數（404 直接原因）**：`KubectlArgoCDClient.build_manifest`（`argocd_kubectl.py` L156–197）只寫 `image`、`replicas` 兩個 helm 參數；subdomain 只進 `hwyuan.uk/app-spec` annotation。而 generic-app chart 的 IngressRoute `Host()` 完全靠 `hostname` 值（`templates/ingressroute.yaml` L8，hostname 空则不渲染 IR）。06:27 重建的 Application 沒有 hostname 參數 → 就算 sync 也渲染不出 -2 host。且 `ARGOCD_AUTO_SYNC` 未設（Application 無 syncPolicy）→ 建立 app 就不會自動部署。
4. **BD1 補的 hostname 是舊值**：BD1 於 06:39／07:03 手動補完整參數修孤兒資源（arm64→amd64 digest＋hostname），hostname 填的是舊 host `nextcloud-c8818350d02170d02680.apps.hwyuan.uk`（對當時還在服務舊 URL 的孤兒資源而言「正常」）→ -2 host 從未出現 → Traefik 404。
5. **狀態顯示脫節**與 BD1 遺留.1 同源：Argo backend 下没有元件把實際部署結果回寫 status（`reconcile_all` 無呼叫者）；BD1 的手動 DB 修正對舊 URL 當時成立、對 -2 app 则是误导。

## 二、修復動作（operational，未改平台程式碼）

1. **Application `hostname` 參數改為 -2 子域名**：`kubectl patch` merge，只改 `hostname` → `nextcloud-c8818350d02170d02680-2.apps.hwyuan.uk`；保留 BD1 的 amd64 ECR digest（`sha256:8f6f90db…`）、repository、TLS（`apps-hwyuan-uk-tls`）、ports、resources 等全部其他參數。
2. **觸發 sync**：kubectl 寫 `spec.operation` 兩次（string／object `initiatedBy`）均未被 controller 執行（第一次被清空、第二次報 no change——疑被 API server schema 丢弃）。改用**暫時加 `syncPolicy.automated`** → controller 08:04:59Z 完成 sync（IngressRoute `configured`→host -2；Deployment／Service unchanged，**零停机**）→ 立即移除暫時 syncPolicy（還原 manual sync）。
3. **HPA 重新釘選 1/1**：sync 把 BD1 的手動釘選回復為 max=6（參數原本就是 max=6，rendered desired 蓋過 live）。把 `autoscaling.max` 參數改 1＋live HPA `maxReplicas` 改 1 → rendered==live，ArgoCD 回到 Synced，且**未来任何 sync 都不会再放开**。（worker CPU 已 83–97%；BD1 observation：nextcloud 安裝初期 CPU 123% 曾使 HPA 扩到 3–4 個 Pending pod 壓縮排程。）
4. 未改 DB（status 本來就是 RUNNING，修完後才與實際一致）；未改 `hwyuan.uk/app-spec` annotation（仍為 fc18a001/-2 → reconciler 的 image/replicas/values diff 無漂移，就不會 re-apply 覆蓋 hostname 參數）。

## 三、驗證（全部通過）

- `https://nextcloud-c8818350d02170d02680-2.apps.hwyuan.uk/` → **HTTP 200**（3793 bytes，Nextcloud HTML，含 `data-requesttoken`／`ng-csp`）。
- 同 host `/status.php` → **HTTP 200** `{"installed":false,…,"version":"35.0.4.3",…}`（连续验证，_nextcloud 真实回应_）。
- IngressRoute `c8818350d02170d02680--nextcloud`：`Host(nextcloud-c8818350d02170d02680-2.apps.hwyuan.uk)`（generation 2）。
- Pod 全程零重啟（age 不變）；ArgoCD Application：sync=**Synced**、health=**Healthy**、無 syncPolicy（manual 已還原）；HPA min=max=1、current=1。
- 舊 URL `nextcloud-c8818350d02170d02680.apps.hwyuan.uk` → **404**（**預期內**：对应 app `10852071…` 已於 06:25 刪除，host 已讓渡給 live app；見四.1）。
- DB：`fc18a001…` status=RUNNING（updated_at 07:20:57，BD1 写入）——現在與集群實際狀態一致。

## 四、遺留與建議（平台 bug，建議另立工作包）

1. **刪除不清集群資源（孤兒資源）**：`sync_app(delete)` 只刪 ArgoCD Application，无 cascade/prune → Deployment/Service/IR/HPA 殘留并继续服务旧 URL。本案孤兒資源因同名被 -2 app「 reused」，舊 URL 由此 404。建議：刪除時 cascade（或刪後 prune 孤兒資源）；若用戶期望旧 URL 继续可用，需知悉对应 app 已删除。
2. **同名衝突**：删除后重建同名 app（或同租戶两个同名 app）会共用同一 Application／資源名，期望狀態互相覆蓋。建議：`application_name` 加入唯一識別（如 app id 前 8 字元或序號），或建立時偵測衝突並提示。
3. **hostname（及全部 chart 參數）缺口**（本 404 直接原因）：`build_manifest` 应把 `values.subdomain` 写为 `hostname` helm 參數，且 mode／ports／TLS／resources／autoscaling 都应来自 run_options，而非靠操作者手动补（BD1 与本案各手动补过一次）。否则每个新 app 都需要人工介入才能部署。
4. **無 auto-sync＋無狀態回寫**：新 app 永远卡 CREATING（**nginx-2 `59cf4193…`、n8n `da416825…` 目前即此狀態**），或依赖手动 DB 修正。建議：启用 auto-sync（含 prune 保护）或部署 app-reconciler operator；status 以 ArgoCD health／資源實際狀態回写。
5. **nginx-2／n8n 未在本包修复（范围控制）**：
   - nginx-2（subdomain `nginx-c8818350d02170d02680-2.apps.hwyuan.uk`，CREATING）：Application `c8818350d02170d02680--nginx` 的 hostname 參數仍是舊值、OutOfSync。修法同本包（hostname→-2＋sync＋HPA 钉选），但需先确认 ECR nginx digest 架构与旧 nginx URL 是否应让渡。
   - n8n（CREATING）：Application `c8818350d02170d02680--n8n` sync/health=Unknown（从未 sync）、无 hostname 參數；n8n image 可能尚未进 ECR mirror。需单独诊断。
6. **操作备忘**：此环境用 kubectl 写 `spec.operation` 触发 sync 不可靠（被静默丢弃）；可行做法是暂时 `syncPolicy.automated`（sync 完成后移除）或 argocd CLI／API。

## 五、改動檔案清單

- 集群物件（未改任何原始碼檔）：
  - Argo Application `c8818350d02170d02680--nextcloud`：helm 參數 `hostname`（旧→-2）、`autoscaling.max`（6→1）； temporarily 加 `syncPolicy.automated` 後已移除。
  - HPA `c8818350d02170d02680--nextcloud`（租戶 ns）：`maxReplicas` 6→1（重新釘選）。
  - IngressRoute（sync 結果）：host → `nextcloud-c8818350d02170d02680-2.apps.hwyuan.uk`。
- `docs/WORKPKG-BN1.md`（本檔，新增）。
- 临时脚本：`~/.hermes/profiles/mian/cache/scratch/bn1_fix.py`、`bn1_fix2.py`、`bn1_hpa.py`（无凭证；24h 自动清理）。
- 未改：`STATUS-MATRIX.md`（依指示不动）、平台源码、portal DB。
