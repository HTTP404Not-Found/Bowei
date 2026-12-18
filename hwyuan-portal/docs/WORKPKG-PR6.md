# WORKPKG-PR6：自訂網域（/domains）全流程修復（PD1 P0/P1）

日期：2026-12-18（台北）
來源：`docs/USER-JOURNEY-6-domains.md`（P0×1、P1×4；P2×3 仅記錄不修）
範圍：`hwyuan-portal/backend`＋`hwyuan-portal/frontend`＋`hwyuan-gitops`
約束遵守：未碰 admin.py／apps.py create/delete／PortEditor.tsx／site-cloud；全程繁體中文；測試零網路。

## 一、根因與修復摘要

| 問題 | 根因 | 修復 |
|---|---|---|
| **P0-1** 「驗證」永遠回 failed「DNS resolver 未設定（離線環境）」 | production lifespan 從未呼叫 `domains.set_dns_resolver`，線上 env 也無 resolver 設定 | 新模块 `app/services/dns_resolver.py`（dnspython）：`DNS_RESOLVER_BACKEND=system`（讀 /etc/resolv.conf → 集群 CoreDNS）／`public`（1.1.1.1、8.8.8.8）／未設＝不注入（維持離線骨架）；`DNS_RESOLVER_SERVERS` 可覆寫；dnspython 延遲 import、失敗降級不阻斷啟動。lifespan 注入＋gitops env 補上 |
| **P1-2** CNAME 目標未設 | `custom_domain_cname_target` 預設空字串、線上未設 | gitops env 補 `CUSTOM_DOMAIN_CNAME_TARGET=hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`（hwyuan-apps-nlb，listener 80/443；apex `apps.hwyuan.uk` 無 DNS 紀錄不能當目標）；`DomainOut.cname_target` 曝光給前端顯示 |
| **P1-3** ACM provisioner 拿到 ARN 就標 active（名實不符）、validation CNAME 沒顯示 | `acm_dns_provisioner` 只取 `CertificateArn`、忽略 `DomainValidationOptions`；`CERT_BACKEND` 未設 | provisioner 契約改為回 dict `{certificate_arn,status,validation_records}`（describe 真實狀態；重用既有憑證、跳過 FAILED）；domains 服務 **ISSUED 才標 active**、FAILED 標 failed、其他停在 verified 並在 `last_error` 顯示要加的 validation CNAME；`CustomDomain` 新增 `cert_status`／`cert_validation_name`／`cert_validation_value` 欄位（`ensure_schema` 冪等補欄位，production SQLite on PVC 不需要手工 ALTER）；前端顯示 ACM validation CNAME 表格 |
| **P1-4** 無路由實作（驗證過也不通） | 沒有任何程式消費 `CustomDomain` 生成集群資源 | 新模块 `app/services/domain_routing.py`＋新 job `app/jobs/domain_sync.py`：active 網域在租戶 ns（`t-<username>`）apply `cd-<domain-slug>` **Certificate**（cert-manager `letsencrypt-prod`、HTTP01——網域已 CNAME 到 NLB，LE 經 NLB:80 → Traefik）＋**IngressRoute**（`websecure`、`Host(<domain>)` → Service `<username>--<app>`，與 ArgoCD chart／direct_deploy 同命名）。`DOMAIN_SYNC_ENABLED` 開關（預設關）；verify 成功後立即同步一次＋背景每 30s 收斂；Kyverno 租戶 Role 補 `cert-manager.io/certificates` 全 CRUD。ACM 憑證無法匯出私鑰、Traefik 用不到 → ACM 作為所有權驗證閘門，實際 TLS 用集群內 LE（同 `cloud-hwyuan-uk` Ready 先例） |
| **P1-5** 孤兒網域 `cc1-130018.example.com` 永久佔配額 | 配額計數未 join App（孤兒列計入）；DELETE 路由先 `_get_app`（过滤 deleted）→ 404 永久無法移除；`uq_custom_domains_domain` 全域唯一 → 網域被封鎖 | ① 配額計數 join App 只計未刪除 app 的綁定；② DELETE 改为依 tenant+domain_id 找綁定（app 已刪除＝孤兒，照样 204 移除＋best-effort 清集群路由＋audit 記 `orphan:true`）；③ `create_domain` 遇到孤兒佔用自動回收旧綁定；④ `domain_sync.run_once` 每輪清孤兒（清路由＋移除列＋audit `domain.orphan_cleanup`）。线上孤兒列由背景任務或 `kubectl exec deploy/backend -- python -m app.jobs.ensure_domain_routes` 一次性清掉 |

