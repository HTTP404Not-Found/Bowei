# WORKPKG-HM：文檔一致性最終 QA — 修殘留數字矛盾

> 執行：2026-12-16（16:20–16:40 CST 實測與修改）｜範圍：`hwyuan-operators/README.md`、`docs/STATUS.md`、`docs/STATUS-PHASE2-DOCS.md`（只改數字、不改敘事）＋本檔。
> 紀律：未刪除或搬移任何檔案；未 git commit／push；本檔未寫入任何金鑰、密碼或權杖。

## 一、結論

1. **12 處數字對齊已完成**（验收要求 ≥8）：
   - `hwyuan-operators/README.md:26`：合計 **581→587**、Python 子計 **534→540**（Go 47 不變；與 `hwyuan-operators/STATUS.md` 之 WORKPKG-GM 回填基準一致）。
   - `docs/STATUS-PHASE2-DOCS.md` 行數欄 **9 處**全部对齐實測 `wc -l`：terms-of-service 111→**113**、acceptable-use-policy 86→**88**、privacy-policy 91→**93**、abuse-report-process 87→**89**、plans-and-quotas 131→**143**、retention-policy 101→**178**、account-deletion 89→**102**、sla-and-status 78→**91**、cost-protection 85→**100**。
   - `docs/STATUS.md:43` runbook 註記：「現共 9 份」→「現共 **10** 份」（其後 WORKPKG-GJ 又新增 `ecr-pull-rebuild.md`，BL-073；`ls docs/runbooks/ | wc -l` = 10 實測）。
2. **本輪實測基準確認**（全部通過、0 失败）：
   - operators：Python 12 元件 **540**（abuse-worker 50、app-reconciler 14、billing-worker 51、compose-normalizer 30、dispatch-engine 52、docker-run-parser 30、image-importer 105、image-inspector 57、node-broker 38、plan-controller 38、tcp-gateway 28、tenant-backup-api 47）＋Go 2 元件 **47** 個頂層測試＝**587**。
   - backend：`.venv/bin/python -m pytest -q` → **352 passed**（1 warning；文件記載之 291／310 均為較早時點）。
   - helm unittest：generic-app **50**＋stack **26**＋tenant **27**＝**103**（plugin 1.3.0 存在，印證 WORKPKG-DJ #20 第五輪裁決）。
   - `STATUS-MATRIX.md` 第八版統計內部一致：awk 逐列計數 **完成 21／部分 135／未開始 7／本機無法 3＝166**，與矩陣宣稱相符。
   - `docs/decisions.md` 決策列＝**26**，與 `docs/STATUS.md:8`「26 項」一致（無矛盾）。
   - `docs/ops/`＝6 檔、`docs/legal/`＝4 檔，與 `docs/STATUS.md` FJ 註記一致。
3. **WORKPKG-DJ 20 列矛盾之处理**：本包范围内可修者（operators 測試數、文件行數、runbook 份數）已修；其余涉及 `STATUS-MATRIX.md`、各 repo STATUS、集群實測敘事者超出本包授权範圍，逐項列入「未解決事項」供后续工作包处理。

## 二、證據

| # | 位置 | 修改前 | 修改後 | 實測依據 |
|---|---|---|---|---|
| 1 | `hwyuan-operators/README.md:26` | 581 | 587 | 12 元件 pytest 合計 540＋Go `grep -c '^func Test'` 47 |
| 2 | 同上 | Python 534 | Python 540 | 同上（差 6＝WORKPKG-FN plan-controller 32→38 之回歸測試） |
| 3 | `docs/STATUS-PHASE2-DOCS.md` terms-of-service | 111 | 113 | `wc -l docs/legal/terms-of-service.md` |
| 4 | 同上 acceptable-use-policy | 86 | 88 | `wc -l` |
| 5 | 同上 privacy-policy | 91 | 93 | `wc -l` |
| 6 | 同上 abuse-report-process | 87 | 89 | `wc -l` |
| 7 | 同上 plans-and-quotas | 131 | 143 | `wc -l docs/ops/plans-and-quotas.md` |
| 8 | 同上 retention-policy | 101 | 178 | `wc -l docs/ops/retention-policy.md` |
| 9 | 同上 account-deletion | 89 | 102 | `wc -l docs/ops/account-deletion.md` |
| 10 | 同上 sla-and-status | 78 | 91 | `wc -l docs/ops/sla-and-status.md` |
| 11 | 同上 cost-protection | 85 | 100 | `wc -l docs/ops/cost-protection.md` |
| 12 | `docs/STATUS.md:43` | 現共 9 份 | 現共 10 份 | `ls docs/runbooks/ \| wc -l`＝10；`docs/WORKPKG-GJ.md` 記載新增 `ecr-pull-rebuild.md` |

測試執行環境：pytest（系統）＋`hwyuan-portal/backend/.venv/bin/python`（tenant-backup-api 需 fastapi／httpx）；`/usr/local/go/bin/go`（go1.27.1 linux/arm64，go.mod 宣告 go 1.24）；`helm unittest` plugin 1.3.0。

## 三、未解決事項（超出本包授权範圍，僅記錄）

1. **舊矩陣統計仍被多處引用**：`README.md:22`、`docs/ONBOARDING.md:23`、`docs/REVIEW-2026-12-16.md:73` 仍寫「完成 3／部分 64／未開始 97／本機無法 2」（第二輪時點）；矩陣第八版現為 21／135／7／3。建議後續工作包更新或加時點註記（`docs/TIMELINE.md:26`、`docs/結案報告-v2:246` 屬歷史時點記錄，建议保留不改）。
2. **`STATUS-MATRIX.md:359／361`**：「backend 291→310」「ES 回歸：backend 291、operators 534」為歷史工作包敘事；本輪實測 backend **352**、operators Python **540**。是否加時點註記待裁決。
3. **`hwyuan-portal/backend/STATUS.md:121`**：測試基線記 291 passed（WORKPKG-DW 時點）；本輪實測 **352 passed**。超出本包範圍，待 backend 負責包回填。
4. **歷史測試場次檔**（`docs/TEST-RUN-final.md` 623／291／332／97、`docs/TEST-RUN-final2.md` 689／103、`docs/DELIVERABLES.md:35`、`docs/結案報告-v5:16／68`）：均為具日期之執行記錄，建議以「時點註記」處理而非改寫（沿 WORKPKG-FJ 慣例）。
5. **Go 版本表述不一致**：`hwyuan-operators/README.md:4` 寫「Go 1.24」（go.mod 指令值），`hwyuan-operators/STATUS.md` 記「Go 1.27.1」（toolchain）。非數字矛盾但建議統一表述（如「go.mod 1.24、toolchain 1.27.1」）。
6. **Kyverno CLI 31**（`STATUS-MATRIX.md:361` 引用）：本輪未重跑 kyverno CLI，沿用既有記載，未驗證。
7. **WORKPKG-DJ 其餘矛盾列**（#1 0.4 口徑、#2 DNS＋ACM、#3 Argo CD、#15 platform 目錄數、#16 RKE2 版本、#18 平台名、#19 集群可達性等）：涉及集群實測與矩陣敘事，超出本包「只改數字」授权，未处理。