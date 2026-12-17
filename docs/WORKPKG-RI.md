# WORKPKG-RI — 把 Cloud 介紹網站公開上線（RD 審計 P0）

- 日期：2026-12-17（CST）
- 任務來源：RD 審計（WORKPKG-RD.md）P0 缺口「cloud.hwyuan.uk 無 DNS、無 ingress」
- 验收标准：`http://cloud.hwyuan.uk/` 回 200；（加分）site-demo 建 host `cloud.apps.hwyuan.uk` 的 ingress
- 约束遵守：未改 STATUS-MATRIX.md；未碰 TLS secret / cert-manager（RH1 施工中）；未刪除任何資源；本文件與日志不含任何 token 值

## 0. 結論（TL;DR）

| 項目 | 狀態 |
|---|---|
| `http://cloud.hwyuan.uk/` | ✅ **200**（10,519 bytes，title「hwyuan Cloud｜把 Docker 映像變成網址」，0.44s） |
| `http://cloud.hwyuan.uk/architecture.html` | ✅ 200 |
| `https://cloud.apps.hwyuan.uk/` | ✅ 200（traefik 預設憑證，需 `-k`；正式憑證待 RH1） |
| RD 原提案「CNAME → S3 website endpoint」 | ❌ **實測不可行**（NoSuchBucket，見 §1），已改道 NLB＋traefik |

## 1. 为什么原提案（CNAME → S3 website endpoint）不可行

實測證據（2026-12-17 01:0x CST）：

1. bucket `hwyuan-site-ky-175827184138`（us-west-2）的 website endpoint 直連本身正常：
   `http://hwyuan-site-ky-175827184138.s3-website-us-west-2.amazonaws.com/` → 200。
2. 先在 Cloudflare 建了任務指定的 CNAME：`cloud.hwyuan.uk` → 该 website endpoint
   （record id `d7d26af2db7285506c993184173cb246`，proxied=false，TTL 300）。DNS 解析正確，
   但 `http://cloud.hwyuan.uk/` → **404**，S3 錯誤本体：
   `NoSuchBucket — The specified bucket does not exist（BucketName: cloud.hwyuan.uk）`。
3. 對照實驗（同一個 website endpoint IP `52.92.153.131`）：
   - `Host: hwyuan-site-ky-175827184138.s3-website-us-west-2.amazonaws.com` → 200
   - `Host: cloud.hwyuan.uk` → 404 NoSuchBucket

**根因**：S3 website endpoint 以 HTTP `Host` header 辨識 bucket；自訂網域 CNAME 過去後
Host 變成 `cloud.hwyuan.uk`，S3 找不到同名 bucket。這是 S3 網站端點的固有限制，
**任何 DNS 設定（含關 proxy）都救不了**。S3 website 要支援自訂網域只能前面掛
CloudFront（即 `hwyuan-site/terraform/main.tf` 的正式設計：私有 bucket＋OAC＋ACM），
但目前憑證下 `cloudfront:*` API 被拒（見 §4），此路暫不可行。

**處置**：該 CNAME record 保留（id 同上），content 已改指 NLB（見 §2）；
S3 bucket 依「不得刪除」規則留存，其 website endpoint 仍是可直連的備份內容源（200）。

## 2. 实际做法（上線架構）

```
client ── Cloudflare DNS（zone hwyuan.uk, 9e29dba065c1687ac5da88dca57c0ff2）
  cloud.hwyuan.uk      CNAME → hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com（proxied=false, TTL 300）
  *.apps.hwyuan.uk     萬用 A alias → 同一 NLB（Route53 zone Z02622313PJERHS2R12NW，既有，未改）
        │
        ▼
  hwyuan-apps-nlb（NLB，TCP:80 → TG hwyuan-traefik-80 → NodePort 30879；TCP:443 → 30091）
        │
        ▼
  traefik（ns traefik）依 Host 路由：
    Host(cloud.hwyuan.uk)      → IngressRoute hwyuan-site-cloud（web entrypoint）      → svc hwyuan-site:80
    Host(cloud.apps.hwyuan.uk) → IngressRoute hwyuan-site-cloud-apps（websecure）      → svc hwyuan-site:80
        │
        ▼
  svc hwyuan-site（ns site-demo，NodePort 30082，nginx:1.27-alpine，ConfigMap hwyuan-site 同一份內容）
```

