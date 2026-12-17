# WORKPKG-GU — 將 FT／FO repo 變更套用至 live cluster 並驗証

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）
> 執行者：Hermes subagent（工作包 GU）
> 上游：`docs/WORKPKG-FT.md`（BL-013／BL-014）、`docs/WORKPKG-FO.md`（BL-017）
> 範圍：live cluster（`kubectl apply -k hwyuan-gitops/platform/traefik/`、`platform/test-app/`）、NLB TG targets（AWS CLI）、本檔
> 限制遵守：未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗 3 次即停手（本次無連續失敗）；模型呼叫 ≤25。

## 結論

1. **traefik（FT／FO 變更）套用成功，達成 BL-014 目標**：
   - `kubectl apply -k platform/traefik/` 全部資源套用成功（12 物件；service／deployment／ingressclass／namespace configured，其餘 unchanged）。
   - live `traefik` Deployment 已帶 `podAntiAffinity`（required、`app.kubernetes.io/name=traefik`＋`instance=traefik-traefik`、hostname）與 `nodeAffinity`（control-plane DoesNotExist）；rolling update（revision 2）成功，**兩 pod 分散至 `ip-172-31-6-23` 與 `ip-172-31-38-199` 兩節點** ✓。
   - Service 維持 `externalTrafficPolicy: Local` 與 TG annotation `preserve_client_ip.enabled=true` ✓。
   - **服務未中斷**：NLB `hwyuan-apps-nlb` https 回 404（traefik 無 `/` router 之預期回應）、http 回 301（redirect middleware 正常），套用前後皆可用。
2. **套用後 NLB TG 容量一度掉至 1/3 healthy，已按 FT 未解項 3 建議修复**：
   - traefik pod 換到新節點後，TG（targets＝舊三節點 IP）只剩 `172.31.38.199` healthy；`172.31.6.23`（有新 pod）不在 TG、`172.31.0-41`／`172.31.30-184`（失去 pod）unhealthy。
   - 以 AWS CLI 將 `172.31.6.23` 註冊進 `hwyuan-traefik-443`（:30091）與 `hwyuan-traefik-80`（:30879）（IP target、AZ `us-west-2c`）→ 兩 TG 各恢復 **2 healthy**（38-199＋6-23）。舊兩筆 unhealthy target 保留註冊（日后 pod 若排回即自動恢復 healthy）。
3. **test-app（whoami）套用後 rolling update 死鎖 → 已 rollback**：
   - `whoami` Deployment 套用 podAntiAffinity 后，新 RS 第二副本 `whoami-dd9d86bdb-s2hr9` 永久 Pending：shared pool 僅 2 節點（`0-41`、`6-23`），旧副本 `bmkbg` 佔住 `0-41`、新副本 `ztprv` 佔住 `6-23`，required anti-affinity（hostname）使新副本無處可排；而 `maxUnavailable: 25%`（2 副本向下取整＝0）使旧副本不能終止 → **死鎖，rollout status 逾時**。
   - 依指引執行 `kubectl -n test-app rollout undo deploy/whoami` → 回到套用前 spec（仅 shared-pool nodeAffinity），2/2 Ready（同在 `0-41`，即 FT 前原状），服务恢复。**whoami 的 BL-014 硬化未完成，需先解死锁（見未解項 1）再重套。**
   - 注意：rollback 不改 `last-applied-configuration`（kubectl 警告），**若直接重跑 `kubectl apply -k platform/test-app/` 會再次带入 anti-affinity 並復現死锁**；重套前必须先修 repo（FT 未解項 4 之 `preferred` 方案或調整 strategy）。
4. **FO 的 grpc-example 修復驗証生效**：live `IngressRouteTCP/grpc-example` 已含 `tls: {}`；套用後 traefik 日誌近 5 分鐘 **0 次** `invalid rule`（套用前為 `ERR invalid rule: "HostSNI(...), has HostSNI matcher, but no TLS on router"`）。此变更與 whoami rollback 無關，保留生效。
5. **IngressClass `is-default-class` 出現治理衝突（repo＝false，live＝true）**：本包 apply 已將 annotation 設為 `"false"`（last-applied-configuration 可証），但 **16:14:44 CST（apply 後約 7 分鐘）`helm`（manager=`helm`，release `rke2-traefik`／kube-system，RKE2 內建 traefik）再次 Apply 並將其改回 `"true"`**。集群同时存在 RKE2 內建 `rke2-traefik` DaemonSet（kube-system，5 pod）与 gitops `traefik` Deployment（traefik ns），两者共用同一個 IngressClass 物件。未強行覆寫（會被再次反轉），需治理決策（見未解項 3）。
6. 備份：套用前 `kubectl get deploy traefik -n traefik -o yaml > /tmp/traefik-backup.yaml`（164 行）、`whoami` 同名備份 `/tmp/whoami-backup.yaml`（91 行）；dry-run=server 先通過才正式 apply。

## 證據

