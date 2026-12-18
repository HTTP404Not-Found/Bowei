# WORKPKG-QS1｜admin/dns 接真 Route 53＋刪 app 後 subdomain 即刻釋放（2026-12-18）

## 背景／症狀
- 用戶喺 `https://admin.hwyuan.uk/admin/dns` 只見到「apps.hwyuan.uk（萬用）」，**冇任何記錄列**。
  - 根因：`ROUTE53_BACKEND` 未設 → lifespan 注入嘅係 `InMemoryRoute53Client`（process-local 空 dict），`GET /v1/dns/records` 永遠回空陣列。前端（`admin/dns/page.tsx`）本身完整，唔使改。
- 第二要求：用戶刪咗 app（pod）之後，個 subdomain 應該**即刻可以重用**——現時設計係 30 天回收期（`SUBDOMAIN_RELEASE_DAYS` 預設 30）。

## 做咗乜

### 1. Route 53 連通性實測＋gitops env
- 後端 pod 內 `boto3 list_hosted_zones` **實測 OK**（IMDS／LabRole，**不涉及任何金鑰檔**）：四個 zone——`tcp.hwyuan.uk`（Z023188618NBGYXDCXUFP）、`node.hwyuan.uk`（Z02644682AXFO1VE8B3Y1）、`apps.hwyuan.uk`（Z02622313PJERHS2R12NW）、`internal.hwyuan.uk`（Z0677168J6F96A9EKASL）。
- `internal.hwyuan.uk` **唔喺** `DELEGATED_ZONES`（`route53.py`）→ 後台只顯示三個委派 zone（apps／tcp／node）。apex `hwyuan.uk` 係 Cloudflare authority（`lab/DNS-CLOUDFLARE.md`），後台唔顯示。
- gitops `platform/portal/backend.yaml` 加 env：`ROUTE53_BACKEND=boto3`、`ROUTE53_AWS_REGION=us-west-2`、`SUBDOMAIN_RELEASE_DAYS=0`。

### 2. route53_boto.py 強化（admin/dns 顯示「現在的 DNS」）
- `_SUPPORTED_TYPES` 擴充：A／AAAA／CNAME／TXT ＋ **MX／NS／SRV／CAA／SOA**——NS／SOA 等系統記錄一併列出（唯讀資訊）。
- wildcard「*」喺 API 回傳被 escape 成「\052」→ `list_records` 轉回「*」。
- alias 記錄（`*.apps.hwyuan.uk` → NLB，無 ResourceRecords）→ 以 `AliasTarget.DNSName` 顯示值，TTL 記 0。
- boto3 `ClientError` → `Route53Error`（router 回 400 附中文訊息，唔再 500＋raw error）。

### 3. subdomain 即刻釋放
- `config.py`：`SUBDOMAIN_RELEASE_DAYS` default **30 → 0**（`recoverable_at = now` → IN_RECOVERY 即刻可重用；`released_at`／`recoverable_at` 欄位保留供審計）。
- `subdomains.py` `allocate_subdomain()`：**原地重用**已過回收期嘅舊 IN_RECOVERY row。根因：`label` 有 unique index——若插入新 row 會撞 `IntegrityError` → 永遠退回 suffix label（`web-alice-2`），舊網址實際上永远唔可以真正重用呢個 bug 喺回收期設計之下一直存在。
- DB 遷移（生產）：`/data/app.db` → 備份 `/data/app.db.bak-qs1` → `UPDATE subdomains SET recoverable_at=now WHERE status='IN_RECOVERY'`（**31 rows** 更新，0 rows 留喺future）。

### 4. 測試
- `tests/test_subdomains.py`：default 0 天斷言（`recoverable_at == released_at`）＋`test_release_immediate_reuse_by_default`（release 後 `is_reusable`／`_label_available`／`check_subdomain` 全部可用、同名新 app **重用原 label 同一 row**）＋窗口行為測試以 `dataclasses.replace(settings, subdomain_release_days=30)` monkeypatch。
- `tests/test_workpkg_jl.py`：NS／SOA 列出、wildcard `\052`→`*`＋alias target 顯示、ClientError→Route53Error。
- 全套 **1173 passed**（前基線 1157）。