P2（仅記錄、本包不修）：配額訊息「大小」冗字；`plans.yaml` 值皆【推定】；前端無網域刪除確認 dialog 之外的細項。

## 二、改了哪些檔

**新增（backend，5 檔）**
- `app/services/dns_resolver.py`：真实 DNS resolver（dnspython）注入；`DNS_RESOLVER_BACKEND`／`DNS_RESOLVER_SERVERS`；FQDN 加点规避 `ndots:5`；TXT 拼接去引号、CNAME 保留尾点由呼叫端剝除。
- `app/services/domain_routing.py`：Certificate＋IngressRoute manifest 生成（`cd-<domain-slug>`）；`apply_manifests`／`delete_manifests`（kubectl 子行程、可注入 runner）。
- `app/jobs/domain_sync.py`：路由同步＋孤兒清理排程器（`DOMAIN_SYNC_ENABLED`／`DOMAIN_SYNC_INTERVAL_SECONDS`、`--once`／`--loop`、範式對齊 `app_deploy_sync`）。
- `app/jobs/ensure_domain_routes.py`：單次收斂 CLI（`kubectl exec deploy/backend -- python -m app.jobs.ensure_domain_routes`）。
- `tests/test_domains_pr6.py`：12 條自測（resolver 注入／FQDN、ACM validation 狀態機、legacy 字串 provisioner 向後相容、孤兒回收／DELETE／配額、manifest 形状、run_once 路由同步＋孤兒清理、ensure_schema 冪等）。

**修改（backend，7 檔）**
- `app/services/domains.py`：verify step 3 改為 dict-aware（ISSUED→active／FAILED→failed／其他→verified＋顯示 validation CNAME）；孤兒佔用自動回收；配額計數 join App。
- `app/services/certs_boto.py`：`acm_dns_provisioner` 回 dict（真實 status＋未 SUCCESS 的 validation records）；新增 `_describe_existing` 重用憑證。
- `app/routers/domains.py`：verify 成功（active）後立即 `ensure_domain_route`（gated）；DELETE 不再要求 app 存在（孤兒可移除）＋best-effort 清路由＋audit detail。
- `app/models.py`：`CustomDomain` 新增 `cert_status`／`cert_validation_name`／`cert_validation_value`；`cname_target` property（讀 settings，不入庫）。
- `app/schemas.py`：`DomainOut` 曝光新欄位＋`cname_target`。
- `app/db.py`：`ensure_schema()` 冪等補欄位（lifespan 呼叫；production 旧 DB 不需要手工 ALTER）。
- `app/main.py`：lifespan 注入 DNS resolver＋啟動 domain_sync 排程器（gated）；teardown 停止。
- `requirements.txt`：＋`dnspython>=2.6`。
- `tests/test_workpkg_nz.py`：ACM provisioner 測試更新為新 dict 契約。

**修改（gitops，2 檔）**
- `platform/portal/backend.yaml`：env ＋`DNS_RESOLVER_BACKEND=system`、`CUSTOM_DOMAIN_CNAME_TARGET=<hwyuan-apps-nlb DNS>`、`CERT_BACKEND=acm`、`DOMAIN_SYNC_ENABLED=true`、`DOMAIN_SYNC_INTERVAL_SECONDS=30`。
- `policies/kyverno/portal-tenant-rbac.yaml`：租戶 ns Role ＋`cert-manager.io/certificates` get/list/watch/create/update/patch/delete。

**修改（frontend，2 檔）**
- `lib/api.ts`：`ApiDomain` ＋`cert_status`／`cert_validation_name`／`cert_validation_value`／`cname_target`。
- `app/domains/page.tsx`：CNAME 步骤改为具体表格（类型/名称/值＝`d.cname_target`）；新增 ACM validation CNAME 表格（有值時顯示）；憑證狀態三態（已簽發／驗證中／尚未簽發）。

未碰：`admin.py`、`apps.py` create/delete、`PortEditor.tsx`、site-cloud。

## 三、驗證結果

