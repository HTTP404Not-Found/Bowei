# WORKPKG-V：Phase 2 未開始項（2.4／2.5／2.6／2.7）設計＋後端骨架（2026-12-16）

> 範圍：hwyuan-portal/backend（新增 router/service/tests＋main.py include＋models/schemas/config 追加）、docs/phase2/（新目錄）、本檔。
> 未触碰：STATUS-MATRIX.md、docs/INDEX.md、結案報告、hwyuan-gitops/、hwyuan-operators/（compose-converter 僅唯讀引用規則）。
> 環境限制：AWS Learner Lab 憑証已撤、集群 API timeout——全程未呼叫 aws CLI／kubectl，未做任何對外动作。
> 測試基線：改动前 215 passed；改动後 **240 passed**（新增 25，≥12 要求達成）。

## 2.4 自訂網域綁定

- **DoD 對应**（TXT 驗證所有權 → CNAME → 憑證 → 路由生效；憑證配額已確認）：
  - TXT 驗證：✅ 完整（token 產生、比對、狀態機 pending_verification→verified→active→failed）。
  - CNAME：✅ 完整（target 由 `CUSTOM_DOMAIN_CNAME_TARGET` env 設定；無預設值，未設定時驗證明確失敗）。
  - 憑證：⚠️ provisioner 注入 hook＋`certificate_ref` 欄位；ACM 實作需 AWS 憑証（已撤），未做。
  - 路由生效：⚠️ `active` 為合同點；external-dns 既有骨架消費 CNAME（集群端未 apply，不連網）。
  - 憑證配額確認：❌ 未做（需連網查 ACM 配額；建議并入 2.22）。
- **新增檔**：`app/services/domains.py`、`app/routers/domains.py`、`tests/test_domains_wpv.py`；追加 `app/models.py`（CustomDomain／DomainStatus）、`app/schemas.py`、`app/config.py`（cname target）、`app/main.py`（include）。
- **API**：POST/GET `/v1/apps/{id}/domains`、POST `/{id}:verify`、DELETE `/{id}`；AuditLog 留痕；跨租戶 404 隔離。
- **測試數**：8（新增/正規化、非法格式、重複、全通過→active、TXT 失敗、無 resolver、刪除、租戶隔離）。
- **未解決**：真實 DNS resolver（Route 53/dnspython）接線；ACM＋NLB SNI 或 LE 實作；憑證配額；NLB DNS 名稱待基础设施定案。
- 設計文件：`docs/phase2/2.4-custom-domain.md`（75 行）。

## 2.5 租戶用量儀表板

- **DoD 對应**（入口網站顯示各應用 CPU、記憶體、流量與費用）：
  - CPU／記憶體／流量／費用聚合：✅ `GET /v1/usage/summary` 从 `usage_records`（1.43b 計量表）聚合 totals＋per-app，附方案基價與 `estimated_total_cents`。
  - 入口網站顯示：❌ 前端頁面未做（API 合同已定，Next.js 可直接消費；属前端工作包）。
- **新增檔**：`app/services/usage.py`、`app/routers/usage.py`、`tests/test_usage_wpv.py`；追加 schemas、main.py include。
- **測試數**：5（空租戶零值合同、單應用聚合、多應用＋方案基價、app_id 過濾、無租戶 404）。
- **未解決**：前端顯示；即時 PromQL 指標端點；流量指標名【推定】待實際 Traefik 欄位；真實費率待 3.10 成本模型；計量管線寫入 usage_records 的排程 job（1.43b 侧）。
- 設計文件：`docs/phase2/2.5-usage-dashboard.md`（66 行）。

## 2.6 docker-compose 進階

- **DoD 對应**（CLI `hwyuan compose up -f`；`build:` 改用 2.7；OCI 套件評估）：
  - API 合同：✅ `POST /v1/stacks:validate`（四分類報告）＋`POST /v1/stacks:convert-advanced`（转换＋拒線）。
  - `build:` 拒線：✅ 400＋明確指引 `POST /v1/builds`（任務 2.7）；規則對齐 compose-converter 介面定義 17（唯讀引用，未修改 operators repo）。
  - healthcheck／條件式 depends_on：✅ noted／正規化（`depends_on_condition`、`container_ports`）。
  - CLI 本体：❌ 未做（建议放 hwyuan-operators/，属 Go CLI 工作包）；本包只定 API 合同。
  - Compose OCI 套件評估：❌ 未做（需平台审核来源政策；未触碰）。
- **新增檔**：`app/services/compose_convert.py`、`app/routers/compose_advanced.py`、`tests/test_compose_advanced_wpv.py`；追加 schemas、main.py include。
- **測試數**：6（healthcheck＋條件 depends_on 驗證、build blocked、convert 拒 build 带指引、depends_on/ports 正規化、外部網路 blocked、缺 services 400）。
- **回归**：既有 1.62 stacks 端點合同未动，12 個 stacks 測試全過。
- **未解決**：CLI 本体；digest 回填 stack 的自動流程；OCI 來源审核清單。
- 設計文件：`docs/phase2/2.6-compose-advanced.md`（63 行）。

## 2.7 從 Git repo 建置

- **DoD 對应**（BuildKit in Kata；推 `tenants/<租戶>/`；digest 部署；compose `build:` context 可建）：
  - repo 注册＋狀態機：✅ `POST /v1/builds`（仅公共 GitHub HTTPS，6 種非法格式拒绝）、queued→building→pushing→succeeded/failed、queued→cancelled（非 queued 取消 409）。
  - 背景任務骨架：✅ runner 注入合同（`set_build_runner`）；離線無 runner 時留 queued＋明確訊息（不假裝執行）；runner 例外→failed。
  - BuildKit／Kata／ECR 推送：❌ 未做（image-builder operator 属 operators 侧；憑証撤銷、不連網）。
  - digest 部署：⚠️ `image_digest` 為一等欄位；App/Stack 替換流程未 wiring（属 2.6 CLI）。
  - compose `build:` context：⚠️ BuildCreate 支援 context/dockerfile 欄位；2.6 拒線指引已通；端到端未跑。
- **新增檔**：`app/services/builds.py`、`app/routers/builds.py`、`tests/test_builds_wpv.py`；追加 models（BuildJob／BuildStatus）、schemas、main.py include。
- **測試數**：6（注册、非法 URL×6、runner→succeeded＋digest、runner 例外→failed、取消、租戶隔離）。
- **未解決**：image-builder operator（BuildKit in Kata）；ECR `tenants/<ns>/` 推送；digest 部署 wiring；私有 repo／webhook 觸發（范围外：仅公共 GitHub）。
- 設計文件：`docs/phase2/2.7-git-build.md`（60 行）。

## 附注：测试基础设施小改

- `tests/conftest.py` 新增 autouse fixture `_raise_rate_limit`（沿用 `tests/test_workpkg_l.py` 既有模式）：限流 middleware 計數跨測試累積（per-IP 120/min sliding window），新增測試後全集请求量触發 429 誤報；此 fixture 仅放寬測試内限流，不动 production 合同。
- 驗證指令：`cd hwyuan-portal/backend && .venv/bin/python -m pytest -q` → **240 passed, 1 warning**（warning 為既有 httpx deprecation，非本包引入）。