1. **備份与 dry-run（apply 前）**

   ```console
   $ export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
   $ kubectl get deploy traefik -n traefik -o yaml > /tmp/traefik-backup.yaml        # 164 行
   $ kubectl get deploy whoami  -n test-app -o yaml > /tmp/whoami-backup.yaml        # 91 行
   $ kubectl apply -k hwyuan-gitops/platform/traefik/  --dry-run=server   # exit 0：service/traefik、deployment/traefik、ingressclass configured，其餘 unchanged
   $ kubectl apply -k hwyuan-gitops/platform/test-app/ --dry-run=server   # exit 0：whoami、grpc-example configured，其餘 unchanged
   ```

   套用前基準：traefik 兩 pod 在 `30-184`／`0-41`（無 affinity）；whoami 兩 pod 同在 `0-41`。

2. **正式 apply（16:07–16:08 CST）**

   ```console
   $ kubectl apply -k hwyuan-gitops/platform/traefik/
   namespace/traefik configured        # 附 warning：缺 last-applied-configuration，自動補上
   service/traefik configured
   deployment.apps/traefik configured
   ingressclass.networking.k8s.io/traefik configured
   （serviceaccount/role/clusterrole/rolebinding/clusterrolebinding/web-redirect-blackhole/ingressroute/middleware unchanged）
   $ kubectl apply -k hwyuan-gitops/platform/test-app/
   deployment.apps/whoami configured
   ingressroutetcp.traefik.io/grpc-example configured
   （namespace/service/whoami ingressroute unchanged）
   ```

3. **traefik rollout 与 pod 分佈（成功）**

   ```console
   $ kubectl -n traefik rollout status deploy/traefik --timeout=180s
   deployment "traefik" successfully rolled out
   $ kubectl -n traefik get pods -o wide
   traefik-7d89667969-9sw9h   1/1 Running   ip-172-31-6-23      # 新節點（不在原 TG targets）
   traefik-7d89667969-mgwm5   1/1 Running   ip-172-31-38-199
   $ kubectl -n traefik get deploy traefik -o jsonpath='{.spec.template.spec.affinity.podAntiAffinity}'
   {"requiredDuringSchedulingIgnoredDuringExecution":[{"labelSelector":{"matchLabels":{
     "app.kubernetes.io/instance":"traefik-traefik","app.kubernetes.io/name":"traefik"}},
     "topologyKey":"kubernetes.io/hostname"}]}
   # nodeAffinity：control-plane DoesNotExist；replicas=2；status.availableReplicas=2
   ```

4. **NLB TG 健康（套用後→修复後）**

   ```console
   # 套用後（apply 完成、未修 TG 前）：
   hwyuan-traefik-443：172.31.38.199 healthy；172.31.0.41、172.31.30.184 unhealthy（Target.FailedHealthChecks）
   hwyuan-traefik-80 ：同上（1 healthy／2 unhealthy）        # ETP=Local 下無 pod 節點即 unhealthy，FT 未解項 3 準確預言
   # 修复：register 172.31.6.23（IP target，AZ us-west-2c，port 30091／30879）
   $ aws elbv2 register-targets --target-group-arn <443-arn> --targets Id=172.31.6.23,Port=30091,AvailabilityZone=us-west-2c
   $ aws elbv2 register-targets --target-group-arn <80-arn>  --targets Id=172.31.6.23,Port=30879,AvailabilityZone=us-west-2c
   # 修复後（16:17 CST 再驗）：兩 TG healthy targets 皆為 172.31.38.199＋172.31.6.23（各 2/4 healthy）
   ```

   服務連通性（NLB `hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`）：
   - 套用前、修复後皆測：`https://…/` → **404**（traefik 無 `/` router，預期）×6 次穩定；`http://…/` → **301**（redirect-to-https middleware 正常）。無 connection refused／timeout → 服务未中斷。

5. **whoami 死锁与 rollback（失敗→回退）**

   ```console
   $ kubectl -n test-app rollout status deploy/whoami --timeout=180s
   error: timed out waiting for the condition
   $ kubectl -n test-app describe pod whoami-dd9d86bdb-s2hr9 | grep -A3 Events:
   Warning FailedScheduling  0/5 nodes are available: 2 node(s) didn't match pod anti-affinity rules,
                             3 node(s) didn't match Pod's node affinity/selector.
   # 死锁結構：shared pool 僅 0-41／6-23 兩節點；旧副本 bmkbg 佔 0-41、新副本 ztprv 佔 6-23；
   # required anti-affinity(hostname) → s2hr9 無節點可排；maxUnavailable 25%×2→0 → 旧副本不得終止。
   # 此时服务仍 2/2 Ready（bmkbg＋ztprv，且恰好分屬兩節點），但 rollout 永不出現完結。
   $ kubectl -n test-app rollout undo deploy/whoami
   deployment.apps/whoami rolled back          # warning：last-applied-configuration 未隨 rollback 更新
   deployment "whoami" successfully rolled out
   whoami-58576d7457-bmkbg  1/1 Running  ip-172-31-0-41
   whoami-58576d7457-p7tpp  1/1 Running  ip-172-31-0-41    # 回到套用前原状（同節點，无 anti-affinity）
   $ kubectl -n test-app get deploy whoami -o jsonpath='{.spec.template.spec.affinity}'
   # 仅 nodeAffinity（pool In [shared]），无 podAntiAffinity → 与 /tmp/whoami-backup.yaml 同构
   ```

