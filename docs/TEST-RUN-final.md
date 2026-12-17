# TEST-RUN-final — 全測試重跑（2026-12-16 下午場）

> 執行日期：2026-12-16（Asia/Taipei），執行時間 15:05–15:10
> 執行位置：`/home/ubuntu/hwyuan/`
> 工作包：DC（見 `docs/WORKPKG-DC.md`）
> 工具版本：Python 3.14.9（`hwyuan-portal/backend/.venv`）、Go 1.27.1 linux/arm64、Helm v4.3.3+gcd79a89（helm-unittest plugin 1.3.0）、Kyverno CLI v1.19.2、kubectl/kustomize v1.37.4、Terraform v1.17.3
> 原則：只讀驗證＋執行測試，未修改任何 code 或測試。
> 基準對照：`docs/TEST-RUN-2026-12-16.md`（上午場）、指令來源 `docs/VERIFY-ALL.md`。

## 總表

| # | 標的 | 指令 | 結果 | 通過／失敗 | 備註 |
|---|------|------|------|-----------|------|
| 1 | hwyuan-portal/backend | `.venv/bin/python -m pytest -q`（於 backend 目錄） | ✅ | **291 passed / 0 failed**（16.97s，rc=0） | 上午場為 148；其間 CO 新增測試與路由（见下方「CO 變動註記」）。1 warning：starlette testclient 建議改用 httpx2（套件層級 deprecation，非失敗） |
| 2 | operators/abuse-worker | `pytest -q` | ✅ | 50 / 0 | 上午場 28 |
| 3 | operators/app-reconciler | `pytest -q` | ✅ | 14 / 0 | 與上午場同 |
| 4 | operators/billing-worker | `pytest -q` | ✅ | 51 / 0 | 上午場 13 |
| 5 | operators/compose-normalizer | `pytest -q` | ✅ | 30 / 0 | 上午場 26 |
| 6 | operators/image-importer | `pytest -q` | ✅ | 39 / 0 | 上午場 29 |
| 7 | operators/node-broker | `pytest -q` | ✅ | 38 / 0 | 上午場 22 |
| 8 | operators/tcp-gateway | `pytest -q` | ✅ | 28 / 0 | 上午場 15 |
| 9 | operators/dispatch-engine | `pytest -q` | ✅ | 52 / 0 | 上午場 30 |
| 10 | operators/docker-run-parser | `pytest -q` | ✅ | 30 / 0 | 與上午場同 |
| 11 | operators（Go 兩套件） | `go test -count=1 -v ./node-attestor/... ./compose-converter/...` | ✅ | **47 PASS / 0 FAIL**（rc=0） | node-attestor 20、compose-converter 27（上午場合計 29，其間新增測試案例） |
| 12 | charts/generic-app（helm unittest） | `helm unittest hwyuan-charts/charts/generic-app` | ✅ | **50 tests / 13 suites 全過**（rc=0） | Snapshot 5/5 |
| 13 | charts/stack（helm unittest） | `helm unittest hwyuan-charts/charts/stack` | ✅ | **26 tests / 3 suites 全過**（rc=0） | |
| 14 | charts/tenant（helm unittest） | `helm unittest hwyuan-charts/charts/tenant` | ✅ | **21 tests / 1 suite 全過**（rc=0） | |
| 15 | charts ×3（helm lint，附加） | `helm lint hwyuan-charts/charts/<c>` | ✅ | 3/3，0 failed | |
| 16 | charts examples（helm template，附加） | `helm template <chart> -f examples/<v>.yaml` | ✅ | 7 檔 rc=0（manifests 6/1/2/3/3/14/5） | `stack/examples/cycle.yaml` rc=1 為**預期負例**（拒絕循環依賴），非缺陷 |
| 17 | gitops kyverno policy tests（5 目錄） | `kyverno test tests/<dir>/` | ✅ | **20 passed / 0 failed**（2+3+3+8+4，各組 rc=0） | 與上午場基準一致 |
| 18 | hwyuan-infra terraform lab | `terraform -chdir=lab init -backend=false` + `validate` | ✅ | `Success! The configuration is valid.`（rc=0） | 未接觸遠端 state、未使用任何金鑰 |
| 19 | hwyuan-infra terraform modules（10 個） | `terraform -chdir=modules/<m> validate` | ✅ | **10/10 rc=0** | cognito、dedicated-node、ecr、eventbridge、guardduty、image-builder、network、rds、s3、sns |
| 20 | link-check | `python3 scripts/link-check.py` | ✅（含文件債） | 無效引用 103 筆（基準 41） | 見下方「Link-check 分析」；腳本依設計輸出 `docs/LINK-CHECK.md` |

