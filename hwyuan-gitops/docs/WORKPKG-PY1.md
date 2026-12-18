# WORKPKG-PY1：整合部署 PR1／PR3／PR5／PR6（2026-12-18）

## 目標

上線映像 `px1-20261218`（06:00 build）之後完成、**只有 code 未 build／未部署**的四個 PR：

| PR | 內容 | 落點 |
|---|---|---|
| PR1 | 狀態同步＋反饋（事件中文 label、deploy_stalled 提示） | backend `app/jobs/app_deploy_sync.py` 等＋frontend `lib/event-message.ts`、`app/apps/[id]/page.tsx` stall Notice |
| PR3 | ArgoCD hard refresh 代碼 | backend `app/services/argocd_kubectl.py` |
| PR5 | compose volumes | backend compose router（`tests/test_cli_compose.py`、`test_compose_advanced_wpv.py` 覆蓋） |
| PR6 | 自訂網域全流程 | backend `app/services/dns_resolver.py`、`domain_routing.py`、`app/jobs/domain_sync.py`、ensure_schema、`dnspython`＋frontend `app/domains/page.tsx` |

gitops 另有未 commit 的 PR6 改動（`platform/portal/backend.yaml` 5 個 env、
`policies/kyverno/portal-tenant-rbac.yaml` certificates RBAC）與 untracked docs。

## 1. 部署前驗證（全過）

- backend：`.venv/bin/python -m pytest tests/ -q` → **1155 passed**, 1 warning（56.6s）。
- frontend：`npx tsc --noEmit` → 0 error；`npm test`（node --test）→ **28/28 pass**
  （含 `lib/event-message.test.ts` 的「等待節點資源：CPU 不足」等 PR1 用例）。

## 2. gitops commit＋push

| commit | 內容 |
|---|---|
| `99ae17a` | PR6：`backend.yaml` 5 env（DNS_RESOLVER_BACKEND=system・CUSTOM_DOMAIN_CNAME_TARGET=hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com・CERT_BACKEND=acm・DOMAIN_SYNC_ENABLED=true・DOMAIN_SYNC_INTERVAL_SECONDS=30）＋`portal-tenant-rbac.yaml` cert-manager `certificates` RBAC |
| `010d521` | docs：WORKPKG-CO1／CP1／DC1／PQ1（untracked 一併 add，無沖突） |
| `5fb50a5` | backend digest → `py1-20261218`（sha256:0ed5818f…） |
| `d2f5c6f` | pod-cleanup CronJob image → `py1-20261218`（與 backend 同映像） |

## 3. backend build＋部署

- `docker buildx build --platform linux/amd64 -t …/hwyuan-portal-backend:py1-20261218 --push .`
  （Dockerfile 第 11–12 行 `COPY requirements.txt`＋`pip install -r requirements.txt`，
  **dnspython≥2.6 內含**；host aarch64，QEMU 模拟 amd64，約 8 分鐘）。
- ECR tag `py1-20261218` ACTIVE，digest
  `sha256:0ed5818fc0c999a475a453397b730ea15a0abf6606db7ed7d9db84eb97f84079`。
- ArgoCD：applicationset `platform` hard-refresh annotate 後 app 仍停舊 revision，
  **补 annotate application `platform-portal` 才生效**（~25s sync 到 `5fb50a5`）。
- rollout 成功：pod `backend-5f996f88f6-ts9ns` 1/1 Running，image digest `0ed5818f…`。
- pod 內實測：5 個 PR6 env 全部注入；`python3 -c "import dns.resolver"` → OK。
- `deploy/lab-override/backend.yaml` image 同步改（防文件與集群漂移）。
- **pod-cleanup CronJob**（gitops `platform/pod-cleanup/cronjob.yaml`，PX1 起與 backend
  同一次 build 產出）：image pin 一併 px1→`py1-20261218`（commit `d2f5c6f`，
  app `platform-pod-cleanup` Synced），避免清理工作跑舊碼。

## 4. frontend build＋部署