6. **grpc-example（FO 修复）驗証**

   ```console
   $ kubectl -n test-app get ingressroutetcp grpc-example -o jsonpath='{.spec}'
   {... "routes":[{"match":"HostSNI(`grpc.apps.hwyuan.uk`)", ...}], "tls":{}}    # tls:{} 已生效
   $ kubectl -n traefik logs deploy/traefik --since=5m | grep -c "invalid rule"
   0        # 套用前基準日誌曾有：ERR invalid rule: "HostSNI(`grpc.apps.hwyuan.uk`)" … no TLS on router
   ```

7. **IngressClass default-class 被 helm 反轉**

   ```console
   $ kubectl get ingressclass traefik -o jsonpath='{.metadata.annotations.ingressclass.kubernetes.io/is-default-class}'
   true                      # repo（values/manifests）為 "false"
   # managedFields：helm Apply @2026-12-16T08:14:44Z（＝16:14:44 CST，晚於本包 16:07 apply）
   #               kubectl-client-side-apply Update @2026-12-16T08:07:56Z（本包 apply，写入 last-applied "false"）
   # last-applied-configuration 內仍為 "false" → 反轉來自 helm（release rke2-traefik，kube-system），非本包未生效
   # 集群同時存在：rke2-traefik DaemonSet（kube-system，5 pod）＋ helm-install-rke2-traefik Job（16:12 CST Completed）
   ```

8. **無其他傷害**：traefik pod 0 重啟、`Available=True (MinimumReplicasAvailable)`；日誌仅有既存之 `Cannot create service … serviceName=traefik-admin`（`admin` ingress 指向未部署之 `traefik-admin:8443` Service，屬其他工作包範圍，非本包引入，見未解項 5）。

## 未解決事項

1. **whoami（test-app）anti-affinity 死锁，BL-014 對 test-app 未達成**：required `podAntiAffinity`＋shared pool 僅 2 節點＋2 副本＋預設 strategy（25%/25%→maxUnavailable 0）＝rolling update 死锁。**重套前必須先改 repo**，建議（任一）：
   - `platform/test-app/deployment.yaml` 改 `preferredDuringSchedulingIgnoredDuringExecution`（FT 未解項 4 之預案）；或
   - strategy 改 `maxUnavailable: 50%`（或 `maxSurge: 100%`）讓旧副本先釋放節點；或
   - 擴充 shared pool 節點至 ≥3。
   注意 `last-applied-configuration` 仍含 anti-affinity（rollback 不清此 annotation），**未改 repo 前切勿重跑 `kubectl apply -k platform/test-app/`**，否则死锁复现。
2. **NLB TG 維持 CLI 手工管理**：本包已把 `172.31.6.23` 注册進兩 TG，但 TG targets 仍非 IaC／LBC 納管（FT 未解項 2／3 延续）；Lab 重設或節點增減後須重跑注册指令，且 `preserve_client_ip` 屬性亦需重套（指令見 WORKPKG-FT §證據 6）。旧 targets `0-41`／`30-184` 保留註冊但 unhealthy（無 pod）；若日后 traefik 排回該兩節點會自動恢復 healthy。
3. **IngressClass `is-default-class` 治理衝突**：gitops repo 期望 `"false"`，但 RKE2 內建 `rke2-traefik` helm release（kube-system）在 16:14:44 CST 将其反轉為 `"true"`，且集群同时存在兩套 traefik（RKE2 DaemonSet＋gitops Deployment）共用同一 IngressClass。需決策：移除 RKE2 內建 traefik、或讓 gitops 不再管理此 IngressClass、或接受 `true` 並修 repo。影响僅为「未標 ingressClassName 之 Ingress 的預設類別」， presently 兩套皆為 traefik controller，実际路由無差異。
4. **traefik pod 所在節點與 TG 動態同步**：此次靠手工注册恢复容量；未来任何 traefik 重排（节点维护、rollout）都可能再次造成 TG unhealthy 缺口，直到 LBC／IaC 纳管（BL-031／BL-075 方向）。
5. **既存错误（非本包引入）**：traefik 日誌持续 `Cannot create service … traefik-admin:8443 service not found`（`admin` ingress 引用的 Service 未部署）；属 `platform/traefik-admin/` 未套用或他包未完成，建议由对应工作包处理。
6. **未 commit**：`hwyuan-gitops/` 非 git repo（FO／FT 同），repo 变更以檔案就位；本包亦未修改任何 repo 檔（僅新增本報告）。
7. **BACKLOG 狀態**：BL-014 對 traefik 已達成（live 验証）、對 test-app 因死锁回退；BL-017 之 grpc-example 已 live 验証生效；文件更新（BACKLOG／STATUS）不在本包範圍。
