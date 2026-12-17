# WORKPKG-RH2：grafana.hwyuan.uk TLS 憑證修復

日期：2026-12-17（台北）｜執行者：Hermes sub-agent｜Account：175827184138（us-west-2）

## 根因（RB 判定，本包確認）

- `hwyuan-console-alb`（`hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com`）443 listener 原掛 ACM 憑證
  `54809079-db45-416d-809a-f188e07d23db`，**只含 `console.hwyuan.uk`、無 SAN** →
  `grafana.hwyuan.uk`（CNAME → 同一 ALB）TLS handshake 失敗（curl 000）。
- DNS／ALB rule／ingress／backend 皆正常；問題純在憑證。

## 做了什麼

1. **新開 ACM 憑證（DNS 驗證）**
   - 第一張 `c42d297c-729d-4aa4-9bcc-ef55c0c150f7`：只含 `grafana.hwyuan.uk`，已 ISSUED，
     但掛 listener 時撞到 Lab 限制 **`TooManyCertificates`：listener 最多 1 張憑證**（不支援 SNI 多張）→ 此張未使用、保留未刪。
   - 改為申請**雙 domain 憑證** `83f82fee-7da8-4fa6-ab20-a332a79bbccc`：
     `console.hwyuan.uk`（CN）＋ SAN `grafana.hwyuan.uk`，一张覆蓋兩個 host。
2. **Cloudflare DNS 驗證**（zone `hwyuan.uk`，id `9e29dba065c1687ac5da88dca57c0ff2`，token 取自 Secrets Manager `hwyuan/cloudflare-dns-token`，未印出）
   - `_38dc4a2ca3aeeac86dd19ffe74177735.grafana` CNAME → `_14e3afb3...acm-validations.aws.`（新建，record id `4a05b519592d652f799e4eeee75eed46`，proxied=false）。
   - `_4adcf37bdce4c2ab20902209b7f62844.console` CNAME：Cloudflare 回報已存在（ACM 對同 domain 重用同一組驗證記錄），值相同，无需重建。
   - 狀態轮询约 30 秒後 → **ISSUED**。
3. **掛上 ALB**：`modify-listener` 將 443 listener 憑證**整組替換**為新憑證
   （原 console-only 憑證已含在新憑證 SAN 内，console 不受影響）。

## 途中攔卡：Lab session 過期（順帶修復）

- `modify-listener` 一度回 `voc-cancel-cred` explicit deny → 检查发现 STS token 已過期
  （creds.json expiration 17:00:21 UTC，恰好在此刻過期）。
- 依 WORKPKG-DK 流程：Vocareum `status` → **stopped** → `startaws` → ready →
  `getaws` 取新 STS 憑證寫回 `~/.local/state/awsacademy/creds.json`（0600，未印金鑰）→ `awslab-sync`。
- 注意：Lab 重启後 EC2 instances 可能为 stopped（公網 IP 会換）；本包验收不需要（ALB backend 正常responding），
  集群恢复另按 RECOVERY／WORKPKG-DK 流程处理，**不在 RH2 范围**。

## 驗證結果（2026-12-16 17:13 UTC）

| 检查 | 结果 |
|---|---|
| `curl -sI https://grafana.hwyuan.uk` | **HTTP/2 302**（`location: /login`），不再 TLS 錯誤 ✅ |
| `curl -sI https://console.hwyuan.uk` | **HTTP/2 200**（换证後无回归）✅ |
| openssl SNI `grafana.hwyuan.uk` | SAN = `console.hwyuan.uk, grafana.hwyuan.uk`，notAfter 2027-07-02 ✅ |
| openssl SNI `console.hwyuan.uk` | 同一张新凭証 ✅ |

## 改了哪些资源／档

- AWS：ACM 新凭証 ×2（1 使用、1 保留）；ALB 443 listener 凭証替换。
- Cloudflare：新增 1 条 DNS-only CNAME（ACM 验证用）。
- 本地：`~/.local/state/awsacademy/creds.json`（凭證刷新，0600）、`~/.aws/credentials [hwyuan]`（awslab-sync）；本文件。
- 未改 STATUS-MATRIX.md；未写入任何金鑰。

## 遗留事项

1. 旧凭証 `54809079-...`（console-only）与 `c42d297c-...`（grafana-only）仍 ISSUED 但未使用；ACM 免费，可留可删。
2. Lab session 刚重启，EC2 instances 若为 stopped，需另包 start-instances + kubeconfig/tls-san 更新（见 skill `aws-learner-lab`）。
3. STS token 有效期约 1 小时（本次实测），到期后会再现 `voc-cancel-cred`；刷新流程同 WORKPKG-DK §前置事故。
