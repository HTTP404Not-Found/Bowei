# WORKPKG-RB-RECOVERY — Lab 重啟後 NLB target unhealthy／whoami・grafana 000 根因探查

> 產生日期：2026-12-17（CST）。依據：唯讀探查（AWS CLI describe／kubectl get／SSM 唯讀指令／openssl／curl／dig）。
> 範圍聲明：本包**未修改任何 AWS／K8s／節點資源**（無 apply/patch/edit/start/stop）；第 7 節所有建議步驟均未執行，留待核准。

## TL;DR 結論

| # | 症狀 | 根因 | 性質 |
|---|------|------|------|
| 1 | NLB TG `hwyuan-traefik-443/80` target 全 unhealthy | 重啟後 pod 重啟期間的**瞬態**；目前 2/4 healthy。剩餘 2 台永久 unhealthy＝traefik svc `externalTrafficPolicy: Local` ＋ 仅 2 replicas，而 TG 注册了 4 個 worker 節點 IP | 既有設計後果（WORKPKG-GU/JW 已記錄） |
| 2 | traefik svc EXTERNAL-IP `<pending>` | Service 注解為 AWS Load Balancer Controller 格式，但 **AWS LBC 未安裝**；RKE2 自帶 CCM 只做節點管理、不認这些注解。NLB/ALB 為手動建置，traffic 不受影響 | 預期行為，無害 |
| 3 | grafana.hwyuan.uk → 000 | ALB 憑證（SAN＝console＋admin）**缺 grafana.hwyuan.uk** → TLS 交握失敗。DNS/ALB rule/ingress/backend 全正常（curl -k → 302） | 憑證設定缺口 |
| 4 | whoami.apps.hwyuan.uk → 000 | NLB 443 為 TCP 直通、TLS 在 traefik 終止；traefik **無任何憑證**（ns 無 secret、無 cert-manager、無 ACME resolver）→ 提供自簽 TRAEFIK DEFAULT CERT（curl -k → 200） | 憑證設定缺口 |
| 5 | whoami-4fzg5 CrashLoop（17+ restarts，`bind: permission denied`） | worker-kvm 的 containerd drop-in `10-sysbox.toml`（WORKPKG-LD 於 2026-12-16 安裝 sysbox 時引入）把 `enable_unprivileged_ports` 從 RKE2 預設 `true` 覆盖為 `false` → pod netns 未放行 <1024 埠 → whoami（root、drop ALL、無 CAP_NET_BIND_SERVICE）绑 :80 被拒 | **節點配置回規**（根因已定案，見第 5 節） |

---

## 1. NLB TG unhealthy（問題 1）

**TG 參數**（`aws elbv2 describe-target-groups`）：
- `hwyuan-traefik-443`（arn …/9d87639d274837e8）：Port **30091**、HealthCheckPort=traffic-port、protocol TCP、interval 30s／timeout 10s。
- `hwyuan-traefik-80`（arn …/84407582fe9964f5）：Port **30879**、同上。
- TargetType=ip；4 個 target＝172.31.0.41、172.31.30.184、172.31.38.199、172.31.6.23（control plane 172.31.8.178 **未注册**，與 `WORKPKG-BN.md:143` 歷史注册记录一致）。
- TG attributes：deregistration_delay 300、stickiness off、preserve_client_ip=true。

**健康檢查 vs 節點實際回應**：
- 目前狀態：172.31.6.23＋172.31.38.199 **healthy**；172.31.0.41＋172.31.30.184 **unhealthy**（`Target.FailedHealthChecks`）。
- healthy 的 2 台＝`kubectl -n traefik get endpointslices` 显示 traefik pod 所在節點（10.42.2.170:8443/8000 @172.31.6.23、10.42.4.90 @172.31.38.199）。
- `kubectl get nodes -o wide`：5 nodes 全 Ready（control ip-172-31-8-178、worker-1 38.199、worker-2 30.184、worker-3 0.41、worker-kvm 6.23），v1.37.3+rke2r1。

**SG 放行確認**（`sg-0a0ded879f15b2787` inbound）：tcp **30879** ← sg-07589cb0e4e7ee14b（NLB SG）；tcp **30091** ← NLB＋ALB SG；另有 30080/80/30090/30082/30081/443 ← 0.0.0.0/0、6443/9345 ← 140.245.120.154/32、-1 ← self。**connectivity 没问题**——2 個 healthy target 已證明 30091/30879 可達。

