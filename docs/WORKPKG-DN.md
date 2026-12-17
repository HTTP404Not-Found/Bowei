# WORKPKG-DN — 1.5 後續：Traefik HTTP→HTTPS redirect、externalTrafficPolicy Local 評估＋客戶端 IP 保留、ACM→NLB TLS termination 方案評估

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（15:10–15:40 CST 執行）
> 執行者：Hermes subagent（工作包 DN）
> 帳號：175827184138，Profile `hwyuan`，us-west-2；KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 上游：`docs/WORKPKG-BN.md`（未解項 3＝客戶端 IP、4＝HTTP→HTTPS 導向、2＝ACM 憑證未接 NLB）
> 交付：`hwyuan-gitops/platform/traefik/redirect-https.yaml`（新檔）、`platform/traefik/kustomization.yaml`（新增一行 resource）、本檔；另有 live cluster／cloud 變更（§3.1，未入 gitops 渲染）。注意：`hwyuan-gitops/` 目錄現況**非 git repository**（`git status` 實測），檔案就定位即可，無 commit 動作
> 限制遵守：**未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗 3 次即停手**（Lab 連測失效 ≥3 次後依規則停手並記錄，~15:24 自行恢復後續作，見 §2.1）。

## 1. 結論（三段）

**結論**：
1. **HTTP→HTTPS redirect：live 已驗證 working**。repo 新增 Middleware `redirect-to-https`（`redirectScheme: https, permanent`）＋ IngressRoute catch-all（web entrypoint）＋佔位 Service，apply 成功。實測 `curl -sI http://whoami.apps.hwyuan.uk/` 回 **308 Permanent Redirect**（`Location: https://whoami.apps.hwyuan.uk/`），萬用子網域 `foo.apps.hwyuan.uk` 同樣 308；**HTTPS 無回归**（`https://whoami.apps.hwyuan.uk/` → 200）。注意：Traefik `redirectScheme` `permanent=true` 的固定語意是 **308**（RFC 7538，保留 method／body），功能等價於 301 永久導向；任務驗收文字為 301，差異說明與選項見 §5.1。
2. **externalTrafficPolicy: Local：live 實測完成，並已連同 NLB TG 屬性一起落地（BN 未解項 3 解除）**。ETP=Local 本身只消除 kube-proxy SNAT、**不足以**保留客戶端 IP——實測發現真根因：NLB 兩個 TG 的 `preserve_client_ip.enabled` 皆為 **false**（TCP TG 在此配置下預設关闭）→ NLB 以自身 ENI IP（172.31.24.190／172.31.12.197，經 `describe-network-interfaces` 確認 Description=`ELB net/hwyuan-apps-nlb/…`）為來源 SNAT。兩個 TG 設 `true` ＋ ETP=Local 後，Traefik `X-Real-Ip` 穩定顯示真實客戶端公網 IP（140.245.120.154，5/5 實測）。代價：無 traefik pod 的節點（172.31.38.199）TG target 轉 unhealthy，容量 3/3→2/3（與預測一致，服務不受影響）。
3. **ACM→NLB TLS termination 評估完成**（§4.2）：三方案（A：NLB TLS listener＋ACM；B：維持 passthrough＋cert-manager／Let's Encrypt；C：LBC 化）。**建議**：短期維持現狀（passthrough＋Traefik 憑證）；若需真憑證，優先方案 B（不動租戶層 TLS 設計）；方案 A 需把 websecure 改明文 entrypoint，與 repo「TLS certificate 於租戶層定義」設計衝突，屬 1.6b 決策範疇。ACM 私鑰不可匯出，**無法**在 cluster 內複用 ACM 憑證本身。

**證據**：§2（暫時性失效時序、redirect 實作與離線驗證、live 308／200 實測、ETP 與 preserve_client_ip 實測與 ENI 鑑別）。

**未解決**：§5。核心殘留：(i) 308 vs 301 文字差異（功能等價，是否接受待parent／評審確認）；(ii) ETP=Local 與 TG 屬性為 live 状态、**未入 gitops／版控**，Lab 重設即遺失，持久化建議見 §3.3。

## 2. 證據

### 2.1 Lab 暫時性失效與恢復（15:10–15:24 CST）

