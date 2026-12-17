# WORKPKG-AR — docs 總整理：link-check 重跑修復、phase2-coverage 更新、INDEX 補收、矛盾清理

> 日期：2026-12-16（Asia/Taipei）｜Wave 2 工作包 AR
> 可寫範圍：`docs/LINK-CHECK.md`、`docs/phase2-coverage.md`、`docs/INDEX.md`、本檔。未改任何 WORKPKG-*（除本檔）、`STATUS-MATRIX.md`、結案報告。未寫入金鑰、無對外動作、無 AWS／叢集操作。

## 結論

1. **link-check 重跑**：修復前基準 **218 檔／81 個無效引用**（舊記載 156 檔／50 已過時）；修復後（最終驗證） **220 檔／39 個**（220 係期間其他工作包新增檔案所致）。本包修復 **42 條**斷鏈，涉及 23 個檔案（含本檔自身引用格式修正）、40+ 處改寫。
2. **修復方式**：可改指 repo 內真實存在路徑者改路徑（如 hwyuan-cloud-plan-v0.11/docs/tasks.md → plan/docs/tasks.md、app/data/templates.yaml → hwyuan-portal/backend/data/templates.yaml、node-broker/registry.py → hwyuan-operators/node-broker/node_broker/registry.py、docs/cost-protection.md → docs/ops/cost-protection.md）；外部暫存檔與範例性檔名（_aws-preflight.md、_task-index.json、secrets.yaml、rke2.yaml、config.yaml、png 建議名等）改為純文字敘述，不再被連結檢查器誤判為引用。
3. **phase2-coverage.md 全檔改寫（第二版）**：31 項逐項對照 STATUS-MATRIX v5 與 WORKPKG-V／Z／W／Y／H／AD／Q 交付證據，狀態更新為**完成 0、部分 14、設計文件 17、未開始 0**；舊版「2.9 無評估檔」「2.1a／2.1b 未開始」等記載已依 `docs/evaluations/spot-shared-pool.md` 等實檔更正；新增「與 STATUS-MATRIX v5 的矛盾裁決」6 節（矩陣盤點類記載已過時、記法差異、已解舊缺口、外部阻塞、Lab 硬限制、測試基線 215→240→267）。
4. **INDEX.md 補收**：根目錄補 `RKE2-FINAL-DECISION.md`、`WORK-PACKAGE-PLAN.md`、`WORK-PACKAGE-PLAN-APPENDIX.md`、`LINK-CHECK-AFTER.md`；WORKPKG 分区由 21 份補至 **docs/ 37 份＋gitops 2 份（F、Y）＝全 repo 39 份**（新增 V／W／X／Y／Z／AA／AB／AD／AE／AF／AG／AH／AI／AJ／AK／AO／AU／AX／AR 列）；`evaluations/` 8→18（補 10 份工作包 W 產出）；`ops/` 5→6（補 `pending-decisions.md`）；新增 `phase2/` 區（4 份，工作包 V 產出）。
5. **矛盾清理（僅記錄、未改禁改檔）**：STATUS-MATRIX v5 對 2.1／2.2（宣稱無 manifests，實際 WORKPKG-Y 已補）、2.3–2.7（宣稱未開始，實際 V／Z 已交付後端）、2.9／2.11／2.13–2.16／2.20／2.21（宣稱無文件，實際 W 已交付評估檔）等記載與實檔不符；全部裁決寫入 phase2-coverage「矛盾裁決」節，v6 整合屬 AS 包。

## 證據

- 修復前基準：`/tmp/ar-before2.txt` 首列 `Scanned 218 md files | 28 md-links, 2688 code-refs checked | 1794 external skipped | 81 broken.`
- 修復後：中間量測 `/tmp/ar-final.txt`＝219 檔／41 broken；最終驗證 `/tmp/ar-verify2.txt`＝`Scanned 220 md files | 28 md-links, 2775 code-refs checked | 1794 external skipped | 39 broken.`；本包可寫四檔（LINK-CHECK／phase2-coverage／INDEX／WORKPKG-AR）斷鏈 **0 條**。
- 修復清單（37 處）：`docs/architecture-summary.md`、`phase1-coverage.md`（4）、`phase0-coverage.md`、`phase0-baseline.md`、`TIMELINE.md`（3）、`lessons-learned.md`、`STATUS-PHASE2-DOCS.md`、`risks-status.md`、`decisions.md`、`success-metrics-status.md`、`evaluations/phase2-remaining.md`（2）、`GITIGNORE-NOTE.md`、`SECRETS-MANAGEMENT.md`、`SCREENSHOT-GUIDE.md`（9）、`ops/account-deletion.md`、`runbooks/etcd-restore.md`、`INSTALL.md`、`NEXT-ACTIONS.md`（2）、`WORK-PACKAGE-PLAN.md`、`WORK-BREAKDOWN-REMAIN.md`（2）、`phase3/compose-compat-plan.md`。
- 計數佐證：`ls docs/*.md | wc -l`＝97（含本檔）；`ls docs/WORKPKG-*.md | wc -l`＝37；`docs/evaluations/`＝18；`docs/ops/`＝6；`docs/phase2/`＝4。
- 2.17 佐證：`hwyuan-gitops/policies/kyverno/kustomization.yaml` 已列 `windows-validate.yaml`（孤兒檔問題已解）。2.19 佐證：`hwyuan-charts/charts/generic-app/templates/_helpers.tpl` 含 tolerations（WORKPKG-AD 落地）。

## 未解決事項

1. **剩餘 41 條斷鏈全部位於本包不可寫範圍**，未修，逐檔列出供對應負責人處理：
   - `docs/LINK-CHECK-AFTER.md`（12 條）：歷史快照，建議加「已被 `LINK-CHECK.md` 取代」註記或直接刪除（本包未授權）。
   - `hwyuan-gitops/docs/WORKPKG-Y.md`（3）、`docs/WORKPKG-E.md`（3）、`WORKPKG-P.md`（2）、`WORKPKG-AH.md`（2）、WORKPKG-X.md／-W／-AI／-AO／-AU／`-AX.md（各 1）：WORKPKG-* 禁改，屬各包自身引用瑕疵（如 lab/ARGOCD-BOOTSTRAP.sh 實為 .md、stale.txt、keys.json、crds/traefik.io_middlewares.yaml 等）。
   - `docs/結案報告-*.md`（5）：禁改。
   - `hwyuan-infra/README.md`／`STATUS.md`、`hwyuan-operators/STATUS.md`、`REVIEW-2026-12-16.md`：非 docs/ 範圍。
   - hwyuan-infra/terraform/dns/.terraform/providers/ 下 vendored README（2）：vendored Terraform provider 快取，理想修法為在 `scripts/link-check.py` 排除 `.terraform`（`scripts/` 非本包可寫）。
2. **STATUS-MATRIX v5 多列與實檔矛盾**（2.1、2.2、2.3–2.7、2.9、2.11、2.13–2.16、2.20、2.21）：已在 phase2-coverage 留裁決，v6 由 AS 包整合；本包未改 STATUS-MATRIX。
3. **WORKPKG-AC 缺檔**：派工記錄有 AC，但 docs/ 未見 WORKPKG-AC 檔；INDEX 已註記「若已派工請補產或註記併包」。
4. **數字時效**：最終 39 條為 2026-12-16 本包重跑時點數字；其他並行工作包仍在寫檔，最終數字以 AS／結案前重跑為準。
5. `docs/LINK-CHECK.md` 已由本包重跑更新為修復後版本（最終 39 條、含上表分檔清單；並行工作包持續寫檔，數字以 AS／結案前重跑為準）。
