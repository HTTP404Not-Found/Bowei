# WORKPKG-NB — 1.6／1.6a／1.6b 現況對照（跨目錄／AWS 唯讀稽核）

> 日期：2026-12-16（18:15–18:30 CST）。帳號 175827184138、Profile `hwyuan`、region us-west-2。
> 性質：**唯讀稽核＋本檔**。未改 `STATUS-MATRIX.md`、未改任何 AWS／集群資源、未寫入任何金鑰。
> 比對來源：STATUS-MATRIX 1.6／1.6a／1.6b 三列（第八版）＋ WORKPKG-BB、BH、BY、CA、EG、EO、HB、JW、MP、MC。
> 方法：live curl／dig／openssl／aws CLI（describe／get，唯讀）／kubectl get（唯讀）逐項重驗。

## 一、結論摘要

| 任務 | 矩陣現況 | 本包裁決 | 一句話理由 |
|---|---|---|---|
| 1.6 console ALB＋WAF | 部分 | **維持「部分」（主鏈路更強，但 DoD 三子項未達）** | ALB＋WAF＋ACM＋301 全 live 復驗通過、TG 已扩至 4/4 healthy；但流量仍 ALB→NodePort 30090 直連（未經 Traefik console entrypoint）、`/admin*` 路徑未拒（實測 200）、租戶 Host 經 ALB 未拒（實測 200） |
| 1.6a admin HTTPS 登入 | 部分 | **維持「部分」（302 驗收成立、端對端未達）** | admin rule authenticate-cognito→forward live 復驗 302 成立、TG 2/4 healthy（ETP=Local 預期）、Cognito domain 存在；但 Traefik-admin hostNetwork:8443 未部署、登入端對端未測、租戶帳號拒登未測 |
| 1.6b 反向代理安全 | 部分 | **維持「部分」（middleware 在、未攔截）** | 9 支 middleware live 存在（含 BY 之 5 支＋CA 之 admin 3 支＋redirect-to-https）；但 console 回應headers live 實測**無 HSTS／CSP／X-Frame**（流量未经 Traefik）、dashboard/ping 未验、securityheaders 檢查未做 |

三列均**不建議升「完成」**；建議升等文字見 §五（僅供 owner 採納，本包未寫入矩陣）。

## 二、live 重驗證據（本包實測，2026-12-16 18:19–18:25 CST）

### 2.1 1.6 主鏈路（通過）

- `curl -sI https://console.hwyuan.uk` → **HTTP/2 200**（Next.js prerender、x-nextjs-cache HIT）。
- `curl -sI http://console.hwyuan.uk` → **301**（server: awselb/2.0）→ HTTPS。
- WAF 攔截：`https://console.hwyuan.uk/?x=<script>alert(1)</script>` → **403**（CommonRuleSet 命中，與 BH 一致）。
- WAF ACL 存在：`list-web-acls` → `hwyuan-console-waf`（25c70cec-…，與 BH 同 ARN）。
- DNS：`console`／`admin` CNAME → `hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com`（與 BB／BH 記錄一致）。
- **TG 健康（较 BH 之 3/3 已擴）**：`hwyuan-console-tg-http` 4 targets **全 healthy**：172.31.0.41／30.184／38.199／**6.23**（新節點 worker-kvm，JW 已注册，與 MP 2.2 一致）。

### 2.2 1.6 DoD 缺口（實測）

- **未经 Traefik**：console 流量路徑仍是 ALB→NodePort 30090 直連 frontend（BY／BH 記錄，本包未變）；DoD「ALB→工作節點 Traefik console entrypoint→console」未達。traefik LB service 仍 `<pending>`（live 復驗）。
- **`/admin*` 未拒**：`https://console.hwyuan.uk/admin` → **200**（非拒絕）；`/api/v1/admin/x` → 404（app 層 404，非 proxy 層拒絕規則）。DoD「ALB listener 規則與 Traefik 都拒絕 `/admin*`、`/api/v1/admin/*`」两層皆未實作（目前只有 admin **主機名**隔離）。
- **租戶子網域未拒**：以 `Host: foo.apps.hwyuan.uk` 打 ALB DNS → **200**（default forward 吸收）。DoD「租戶子網域無法經 ALB 存取 console」未達（需 host-header 白名單或 default-action 改 403）。
- `/api/*` 去前綴轉 portal-api：MP 實測 `/api/` 308→200 JSON（backend v5），但此為 frontend／app 層路由，**非 DoD 所述 Traefik 去前綴**；Traefik 不在路徑上，此子項記「替代實作、未達原意」。

### 2.3 1.6a（302 驗收成立）