### 2.1 DNS 变更（Cloudflare API，token 只用不印）

- PUT record `d7d26af2db7285506c993184173cb246`：
  content 由 `hwyuan-site-ky-175827184138.s3-website-us-west-2.amazonaws.com`
  改為 `hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`；
  型別 CNAME、TTL 300、proxied=false 維持；comment 更新为「RI: hwyuan-site via apps NLB + traefik; S3 website CNAME 不可行见 WORKPKG-RI.md」。
- 讀回確認＋`dig @1.1.1.1 / @8.8.8.8` 確認 propagates（解析到 NLB IP 54.149.126.20、32.184.216.21）。
- 若需 revert 回 S3 指向：PUT 同一 record 改回 website endpoint——但會回到 §1 的 404，不建議。

### 2.2 K8s 变更（ns site-demo，manifest：`lab/site/ingress.yaml`）

新增两条 **Traefik IngressRoute**（`traefik.io/v1alpha1`）：

| 名称 | entryPoint | match | backend |
|---|---|---|---|
| `hwyuan-site-cloud` | `web`（:8000→NLB:80） | ``Host(`cloud.hwyuan.uk`)`` | svc `hwyuan-site`:80 |
| `hwyuan-site-cloud-apps` | `websecure`（:8443→NLB:443） | ``Host(`cloud.apps.hwyuan.uk`)`` | svc `hwyuan-site`:80 |

設計说明：

- **为什么是 IngressRoute 而不是 Ingress**：集群正在安裝 AWS Load Balancer Controller，
  其 validating webhook `vingress.elbv2.k8s.aws` 後端 service 無 endpoints，
  所有 `networking.k8s.io/v1 Ingress` 建立都被擋（InternalError: failed calling webhook）。
  IngressRoute CRD 不走該 webhook；任務明示「Ingress/IngressRoute」皆可。
  ALB controller 装好後若要轉 Ingress 格式，規則可原样移植。
- **web entrypoint 與平台 redirect 政策的關係**：traefik 有 catch-all IngressRoute
  `traefik/web-to-https-redirect`（`HostRegexp(`.*`)` → 301 https，含 blackhole service）。
  精確 `Host(...)` 規則優先級高於该 catch-all，實測 `cloud.hwyuan.uk` 的 HTTP 請求
  直接进网站（200）而非 301。这是**故意**的 HTTP 例外：任務验收标准就是 http 200，
  且原提案（S3 website）本来只有 HTTP。`cloud.apps.hwyuan.uk` 则跟随平台政策
  （http → 301 → https，實測 301 正常）。
- **TLS**：依约束未加 `tls` 段、未建/改 secret、未碰 cert-manager。websecure rule
  暂用 traefik 預設憑證（TLS 交握實測 OK）。`*.apps.hwyuan.uk` 的 ACM 憑證
  （us-east-1 `db08fb51-1719-4fd7-a786-e4e0e57ba3df`，ISSUED）尚未接到 traefik，
  待 RH1 TLS 修复完成后由其机制接手（见 §5）。

### 2.3 环境修复（过程中必要的前置）

- **SSM tunnel**：原 tunnel 程序虽在但 API 不通；因凭證問題 `ssm:StartSession` 被拒
  （見 §4），凭證修復後 `lab/ssm-k8s-tunnel.sh restart` 成功，kube API 恢复（5 nodes Ready）。

## 3. 验证记录（2026-12-17 01:2x CST，全部實測）

```
dig +short cloud.hwyuan.uk @1.1.1.1   → hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com.
                                         54.149.126.20 / 32.184.216.21（@8.8.8.8 同）
curl http://cloud.hwyuan.uk/          → 200，10519 bytes，0.44s
                                         <title>hwyuan Cloud｜把 Docker 映像變成網址
curl http://cloud.hwyuan.uk/architecture.html → 200
curl https://cloud.apps.hwyuan.uk/    → 200，10519 bytes（預設憑證，需 -k）
curl http://cloud.apps.hwyuan.uk/     → 301 → https://cloud.apps.hwyuan.uk/（平台 catch-all，预期内）
NLB TG health（80 与 443）            → 2/4 healthy：172.31.6.23（kvm）、172.31.38.199（worker-1）；
                                         172.31.0.41（worker-3）、172.31.30.184（worker-2）unhealthy（§5）
```

