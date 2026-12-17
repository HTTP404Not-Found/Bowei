# WORKPKG-MP：最終健康表再量測（23 URLs → 27 項端點檢查＋5 節點）→ 更新 FINAL-URLS.md

> 日期：2026-12-16（Asia/Taipei，量測 18:05–18:12 CST）
> 執行者：Hermes subagent（工作包 MP）
> 上游參考：`docs/WORKPKG-EC.md`（前次恢复後量測）、`docs/WORKPKG-JW.md`（TG 注册 6-23、NodePort 20/20）、`docs/WORKPKG-GX.md`（NodePort／taint）、`docs/WORKPKG-GU.md`（traefik TG 注册）、`docs/FINAL-URLS.md`（本包更新對象）
> 範圍：重跑 `docs/FINAL-URLS.md` 全部端點（任務書稱「23 URLs」；因第 5 節點加入，NodePort 由 4×4＝16 扩為 5×4＝20，實際端點檢查 **27 項**＝5 網域＋20 NodePort＋2 LB 直連）＋輔助診斷（TLS／:6443／Cognito／TG 健康／traefik 与 backend 变更验証）＋`docs/FINAL-URLS.md` 原地更新＋本檔。
> 限制遵守：未刪除或搬移任何檔案（FINAL-URLS.md 為原地更新，EC／DH 舊量測保留為歷史紀錄節，BL-057／HT 註記原樣保留）；未寫入任何金鑰；同一步驟失敗未达 3 次（本次零步驟失敗）；模型呼叫 ≤60。

## 一、結論

1. **27 項端點檢查全數通過或如設計回應**：
   - 網域端點 5 項：console `/` 200、console `/api/` 308（follow 後 200）、admin `/` 302→Cognito、whoami.apps HTTPS 200、HTTP 301→HTTPS。
   - NodePort **20/20 全 HTTP 200**（5 節點公網 IP × 30080／30081／30082／30090，含新節點 worker-kvm 184.35.219.188；公網侧复驗，與 GX／JW 叢集內 20/20 一致）。
   - LB 直連 2 項：ALB DNS 200；NLB DNS 404（TCP 通、無 Host 匹配之預期回應，經網域名稱 200）。
2. **本輪变更全部验証生效**：
   - **backend v5**：`/api`（308 導向後本體）与 `/healthz` 由 EC 量測時之 **404 改為 200 JSON** `{"status":"ok","version":"0.1.0"}`——EC 標記之「路由層 404」問題已修复。backend deploy gen=8、1/1 Ready、pod 16:23 CST 起、0 重啟。
   - **frontend 重建**：`frontend-86855d99c9-4nzc6` Running、0 重啟；:30090 五節點全 200。
   - **traefik anti-affinity／taint**：deployment（replicas=2、available=2）具 requiredDuringScheduling `podAntiAffinity`（hostname）＋`nodeAffinity`（排除 control-plane）；兩 pod 分佈 6-23／38-199；control-plane 節點带 `NoSchedule` taint，worker 無 taint。
   - **admin／console TG 注册 6-23（JW）**：`hwyuan-admin-tg` 2/4 healthy（6-23＋38-199）、`hwyuan-console-tg-http` **4/4 healthy**、`hwyuan-traefik-80／443` 各 2/4 healthy——4 TG 全含 6-23；0-41／30-184 unhealthy 属 ETP=Local 無本地 traefik pod 之預期狀態（JW 決策保留）。
3. **5 節點全 Ready**（v1.37.3+rke2r1）：0-41／30-184／38-199／6-23／8-178；kube-apiserver :6443 TCP OPEN。
4. **辅助診断**：TLS 憑證 CN=console.hwyuan.uk、notAfter 2027-07-02（未變）；Cognito 端點 200；NLB 两个現行 IP（32.184.216.21、54.149.126.20）:443 皆 OPEN、`--resolve` 实测 whoami 200。
5. **DNS 観察**：whoami.apps.hwyuan.uk 現解析为 **2 個 NLB IP**（前次快照之 54.188.250.23 已不在）——NLB IP 会變動，属正常；`apps.hwyuan.uk` 仍無 DNS 記錄（既有狀態，JW §2.4 同結論）。

## 二、證據

### 2.1 量測脚本与原始输出

脚本：`mp_measure.sh`（scratch，唯讀量測：curl HTTP code、TCP `/dev/tcp`、openssl s_client、kubectl/aws 唯讀查询）。原始输出存 `mp_results.txt`（scratch）。關鍵摘录：