| 時間（CST） | 動作 | 結果 |
|---|---|---|
| ~15:10 | `kubectl get svc/ingressroute/middleware -A`、`get pods -n traefik`、`get nodes` | 全部 `dial tcp 44.251.163.29:6443: i/o timeout`（≥3 次，含重試）→ 依規則停手 |
| ~15:12 | `curl -sk https://44.251.163.29:6443/healthz`；TCP 探測 6443；替代 IP 44.247.27.229:6443（CONTROL-RECOVERY.md 載） | 超時／closed |
| ~15:12 | `curl -sk https://whoami.apps.hwyuan.uk` | 超時（HTTP 000）；`dig` 仍解析出三個 NLB IP → DNS 記錄尚在 |
| ~15:14 | `awslab-sync` | 同步成功但 `expires=2026-12-16T15:03:14+08:00`（同步當下已過期） |
| ~15:15 | `aws sts get-caller-identity`（hwyuan） | OK；但 `aws elbv2 describe-load-balancers` → **AccessDenied：explicit deny `voc-cancel-cred`** |
| ~15:17 | SSH 探測 control EIP 44.247.27.229:22、worker:22 | 全 timeout／closed；`awslab-sync` 無重啟 Lab 功能 |
| 對照 | 一般網路 | `curl https://www.google.com` → 200（非本地網路問題） |
| **~15:24** | **恢復**：`kubectl get nodes`、`aws elbv2 describe-load-balancers`、`curl https://whoami…` | **全部正常**；節點 AGE 11h（**同一 cluster、未重啟**）、NLB active、HTTPS 200 |

研判【不確定】：失效為**暫時性**（憑證／session 更新或網路路徑問題），~15:24 自行恢復；因恢復前即已停手（符合「失敗 3 次即停手」規則），未及深查根因。WORKPKG-DD 上午勘查之「Lab session 結束」與本段失效是否同一事件【不確定】——本 cluster 未重啟（AGE 11h）、BN 建的 NLB／ACM／Route 53 资源全部还在。

### 2.2 redirect 實作（repo 層，本包交付）

**新檔 `platform/traefik/redirect-https.yaml`**（三個物件，全部新増、不改既有資源、不需重啟 Traefik）：

| 物件 | 内容 | 設計理由 |
|---|---|---|
| `Middleware/redirect-to-https`（ns traefik） | `redirectScheme: {scheme: https, permanent: true}` | 任務指定路徑（web entrypoint → redirectScheme https）；官方文件核對（doc.traefik.io/traefik/middlewares/http/redirectscheme/，v3.8）；`port` 省略 → Location 沿用請求 Host（无埠号）→ 隐含 443 |
| `IngressRoute/web-to-https-redirect`（ns traefik） | entryPoints `[web]`；`match: HostRegexp(`.*`)` catch-all；挂上述 middleware | BN 実測 web entrypoint 无 router → 404；catch-all 補上後所有 HTTP → 永久導向。與現有資源無衝突：whoami IngressRoute 挂 `websecure`（`platform/test-app/ingressroute.yaml` 核對） |
| `Service/web-redirect-blackhole`（ns traefik） | 无 selector 佔位 Service（无 endpoints） | IngressRoute 的 service 參考必须存在，否則 Traefik 停用該 router；redirect middleware 在到達後端前短路回应，後端永不被使用；deployment args 已含 `--providers.kubernetescrd.allowEmptyServices=true` |

`kustomization.yaml` 新增 `- redirect-https.yaml`（WORKPKG-DL 同時在編此 dir；本包僅 patch resources 清單一行，read-modify-write 最小修改）。

**離線驗證輸出（全部通過）**：

```console
$ kubectl kustomize platform/traefik/          # render 正確，含三个新物件
$ python3 jsonschema 驗證（repo 自帯 traefik-admin/middlewares-crd.yaml 之
  middlewares.traefik.io v1alpha1 openAPIV3Schema）
  Middleware redirect-to-https schema-valid: OK
$ kubectl apply --dry-run=client -f platform/traefik/redirect-https.yaml   # 通過
```

### 2.3 live 驗證：redirect（BN 未解項 4）— **通過**

前置確認：`kubectl get crd` → `middlewares.traefik.io`、`ingressroutes.traefik.io` 皆存在（traefik-admin 已装 CRD bundle）。

```console
$ kubectl apply -f platform/traefik/redirect-https.yaml
service/web-redirect-blackhole created
middleware.traefik.io/redirect-to-https created
ingressroute.traefik.io/web-to-https-redirect created

基線（apply 前）：curl -sI http://whoami.apps.hwyuan.uk/  → 404（與 BN 観測一致）

$ curl -sI http://whoami.apps.hwyuan.uk/
HTTP/1.1 308 Permanent Redirect
Location: https://whoami.apps.hwyuan.uk/

$ curl -sI http://foo.apps.hwyuan.uk/        → 308（萬用子網域同样生效）
$ curl -sk https://whoami.apps.hwyuan.uk/    → 200（HTTPS 無回归；HTML 正常）
```

