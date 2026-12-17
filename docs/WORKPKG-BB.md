# WORKPKG-BB — 0.14 Cloudflare→Route 53 委派（3 子網域）＋0.14a ACM 憑證與 DNS 驗證

日期：2026-12-16（13:23–13:40 CST／05:23–05:40 UTC）
執行者：Hermes subagent（工作包 BB）
帳號：175827184138，Profile `hwyuan`；ACM 於 us-east-1，Route 53 為 global。
詳細操作與現況見 `lab/DNS-CLOUDFLARE.md`。

## 路徑決策

**直接用 AWS CLI＋Cloudflare API，未走 `hwyuan-infra/terraform/dns/` 模組。**
原因：

1. 模組設計是「單一根網域 zone＋registrar 級委派」（`dns` 子網域 NS 記錄），
   與 0.14 DoD 要求的「apps／tcp／node 三個子網域各自的 NS 委派」不符。
2. 模組無 state backend、未 apply；Lab 憑證環境下 CLI 建資源＋記錄 id 較可控。
3. 任務明確允許「直接用 aws cli 與 Cloudflare API（後者更可控）」。

模組保留未動（READ ONLY），後續若要收編為 Terraform 管理，需先改模組支援
多 zone 委派並 import 本次建立的資源（见下「未解決事項」）。

## 0.14 Route 53 hosted zone ×3（已建立）

| 子網域 | Zone ID | Route 53 名稱伺服器 |
|---|---|---|
| apps.hwyuan.uk | `Z02622313PJERHS2R12NW` | ns-1520.awsdns-62.org、ns-466.awsdns-58.com、ns-1789.awsdns-31.co.uk、ns-866.awsdns-44.net |
| tcp.hwyuan.uk | `Z023188618NBGYXDCXUFP` | ns-826.awsdns-39.net、ns-1197.awsdns-21.org、ns-43.awsdns-05.com、ns-2021.awsdns-60.co.uk |
| node.hwyuan.uk | `Z02644682AXFO1VE8B3Y1` | ns-392.awsdns-49.com、ns-1572.awsdns-04.co.uk、ns-884.awsdns-46.net、ns-1359.awsdns-41.org |

Cloudflare `hwyuan.uk` zone（id `9e29dba065c1687ac5da88dca57c0ff2`）內新增
12 筆 NS 記錄（每子網域 4 筆，TTL 300，全部 API `success=true`）。

### 驗証（實際輸出摘要）

```
# Cloudflare 記錄數：before 18 → after NS 18+12=30 → 最終 30+2(ACM CNAME)=32
# 既有 18 筆零改動：comm -23 cf-before.tsv cf-after.tsv | wc -l → 0

$ dig NS apps.hwyuan.uk @1.1.1.1 +short
ns-1520.awsdns-62.org.
ns-1789.awsdns-31.co.uk.
ns-466.awsdns-58.com.
ns-866.awsdns-44.net.
$ dig NS tcp.hwyuan.uk @1.1.1.1 +short   # 同回 tcp zone 的 4 筆 Route53 NS
$ dig NS node.hwyuan.uk @1.1.1.1 +short  # 同回 node zone 的 4 筆 Route53 NS

# 委派端到端：直接打 Route 53 NS 也正確回答
$ dig NS apps.hwyuan.uk @ns-1520.awsdns-62.org +short
ns-1520.awsdns-62.org. …（4 筆）

# 既有記錄不受影響
$ dig code.hwyuan.uk @1.1.1.1 +short   → 140.245.120.154
$ dig MX hwyuan.uk @1.1.1.1 +short     → route1/2/3.mx.cloudflare.net.（Email Routing 仍在）

# DNSSEC：zone 狀態 active，委派未造成解析失敗
$ dig apps.hwyuan.uk NS @1.1.1.1        → status: NOERROR（+dnssec 同 NOERROR）
$ dig code.hwyuan.uk A @1.1.1.1         → status: NOERROR
```

DNSSEC 備註：Cloudflare 對 zone 內所有記錄（含新 NS 委派）自動簽名；
Route 53 子 zone 未簽名、無 DS 記錄，屬「父簽名、子不簽」的合法委派，
1.1.1.1 解析全部 NOERROR，无失敗。

## 0.14a ACM 憑證（us-east-1，DNS 驗證，两張均 ISSUED）