```console
# A. 網域端點
https://console.hwyuan.uk/        -> 200
https://console.hwyuan.uk/api/    -> 308        （follow 後 /api -> 200 {"status":"ok","version":"0.1.0"}）
https://console.hwyuan.uk/healthz -> 200        （前次 EC：404；backend v5 修复）
https://admin.hwyuan.uk/          -> 302        （Cognito OAuth 導向，如設計）
https://whoami.apps.hwyuan.uk/    -> 200
http://whoami.apps.hwyuan.uk/     -> 301        （→HTTPS）

# B. NodePort（5 節點 × 4 埠，公網 IP 直測）
control(16.147.49.51)    : 30080/30081/30082/30090 -> 200/200/200/200
worker-1(54.184.57.55)   : 同上 -> 200×4
worker-2(34.212.27.127)  : 同上 -> 200×4
worker-3(44.243.159.68)  : 同上 -> 200×4
worker-kvm(184.35.219.188): 同上 -> 200×4       # 20/20 PASS

# C. LB 直連
ALB DNS  https://hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com/ -> 200
NLB DNS  https://hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com/ -> 404（預期）

# D. 輔助
control:6443 TCP OPEN；NLB IP :443 TCP OPEN（两 IP 皆然）
TLS：subject=CN=console.hwyuan.uk、notAfter=Jul 2 06:38:47 2027 GMT
Cognito endpoint -> 200
```

### 2.2 節點狀態

```console
$ kubectl get nodes -o wide     # KUBECONFIG=lab/kubeconfig.yaml
ip-172-31-0-41    Ready  v1.37.3+rke2r1   172.31.0.41
ip-172-31-30-184  Ready  v1.37.3+rke2r1   172.31.30.184
ip-172-31-38-199  Ready  v1.37.3+rke2r1   172.31.38.199
ip-172-31-6-23    Ready  v1.37.3+rke2r1   172.31.6.23    （worker-kvm，133m）
ip-172-31-8-178   Ready  control-plane,etcd  172.31.8.178／44.247.27.229
$ aws ec2 describe-instances    # 5 台 running，公網 IP 与上表一致（权威值）
```

- taint：仅 control-plane（8-178）带 `node-role.kubernetes.io/control-plane:NoSchedule`；4 台 worker 無 taint。

### 2.3 TG 健康（`aws elbv2 describe-target-health`，唯讀）

```console
hwyuan-admin-tg       : 38-199 healthy、6-23 healthy、0-41 unhealthy(Target.Timeout)、30-184 unhealthy(Target.Timeout)  → 2/4
hwyuan-console-tg-http: 38-199／0-41／30-184／6-23 全 healthy                                                            → 4/4
hwyuan-traefik-80     : 6-23 healthy、38-199 healthy、0-41／30-184 unhealthy(Target.FailedHealthChecks)                 → 2/4
hwyuan-traefik-443    : 同上                                                                                            → 2/4
```

- 4 TG 全含 `172.31.6.23`（JW＋GU 注册継続生效）；unhealthy 者為 ETP=Local 無本地 traefik pod 之節點，預期狀態、保留（JW 決策先例）。

### 2.4 本輪变更对象验証

```console
$ kubectl get deploy traefik -n traefik -o jsonpath='{.spec.template.spec.affinity}'
  # podAntiAffinity: requiredDuringScheduling（app.kubernetes.io/name=traefik, topologyKey=hostname）
  # nodeAffinity:    requiredDuringScheduling（node-role.kubernetes.io/control-plane DoesNotExist）
$ kubectl get deploy traefik -n traefik        # replicas=2、available=2
$ kubectl get pods -n traefik -o wide          # traefik-7d89667969-9sw9h→6-23、-mgwm5→38-199，各 1/1 Running、0 重啟
$ kubectl get svc traefik -n traefik           # LoadBalancer、externalTrafficPolicy=Local
$ kubectl get deploy backend -n hwyuan-portal  # gen=8、1/1 Ready；pod 起 2026-12-16T08:23:21Z（16:23 CST）、0 重啟
$ kubectl get deploy frontend -n hwyuan-portal # frontend-86855d99c9-4nzc6 1/1 Running、0 重啟（重建後 ~88m）
$ curl -skL https://console.hwyuan.uk/api/     # {"status":"ok","version":"0.1.0"}（200）
$ curl -sk https://console.hwyuan.uk/healthz   # {"status":"ok","version":"0.1.0"}（200）
```

- 镜像均为 ECR digest 固定（backend `hwyuan-portal-backend@sha256:d716…`、frontend `hwyuan-portal-frontend@sha256:655e…`）；「backend v5」以 rollout history（gen 至 8）与行为变化（/api、/healthz 404→200）验証，应用自報版本字串仍为 `0.1.0`（見未解事項 2）。

