# WORKPKG-FT — BL-013／BL-014：Traefik ETP／NLB TG `preserve_client_ip` 持久化＋podAntiAffinity 硬化

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）
> 執行者：Hermes subagent（工作包 FT）
> 上游：`docs/WORKPKG-DN.md`（§2.4 客戶端 IP 實測、§3.3 持久化建議）、`docs/WORKPKG-BN.md`、`docs/BACKLOG.md` BL-013／BL-014
> 範圍：`hwyuan-gitops/platform/traefik/`、`hwyuan-gitops/platform/test-app/`、`docs/WORKPKG-FT.md`
> 限制遵守：未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗 3 次即停手（本次無連續失敗）。

## 結論

1. **BL-013 已持久化進 gitops（repo 層）**：
   - `platform/traefik/values.yaml`：`service.spec.externalTrafficPolicy: Local`（WORKPKG-DN 已納入，FT 重新確認仍存在且經 chart 渲染到 Service）。
   - `platform/traefik/values.yaml` 新增 LBC Service annotation
     `service.beta.kubernetes.io/aws-load-balancer-target-group-attributes: "preserve_client_ip.enabled=true"`，
     把 DN 在 cloud 端手動套用的 NLB TG 屬性寫成 gitops 期望狀態（與 ETP=Local 成對；DN 實測單獨 ETP 不足）。
   - `platform/traefik/manifests.yaml` 以 `helm template traefik/traefik --version 43.3.0 -f values.yaml` 重新渲染，
     與修改前相比**僅新增上述 annotation 與 podAntiAffinity 兩段**，values／manifests 保持一致（承接 BL-017 修復）。
   - 現況無 LBC（BN 未解項 1），該 annotation 只是宣告、尚未由控制器下發；TG 屬性目前仍由 AWS CLI 維持，
     重跑指令見 §證據 6。DN 在 live 的 TG 443／80 `preserve_client_ip.enabled` 實測皆為 `true`（唯讀複驗，見 §證據 5）。
2. **BL-014 已完成 podAntiAffinity 硬化**：
   - `platform/traefik/values.yaml` 的 `affinity` 新增 `podAntiAffinity.requiredDuringSchedulingIgnoredDuringExecution`，
     labelSelector 為 `app.kubernetes.io/name=traefik`＋`app.kubernetes.io/instance=traefik-traefik`，
     `topologyKey: kubernetes.io/hostname` → 兩個 Traefik pod 必須落在不同節點。
     理由：ETP=Local 下每個節點只服務本地 endpoint；兩 pod 同節點會讓 NLB TG 健康目標由 2/3 掉到 1/3。
   - `platform/test-app/deployment.yaml`（whoami，2 副本）同步加上 `podAntiAffinity`（label `app=whoami`、hostname），
     避免共享 pool 的兩副本集中在同一節點（live 量測原本兩 pod 都在 `ip-172-31-0-41`）。
     test-app Service 為 ClusterIP，不涉 ETP；`test-app/` 範圍本次僅做此硬化。
3. **驗收結果**：`kubectl kustomize platform/traefik/`（12 物件）與 `platform/test-app/`（5 物件）皆成功；
   渲染後 Service 有 `externalTrafficPolicy: Local` 與 TG annotation，Deployment 有 `podAntiAffinity`（含 topologyKey hostname）；
   兩個 kustomization 的 `kubectl apply --dry-run=server` 皆通過（traefik service／deployment、whoami deployment 為 configured，其餘 unchanged）。
4. **live 叢集本次未變更**（僅唯讀盤點與 server dry-run）：live `traefik` Deployment 的 affinity 目前仍為空、
   whoami 兩 pod 同節點、TG 443 為 2 healthy／1 unhealthy（`172.31.38.199` `Target.FailedHealthChecks`，ETP=Local 的預期結果）。
   套用 gitops 後預期可消除單節點風險；套用指令與後續檢查見 §證據 6、§未解決事項 1。

## 證據

1. **變更檔案**

   | 檔案 | 變更 |
   |---|---|
   | `hwyuan-gitops/platform/traefik/values.yaml` | `affinity` 新增 `podAntiAffinity`（required、hostname）；`service.annotations` 新增 `aws-load-balancer-target-group-attributes: preserve_client_ip.enabled=true`；補註解說明 LBC 未納管現況與取捨 |
   | `hwyuan-gitops/platform/traefik/manifests.yaml` | 由 `values.yaml` 以 chart `traefik/traefik` 43.3.0 `helm template` 重渲染（+8 行，僅 Service annotation 與 Deployment podAntiAffinity） |
   | `hwyuan-gitops/platform/test-app/deployment.yaml` | `affinity` 新增 `podAntiAffinity`（required、label `app: whoami`、hostname） |
   | `docs/WORKPKG-FT.md` | **新增**：本報告 |

   `values.yaml` 與 `manifests.yaml` 的 `service.spec.externalTrafficPolicy: Local` 在 FT 開始前即存在（WORKPKG-FO 15:55–15:56 落地），本次未改其值，只確認渲染結果。