**根因**：traefik svc `externalTrafficPolicy: Local` ＋ `replicas=2`（nodeAffinity pool In [shared]）→ 只有本地有 traefik pod 的節點能通過 health check。任務背景所述「4 個 target 全 unhealthy」為 00:15 CST 重啟後 pod 重啟（exitCode 255 @16:16:37Z）期間的瞬態，之後恢复为 2/4。
- 對照組：`hwyuan-console-tg-http`（frontend，ETP 非 Local）→ **4/4 healthy**；`hwyuan-admin-tg`（走 traefik 30091）→ 2 healthy／2 `Target.Timeout`（同根因）。
- 文件佐證：`docs/WORKPKG-GV.md:13`、`WORKPKG-GU.md:20/80-81`、`WORKPKG-JW.md:12/43/46` 早已記錄「ETP:Local 致部分 TG target 永久 unhealthy 為預期」。

## 2. traefik EXTERNAL-IP `<pending>`（問題 2）

- 叢集**有** cloud-provider：`kube-system/cloud-controller-manager-ip-172-31-8-178`，image `rancher/rke2-cloud-provider:v1.37-r2-build20261130`。但 RKE2 內建 CCM 只负责节点／route 管理，**不會**為 Service 建雲端 LB。
- traefik svc 注解為 AWS Load Balancer Controller 格式：`aws-load-balancer-type: external`、`aws-load-balancer-nlb-target-type: ip`、`aws-load-balancer-scheme: internet-facing`、`aws-load-balancer-target-group-attributes: preserve_client_ip.enabled=true`。**AWS LBC 未安裝**（全叢集無 aws-load-balancer-controller deployment）→ 无人 reconcile 該 Service → `status.loadBalancer: {}` → EXTERNAL-IP 永久 pending。
- **ALB 指向**：`hwyuan-console-alb`（application、internet-facing、DNS `hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com`）：443 HTTPS（憑證 54809079-db45-416d-809a-f188e07d23db）→ default `hwyuan-console-tg-http`（30090）；rule priority1 admin.hwyuan.uk → `hwyuan-admin-tg`（30091）、priority2 grafana.hwyuan.uk → `hwyuan-admin-tg`；80 → redirect。
- **NLB 指向**：`hwyuan-apps-nlb`（network、internet-facing、DNS `hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`）：80 TCP → traefik-80 TG（30879）、443 TCP → traefik-443 TG（30091）。TLS 在 traefik 終止。
- 两 LB 均 active；console 200／admin 302 證明手動 LB 路徑正常。**pending 無害**。

## 3. grafana.hwyuan.uk → 000（問題 3）

- DNS：grafana → CNAME `hwyuan-console-alb-696415712…`（與 console/admin 同一 ALB）✓。注意：該筆 record **不在本 profile 可見的任何 zone**（`list-hosted-zones` 僅見 tcp/node/apps.hwyuan.uk；apps zone 只有 wildcard `\052.apps.hwyuan.uk.` → NLB）。
- ALB：443 listener 存在；憑證 `54809079-db45-416d-809a-f188e07d23db` SAN＝**console.hwyuan.uk＋admin.hwyuan.uk，缺 grafana.hwyuan.uk**；rule（Host grafana.hwyuan.uk → admin-tg）存在 ✓。
- Ingress：`monitoring/grafana`（class traefik）存在 ✓；grafana pod 3/3 Running ✓。
- 實測：`openssl s_client` → `SSL: no alternative certificate subject name matches target host name 'grafana.hwyuan.uk'`；`curl -k https://grafana.hwyuan.uk` → **302**（backend 路徑完全正常）。
- **根因：憑證 SAN 缺 grafana.hwyuan.uk** → TLS 驗證失敗 → 000。

## 4. whoami.apps.hwyuan.uk → 000（問題 4）

