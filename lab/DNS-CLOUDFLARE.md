# DNS 現況：Cloudflare 主 zona ＋ Route 53 子網域委派（2026-12-16）

- Cloudflare zone：`hwyuan.uk`，id `9e29dba065c1687ac5da88dca57c0ff2`，DNSSEC **active**（ECDSAP256）
- 記錄總數：**32**（原有 18 ＋ 委派 NS 12 ＋ ACM 驗證 CNAME 2）
- AWS 帳號：175827184138，Profile `hwyuan`
- Token 位置：本機 `/home/ubuntu/.config/hwyuan/cloudflare.env`（chmod 600）；
  AWS 端 `secretsmanager:hwyuan/cloudflare-dns-token`
  （arn:aws:secretsmanager:us-west-2:175827184138:secret:hwyuan/cloudflare-dns-token-2IKoQ2）。
  **任何文件／日志不得含 token 值。**

## 委派架構（0.14）

`hwyuan.uk` 由 Cloudflare 權威解析；三個子網域委派給 Route 53：

| 子網域 | Route 53 Zone ID | 用途（規劃） |
|---|---|---|
| apps.hwyuan.uk | `Z02622313PJERHS2R12NW` | 租戶應用（1.7 萬用 ALIAS → NLB） |
| tcp.hwyuan.uk | `Z023188618NBGYXDCXUFP` | TCP 入口 |
| node.hwyuan.uk | `Z02644682AXFO1VE8B3Y1` | 節點層 |

Cloudflare 內每子網域 4 筆 NS（TTL 300）指向 Route 53 名稱伺服器：

```
apps.hwyuan.uk  NS ns-1520.awsdns-62.org. / ns-466.awsdns-58.com. / ns-1789.awsdns-31.co.uk. / ns-866.awsdns-44.net.
tcp.hwyuan.uk   NS ns-826.awsdns-39.net. / ns-1197.awsdns-21.org. / ns-43.awsdns-05.com. / ns-2021.awsdns-60.co.uk.
node.hwyuan.uk  NS ns-392.awsdns-49.com. / ns-1572.awsdns-04.co.uk. / ns-884.awsdns-46.net. / ns-1359.awsdns-41.org.
```

驗証（2026-12-16，@1.1.1.1）：三子網域 `dig NS` 均回上表 Route 53 NS；
直接打 `ns-1520.awsdns-62.org` 查 apps.hwyuan.uk NS 也正確回答；
既有記錄（code→140.245.120.154、MX/SPF/DKIM/Email Routing）零改動、解析正常；
DNSSEC 下委派解析 NOERROR（子 zone 未簽名、無 DS，合法）。

## ACM 憑證（0.14a，us-east-1，DNS 驗證）

| 憑證 | ARN | 網域 | 狀態 |
|---|---|---|---|
| apps | `…:certificate/db08fb51-1719-4fd7-a786-e4e0e57ba3df` | apps.hwyuan.uk＋`*.apps.hwyuan.uk` | ISSUED（自動續約） |
| console | `…:certificate/6645a6f3-af69-479e-9c27-0afb0f0d2825` | console.hwyuan.uk＋admin.hwyuan.uk | ISSUED（自動續約） |

驗證記錄位置：

- apps（含 wildcard）：Route 53 `Z02622313PJERHS2R12NW` 內
  `_b9f6f039c7de1985599dd8cbee9621f6.apps` CNAME → `_8286fba3aa74000da95f72c997f9f533.wzccmgtwzk.acm-validations.aws.`
- console：Cloudflare `_4adcf37bdce4c2ab20902209b7f62844.console` CNAME → `_720c33117be1c308579f91b2024ea4aa.wzccmgtwzk.acm-validations.aws.`（proxied=false）
- admin：Cloudflare `_975f8eac055a75ffbc33d9bd01e0b4ed.admin` CNAME → `_d35fca4ae156a2ca1c9d582be825eb88.wzccmgtwzk.acm-validations.aws.`（proxied=false）

## 已知缺口（未完成）

1. **console／admin → ALB 的 CNAME 未建**：ALB（1.6）尚不存在；建好後在
   Cloudflare 補 `console`、`admin` 指向同一 ALB、proxied=false。
2. **憑證區域**：現有两張在 us-east-1。ALB 憑證需與 ALB 同區；若 ALB 在
   us-west-2 需另建。apps 憑證若掛 NLB/ALB 同理。
3. Route 53 三 zone 尚無任何記錄（等 NLB ALIAS 等回填）。
4. 資源都在 Learner Lab 帳號，labs 重置即消失。

## 常用檢查指令

```bash
export AWS_PROFILE=hwyuan
dig NS apps.hwyuan.uk @1.1.1.1 +short
dig NS tcp.hwyuan.uk @1.1.1.1 +short
dig NS node.hwyuan.uk @1.1.1.1 +short
dig code.hwyuan.uk @1.1.1.1 +short          # 既有記錄 still alive
aws route53 list-hosted-zones --query 'HostedZones[].Name'
aws acm list-certificates --region us-east-1 --query 'CertificateSummaryList[].DomainName'
# Cloudflare 記錄清單（token 不印出）：
# curl -s -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
#   "https://api.cloudflare.com/client/v4/zones/9e29dba065c1687ac5da88dca57c0ff2/dns_records?per_page=100" | jq '.result_info.count'
```