- **ALB rule live 復驗**：listener af181349baa8cc0f priority 1（host `admin.hwyuan.uk`）actions＝`authenticate-cognito`（Order 1，pool us-west-2_zc4kk53iw、client 78pnh…cou9p、domain `hwyuan-operators`、OnUnauthenticatedRequest=authenticate）＋`forward`（Order 2 → `hwyuan-admin-tg/3a54ed97d8c68fdc`）——與 EG 完成時一致，未退化。
- `curl -sI https://admin.hwyuan.uk` → **HTTP/2 302**，Location＝`hwyuan-operators.auth.us-west-2.amazoncognito.com/oauth2/authorize?...`（live）。
- Cognito：`describe-user-pool` → `Domain: "hwyuan-operators"`（EG 建成，仍在）。
- **TG 健康（较 EO 已變化）**：`hwyuan-admin-tg` 4 targets（JW 已注册 6.23）：**38.199、6.23 healthy；0.41、30.184 unhealthy/Target.Timeout**——與 MP 2.2 一致（traefik pod 現分佈 6-23／38-199，0.41／30.184 無本地 endpoint 属 ETP=Local 預期，JW 決策保留）。EO 文內「2/3 healthy（0.41＋30.184）」為舊時點快照，非矛盾。
- node SG `sg-0a0ded879f15b2787`：30091 inbound 含 `sg-07589cb0e4e7ee14b`（NLB）＋`sg-0d7c2b4c59efd967d`（ALB）——EO 之 rule 仍在；新節點 6.23 亦掛同一 node SG（live 復驗）。
- 集群侧（CA 建，live 仍在）：middleware `admin-basic-auth`／`admin-rate-limit`／`admin-chain`／`admin-ip-allowlist`、ingress `admin`（traefik ns）、secret `admin-basic-auth` 存在。
- **未達子項**：Traefik-admin（hostNetwork、控制節點 8443、自簽憑證、SG 只容 ALB）**未部署**（無 traefik-admin namespace／deployment，live 確認；backend `traefik-admin:8443` 仍 placeholder）；登入端對端（真实帳號→200）未測；「租戶帳號登入不了」未測；ALB 簽章標頭→portal-api 營運者群組驗證未測；後台內容（營運畫面／Argo CD／Grafana OIDC）未接。
- **新發現（HB 引入、非本包範圍但影響 1.6a 鏈路敘述）**：listener priority 2 新增 host `grafana.hwyuan.uk` → forward `hwyuan-admin-tg`（HB 建 Grafana 入口，經 traefik ingress）。該域名 TLS 憑證不符（ALB 憑證 SAN 僅 console＋admin，`openssl s_client` 實測 CN=console.hwyuan.uk，curl 需 `-k`／exit 60）——**grafana.hwyuan.uk 現為憑證警告狀態**，建議記入 BACKLOG（ACM 補 SAN 或獨立憑證／rule）。

### 2.4 1.6b（middleware 在、未攔截）

- live：`kubectl get middleware -n traefik` → **9 支**：BY 之 `console-security-headers`／`console-rate-limit`／`console-request-size`／`console-chain`／`admin-ip-allowlist`＋CA 之 `admin-basic-auth`／`admin-rate-limit`／`admin-chain`＋`redirect-to-https`。
- **console 回應 headers 實測**：`curl -sI https://console.hwyuan.uk` → **無** `strict-transport-security`、**無** `content-security-policy`、**無** `x-frame-options`、**無** `x-content-type-options`（server 標頭亦未覆寫為 reverse-proxy）——因流量未经 Traefik，`console-chain` 未掛到任何 router（grep repo：僅 `console-ingress-example.yaml` 範例檔引用，無實際 ingress annotation）。
- DoD 未達項：Traefik dashboard／ping 不對外（未验）；「以 securityheaders 類工具檢查 console 得預期結果」（未做，且現況必失敗）；來源 IP 信任範圍（proxy protocol trustedIPs，MC 記 BN 未採、改 preserve_client_ip）；請求逾時未設。
- ALB 層既有安全（BH，live 仍成立）：TLS13 policy、HTTP→HTTPS 301、WAF 速率限制＋CommonRuleSet、admin 主機隔離。

## 三、與最新 WORKPKG 之銜接確認

- **JW／MP（最新）**：4 條 TG（admin／console／traefik-80／traefik-443）皆已含新節點 6.23；console TG 4/4 healthy、admin TG 2/4 healthy（0.41／30.184 unhealthy 属 ETP=Local 預期）——本包 live 復驗與 MP 記錄一致，**無矛盾**。
- **MC 抽檢**：1.6 系列不在 MC 抽樣 8 項內；MC 對 1.5 之「proxy protocol 未採」結論影響 1.6b「來源 IP 信任範圍」子項之定義（以 preserve_client_ip 為替代）。
- **HB**：grafana.hwyuan.uk 入口（ALB rule priority 2＋traefik ingress monitoring/grafana）為 1.6a 之後新變數，凭證 SAN 缺口見 §2.3。
- **EO 文件時效**：EO 記「2/3 healthy（0.41＋30.184）」為 JW 注冊 6.23 與 traefik pod 重排前之快照；引用時以 MP §2.2 與本包 live 為準。