## 彙總數字

- **Python 合計：623 passed / 0 failed**（backend 291 ＋ operators 九元件 332＝50+14+51+30+39+38+28+52+30）。上午場基準 355；差異全部來自其間各工作包新增的測試，無任何失敗。
- **Go：47 PASS / 0 FAIL**（node-attestor 20、compose-converter 27）。
- **Helm unittest：97 tests 全過**（generic-app 50、stack 26、tenant 21），三 chart rc=0。
- **Kyverno：20 passed / 0 failed**，與基準一致。
- **Terraform：lab + 10 modules 全部 validate 通過**。
- **Link-check：103 筆無效引用**（分析見下；無新增程式碼層問題）。

## CO 變動註記（backend）

- backend 原始碼最後變動時間：**13:19:30**（`app/routers/streams.py`、`app/services/app_reconciler.py`、`tests/test_workpkg_ak.py`）；14:00 之後沒有任何原始碼變動。
- `.pytest_cache/v/cache/nodeids` 於 **15:02** 被更新 → CO 在本場開跑前（15:05）剛執行過 pytest。
- 本場 backend 結果（291 passed）反映 13:19 版程式碼；執行期間（15:05–15:10）backend 無新變動，結果未受併發修改污染。
- 上午場 148 → 本場 291 的成長與 CO 下午工作包（catalog cache、streams、app_reconciler 等新路由／測試）一致。

## Link-check 分析

103 筆無效引用分類（來源：`docs/LINK-CHECK.md`，產生時間 15:09:32，掃描 301 個 md）：

| 類別 | 筆數 | 說明 |
|------|------|------|
| `.terraform` provider 自帶 README | 2 | terraform init 下載的 cloudflare provider 文件內部連結，非 repo 文件債，屬掃描噪音 |
| `docs/WORKPKG-*.md`（其他工作包今日新寫） | 68 | 多為指向 scratch 路徑或相對路徑未相對於 docs/ 解析；屬新文件債，非程式碼問題 |
| 既有文件債 | 33 | `LINK-CHECK-AFTER.md`、`結案報告-v3`、`kata.yaml`、`hwyuan-cloud-plan-v0.11` 等上午場已記錄類型的引用 |

結論：無效引用上升（41→103）主要由**其他工作包今日新增的 WORKPKG 文件**與 **terraform provider 快取噪音**造成；`hwyuan-*` 原始碼與既有核心文件無新增broken引用。link-check.py 依設計將報告寫入 `docs/LINK-CHECK.md`（腳本既定輸出，非人工改檔）。

## 與上午場基準（TEST-RUN-2026-12-16.md）對照

| 項目 | 上午場 | 本場 | 變化原因 |
|------|--------|------|----------|
| backend pytest | 148 | 291 | CO 工作包新增測試（全過） |
| operators Python | 207 | 332 | 各元件工作包新增測試（全過） |
| Go test | 29 | 47 | node-attestor／compose-converter 新增案例（全過） |
| helm unittest | （上午僅 lint+template） | 97 tests 全過 | 本場新增 unittest 執行 |
| kyverno | 20 | 20 | 無變化 |
| terraform | lab+modules 通過 | lab+10 modules 通過 | 無變化 |
| link-check 無效引用 | 41 | 103 | 新 WORKPKG 文件＋provider 噪音（文件債，見分析） |

## 未跑項目（超出 DC 範圍）

- `kubectl kustomize`（platform 15 目錄）與 `lab/smoke.sh`：不在本工作包範圍（VERIFY-ALL §5、§8），如需請另行派包。

## 結論

**全數通過。** pytest 623、Go 47、helm unittest 97、kyverno 20、terraform 11（lab+10 modules）皆 0 失敗；link-check 之上升屬文件債（新 WORKPKG 文件與 provider 快取噪音），無程式碼層回歸。唯一需留意事項：CO 於 13:19 改過 backend、15:02 跑過 pytest，本場結果為其最新版本之狀態。