2. **重渲染前後 diff（只列 FT 新增）**

   ```diff
   --- manifests.yaml（前）
   +++ manifests.yaml（後）
   @@ Service metadata.annotations
   +    service.beta.kubernetes.io/aws-load-balancer-target-group-attributes: preserve_client_ip.enabled=true
   @@ Deployment spec.template.spec.affinity
            - key: node-role.kubernetes.io/control-plane
              operator: DoesNotExist
   +        podAntiAffinity:
   +          requiredDuringSchedulingIgnoredDuringExecution:
   +          - labelSelector:
   +              matchLabels:
   +                app.kubernetes.io/instance: traefik-traefik
   +                app.kubernetes.io/name: traefik
   +            topologyKey: kubernetes.io/hostname
   ```

   `helm template` 指令與結果：

   ```console
   $ cd hwyuan-gitops/platform/traefik
   $ helm template traefik traefik/traefik --version 43.3.0 --namespace traefik \
       -f values.yaml --skip-tests > /tmp/ft-render-new.yaml   # rc=0
   $ diff -u manifests.yaml /tmp/ft-render-new.yaml            # 僅上述 2 個 hunk；其後寫回 manifests.yaml
   ```

3. **kustomize build 與設定檢查**

   ```console
   $ kubectl kustomize platform/traefik/   > /tmp/ft-kust-traefik.yaml   # OK，12 物件
   $ kubectl kustomize platform/test-app/  > /tmp/ft-kust-testapp.yaml   # OK，5 物件
   $ grep -n 'externalTrafficPolicy\|target-group-attributes\|podAntiAffinity\|topologyKey' ...
   traefik:  service.beta.kubernetes.io/aws-load-balancer-target-group-attributes: preserve_client_ip.enabled=true
   traefik:  externalTrafficPolicy: Local
   traefik:  podAntiAffinity: … topologyKey: kubernetes.io/hostname
   test-app: podAntiAffinity: … topologyKey: kubernetes.io/hostname
   ```

   Python `yaml.safe_load_all` 解析後確認：
   - `platform/traefik/manifests.yaml`（8 docs）Service：`ETP=Local`；annotations 含 `preserve_client_ip.enabled=true`；
     Deployment affinity：`nodeAffinity`（排除 control-plane）＋`podAntiAffinity.requiredDuringSchedulingIgnoredDuringExecution`（instance/name selector、hostname）。
   - `platform/test-app/deployment.yaml`：affinity 保留原 `nodeAffinity`（consume `node-restriction.kubernetes.io/pool In [shared]`），
     新增 `podAntiAffinity`（`app: whoami`、hostname）。
   - `platform/traefik/values.yaml`：合法 YAML（1 doc）。

4. **Server-side dry-run（不落地）**

   ```console
   $ export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
   $ kubectl apply -k hwyuan-gitops/platform/traefik/ --dry-run=server
   namespace/traefik configured (server dry run)
   serviceaccount/traefik unchanged (server dry run)
   role… / clusterrole… / rolebinding… / clusterrolebinding… unchanged (server dry run)
   service/traefik configured (server dry run)
   service/web-redirect-blackhole unchanged (server dry run)
   deployment.apps/traefik configured (server dry run)
   ingressclass.networking.k8s.io/traefik configured (server dry run)
   ingressroute…/middleware… unchanged (server dry run)

   $ kubectl apply -k hwyuan-gitops/platform/test-app/ --dry-run=server
   namespace/test-app unchanged (server dry run)
   service/whoami unchanged (server dry run)
   deployment.apps/whoami configured (server dry run)
   ingressroute.traefik.io/whoami unchanged (server dry run)
   ingressroutetcp.traefik.io/grpc-example configured (server dry run)   # 屬 BL-017 既有 repo 內容，非 FT 新增
   ```

   註：`ingressclass/traefik` 顯示 configured 為 live 標籤／預設類別差異，非 FT 本次欄位；traefik deployment 的 configured 含 affinity。

