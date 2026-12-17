# WORKPKG-L.md — hwyuan-portal backend 收尾（2026-12-16）

工作包 L：`WORK-BREAKDOWN-REMAIN.md` L 節 10 項（34h）。本輪做逐項核對＋補缺口，全部变更限 `hwyuan-portal/backend/`（未碰 frontend、未動 AWS）。

## 逐項真實狀態（核對結果）

| # | 任務 | 狀態 | 依據 |
|---|---|---|---|
| 1.31 | portal-api 骨架 | ✅ 骨架完成 | `app/main.py`＋health＋限流 middleware（`app/middleware.py`）；Alembic 初始 revision `bdc3ee42025f` 已生成且 `alembic upgrade head` 实跑通過。❌ CI 推 ECR／Argo CD 部署（範圍外，不得動 AWS） |
| 1.33 | 租戶建立流程 | ✅（本轮补完 Cognito 接线） | `POST /v1/tenants`、username 验证、namespace/配額/wallet。**本輪新增**：`app/auth.py` 設 `COGNITO_ISSUER`＋`COGNITO_JWKS_URI` 時改用 `CognitoJwtVerifier`（RS256+kid 验章、exp、iss 全验，補上骨架版 `verify_iss=False` 缺口）；`set_cognito_verifier()` 可注入測試。5 個新測試（真实 JWT 建租戶、錯 iss/過期/壞簽名 401、fallback 不变）。**不確定**：Lab `hwyuan-tenants` 池端到端未實測（無憑證、本輪不打真實網路） |
| 1.36b | registry 憑證 | ✅（本轮补完） | 原本只有 `registries.py` 骨架 CRUD。**本輪新增** `app/services/secrets_manager.py`（Protocol＋`InMemorySecretsManager`／`AwsSecretsManager`，boto3 延遲 import 非硬相依，`SECRETS_MANAGER_BACKEND` 切换）＋ `app/routers/registry_credentials.py`：`PUT/GET/DELETE /v1/registries/{id}/credentials`。明文只進 Secrets Manager；DB 只存 `secret_ref`；所有回應模型無明文欄位；DELETE＝revoke（删 SM secret＋清空 ref＋audit log，冪等）；`resolve_credential()` 為拉取路徑 enforcement point，刪除後抛 `CredentialUnavailable`（**刪除後不能再用**，有測試）。secret 命名 `hwyuan/tenants/{tid}/registries/{rid}` |
| 1.38 | 應用 CRUD | ✅ 骨架完成 | `apps.py` CRUD＋audit log＋配額检查（`tests/test_apps*.py` 等）。❌ restart/run/logs/terminal 属 1.40；❌ app-reconciler 部署鏈（範圍外） |
| 1.39 | 子網域分配 | ✅ | `subdomains.py`：保留字、衝突自動加後綴、30 天回收期（`tests/test_subdomains.py`）。❌ Route53 实际写入（判定不需要，DNS 由 ingress 萬用憑證處理——推定，同 STATUS.md） |
| 1.40 | 日誌/終端/attach | 🔶 骨架＋本輪往前一步 | `streams.py` WS（4401/4403/4404、租戶授权）＋設計文件 `docs/design-logs-terminal.md`。**本輪新增**（`k8s_exec.py`，不动路由檔）：`build_kubectl_logs_command()`（namespace/label selector、`--tail`、`-f`、`--since-time`、`-c`、`--timestamps`）、`KubectlLogStreamer`（runner 可注入、解析 RFC3339 前缀）、`K8S_LOG_BACKEND=kubectl` factory 切換（預設仍 mock，router 協定不變）。4 個新測試。**未做**：真实 exec/attach（SPDY 四通道，需集群）、kubectl 子程序路径未對真集群实跑（不確定：本機無 kubectl/集群） |
| 1.49 | 信任分級 | ✅（在 abuse-worker） | 状态機在 `hwyuan-operators/abuse-worker/abuse_worker/trust.py`（new/standard/trusted、30 天乾淨升級、3 次違規降級、new 租戶三限制、audit log）。portal 侧 `TrustLevel` 枚举＋`Tenant.trust_level` 預設 new＋`TenantOut` 曝露。**不確定**：portal 建應用時未見 trust/balance gate（`apps.py:49` 註解聲稱含但代码只有 app_count 配額）；gate 是否应在 reconciler/abuse-worker 落地待確認 |
| 1.53 | 手動調資源 API | ✅ | `:preview` 零变化/扩容 delta/不写 DB/超配額 403/HPA 400（`tests/test_preview.py`）。**不確定**：费用单价、HPA 旗标位置为推定（STATUS.md 未解決项 6） |
| 1.54 | 營運 API | ✅ | nodes/ASG/rebalance 权限＋audit_logs（`tests/test_admin_ops.py`，`require_operator`）。**不確定**：rebalance 語義推定 |
| 1.62 | 堆疊 API | ✅ | convert/CRUD/:update/:diff/compose 汇出/持久卷确认删除（`tests/test_stacks.py`）。❌ 部署到丛集（属 reconciler/1.57） |

## 本轮变更清单

**新增**：
- `app/services/secrets_manager.py`（139 行）
- `app/routers/registry_credentials.py`（165 行）
- `tests/test_workpkg_l.py`（16 測試）

**修改**：
- `app/auth.py`：Cognito verifier 接線（`set_cognito_verifier()`／`_get_verifier()`；有 verifier 走全验路徑，否則维持原 PyJWKClient/503/X-Test-Sub 逻辑）
- `app/services/k8s_exec.py`：kubectl logs backend（`build_kubectl_logs_command()`、`KubectlLogStreamer`、`KubectlCommandError`、factory 切换）
- `app/main.py`：include `registry_credentials.router`（唯一动到的既有路由相关文件，符合範圍限制）
- `STATUS.md`：1.33 Cognito 列改 ✅＋新增「工作包 L 收尾」节

**未動**：`registries.py` 骨架、其他所有路由檔、frontend、AWS。

## 測試

```
.venv/bin/python -m pytest -q
→ 215 passed, 1 warning in 9.13s
```
（基准 199 passed ＋ 本輪新增 16；warning 为既有 Starlette httpx deprecation，非本輪引入。）

## 未解決 / 不確定

1. Lab `hwyuan-tenants` Cognito 池端到端未實測（無憑證；接線已就緒，設两个 env 即可切真实路徑）。
2. boto3 未安裝於 venv（pyproject 未列）；`AwsSecretsManager` 为延遲 import，production 部署需加依赖。
3. kubectl logs 子程序路径未對真集群实跑；exec/attach 仍 stub。
4. portal 建應用的 trust/balance gate 未見实作（1.49 边界待确认）。
5. 1.53/1.54 单价与 rebalance 語義推定、`tasks.md` 原文 DoD 逐字比对未完成（沿袭 STATUS.md 未解決项 5/6）。
6. 限流 middleware 计数跨测试累积问题：本轮以 fixture 提高上限解决，但「SSE 长连计数影响」仍未实测（STATUS.md 未解決项 7）。