1. **單元測試**：`pytest tests/` → **1155 passed**（含新增 `test_domains_pr6.py` 12 條、既有 `test_domains_wpv.py` 8 條全數不回退；conftest 零網路原則維持——resolver／provisioner／路由執行器全部注入假物件）。
2. **真 DNS 實測**（本機，dnspython 已裝入 venv）：
   - `DNS_RESOLVER_BACKEND=public`：TXT `google.com` → `arcules-domain-verification=…` ✓；CNAME `www.oracle.com` → `ds-www.oracle.com.edgekey.net.` ✓
   - `DNS_RESOLVER_BACKEND=system`（本機 resolv.conf）：TXT `google.com` ✓
   - **集群內路徑**：backend pod（nameserver 10.43.0.10 CoreDNS）`socket.gethostbyname('google.com')` → 192.179.26.113 ✓（CoreDNS 上游轉发正常；`system` backend 在 pod 內走同一條路徑，且查詢一律 FQDN 加點规避 `ndots:5`）
3. **前端**：`npx tsc --noEmit` → exit 0。
4. **import／lifespan**：`import app.main`＋全部新模块 ✓；完整測試套件含 TestClient lifespan 启动（新注入鉤子在啟動路径上执行過）。
5. **gitops env 就位確認**：`grep` backend.yaml 五個新 env 全部在位；kyverno certificates 規則在位。

## 四、部署備註（尚未執行，供後續跟進）

- **gitops 变更未 commit/push**：`platform/portal/backend.yaml`＋`policies/kyverno/portal-tenant-rbac.yaml` 在工作樹（與 sibling 包并存）；commit＋push 後 ArgoCD `platform-portal` 同步即生效（env＋RBAC）。
- **後端映像需重建**：`requirements.txt` 新增 dnspython，线上映像（digest `sha256:447118e4…`）尚無此依赖 → 不重建則 resolver 降級 `none(fallback)`（「驗證」仍回未設定）。SOP：`docker buildx build --platform linux/amd64`（本機 aarch64，節點 amd64）→ ECR push → gitops image digest 更新（或 `kubectl set image` 過渡）→ rollout → port-forward 18000 煙霧。
- **前端需重建**：`pf1-20261218` tag 映像（非 Argo 管理）；重建发布路径待釐清（gitops 無 frontend manifest、`hwyuan-portal/scripts/` 不存在）。
- **孤兒網域清理**：部署後背景任務（`DOMAIN_SYNC_ENABLED=true`）會自動清 `cc1-130018.example.com`（app 已刪除 → 移除列＋audit `domain.orphan_cleanup`）；或手動 `kubectl -n hwyuan-portal exec deploy/backend -- python -m app.jobs.ensure_domain_routes`。
- **E2E 限制**：`hwyuan.uk` NS 在 Cloudflare（本環境無憑證），Route53 僅四個子 zone——**任意自訂網域的 TXT/CNAME/ACM validation CNAME 必須由用戶在 Cloudflare 自行發布**；平台侧无法代為寫入。ACM 签发同样依赖用戶完成 validation CNAME 後才会 ISSUED。这是 DNS 所有权的硬限制，非本包缺陷。
- **TLS 路徑**：自訂網域 active 後，cert-manager 经 HTTP01 簽 LE 憑證（需網域已 CNAME 到 NLB 且 :80 可達）；IngressRoute `websecure` 使用 `cd-<slug>-tls` Secret。若用戶只設 CNAME 未設 TXT，verify 不会通過、路由不会生成（设计如此：所有權驗證閘門）。

## 五、新 env 一覽

| 變數 | 值 | 作用 |
|---|---|---|
| `DNS_RESOLVER_BACKEND` | `system` | 注入真实 resolver（/etc/resolv.conf nameserver）；`public`＝1.1.1.1/8.8.8.8；未設＝不注入 |
| `DNS_RESOLVER_SERVERS` | （未設） | 逗号分隔 nameserver 覆写 |
| `CUSTOM_DOMAIN_CNAME_TARGET` | `hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com` | 用戶应 CNAME 指向的平台入口（DomainOut 曝光） |
| `CERT_BACKEND` | `acm` | 真 ACM provisioner（dict 契約、ISSUED 才 active） |
| `DOMAIN_SYNC_ENABLED` | `true` | 路由同步＋孤兒清理背景执行緒（預設關） |
| `DOMAIN_SYNC_INTERVAL_SECONDS` | `30` | 收斂週期（<5 用預設 30） |