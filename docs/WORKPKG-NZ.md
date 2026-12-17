# WORKPKG-NZ：portal/backend 十一項對照與補缺口（2026-12-16）

## 1. 範圍與做法

- 對照對象：STATUS-MATRIX.md 第十一版 11 列（皆「部分」）——1.31(:110)、1.36b(:117)、1.38(:120)、1.40(:122)、1.49(:135)、1.62(:148)、2.3(:159)、2.4(:160)、2.5(:161)、2.6(:162)、2.7(:163)。
- 依據：plan/docs/tasks.md DoD 原文 ×【WORKPKG-NV 第十一版】×【WORKPKG-NF】×【WORKPKG-MK】×原始碼直核。
- 方法：逐項源码直核 → 缺口分類（後端程式缺口／環境缺口／跨包缺口）→ 僅修後端程式缺口（只動 hwyuan-portal/backend/**）→ pytest 全量迴歸。
- 限制：Lab 叢集 19:26 中斷（16.147.49.51:6443 ping 100% loss），所有需 cluster／真实外部服務 live 驗證之項目標「環境限制」，未執行任何 kubectl／cluster 呼叫；STATUS-MATRIX.md 未改（本包仅新增本檔）。

## 2. 逐項判定（11 項）

| 項 | 直核結論 | 本包動作 | 殘留缺口（分類） |
|---|---|---|---|
| 1.31 portal-api 骨架 | 健康檢查（GET /health）、限流中介層（per-IP 120／per-tenant 600 per min）、Alembic 鏈既有 6 個 revision；auth.py 已有真實 Cognito JWKS 驗簽——矩陣「未對接真實 Cognito」「Alembic 初始 revision 未生成」文字已過時 | 本輪新增 revision `c9e1a3b5d7f4`（1.49 欄位）；矩陣文字回填留給下版整合者（指令禁止改矩陣） | CI 推 ECR job 未做（.github/workflows 在 backend/** 範圍外）；Lab 部署複測（環境限制） |
| 1.36b 租戶 registry 憑證 | secrets_manager.py Protocol＋InMemory／AwsSecretsManager、registry_credentials router（PUT／GET／DELETE）完備；明文只進 SM、DB 只存 secret_ref、resolve_credential() 為 enforcement point | 無程式缺口，未改 | 真實 SM live 寫入驗證（環境限制） |
| 1.38 應用 CRUD 與 app-reconciler | apps CRUD＋稽核＋配額完備；Argo CD 同步後端原未接線 | **新增 `app/services/argocd_kubectl.py`（253 行）**：KubectlArgoCDClient 適配 portal ArgoCDClient Protocol（kubectl 子進程、runner 注入 seam 供 FakeRunner 離線測試）；只處理带 `hwyuan.uk/managed-by: app-reconciler` label 之 Application（避免誤判他人管轄為 orphan）；build_manifest 讀 ARGOCD_* 環境、repo_url 未設時拒绝生成 placeholder source；`get_argocd_client()` 支援 `ARGOCD_BACKEND=kubectl`（kubernetes 值預留） | 真实集群 ArgoCD 同步未實測（環境限制）；ARGOCD_REPO_URL 屬部署環境提供（owner） |
| 1.40 日誌、網頁終端、attach | WS 骨架（4401／4403／4404）＋租戶隔離＋attach 已有 | **streams.py terminal 重寫為雙模式**：`K8S_EXEC_BACKEND=mock`（預設）echo 骨架；`kubernetes` 時開真 pod exec session（stdin 幀轉發、resize、pod 記入 audit）；真模式任何失敗降級 mock echo 並記 audit `mock: true`；attach 僅 INTERACTIVE 模式，mock 回 501 | 真实 k8s exec／SPDY live 驗證（環境限制） |
| 1.49 信任分級與檢舉 | TrustLevel＋檢舉 API＋abuse-worker 狀態機（28 測試）完備；後端缺「處理紀錄」落地 | **補齊**：`AbuseReport.handled_by／resolved_at` 欄位＋`GET /v1/admin/abuse-reports`（operator 權限、status 過濾）＋`POST .../abuse-reports/{id}:resolve`（404／409 已處理／寫 AuditLog `abuse.report_resolved`）＋Alembic `c9e1a3b5d7f4` | 前端檢舉表單與 namespace 信任標籤連動（前端包範疇）；付款升級連動 1.19a（跨包） |
| 1.62 堆疊 API | convert／CRUD／:diff／:update／匯出／刪除完備；audit 僅 stack.create | **補齊**：`stack.diff`、`stack.export` 兩個操作写入 audit_logs | 「更新只同步變動服務」集群端行為未實測（環境限制） |
| 2.3 濫用防護進階 | abuse.py 六端點＋高風險映像清單（9 條全 deny）＋egress／CPU 告警閾值＋OTP（僅存 SHA-256 雜湊）完備 | 無程式缺口，未改 | 前端與 SNS 真實串接（跨包／環境） |
| 2.4 自訂網域綁定 | TXT 驗證狀態機＋CNAME 檢查＋凭证狀態機（verified／active）完備；缺「憑證數量配額」與「憑證後端接線」 | **補齊①配額**：plans.yaml 六 tier `max_custom_domains`（2／10／50／100／100／50，【推定】值待 owner 確認）＋plans_data 可選鍵驗證＋`quotas.check_domain_count()`＋create_domain 建前檢查＋router `QuotaViolation→422`。**補齊②憑證 seam**：新增 `app/services/certs_boto.py`（acm_dns_provisioner，lazy boto3、不讀寫任何金鑰檔）＋main.py lifespan `CERT_BACKEND=acm` 注入 provisioner，初始化失敗降級不注入（網域停在 verified，不偽造 active） | ACM／Let's Encrypt 真實簽發＋NLB SNI 路由生效未實測（環境限制；BL-016 ACME HTTP-01 被 redirect catch-all 攔截屬集群側）；配額數值待 owner 確認 |
| 2.5 租戶用量儀表板 | usage.py `GET /v1/usage/summary` 契約欄位齊全（tenant_id／period／totals／apps／plan_code／estimated_total_cents）；前端已接（WORKPKG-AF） | 無程式缺口，未改 | 真實費率待 3.10（跨包） |
| 2.6 docker-compose 進階 | compose build 拒絕（400 指引 POST /v1/builds）＋:validate／:convert-advanced 完備；缺 CLI | **補齊 CLI**：新增 `app/cli.py`（140 行）——`hwyuan compose up -f <file>`：本機 yaml＋validate_compose（離線、零網路）→ 含 `build:` 阻擋並指引 2.7（POST /v1/builds）；預設 dry-run 列 services／images；給定 `--api-url` 才经 HTTP POST `/v1/stacks:convert-advanced`（poster 注入 seam、連線失敗與 HTTP 錯誤區分）。`pyproject.toml` 加 `[project.scripts] hwyuan = "app.cli:main"`。**Compose OCI 評估結論：不做 OCI 打包**——無官方規範落地、增加 registry 依賴；宣告式部署已由 /v1/stacks＋Argo CD gitops 覆蓋（結論記入 CLI epilog 與本包） | CLI 對 live portal 實測（環境限制） |
| 2.7 從 Git repo 建置 | builds API（POST /v1/builds 201 queued＋負例 400）＋image_digest 欄位完備；runner 未配置（離線環境） | **補齊 runner seam**：新增 `app/services/build_runner.py`（72 行）——BuildExecutor Protocol＋`make_build_runner(executor)`：BUILDING→PUSHING→SUCCEEDED 狀態推進、digest 格式驗收（`sha256:<hex>`）、registry 路徑慣例 `tenants/<tenant>/<image>`；**executor 未接線時 fail-loud RuntimeError（不偽造 digest）**，由 dispatch_build 捕捉標 FAILED；不寫任何憑據（registry 認證由集群側 imagePullSecrets／IRSA 處理） | BuildKit-in-Kata 實建 executor 未接（集群層、環境限制）；部署端 `set_build_runner(make_build_runner(...))` 接線點待集群恢復 |

## 3. 本輪改动檔案（僅 hwyuan-portal/backend/**＋本檔）

新增（6）：
- `app/services/certs_boto.py`（71 行，ACM DNS provisioner＋apply_cert_backend）
- `app/services/argocd_kubectl.py`（253 行，1.38 kubectl 後端）
- `app/services/build_runner.py`（72 行，2.7 executor seam）
- `app/cli.py`（140 行，2.6 CLI）
- `alembic/versions/c9e1a3b5d7f4_abuse_report_handling_1_49.py`（34 行，1.49 欄位 migration）
- `tests/test_workpkg_nz.py`（30 測試，全離線：FakeRunner／FakeSession／注入 poster／注入 executor，零集群、零網路、零憑讀取）

修改（13）：
- `app/models.py`（AbuseReport＋handled_by／resolved_at）
- `app/schemas.py`（＋AbuseReportResolve／AdminAbuseReportOut）
- `app/routers/admin.py`（＋GET /v1/admin/abuse-reports、＋POST :resolve）
- `app/main.py`（lifespan 憑證後端注入）
- `app/services/app_reconciler.py`（get_argocd_client kubectl／kubernetes 分支）
- `app/routers/streams.py`（terminal 雙模式＋attach 501 語意）
- `app/routers/stacks.py`（＋stack.diff／stack.export audit）
- `app/services/quotas.py`（＋max_custom_domains／check_domain_count）
- `app/services/domains.py`（＋建網域配額檢查）
- `app/routers/domains.py`（＋QuotaViolation→422）
- `app/services/plans_data.py`（＋可選鍵驗證）
- `data/plans.yaml`（＋六 tier max_custom_domains，標【推定】）
- `pyproject.toml`（＋[project.scripts] hwyuan）

## 4. 環境限制（Lab 19:26 中斷，未執行）

Lab 部署複測（1.31）、真實 SM live 寫入（1.36b）、ArgoCD 真實同步（1.38）、k8s exec／SPDY live（1.40）、ACM 簽發＋NLB SNI 路由（2.4）、CLI 對 live portal 實測（2.6）、BuildKit-in-Kata 實建（2.7）。本包全部測試不依賴集群（離線 seam），上述項集群恢復後補測即可。

## 5. 驗證結果

- `.venv/bin/python -m pytest -q` 全量：**641 passed、0 failed、1 warning**（30.3s；基線 611＋本包新增 30）。注意：需乾淨環境執行——會話核心 PYTHONPATH 混入外部 site-packages 時，他包測試（test_workpkg_ak）會出現與本包無關的 import 偽失敗。
- py_compile：5 個新模块全過；`import app.cli, app.main` OK。
- 纪律：STATUS-MATRIX.md 未改；未做任何集群呼叫；未讀寫任何憑据；plans.yaml 配額值為【推定】待 owner 確認；1.31 矩陣兩处文字過時（Cognito／Alembic）留待下版整合者回填。