5. **live 唯讀量測（FT 基準）**

   ```console
   $ kubectl -n traefik get svc traefik -o jsonpath='{.spec.externalTrafficPolicy}'   # Local
   $ kubectl -n traefik get deploy traefik -o jsonpath='{.spec.template.spec.affinity}'  # 空（尚未套用 repo 變更）
   $ kubectl -n traefik get pods -o wide
   traefik-659f6dd6b5-626nz   Running   ip-172-31-30-184
   traefik-659f6dd6b5-k96nj   Running   ip-172-31-0-41
   $ kubectl -n test-app get deploy whoami -o jsonpath='{.spec.template.spec.affinity}'  # 僅 nodeAffinity（shared pool）
   $ kubectl -n test-app get pods -o wide
   whoami-58576d7457-bmkbg    Running   ip-172-31-0-41
   whoami-58576d7457-sbgng    Running   ip-172-31-0-41      # 兩副本同節點
   ```

   AWS（`AWS_PROFILE=hwyuan`, `us-west-2`）：

   ```console
   $ aws elbv2 describe-target-group-attributes --target-group-arn .../hwyuan-traefik-443/... \
       --query 'Attributes[?Key==`preserve_client_ip.enabled`]'
   [{"Key": "preserve_client_ip.enabled", "Value": "true"}]
   $ aws elbv2 describe-target-group-attributes ... hwyuan-traefik-80 ...
   [{"Key": "preserve_client_ip.enabled", "Value": "true"}]
   $ aws elbv2 describe-target-health --target-group-arn .../hwyuan-traefik-443/...
   172.31.38.199:30091  unhealthy  Target.FailedHealthChecks
   172.31.0.41:30091    healthy
   172.31.30.184:30091  healthy
   ```

   節點（2026-12-16 16:00 前後）：worker 4 台 `ip-172-31-0-41`、`ip-172-31-30-184`、`ip-172-31-38-199`、`ip-172-31-6-23`（新加入，約 8 分鐘）；
   其中 shared pool 標籤在 `ip-172-31-0-41` 與 `ip-172-31-6-23`，控制節點 `ip-172-31-8-178` 有 `node-role.kubernetes.io/control-plane=true`。
   → Traefik（排除 control-plane）可用節點 4 台、whoami（shared）2 台，required podAntiAffinity 對 2 副本皆可滿足。

6. **後續套用／重建指令（供 parent 或維運執行；本次未執行）**

   ```bash
   export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
   kubectl apply -k /home/ubuntu/hwyuan/hwyuan-gitops/platform/traefik/
   kubectl apply -k /home/ubuntu/hwyuan/hwyuan-gitops/platform/test-app/
   # 驗證 pod 分佈（兩 traefik 應在不同 NODE；whoami 亦應分開）
   kubectl -n traefik get pods -o wide
   kubectl -n test-app get pods -o wide
   ```

   TG 屬性（Lab 重設／重建 NLB TG 後重跑；不需金鑰，用環境既有 AWS profile）：

   ```bash
   export AWS_PROFILE=hwyuan AWS_REGION=us-west-2
   for tg in hwyuan-traefik-443 hwyuan-traefik-80; do
     arn=$(aws elbv2 describe-target-groups --names "$tg" \
       --query 'TargetGroups[0].TargetGroupArn' --output text)
     aws elbv2 modify-target-group-attributes --target-group-arn "$arn" \
       --attributes Key=preserve_client_ip.enabled,Value=true
   done
   ```

## 未解決事項

1. **gitops 變更尚未套用至 live**：本包僅改 repo 檔＋server dry-run，未對叢集執行 `kubectl apply -k`。
   live `traefik` / `whoami` Deployment 的 affinity 仍為舊值（traefik 無 affinity、whoami 兩 pod 同在 `ip-172-31-0-41`）；
   套用後需確認 rollout 成功、兩 traefik pod 分屬不同節點、whoami 分屬 `ip-172-31-0-41` 與 `ip-172-31-6-23`。
   `hwyuan-gitops/` 無 `.git`、亦無 ArgoCD Application 自動同步（BL-031／BL-075），需人工／parent 套用。
2. **LBC 未安裝（BN 未解項 1）**：TG attributes annotation 對目前 CLI 直建的 NLB 無效果，只是 gitops 宣告；
   cloud 端 `preserve_client_ip=true` 仍賴 §證據 6 的 CLI 指令維持，Lab 重設後須重跑。
3. **NLB TG targets 未含新 worker `ip-172-31-6-23`**：TG 443／80 仍註冊三個舊節點（0-41、30-184、38-199）。
   若套用 anti-affinity 後 traefik pod 被排到 6-23，該節點不在 TG target 清單、且原節點可能失去 pod 使對應 target unhealthy；
   建議日後由 LBC／IaC 納管 TG 並動態維護 targets，或把新節點加入 TG。
4. **required podAntiAffinity 的取捨**：worker 少於 2 台（或 shared pool 只有 1 台）時第二副本會 Pending；
   目前資源足夠（worker 4、shared 2）。若未來縮容或 single-node 測試，需改 `preferredDuringSchedulingIgnoredDuringExecution`。
5. **test-app 套用會一併帶入 BL-017 既有 repo 變更**：server dry-run 顯示 `ingressroutetcp/grpc-example` 會 configured（`tls: {}`），
   非本包修改；若只欲套用 FT 的 podAntiAffinity，套用前請先確認該變更是否已由其他包排程。
6. **未動項目**：`platform/traefik/` 其他無關檔案（redirect-https、kustomization、namespace）未改；未建立 git commit（目錄非 git repo）。
7. **並發編輯**：`values.yaml`／`manifests.yaml` 在 15:55–15:56 曾由 WORKPKG-FO 更新；FT 以 read-modify-write 方式僅新增本次欄位，
   重渲染 diff 已確認無覆蓋他人內容。若日後再有並發修改，請以 `helm template` 重渲染結果為準。