## 四、已覆蓋／仍缺（逐項）

### 1.6 console ALB＋WAF
**已覆蓋**：公網 ALB（3AZ、internet-facing）、ACM 憑證（us-west-2、ISSUED、自動續約）、WAF（CommonRuleSet＋rate 2000/5min，XSS 實測 403）、HTTP→HTTPS 301、TLS1.2+ policy、console／admin DNS CNAME、console TG 4/4 healthy（含新節點）。
**仍缺**：①流量改經 Traefik console entrypoint（現為 NodePort 30090 直連）；②ALB＋Traefik 兩層拒絕 `/admin*`、`/api/v1/admin/*`（實測 console/admin 路徑 200）；③租戶子網域 Host 經 ALB 拒絕（實測 200）；④`/api/*` 去前綴之 Traefik 實作（現為 app 層替代）。

### 1.6a admin HTTPS 登入
**已覆蓋**：ALB admin rule authenticate-cognito→forward（live 302 復驗）、Cognito domain＋client＋secret、admin TG（2/4 healthy，ETP=Local 預期）、node SG 放行 ALB→30091、traefik-admin middleware×3＋ingress＋basicAuth secret（明文僅 Secrets Manager）。
**仍缺**：①Traefik-admin hostNetwork:8443 部署（SG 只容 ALB）；②登入端對端實測（真实營運者帳號→後台 200）；③租戶帳號拒登實測；④簽章標頭→portal-api 營運者群組驗證；⑤後台服務（營運畫面／Argo CD／Grafana OIDC）接續；⑥grafana.hwyuan.uk 憑證 SAN 缺口（HB 引入）。

### 1.6b 反向代理安全
**已覆蓋**：Traefik middleware 9 支已 apply（HSTS／CSP／rate-limit／request-size／chain／ipAllowList／basic-auth／redirect-to-https）、ALB 層 TLS＋301＋WAF、console-chain bug 已修（BY／CA）。
**仍缺**：①chain 挂到實際 console／admin ingress（現無任何 router 引用）；②securityheaders 工具檢查（現況必失敗：無 HSTS／CSP）；③dashboard／ping 不對外驗證；④來源 IP 信任範圍（trustedIPs 未採，preserve_client_ip 替代需記入偏差）；⑤請求逾時；⑥CSP／rate-limit 數值仍為【推定】。

## 五、建議升等文字（供 owner 採納；本包未改矩陣）

- **1.6**（維持部分）：備註補「【WORKPKG-NB】live 復驗：console 200／HTTP 301／WAF XSS 403；console TG 已含新節點 4/4 healthy（JW）；但 DoD 之 Traefik console entrypoint 路徑、`/admin*` 兩層拒絕（實測 200）、租戶 Host 隔離（實測 200）仍未達；grafana 憑證 SAN 缺口見 NB §2.3」。
- **1.6a**（維持部分）：備註補「【WORKPKG-NB】live 復驗：admin 302→Cognito 未退化；admin TG 2/4 healthy（38-199＋6-23；0-41／30-184 unhealthy 属 ETP=Local 預期，JW 決策）；EO 之 2/3 為舊快照；仍缺 Traefik-admin 部署＋端對端登入實測」。
- **1.6b**（維持部分）：備註補「【WORKPKG-NB】live 復驗：middleware 9 支在；console 回應無 HSTS／CSP／X-Frame（未經 Traefik）；chain 未挂實際 ingress；securityheaders 檢查未做」。

## 六、未解決事項（交接）

1. console 路徑改經 Traefik console entrypoint（阻塞於 traefik LB pending／BN 系列；改後才可能通過 DoD 之 `/admin*` 與 chain 子項）。
2. ALB 層 `/admin*`、`/api/v1/admin/*` 拒絕規則＋租戶 Host 隔離（default rule 或 host 白名單；屬寫入操作，本包唯讀未做）。
3. Traefik-admin 部署（CA 事項 4 沿用）；部署後補端對端登入實測。
4. grafana.hwyuan.uk TLS SAN（ACM 憑證補 SAN 需重新簽發＋驗證；或 grafana 改走 NLB passthrough）。
5. admin TG 之 0.41／30.184 unhealthy 属 ETP=Local 預期（JW 保留），如需全 healthy 需 scale traefik 至每節點或改 ETP=Cluster（EO 事項 1 三选一沿用）。
6. `admin-ip-allowlist` 之 10.0.0.0/8 placeholder 未換實際來源（BY 事項 2 沿用）。

## 七、修改檔案

- 新增 `docs/WORKPKG-NB.md`（本檔）。
- **未改** `STATUS-MATRIX.md`、任何 WORKPKG、任何 repo 檔、任何 AWS／集群資源（全部唯讀）。
- 未寫入任何金鑰；無失敗步驟需停手。