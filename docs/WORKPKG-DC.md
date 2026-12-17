# WORKPKG-DC — 全測試重跑工作包紀錄

> 日期：2026-12-16（Asia/Taipei），執行 15:05–15:10
> 位置：`/home/ubuntu/hwyuan/`
> 產出：`docs/TEST-RUN-final.md`（完整報告）、本檔（工作包全表）
> 限制遵守：唯讀驗證、未改任何 code／測試、未刪除或搬移任何檔案、無任何步驟失敗 3 次、未寫入金鑰。

## 工作包全表（驗收用）

| 項 | 步驟 | 指令（實際執行） | exit code | 結果 | 通過數 | 失敗數 |
|----|------|------------------|-----------|------|--------|--------|
| DC-1 | pytest backend | `cd hwyuan-portal/backend && .venv/bin/python -m pytest -q` | 0 | ✅ | 291 | 0 |
| DC-2 | pytest operators（9 元件，逐一） | `pytest -q`（abuse-worker／app-reconciler／billing-worker／compose-normalizer／image-importer／node-broker／tcp-gateway／dispatch-engine／docker-run-parser） | 0（各元件） | ✅ | 50+14+51+30+39+38+28+52+30＝332 | 0 |
| DC-3 | go test operators | `go test -count=1 -v ./node-attestor/... ./compose-converter/...` | 0 | ✅ | 47（20+27） | 0 |
| DC-4 | helm unittest generic-app | `helm unittest hwyuan-charts/charts/generic-app` | 0 | ✅ | 50 tests／13 suites | 0 |
| DC-5 | helm unittest stack | `helm unittest hwyuan-charts/charts/stack` | 0 | ✅ | 26 tests／3 suites | 0 |
| DC-6 | helm unittest tenant | `helm unittest hwyuan-charts/charts/tenant` | 0 | ✅ | 21 tests／1 suite | 0 |
| DC-7 | helm lint ×3（附加） | `helm lint hwyuan-charts/charts/<c>` | 0 | ✅ | 3/3 chart，0 failed | 0 |
| DC-8 | helm template examples（附加） | `helm template <chart> -f examples/<v>.yaml` ×7 | 0 | ✅ | 7 檔（6/1/2/3/3/14/5 manifests） | 0（cycle.yaml rc=1 為預期負例） |
| DC-9 | kyverno test ×5 | `kyverno test tests/<dir>/`（dedicated-mutate／dedicated-validate／shared-pool-mutate／shared-pool-validate／tenant-images） | 0（各組） | ✅ | 2+3+3+8+4＝20 | 0 |
| DC-10 | terraform validate lab | `terraform -chdir=lab init -backend=false` → `terraform -chdir=lab validate` | 0 | ✅ | Success! valid | 0 |
| DC-11 | terraform validate modules ×10 | `terraform -chdir=modules/<m> validate`（cognito／dedicated-node／ecr／eventbridge／guardduty／image-builder／network／rds／s3／sns） | 0（各 module） | ✅ | 10/10 | 0 |
| DC-12 | link-check | `python3 scripts/link-check.py` | 0 | ✅（含文件債） | 掃描 301 md；無效引用 103 筆（基準 41，上升屬文件債：68 筆新 WORKPKG 文件＋2 筆 provider 快取噪音＋33 筆既有） | — |

## 環境與版本

- PATH：`$HOME/.local/bin:/usr/local/go/bin`
- Python 3.14.9（backend .venv）、Go 1.27.1 linux/arm64、Helm v4.3.3+gcd79a89（unittest plugin 1.3.0）、Kyverno v1.19.2、kubectl/kustomize v1.37.4、Terraform v1.17.3

## 關鍵觀察

1. **CO 稍早改過 backend**：原始碼最後變動 13:19:30（streams.py、app_reconciler.py、test_workpkg_ak.py）；`.pytest_cache` 15:02 更新 → CO 剛跑過 pytest。本場 15:05 開跑，14:00 後無原始碼變動，結果反映最新版且未受併發修改污染。已於 TEST-RUN-final.md 註明。
2. **測試總數成長屬預期**：Python 355→623、Go 29→47，全部來自其間工作包新增測試，0 失敗，無回歸。
3. **helm template 語法注意**：VERIFY-ALL.md §3 所寫 `helm template hwyuan-charts/generic-app/examples/basic.yaml` 語法有誤（缺 chart 路徑，會報「expected a gzipped archive」）；正確為 `helm template <chart-dir> -f <values>`。本場以正確語法執行，7 檔全過。此為文件修正建議，未更動 VERIFY-ALL.md（超出本包範圍）。
4. **link-check 上升非代碼問題**：103 筆中 68 筆來自其他工作包今日新寫之 `docs/WORKPKG-*.md`（scratch／相對路徑引用），2 筆為 terraform provider 快取內自帶文件，33 筆為既有文件債。`hwyuan-*` 原始碼與核心文件無新增 broken 引用。
5. **未跑**：kustomize（VERIFY-ALL §5）與 smoke.sh（§8）不在 DC 範圍。

## 結論

12 個步驟全數完成、0 失敗（無任何步驟觸及「失敗 3 次停手」規則）。完整數據見 `docs/TEST-RUN-final.md`。