**308 而非 301**：Traefik `redirectScheme` middleware `permanent: true` 的固定行為為 308（RFC 7538 Permanent Redirect，語意同 301 但保留 method／body）；官方推薦之 HTTP→HTTPS 机制（entrypoint redirection／redirectScheme）皆産生 308。`curl -L` 與瀏覽器對 308／301 跟隨行為一致。若必須字面 301 → 需改用 `RedirectRegex` middleware，其状态碼【不確定，未實測】，且官方文件明示 RedirectRegex 為字串替換、有已知限制（不推薦用于单纯 scheme 導向）。取捨見 §5.1。

### 2.4 ETP=Local 與客戶端 IP（BN 未解項 3）— **落地並驗證**

| 步骤 | 動作 | 結果 |
|---|---|---|
| 1. 基線 | ETP=Cluster；`curl -s https://api.ipify.org` | 本機真实出口 IP＝**140.245.120.154**；whoami `X-Real-Ip: 10.42.3.0`（cluster 内部 SNAT 産物，≠真实 IP）；TG 443 3/3 healthy |
| 2. ETP=Local | `kubectl -n traefik patch svc traefik -p '{"spec":{"externalTrafficPolicy":"Local"}}'` | TG 443：**2 healthy（172.31.0.41、172.31.30.184）／1 unhealthy（172.31.38.199，`Target.FailedHealthChecks`）**——與預測一致（該節點無 traefik pod，kube-proxy 丢包 → TCP 健康検査失敗）；服務仍 200 |
| 3. 但 IP 仍不对 | `curl … \| grep X-Real-Ip` | 変為 **172.31.24.190／172.31.12.197**（交替）——kube-proxy SNAT 已消除，但 NLB 自身在 SNAT |
| 4. ENI 鑑別 | `aws ec2 describe-network-interfaces --filters private-ip-address=…` | 两 IP 皆為 **NLB 自己的 ENI**（Description=`ELB net/hwyuan-apps-nlb/2afb41ee0a1b3723`、RequesterManaged=true、SG=NLB SG） |
| 5. 根因 | `aws elbv2 describe-target-group-attributes`（TG 443、TG 80） | **`preserve_client_ip.enabled=false`**（TCP TG 預設关闭）→ NLB 以自身 ENI 為來源 |
| 6. 修正 | `aws elbv2 modify-target-group-attributes --attributes Key=preserve_client_ip.enabled,Value=true`（TG 443 先測、TG 80 後跟） | TG 健康維持 2/3（**SG 无破損**：worker SG「自 NLB SG 允許 30091/30879」規則在 preserve 模式下仍匹配） |
| 7. 験収 | `curl -sk https://whoami… \| grep X-Real-Ip` ×5 | **5/5 皆 `140.245.120.154`**（真实客戶端 IP）。首測一次仍現 NLB ENI IP（屬性传播延遲【推定】，其後全部正常） |

 traefik pod 分布（実測）：`traefik-659f6dd6b5-626nz` @ ip-172-31-30-184（10.42.3.234）、`traefik-659f6dd6b5-k96nj` @ ip-172-31-0-41（10.42.1.238）——两 pod 异節點，故容量 2/3 而非 1/3。

**結論**：ETP=Local ＋ `preserve_client_ip.enabled=true` 組合 → Traefik 直見真实客戶端公網 IP（X-Real-Ip／X-Forwarded-For）。**BN 未解項 3 解除**。单独 ETP=Local 不充分（NLB 端仍 SNAT）。

### 2.5 鏈路核對（redirect 生效路徑，live 確認）

```
client → NLB listener TCP:80（passthrough，TG hwyuan-traefik-80，preserve_client_ip=true）
       → 工作節點 NodePort 30879 → Service traefik:80（web entrypoint，container :8000）
       → router web-to-https-redirect（catch-all）
       → middleware redirect-to-https → 308 Location: https://<Host>/
```

NLB 為 L4 TCP passthrough、不加 X-Forwarded 標头 → redirectScheme 依請求本身 scheme（http）判定，无「trusted proxy」問題。TG 健康検査為 TCP，不受 308 影響。

## 3. 執行記録與回滚

### 3.1 已執行变更（本包）