- DNS：`\052.apps.hwyuan.uk.`（wildcard）A alias → `hwyuan-apps-nlb` ✓（zone `Z02622313PJERHS2R12NW`）。实测解析到 NLB IP（54.149.126.20／32.184.216.21）。
- NLB 443＝TCP listener → traefik-443 TG（TCP 直通，TLS 在 traefik 終止）。
- traefik 無憑證：`kubectl -n traefik get secrets` 僅 `admin-basic-auth`；deploy args 無 certificatesResolvers；**cert-manager 未安裝** → traefik 提供自簽 **TRAEFIK DEFAULT CERT**（SAN `…traefik.default`）。
- 實測：`curl https://whoami.apps.hwyuan.uk` → `self-signed certificate`／`TLSv1.3 alert unknown CA` → 000；`curl -k` → **200**（由 worker-3 上健康 replica 服务，backend 路徑正常）。
- 孤兒憑證：ACM `apps.hwyuan.uk`（e7a46fb9-d1de-441f-a24c-88de9a5eb9e8，ISSUED／AMAZON_ISSUED）存在但**未被使用**（NLB 為 TCP listener 無 TLS 終止；ACM 私鑰不可匯出）。
- **根因：traefik TLS 層無有效憑證**。

## 5. whoami CrashLoop 根因（加項探查，已定案）

**症狀**：`test-app/whoami-58576d7457-4fzg5` @ip-172-31-6-23（worker-kvm）CrashLoopBackOff，17+ restarts，log：`listen tcp :80: bind: permission denied`；另一 replica `whoami-58576d7457-p7tpp` @172-31-0-41（worker-3）Running 正常。

**已排除**（皆兩節點實測相同）：
- 同 image `traefik/whoami:v1.10.2`（OCI config：`User` 未設定→以 root 執行、ExposedPorts 80/tcp）。
- 同 securityContext（`drop: ALL`、無 capabilities.add → 無 CAP_NET_BIND_SERVICE）。
- 两 pod `runtimeClassName=<none>`；两 sandbox 皆 **runc** shim（`containerd-shim-runc-v2`；worker-kvm 上唯一 kata shim 属于 `t-ll-test/ll-probe`，與 whoami 無關）。
- 宿主 sysctl `net.ipv4.ip_unprivileged_port_start`＝1024（三節點一致）、`/etc/sysctl.d`／`/etc/sysctl.conf` 無持久化設定。

**根因（配置差異，唯一變數）**：
- RKE2 生成的 `/var/lib/rancher/rke2/agent/etc/containerd/config.toml`（v3，`imports = ["…/config-v3.toml.d/*.toml"]`）預設 `enable_unprivileged_ports = true`、`enable_unprivileged_icmp = true`。
- worker-kvm 多了 drop-in `config-v3.toml.d/10-sysbox.toml`（mtime **2026-12-16 10:02:31 UTC**），内容：`[plugins.'io.containerd.cri.v1.runtime'] enable_unprivileged_ports = false`、`enable_unprivileged_icmp = false`＋注册 sysbox runtime → **覆盖**主配置为 false。worker-3 的 drop-in 目录只有 `kata-deploy.toml`，无此覆盖。
- 来源：`WORKPKG-LD.md:27-29` 明確記載 2026-12-16 经 SSM 在 worker-kvm 安裝 Sysbox CE v0.7.2，該 drop-in 為其必要設定（LD.md:28）。
- 對照實測：worker-3 的 whoami pod netns 內 `ip_unprivileged_port_start=0`、`ping_group_range=0 2147483647`（即 enable_unprivileged_ports=true 的放行效果）→ :80 bind 成功；worker-kvm 被覆盖为 false → netns 維持 1024 → root（無 CAP_NET_BIND_SERVICE）bind :80 → EACCES。
- 時間線：LD 於 12-16 10:02 UTC 裝 sysbox；4fzg5 約 16:5x UTC 排程到 worker-kvm 後即開始 crash。**與 00:15 CST Lab 重啟無直接因果**（重啟只讓既有問題更明顯）；在 worker-kvm 加入叢集前沒有 whoami pod 跑在它上面，故問題 previously 不可見。
- 附注：探查結束前观察到新 ReplicaSet `whoami-dd9d86bdb`（pod Pending，19 秒）——**有平行 session 正在改 whoami Deployment**（非本包操作），執行修复前應先协调。

## 6. 其他观察（唯讀）