### 2.5 DNS

```console
$ getent hosts console.hwyuan.uk       # CNAME → hwyuan-console-alb-696415712…（54.188.96.136、100.20.9.34、32.191.238.79）
$ getent hosts admin.hwyuan.uk         # 同一 ALB
$ getent hosts whoami.apps.hwyuan.uk   # 32.184.216.21、54.149.126.20（2 個 NLB IP）
$ getent hosts apps.hwyuan.uk          # 无记录（既有状态）
$ curl --resolve whoami.apps.hwyuan.uk:443:54.149.126.20 https://whoami.apps.hwyuan.uk/  # 200
```

## 三、變更清單

| # | 變更 | 回滾方式 |
|---|---|---|
| 1 | `docs/FINAL-URLS.md` 原地更新：主體換为 MP 再量測（27 項＋TG 健康＋变更验証節）；EC（15:20–15:28）与 DH（15:05–15:12）旧量測降為文末歷史紀錄節（内容保留）；BL-057／HT 註記原樣保留；新增〔WORKPKG-MP 註記〕 | 非 git 倉库、無版本控制回滾；如需还原，参照 `docs/WORKPKG-EC.md` 内记载之 EC 版内容手動恢复（旧文本已完整保留於本檔歷史紀錄節，未删除任何原始叙述） |
| 2 | 新增本檔 `docs/WORKPKG-MP.md` | 删除本檔（無其他檔案改動） |

- 丛集／AWS **零寫入操作**（全部唯讀：kubectl get／describe、aws describe-*、curl）；未建立或残留任何测试 pod。
- 量測脚本与原始输出存於 scratch（`mp_measure.sh`、`mp_results.txt`），不在 repo 内、不影響文件树。

## 四、未解決事項／移交

1. **TG 仍為 CLI 手工管理**（延续 JW 未解項 1／GU／FT）：4 TG targets 非 IaC／LBC 納管，traefik 重排、節點增減或 Lab 重設後需重跑注册；根本解为 AWS Load Balancer Controller 或 terraform（BL-031／BL-075 方向）。本包仅唯讀验証、未動任何 target。
2. **backend 应用自報版本仍为 `0.1.0`**：「backend v5」为部署迭代称呼（rollout gen 8）；若需 `/api`、`/healthz` 回傳与部署版本对齐的版本字串，属应用层工作包范围。
3. **admin／traefik TG 之 0-41／30-184 unhealthy**：ETP=Local 无本地 traefik pod 之预期状态（traefik replicas=2 仅排 6-23／38-199）；若需 4/4 healthy，须扩 replicas 或改 ETP，属架构决策，不在本包范围。
4. **NLB 直連 404**：无 SNI/Host 匹配之预期行为；真实流量经 whoami.apps.hwyuan.uk 为 200，无需处理。
5. **worker-kvm（6-23）不在 terraform**（延续 GV／JW／HT）：Lab 重設後消失风险；本包确认其 NodePort 4/4 200、TG healthy，但长期去留待 owner 拍板。
6. **`apps.hwyuan.uk` 無 DNS 記錄**：既有状态；是否补记录待 owner 决策。
7. **`docs/INDEX.md` 未收錄本檔**：INDEX 更新不在本包范围（延续 JW 未解項 7）；建议主流程补收 `WORKPKG-MP.md` 列。
8. **whoami.apps NLB IP 变动**（3 个→2 个）：NLB IP 非固定承诺，FINAL-URLS 表已改以网域为主、IP 为观察项；若未来以 IP 硬编码引用需注意。

## 驗收對照

- [x] 重跑 FINAL-URLS.md 全部端点：27 项检查（5 网域＋20 NodePort＋2 LB 直連）全数有 status，全部健康或如设计回应；辅助诊断（TLS／:6443／Cognito／TG）全通过
- [x] 5 节点 Ready 检查：5/5 Ready（v1.37.3+rke2r1）＋ :6443 OPEN
- [x] 本轮变更验証：backend v5（/api、/healthz 404→200）、frontend 重建（Running 0 重啟）、traefik anti-affinity／taint（配置与实际排布确认）、admin TG（2/4 healthy 含 6-23、console-tg 4/4）
- [x] `docs/FINAL-URLS.md` 已更新（原地、旧量測保留为历史纪录节、BL-057／HT 註記未动）
- [x] `docs/WORKPKG-MP.md` 已写入
- [x] 未删除／搬移任何文件；未写金鑰；零步骤失败；丛集／AWS 零写入；模型呼叫 ≤60