### 5. 部署（已完成並驗證）
- Build：`docker buildx build --platform linux/amd64 -t …/hwyuan-portal-backend:qs1-20261218 --push .` → digest `sha256:d59c5f52fe34742d19d005cb989911e9d39a41f003bee605af68fdffc63467d6`（ECR describe-images 確認）。同一棵 tree build → **已包含 QJ1 node_sync 分流計數 code**（QJ1 commit `65f3a46` 已 push，qs1 image 係佢嘅 superset）。
- GitOps：`platform/portal/backend.yaml` image digest＋env → commit `e13a1b6` push main。
- ArgoCD（automated sync）：~2 分鐘後 sync → `kubectl rollout status deploy/backend` successfully rolled out → 新 pod `backend-675689cf9b-8q87h` Running 1/1（0 重啟）。
- pod 內 env 確認：`ROUTE53_BACKEND=boto3`／`ROUTE53_AWS_REGION=us-west-2`／`SUBDOMAIN_RELEASE_DAYS=0` ✓；`/health` → 200 `{"status":"ok"}` ✓。

## 改咗邊啲檔
| 檔案 | 改動 |
|---|---|
| `hwyuan-portal/backend/app/config.py` | `SUBDOMAIN_RELEASE_DAYS` default 30→0 |
| `hwyuan-portal/backend/app/services/subdomains.py` | docstring；`allocate_subdomain` 原地重用已過期 IN_RECOVERY row |
| `hwyuan-portal/backend/app/services/route53_boto.py` | ＋NS/SOA/MX/SRV/CAA 型別；`\052`→`*`；alias target 顯示；ClientError→Route53Error |
| `hwyuan-portal/backend/tests/test_subdomains.py` | 即刻釋放／窗口測試／重用 row 測試 |
| `hwyuan-portal/backend/tests/test_workpkg_jl.py` | NS/SOA 列出、wildcard/alias、ClientError 測試 |
| `hwyuan-gitops/platform/portal/backend.yaml` | image digest → `d59c5f52…`＋三個新 env（commit `e13a1b6`） |
| 生产 DB | `/data/app.db.bak-qs1` 備份；31 rows `recoverable_at` → now |

## 驗證 Checklist
- [x] pytest：1173 passed（含 QS1 新測試）
- [x] 部署：ArgoCD synced、rollout OK、pod Running 1/1、env 就位、/health 200
- [x] `GET /v1/subdomains/check/n8nio-c8818350d02170d02680` → **`available: true`**（旧 label 即刻释放）
- [x] DNS 数据层（pod 内同一 injection 路径）：apps zone → NS／SOA／**`*.apps.hwyuan.uk` A → `hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`（alias）**／ACM validation CNAME；tcp／node zone → NS＋SOA
- [x] `GET /v1/dns/zones` → 三個委派 zone＋wildcard 標記
- [ ] `POST /v1/apps` 舊名 E2E：**lab `admin-token.txt`／`tenant-token.txt` 全部過期**（exp 喺 ~6.5 小時前；唔會猜憑據）→ 以 unit test 覆蓋 reallocation 路徑（`test_release_immediate_reuse_by_default`）替代

## 遗留事项
1. **admin/dns 页面要用户重新登录**：endpoint 对过期 token 回 401「未授權」係正确行为；用户经 ALB Cognito 重新登录后即可见到真实记录（数据层已验证）。
2. **`deploy/lab-override/backend.yaml` 快照过旧**（PY1 年代 digest）——QF1／QG1／QA1／QJ1 均无同步，QS1 唔补（gitops 系 ArgoCD 实吃来源；完整同步属独立清理工作）。
3. **`internal.hwyuan.uk`** zone 存在但唔喺 `DELEGATED_ZONES` → 後台不显示；如需显示要扩 `route53.py`。
4. **tcp.hwyuan.uk 暂无 per-label 记录**（external-dns 未建或已清）——admin/dns 该 zone 而家只会显示 NS／SOA。