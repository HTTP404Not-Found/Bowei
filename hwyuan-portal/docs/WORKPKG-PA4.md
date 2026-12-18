# WORKPKG-PA4：每埠 HTTP 子網域＋TLS SNI passthrough＋UI 網址顯示／複製

## 狀態

**完成**（2026-12-18）。後端、chart（兩份同步）、前端、測試全數落地並通過驗證。

## 使用者設計（原文）

> HTTP/HTTPS：每個連接埠各配一個子網域，例如 `8080-myapp-user1.apps.hwyuan.uk`，
> Traefik 依網域名稱轉到對應的連接埠，使用者一律走 443；TLS 的 TCP：Traefik 依
> SNI 分流；純 TCP/UDP：UI 顯示 host:port＋複製按鈕（NLB，階段 B 才做，本包不動）。

## hostname 規則（三層鏡像：後端參數／chart／前端顯示）

| 埠形態 | hostname | 對外網址（UI 顯示） |
|---|---|---|
| 主 http 埠 | `<subdomain>`（**不变**，如 `myapp-user1.apps.hwyuan.uk`） | `https://<subdomain>` |
| 其余 http 埠 | `<port>-<subdomain>`（如 `3000-myapp-user1.apps.hwyuan.uk`） | `https://<port>-<subdomain>` |
| tls 埠 | `<port>-<subdomain>` | `tls://<port>-<subdomain>:443` |
| tcp／udp 埠 | 無（不送 hostname） | `host:port` 佔位文字（NLB 階段 B） |
| only-cluster／none | 無 | —（僅叢集內） |

- `<port>-<subdomain>` 靠現有 wildcard DNS `*.apps.hwyuan.uk` 與万用憑證
  `apps-hwyuan-uk-tls` 直接覆蓋，**無需新增 DNS／憑据**。
- 全 dict 埠且 primary 未定（舊資料）：第一個 http 埠拿 bare subdomain
  （維持 PA4 前行為），其余加前綴。
- subdomain 未定（空／缺）→ 任何 hostname 都不送、chart 不渲染路由。

## 改動明細

### 後端（`hwyuan-portal/backend`）

1. **`app/schemas.py`** — `PortSpec.expose` 列舉加 `"tls"`；`"only-cluster"`
   （PA3 前端詞彙）正規化為 `"none"`——此前前端送 only-cluster 會 422
   （PA4 整合修正）。大小寫正規化（`TLS`→`tls`）沿用。
2. **`app/services/argocd_kubectl.py`** — `_helm_parameters` per-port hostname：
   主 http 埠→bare `<subdomain>`；其余 http／tls 埠→`<port>-<subdomain>`；
   tcp／udp／none 埠不送 `ports[i].hostname`；頂層 `hostname`（chart 回落＋
   旧行为相容）照送。`only-cluster`→`none` 映射；`base_hostname_assigned`
   旗標確保 bare subdomain 只配給一個主 http 埠。
3. **`app/services/port_validation.py`** — expose=tls 計入
   `max_external_ports`（对外形态：443 SNI 直通）；`only-cluster` 正規化為
   `none`（dict 与屬性两分支）；错误文案改「对外 TCP／UDP／TLS 埠」。
   **「最多 1 個 HTTP 暴露埠」（PA1）规则不变**（見下方已知边界）。

### Chart（`hwyuan-gitops` 与 `hwyuan-charts` **兩份同步**）

4. **`templates/ingressroute.yaml`**（重寫）— 每个 expose=http 埠一条 route：
   `match: Host(<該埠 hostname，未設回落頂層>)` → Service 埠（`.name`）；
   保留 WORKPKG-1.24 ServersTransport 相容（backendProtocol: https／timeouts）
   与 `ingressRoute.tls.secretName` 万用凭据；顶層 `hostname` 未設→不渲染
   （旧单埠形态负例测试不变）。
5. **`templates/ingressroute-tls.yaml`**（新增）— expose=tls 埠独立资源
   `<release>-tls`：`entryPoints: [websecure]`＋`match: HostSNI(<hostname>)`
   ＋`tls: {passthrough: true}`（不掛 secretName，憑證由應用自己提供）→
   Service 埠。
6. **`values.schema.json`** — `ports.items.expose` 列舉加 `"tls"`；
   `ports.items` 新增 `hostname: {type: string}`（`additionalProperties: false`
   下必须显式声明）。两仓 identical（cp 同步）。