| 憑證 | ARN | 網域 | 狀態 | 有效期 |
|---|---|---|---|---|
| apps | `arn:aws:acm:us-east-1:175827184138:certificate/db08fb51-1719-4fd7-a786-e4e0e57ba3df` | apps.hwyuan.uk＋SAN `*.apps.hwyuan.uk` | **ISSUED** | 2026-12-16 → 2027-07-02（ACM 自動續約） |
| console | `arn:aws:acm:us-east-1:175827184138:certificate/6645a6f3-af69-479e-9c27-0afb0f0d2825` | console.hwyuan.uk＋SAN admin.hwyuan.uk | **ISSUED** | 2026-12-16 → 2027-07-02（ACM 自動續約） |

RSA-2048。驗證記錄：

- `*.apps`／`apps` 驗證 CNAME 寫入 **Route 53** apps zone（`Z02622313PJERHS2R12NW`）：
  `_b9f6f039c7de1985599dd8cbee9621f6.apps` CNAME
  `_8286fba3aa74000da95f72c997f9f533.wzccmgtwzk.acm-validations.aws.` TTL 60，
  change `C03577401D08WC0EVCV2T` INSYNC。符合 DoD「*.apps.hwyuan.uk 驗證記錄寫入 Route 53」。
- `console`／`admin` 驗證 CNAME 寫入 **Cloudflare**（僅 DNS，proxied=false，TTL 60）：
  - `_4adcf37bdce4c2ab20902209b7f62844.console` → `_720c33117be1c308579f91b2024ea4aa.wzccmgtwzk.acm-validations.aws.`
  - `_975f8eac055a75ffbc33d9bd01e0b4ed.admin` → `_d35fca4ae156a2ca1c9d582be825eb88.wzccmgtwzk.acm-validations.aws.`

三筆驗證 CNAME 均可解析（dig 回 acm-validations.aws 目標）；兩張憑證從
PENDING_VALIDATION 到 ISSUED 約 1 分鐘。

## 附加：Cloudflare token 存 Secrets Manager（DoD 要求，已完成）

- Secret 名稱 `hwyuan/cloudflare-dns-token`
- ARN `arn:aws:secretsmanager:us-west-2:175827184138:secret:hwyuan/cloudflare-dns-token-2IKoQ2`
- 值＝原本 `/home/ubuntu/.config/hwyuan/cloudflare.env` 的 token；**全程未打印、未寫入任何 repo 檔案**（日志遮 [REDACTED]）。
- 注意：Learner Lab 帳號撤銷後此 secret 一併消失，不構成永久保存。

## 未解決事項

1. **ALB 不存在（1.6／0.14a 下游）**：DoD 的「Cloudflare 上 console、admin 的
   CNAME 指向同一台 ALB、Proxy 僅 DNS」無法完成——ALB 尚未建立。本包只完成
   「驗證 CNAME 寫入 Cloudflare（僅 DNS）」與憑證簽發。ALB 建好後需補：
   `console`／`admin` A/CNAME → ALB（proxied=false）。
2. **憑證區域**：两張憑證依任務指示建於 us-east-1。**ALB 憑證必須與 ALB 同區域**；
   若 console/admin 的 ALB 建在 us-west-2，需另建 us-west-2 憑證（或 ALB 改 us-east-1）。
   【不確定】最終 ALB 區域尚未決定（0.2 Region 決策）。apps 憑證同理：若
   Traefik NLB／ALB 在 us-west-2，需对应区域憑證；us-east-1 這張比較适用于
   CloudFront／Global Accelerator 场景。
3. **Terraform 收編**：本次資源為 CLI 建立，`terraform/dns/` 模組未含三子網域委派
   寫法；若要 IaC 化需改模組（多 zone for_each＋子網域 NS 記錄）並 import。
4. Route 53 三個 zone 目前是空的（無記錄），等 1.5 NLB／1.7 萬用 ALIAS 回填。
5. Learner Lab 期限：zone／憑證／secret 都在 Lab 帳號內，labs 重置會全部消失；
   `awslab-sync` 可續憑證但資源不保留。【不確定】是否已有永久帳號移轉計畫。

## 指令足跡（可重跑）

```bash
export AWS_PROFILE=hwyuan
# zone
aws route53 create-hosted-zone --name apps.hwyuan.uk --caller-reference <ref>   # tcp/node 同款
# Cloudflare NS（token 從 cloudflare.env source，不印出）
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  --data '{"type":"NS","name":"apps.hwyuan.uk","content":"<ns>","ttl":300}' \
  https://api.cloudflare.com/client/v4/zones/9e29dba065c1687ac5da88dca57c0ff2/dns_records
# ACM
aws acm request-certificate --region us-east-1 --domain-name apps.hwyuan.uk \
  --subject-alternative-names '*.apps.hwyuan.uk' --validation-method DNS
aws route53 change-resource-record-sets --hosted-zone-id Z02622313PJERHS2R12NW --change-batch file://...
```