| 層 | 変更 | 指令 | 入版控？ |
|---|---|---|---|
| repo 檔 | `redirect-https.yaml` 新檔＋`kustomization.yaml` 一行 | 見 §2.2 | **是**（檔案就定位；該目錄非 git repo，無 commit 動作） |
| cluster | traefik svc `externalTrafficPolicy: Local` | `kubectl -n traefik patch svc traefik -p '{"spec":{"externalTrafficPolicy":"Local"}}'` | 否 |
| cloud | TG 443／80 `preserve_client_ip.enabled=true` | `aws elbv2 modify-target-group-attributes --region us-west-2 --target-group-arn <TG-ARN> --attributes Key=preserve_client_ip.enabled,Value=true` | 否 |

TG ARN：443＝`arn:aws:elasticloadbalancing:us-west-2:175827184138:targetgroup/hwyuan-traefik-443/9d87639d274837e8`；80＝`…/hwyuan-traefik-80/84407582fe9964f5`。

### 3.2 回滚指令（任一験収項退化時）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
# ETP 回滚（恢复 3/3 容量，但客戶端 IP 回到 SNAT 状态）
kubectl -n traefik patch svc traefik -p '{"spec":{"externalTrafficPolicy":"Cluster"}}'
# preserve_client_ip 回滚
aws elbv2 modify-target-group-attributes --region us-west-2 \
  --target-group-arn <TG-ARN> --attributes Key=preserve_client_ip.enabled,Value=false