- `scripts/build-frontend.sh py1-20261218`（含 3 個 COGNITO build-arg）→ ECR tag
  `py1-20261218`，digest `sha256:9e2ea1ce4769b253f0600dbb489df98806c715b61e7416fd7f9128231b3311e3`。
- frontend 不在 ArgoCD（手動管）：`kubectl set image deploy/frontend` → rollout 成功，
  pod `frontend-6bd5bb7b5b-hc8sd` Running。
- `deploy/lab-override/frontend.yaml` image 同步改 py1-20261218。

## 5. 驗證結果（全部通過）

| 項 | 結果 |
|---|---|
| backend `/health` | **200** |
| `POST /v1/admin/cleanup {"dry_run":true}`（REGRESS） | **200**，errors 空陣列（RBAC 跨 ns 讀取正常）；基輪候選 1 筆 orphan（descheduler Job pod）→ 部署後 0 筆（已被 pod-cleanup CronJob 清掉） |
| `GET /v1/usage/summary`（租戶 token） | **200**，真實資料（cpu 0.5 core-hours、cost 4 cents、2 apps） |
| `GET /v1/apps`（租戶 token） | **200**，status 欄位正常（現無卡住應用，皆 running） |
| `GET /v1/apps/{id}/domains`（PR6 API） | **200** `[]` |
| `/login`（公網 console.hwyuan.uk） | 200，「尚未設定 Cognito」出現次數＝**0**（Cognito build-arg 有帶進去） |
| `/domains` 頁（PR6 前端） | 200，HTML 含「自訂網域」「網域」 |
| app-detail bundle（PR1 前端） | chunk `page-5db66721dea6ef3e.js` 含「部署卡住」「已建立應用」「映像已同步至 ECR」「狀態：執行中」label＋`deploy_stalled`／`status_error`／`image_unavailable` 提示邏輯 |
| PR6 env＋dnspython | pod 內 5 env 全對；`import dns.resolver` OK |

注：「等待節點資源：CPU 不足」是 **PR1 backend 寫進事件 detail 的中文資料**
（frontend `eventDetailText()` 渲染），非前端字面常量——bundle grep 無該字串屬預期；
前端側證據＝label 映射＋stall Notice 邏輯在 bundle、28/28 測試過。

## 6. 過程記實／坑

- **admin token 過期**：`lab/admin-token.txt`（06:54 exp）部署中剛好過期。依
  `cognito-test/bi1_get_token.py` 同样方法（`admin-set-user-password` 隨機密碼＋SRP）
  刷新 operator 用戶 `38f18390-…`（ij-operator@example.com，group `operators`）→
  新 AccessToken 1h 有效；`tenant-token.txt`（test@example.com，租戶
  `56b7e7f0…`）同法刷新。token 檔第 0 行才是 JWT（WORKPKG-BK5 已知坑），用 `head -1`。
- **curl 400「Invalid HTTP request received」**：token 檔含換行尾巴帶進 header → h11 拒收；
  `tr -d '\n\r '`＋`--noproxy '*'` 後正常。
- **ArgoCD hard refresh**：只 annotate applicationset 不够（app revision 不动），
  要再 annotate application `platform-portal` 本體。
- **pkill 自殘**：`pkill -f "port-forward …"` 会匹配到自身 shell command line → SIGTERM；
  改用 pgrep 列 PID 避開 `$$`，或直接把 port-forward 跑成受管背景程序。
- SSM tunnel 本次未斷（kubeconfig 直連 control-plane 可用），未需要
  `lab/ssm-k8s-tunnel.sh restart`。

## 7. 遗留

- 租戶目前無 active 自訂網域 → domain_sync 背景執行緒無實質動作（日誌無 domain 行屬預期）；
  待有用戶綁網域後觀察 Certificate（cert-manager）與 IngressRoute 生成。
- `CERT_BACKEND=acm`：ACM provisioner 路徑上線，但無真實網域驗證走過全鏈（無用戶網域可測）。