## 4. 凭證事故（voc-cancel-cred）与修复

- 任務開始時 `AWS_PROFILE=hwyuan` 的凭證虽 STS 有效，但 s3／ec2／ssm／route53／
  secretsmanager 全部被 `policy/voc-cancel-cred`（explicit deny）拒；首次 `awslab-sync` 无效。
- 01:07 `~/.local/state/awsacademy/creds.json` 被自动刷新（新凭證到期 05:06）后，
  重跑 `awslab-sync` → **全部权限恢复**（ec2/s3/route53/elbv2/acm/ssm 均可用）。
- 但 `cloudfront:ListDistributions` 在凭證修復後仍被拒（"no identity-based policy allows"，
  非 voc-cancel-cred）→ CloudFront 路线（terraform 正式设计）目前凭證下不可行；
  ACM **读**允许（可列到 apps/console 两张 ISSUED 凭證）。
- **经验**：遇 voc-cancel-cred deny 先看 creds.json 的 mtime／expiration，
  等自动刷新或手动触发后再 `awslab-sync`，不要急着判死。
- Cloudflare token 全程只用不印；本機副本 `~/.config/hwyuan/cloudflare.env`（chmod 600）；
  过程中暂存的 `/tmp/.cf_token_ri` 已于任务结束删除。

## 5. 观察到的异常／遗留事项

1. **worker-2／worker-3 的 NodePort 异常**（非本包造成，任务开始时即存在）：
   `172.31.30.184`（worker-2）、`172.31.0.41`（worker-3）上 NodePort 30879/30091
   从 VPC 内部（control node）curl 即 CONNECT-FAIL，NLB health check `Target.FailedHealthChecks`；
   两节点 kube-proxy pod 虽 Running（且 4–6 分钟前刚重启过）但规则疑似未下发。
   当前 2/4 healthy targets 足以服务，不阻碍本包验收；建议另包查 kube-proxy logs／
   DiskPressure（SITE-STATE.md 曾记录 DiskPressure 抖动）。
2. **cloud.apps.hwyuan.uk 的正式凭證**：目前 traefik 預設憑證（浏览器警告）。
   ACM `*.apps.hwyuan.uk` 凭證已 ISSUED 但未接上 traefik；依约束本包未碰 TLS，
   待 RH1 完成后接手。接手前 https 需 `-k` 或匯入預設 CA。
3. **cloud.hwyuan.uk 无凭證** → 只有 HTTP（验收标准即 HTTP 200，已达成）。
   若要 HTTPS：需 ACM 凭證（cloud.hwyuan.uk 不在现有两张凭證的网域范围）＋
   挂到 traefik websecure 或改走 CloudFront。
4. **回归正式设计的路线**（未来、需先解凭證）：apply `hwyuan-site/terraform`
   （私有 bucket＋CloudFront OAC＋ACM，需 cloudfront/acm/iam 写权限）→
   Cloudflare CNAME 改指 distribution domain → 可把现存的公开读 KY bucket
   回收（依不得删除规则，本包未动）。
5. **ALB controller webhook 目前挡所有 Ingress 建立**——其他包若需建 Ingress 会踩到；
   等其安装完成，或续用 IngressRoute。
6. `lab/SITE-STATE.md`、`lab/DNS-CLOUDFLARE.md` 未更新（不在本包范围）；
   DNS 现况以本文件 §2.1 与 Cloudflare API 读回为准。

## 6. 变更资源清单

| 资源 | 动作 |
|---|---|
| Cloudflare DNS record `d7d26af2db7285506c993184173cb246` | 新建（本包）→ 改指 NLB（原指 S3 website endpoint） |
| `site-demo/IngressRoute hwyuan-site-cloud` | 新建 |
| `site-demo/IngressRoute hwyuan-site-cloud-apps` | 新建 |
| `lab/site/ingress.yaml` | 新建（manifest） |
| `docs/WORKPKG-RI.md` | 新建（本文件） |
| S3 bucket／NLB／ALB／traefik 配置／TLS secrets／cert-manager／STATUS-MATRIX.md | **未动** |