- 重啟後瞬態（已自愈，無需動作）：prometheus/loki 503、rke2-traefik-fzwg4 waiting、HPA `FailedGetResourceMetric`（metrics-server 重啟中）；目前 metrics-server＋rke2-metrics-server 皆 Running、rke2-traefik DaemonSet 5/5 Running。
- control 節點 kubectl 显示 EXTERNAL-IP 44.247.27.229 ≠ describe-instances 的 34.209.25.114（舊值；kubeconfig 用現值，操作正常）。
- kubeconfig 實際 `server: https://127.0.0.1:16443`（本機 session-manager tunnel，pid 3959678）＋`tls-server-name: 172.31.8.178`——與任務背景叙述的 34.209.25.114 不同，但 kubectl 全指令正常。
- SSM 有第 6 台注册记录 `i-02fb0fc3ef74af822`（terminated／t3.medium）——過期記錄，非本次 Lab 5 台之一，無需動作。
- 安全暴露（未處理，僅记录）：NodePort 30080/30081/30082/30090 對 0.0.0.0/0 開放，節點公網 IP 直连 :30080/:30090 回 200；6443/9345 仅 140.245.120.154/32。
- worker userdata：`server: https://172.31.8.178:9345` 硬编碼（BL-010/BL-056 範疇，本包不動）；token 三来源 fallback（env → `/etc/hwyuan/rke2-token` → SSM parameter）。

## 7. 建議恢復步驟（全部未執行，待核准）

1. **whoami CrashLoop**（三選一；注意平行 session 已在改 Deployment，先协调）：
   - a. 應用端（最小影響、不動節點）：whoami deployment 加 `securityContext.capabilities.add: ["NET_BIND_SERVICE"]`，或改听 8080＋svc targetPort 同步調整。
   - b. 節點端：sysbox 評估若已結束，移除 worker-kvm 的 `10-sysbox.toml` 並重啟 rke2-agent（恢复 enable_unprivileged_ports=true）；注意 LD 結論指 sysbox 需要該設定，移除會影響 sysbox RuntimeClass 使用。
   - c. 迴避：whoami 加 nodeSelector/affinity 避开 ip-172-31-6-23。
2. **NLB TG 2/4 unhealthy**：把 traefik deployment 扩到 4 replicas（先確認 podAntiAffinity 允许每節點一個）→ TG 4/4 healthy＋節點级 HA；或維持现状（2 healthy 已足够承载流量，GU 决策為保持注册、不手動 deregister）。
3. **grafana 000**：申請新 ACM 憑證（SAN：console.hwyuan.uk＋admin.hwyuan.uk＋grafana.hwyuan.uk，或 wildcard `*.hwyuan.uk`）→ 替换 ALB 443 listener 憑證。DNS 驗證記錄需放在 hwyuan.uk zone（本 profile 不可見，需 zone 拥有者协助）。替代方案：grafana DNS 改指 `*.apps.hwyuan.uk`（但須先解決 #4 的 traefik 憑證）。
4. **whoami.apps 000**：安裝 cert-manager＋Let's Encrypt（apps.hwyuan.uk zone DNS-01 wildcard，或 HTTP-01 走已开放的 NLB:80）；或設 traefik 內建 ACME resolver（需注入 AWS 憑證）。孤兒 ACM apps 憑證私鑰不可匯出，建議弃用或保留给未来 NLB TLS listener。
5. **EXTERNAL-IP pending**：若不需自動管理可忽略（或移除误导性 `aws-load-balancer-*` 注解）；若要用 AWS LBC 自動管理，需另外规划（LBC 会自建 NLB，與手動 NLB 并存需迁移）。
6. **安全收斂（可選）**：NodePort 30080/30081/30082/30090 的 0.0.0.0/0 收斂為 NLB SG 或內網来源。

## 8. 驗證清單（探查當下狀態）

- console.hwyuan.uk → **200** ✓；admin.hwyuan.uk → **302** ✓（憑證有效）
- grafana.hwyuan.uk → 000（`curl -k` → 302）— 待憑證 SAN 修复（#3）
- whoami.apps.hwyuan.uk → 000（`curl -k` → 200）— 待 traefik 憑證修复（#4）
- NLB TG：traefik-443／traefik-80 各 2/4 healthy；console-tg-http 4/4 healthy；admin-tg 2/4
- 5 nodes 全 Ready；非 Running pod 仅 whoami-4fzg5（根因已定案，见第 5 節）＋新 RS whoami-dd9d86bdb Pending（平行 session 動向）
- 本包全程唯讀：無任何 AWS／K8s／節點修改