# redirect 回滚（撤銷 catch-all，HTTP 回到 404）
kubectl -n traefik delete middleware redirect-to-https ingressroute web-to-https-redirect svc web-redirect-blackhole
```

### 3.3 持久化建議（後續工作包）

1. **ETP=Local 入 gitops**：Service 補 `externalTrafficPolicy: Local`（`values.yaml` service 段或 manifests render 産物）——注意 BN 未解項 5（values／manifests 不一致）需一併処理；否则下次 `kubectl apply -k` 可能覆盖回 Cluster（drift 風险）。
2. **TG 属性**：cloud 端状态、gitops 未覆蓋——建議記于 runbook（`lab/` 目录）；未来 LBC 化（ip target mode）時由 LBC 按其机制管理（BN 未解項 1）。
3. **Lab 重設即全部遺失**（BN 未解項 8）：NLB／TG／ACM／Route 53／本包 live 変更（ETP、TG 属性）重設後需重建＋重执行；repo 层（redirect-https.yaml）随 gitops 还在。

## 4. 方案評估

### 4.1 客戶端 IP 保留：ETP=Local vs 替代（BN 未解項 3；含 live 実測修正）

| 方案 | 机制 | 優 | 缺 | 判定 |
|---|---|---|---|---|
| **ETP=Local ＋ TG `preserve_client_ip=true`（已落地）** | kube-proxy 不 SNAT＋NLB 保留来源 IP | 一行 patch＋每 TG 一属性、无元件重啟；**実測 X-Real-Ip＝真实 IP（5/5）** | 无 pod 節點 target unhealthy（容量 2/3）；pod 重排需关注 TG 健康；两変更未入版控 | **採用** |
| 单独 ETP=Local | 仅 kube-proxy 不 SNAT | 同上（partial） | **実測不充分**：`preserve_client_ip=false` 時 NLB 以自身 ENI SNAT，客戶端 IP 仍不可見 | 单独不足 |
| NLB proxy protocol v2＋Traefik trustedIPs | TG `proxy_protocol_v2.enabled`＋Traefik entrypoint 解 PPv2 | 真实 IP 随 PPv2 標头传递（即使 NLB SNAT）；不受 ETP／pod 位置影響 | 需改 Traefik Deployment（重啟）＋trustedIPs 静態配置；変更多 | 備援 |
| LBC＋ip target mode | LBC 直接注册 **pod IP** 為 target、無 NodePort hop | 最 gitops 原生；順帶解决 EXTERNAL-IP `<pending>`（BN 未解項 1） | LBC 未安装：cluster 无 OIDC provider（IRSA 不可用）→ 属 1.6／1.2a 範疇 | 正式環境方向 |

### 4.2 ACM 憑證挂 NLB TLS termination（BN 未解項 2／任務 (c)）

前提事実：ACM 憑證 `e7a46fb9-d1de-441f-a24c-88de9a5eb9e8`（apps.hwyuan.uk＋SAN `*.apps.hwyuan.uk`，ISSUED）的**私鑰不可匯出** → 只能在 AWS 端（NLB／ALB／CloudFront）使用，**无法**直接配置進 Traefik。現況（live 確認）：NLB 443 為 TCP passthrough，TLS 由 Traefik 处理，憑證為 Traefik 預設自簽（curl 需 -k）。

| 方案 | 做法 | 優 | 缺／風险 |
|---|---|---|---|
| **A：NLB TLS termination＋ACM** | 443 listener 由 TCP 改 **TLS**（listener protocol 不可原地改 → 需删除重建，短暂中断）＋挂 ACM 憑證＋SSL policy（如 `ELBSecurityPolicy-TLS13-1-2-2021-06`） | 憑證 ACM 统一管理＋自動續期；用戶端見真憑證（不再自簽） | **後端变明文**：TG 指向 NodePort 30091 → Traefik `websecure` 為 TLS-only → 明文打进 TLS 埠失敗。需新增明文 entrypoint＋租戶 IngressRoute 改挂＋移除 router 層 TLS → **与 repo「TLS certificate 於租戶層定義」設計衝突**，属 1.6b 安全設計決策 |
| **B：維持 passthrough＋cluster 內憑證** | NLB 不动；cert-manager（或 Traefik 内建 ACME）向 Let's Encrypt 簽万用憑證：DNS-01（Route 53 验证）或 HTTP-01（經 NLB:80，与 redirect catch-all 交互【不確定】） | 端到端 TLS；**不动租戶層架构**；与现有 repo 設計一致 | 新增 cert-manager 元件；DNS-01 需 Route 53 授权（IAM／IRSA → Lab 可用静态鍵【不入版控】或 LabRole）；LE rate limit |
| **C：LBC 化＋service annotation** | LBC 安装后 Service 加 `aws-load-balancer-ssl-cert: <ACM arn>`（NLB ip target mode） | 最 gitops 原生；与 4.1 方案四同源 | 阻塞于 LBC 安装（無 OIDC／IRSA，BN 未解項 1）；後端明文問題同 A |

**建議**：
1. **短期（Lab）**：維持現狀（passthrough＋Traefik 預設憑證）。HTTPS 功能正常，自簽僅影响瀏覽器信任，Lab 可接受。
2. **需真憑證時**：優先 **B**（cert-manager＋LE DNS-01）——不动租戶層、端到端加密、与 repo 既有設計一致；A 仅在组织政策强制 ACM 管理憑證時採用，且须先定案 1.6b 明文 entrypoint 設計。
3. **正式環境**：C（LBC）一併解决 EXTERNAL-IP、客戶端 IP、憑證三件事，但依赖 OIDC／IRSA 前置（1．6／1．2a）。

## 5. 未解決事項

1. **308 vs 301（驗收文字差異）**：任務步骤 3 写「回 301」，実測為 **308**——Traefik `redirectScheme` permanent 的固定語意（RFC 7538，功能等價永久導向，`curl -L`／瀏覽器行为与 301 一致）。是否接受 308、或需改 RedirectRegex 取字面 301（【不確定】其状态碼、未実測、官方不推薦）——**待parent／評審确认**。
2. **ETP=Local 与 TG `preserve_client_ip` 未入版控**：live 状态（§3.1），Lab 重設或 Service 重 apply 即遺失／被覆盖；持久化路径見 §3.3。
3. **容量 2/3**：172.31.38.199 无 traefik pod → unhealthy（预期行为）。目前两 pod 异節點；若未来两 pod 同節點，容量降为 1/3 → 建議 podAntiAffinity／DaemonSet 硬化（BN 未解項 6 同源）。
4. **暫時性失效根因【不確定】**：15:10–15:20 全連不通、~15:24 自行恢復（同一 cluster、未重啟）——推定為憑證／session 更新或網路問題，未深查。
5. **ACME HTTP-01 与 redirect catch-all 交互【不確定】**：若未来走 §4.2 方案 B 之 HTTP-01（經 NLB:80），需実測 `/.well-known/acme-challenge/` 是否被 308 攔截；若被攔截補 path 排除或 Priority router。DNS-01 路線无此問題。
6. **repo 既存不一致未動**（BN 未解項 5／6）：`values.yaml` 與 `manifests.yaml` 落差、test-app `runAsNonRoot` bug、grpc-example 無效規則——本包范围仅 middleware＋svc／TG，未改。
7. **并発編集風险**：WORKPKG-DL 同時在 `platform/traefik/` 作業；本包對 `kustomization.yaml` 仅新增一行 resource（patch 前重読確認）。`hwyuan-gitops/` 非 git repository（實測），repo 檔变更以檔案形式就位，由parent 的同步机制處理。
8. **NLB／TG ARN 時效**：本報告所引 ARN 為 hiện 值；Lab 重設後重建必変 → 執行時以 `aws elbv2 describe-target-groups` 実際値替換。