7. **`values.yaml`** — `hostname` 与 ports 示例注釈更新（PA4 語義）。
8. **`tests/pa4_ingress_test.yaml`**（新增，两仓同步）— 两个 suite：
   ①多 http 埠各一条 route（Host＋Service 埠）＋1.24 ServersTransport 相容；
   ②TLS SNI passthrough（`<release>-tls`、HostSNI、passthrough、websecure）。
   注意：helm-unittest 1.3.0 的 selector-less asserts 逐模板套用，负面／回落
   測試須拆单模板 suite（仿 `ingress_test.yaml` 惯例）；无 `notMatch` 断言。

### 前端（`hwyuan-portal/frontend`）

9. **`lib/port-policy.ts`** — `PortExpose`／`PORT_EXPOSES`／`PORT_EXPOSE_LABELS`
   加 `tls`（TLS SNI 直通）；新增 `portHostname()`／`portEndpoint()`（与后端
   规则镜像）；`validatePortSpecs` 对外计数含 tls（文案 TCP／UDP／TLS）。
10. **`components/PortEditor.tsx`** — 新 prop `subdomain`；表格新增「对外網址」
    栏：http→`https://<hostname>`、tls→`tls://<hostname>:443`、tcp/udp→
    `host:port` 佔位、only-cluster→`—`、subdomain 未定→「命名應用後生成網址」；
    每列**複製按钮**（clipboard API，非安全上下文回落 textarea＋execCommand，
    成功显示「✓ 已複製」1.6s）；tls 列提示「Traefik 依網域名稱轉到本埠
    （443 直通），憑證由應用自己提供」；配额计数含 tls。
11. **`app/deploy/DeployWizard.tsx`** — `subdomain={hostPreview}` 传入
    PortEditor（与步骤总览网址预览同源；命名前带 app/username 佔位）。
12. **`app/globals.css`** — `.port-editor__endpoint`／`.port-editor__url`。
13. **`lib/port-policy.test.ts`**（新增）＋`package.json` test script 改
    `lib/*.test.ts` glob（与 user-message.test.ts 同跑，node --test
    --experimental-strip-types）。

### 測試（後端）

14. **`tests/test_workpkg_pa4.py`**（新增，17 条）— PortSpec tls／only-cluster
    别名／大小写；validate_ports tls 計配额、only-cluster 不计、http ≤1 不变；
    `_helm_parameters` per-port hostname 全形态（主埠 bare、其余 http 前缀、
    tls 前缀、tcp/udp/none 不送、全 dict 旧资料、int 旧形式、顶層相容、
    subdomain 未定不送）。

## 驗證結果（全部通過）

| 驗證 | 結果 |
|---|---|
| `helm unittest`（hwyuan-gitops/charts/generic-app） | **73/73 passed**（含 PA4 suite） |
| `helm unittest`（hwyuan-charts/charts/generic-app） | **72/72 passed**（两仓既有差异：少 1 条 chart-specific 测试，非 PA4 范围） |
| backend `pytest`（pa4＋port_validation＋pa2/bo1/bq1/cw1） | **111 passed**（PA4 新增 17） |
| frontend `npm test` | **23/23 passed**（port-policy 14＋user-message 9） |
| frontend `npx tsc --noEmit` | 無錯誤 |

## 已知边界／后续

- **「最多 1 個 HTTP 暴露埠」未放寬**（PA1 规则，後端 `validate_ports`
  `http_count > 1` 与前端 `validatePortSpecs` `httpRows > 1` 都仍挡）。路由层
  （chart 多 route＋后端 per-port hostname＋前端網址生成）**已完备支援多
  http 埠**；放寬验证是产品决策——若要让「第二个 HTTP 子網域埠」实际上线，
  需后续包同步改两处验证。当前多埠网址能力主要服务 **tls 埠**（可多个）与
  主 http 埠。
- tls passthrough 埠不走平台万用凭据（`apps-hwyuan-uk-tls`）——憑證由應用
  自己提供（ClientHello 直转，Traefik 不终結 TLS）。
- tcp／udp 的 `host:port` 是格式佔位文字（NLB 阶段 B 配发后才可换成实际位址）。
- PA3 遗留第 8 项（`/apps/[id]` 连接埠区块）仍未做；做时可直接复用
  `PortEditor` 的 `subdomain` prop 与 `portEndpoint()`。
- `hwyuan-charts` 仓非 git repo，改动不入版本控管（与 PA1–PA3 同状况）。