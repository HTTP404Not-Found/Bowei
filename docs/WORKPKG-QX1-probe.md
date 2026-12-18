# WORKPKG-QX1 定位探測（唯讀）— 「連接埠加入 ICMP 協定」準備

## 協議定義（現況：只有 TCP/UDP；expose 只有 http/tls/tcp/udp/none；全無 ICMP）
- `hwyuan-portal/backend/app/schemas.py:63` — `protocol: Literal["TCP","UDP"]="TCP"`；`:68` — `expose: Literal["http","tls","tcp","udp","none"]`；`:70-87` before-validator 正規化（未知協定回落 TCP）。
- `hwyuan-portal/backend/app/services/port_validation.py:58-92` — `normalize_port()`：protocol 轉大寫、未知回落 TCP；`:162` — 對外配額只計 `expose in ("tcp","udp","tls")`；`:9`、`:112-113` — 配额規則註解。
- `hwyuan-portal/frontend/lib/port-policy.ts:48` — `type PortProtocol='TCP'|'UDP'`；`:69` — `PORT_PROTOCOLS=['TCP','UDP']`（下拉資料源）。
- `hwyuan-portal/frontend/components/PortEditor.tsx:199-208` — 協定 `<select>` 渲染 `PORT_PROTOCOLS`；`:210-217` — expose `<select>`；`:138` — 對外埠過濾 `tcp/udp/tls`。
- `hwyuan-portal/frontend/lib/api.ts:15` — PortSpec 轉出自 `lib/port-policy.ts`（本身無協定列舉）。

## 對外 port 實現路徑
- `hwyuan-portal/backend/app/services/argocd_kubectl.py:237-259` — 把 dict port 的 protocol/expose 下傳 chart values（protocol 只收 TCP|UDP，未知回落）。
- `hwyuan-gitops/charts/generic-app/values.schema.json:117-121` — protocol enum `["TCP","UDP"]`；`:124-130` — expose enum（http/tls/tcp/udp/none）。
- `hwyuan-gitops/charts/generic-app/templates/networkpolicy.yaml:9-13,27-29` — expose tcp/udp → 入站 NetworkPolicy（protocol 欄位）。
- `hwyuan-gitops/charts/generic-app/templates/service.yaml:18,40` — Service port 的 protocol（`default "TCP"`）。
- `hwyuan-gitops/charts/generic-app/templates/ingressroute.yaml:5,12` — expose=tcp/udp 不走 IngressRoute；http 才渲染；tls → `ingressroute-tls.yaml:10`。
- chart 內無 hostPort/NodePort/externalIP（`direct_deploy.py:192` 註明 VAP 禁 NodePort/LB，Service 固定 ClusterIP）；tcp/udp 對外路徑【不確定】——chart 註解稱「经平台 gateway/NLB 路徑進來」（networkpolicy.yaml:2-3），實際入口未在程式碼中找到。

## ICMP
- `grep -rni icmp` backend/app、frontend、charts：零命中。全鏈路無現成支援。

## 加 icmp 需改（推估）
schemas.py:63/68/70-87 → port_validation.py:162 → port-policy.ts:48/69 → PortEditor.tsx → argocd_kubectl.py:237-259 → values.schema.json:117-130 → networkpolicy.yaml/service.yaml。注意：ICMP 非 L4 port 協定，Service/containerPort 的 protocol 欄位不適用；对外語意需另行設計【不確定】。