# 工作包 MZ：docs/ops 未完 16 項對照最新證據、補缺口（2026-12-16）

- **日期**：2026-12-16（Asia/Taipei）
- **範圍**：`STATUS-MATRIX.md` 16 個非完成列（0.1、0.2、0.4、0.5、0.6、0.6a、0.7、0.10、1.47、2.22、2.23、2.24、2.25、2.26、2.27、2.28）↔ 最新 WORKPKG／ops／evaluations／legal 證據比對；缺口修補限 `docs/**`。
- **規則遵守**：未改 `STATUS-MATRIX.md`；未刪除或搬移任何檔案；未寫入任何金鑰／憑據；同一步驟失敗未達 3 次。

## 一、做法

1. 讀 `STATUS-MATRIX.md` 16 列原文（L31／32／34–38／41／131／176–182）與 `plan/docs/tasks.md` 對應 DoD 原文。
2. 比對最新證據包：LK（17:48，0.1–0.4 回填）、HO（2.22 配額修訂）、FN（2.22 缺陷 A/B）、KD（17:37，2.22 集群真套用）、IN（17:35，2.23/2.24/2.26 API）、MN（2.23 purge 排程器）、LA（17:38，2.25 狀態頁工具）、IX（17:41，2.27/2.28 實測）、MG（2.28 descheduler labelSelector）、LN（准入框架）、CZ/DX/P/O（0.6/0.7/0.10 相關）、Z（1.47）。
3. 已覆蓋者於下表註「建議升完成」；文件落後於證據之缺口以 docs/** 修補（見§三）。

## 二、16 列比對結論

| # | 矩陣現況 | 最新證據 | 判定 | 殘餘缺口（不可由 docs 補者） |
|---|---|---|---|---|
| 0.1 | 部分 | LK §6.4：26 項拍板仍待 owner；decisions.md 已含 §6 回填 | **維持部分** | 金流（A14/D1）、規模、定價、前端框架、Docker 訂閱、PSL、子網域回收天數等需使用者拍板（WORKPKG-O §2） |
| 0.2 | 部分 | LK §6.1 已把 DryRun 複測回填 decisions.md（矩陣註「未回填 decisions.md」之缺口已解除） | **維持部分** | Windows Server 2022 AMI 未實測（待 Lab 重啟 B4）；逐 AZ DryRun、NV 逐機型開機實測未做 |
| 0.4 | 部分 | LK §6.3＋STATUS.md 0.4 列已回填唯讀盤點（「未寫入 repo STATUS」缺口已解除） | **維持部分** | root MFA／Identity Center／CloudTrail／Budgets／Service Quotas 屬正式帳號治理，Learner Lab 本機無法（FJ 口徑註記） |
| 0.5 | 未開始 | 無新證據 | **維持未開始** | Docker 訂閱待決策（0.1/D2）、PAT 未建（對外動作，待使用者） |
| 0.6 | 部分 | `docs/legal/` 四份草稿齊備；AUP 含禁止挖礦／垃圾郵件／釣魚條款（grep 驗證） | **建議升完成** | DoD 字面僅要求「草稿」，已達成；律師審閱（A15–A18）與公開發布屬 DoD 外對外動作，若父任務以「已公開」為口徑則維持部分 |
| 0.6a | 未開始 | 無新證據 | **維持未開始** | 網域續約、TXT 記錄、PSL PR 提交均為對外動作，待使用者確認（D3） |
| 0.7 | 部分 | P：6 repo workflow＋yamllint 零錯誤；CZ：金鑰外洩掃描；DX：gitignore 補齊 | **維持部分** | repo 未建未 push、main 保護需 GitHub 帳號／PAT（對外動作） |
| 0.10 | 部分 | terraform.yml（check/plan/apply 三 job）已建、lint 通過 | **維持部分** | 依賴 0.7（repo 未建）與 0.9（OIDC 未驗證）；未在 GitHub 實際跑過 |
| 1.47 | 部分 | Z：mock provider 後端骨架＋測試 240→267 passed | **維持部分** | 金流服務商待 A14 拍板；真實回呼未接 |
| 2.22 | 部分 | HO：6 方案新配額（plans.yaml v0.2＋§9）；FN：缺陷 A/B 修正；KD：ns `t-kd22-apply` 真套用 6 方案（exit 0、讀回零不符、enforcement、升降級、失敗路徑、38 tests）；LN：准入框架落地 | **維持部分**（缺口大幅收斂） | DoD「變更方案時自動套用」之 reconciler/GitOps 自動觸發未實作（KD 未解 #1，現為人工 `apply --execute`）；映像大小准入規則未寫入 CEL/VAP（B3）；配額值仍待 owner 核准＋benchmark 複核 |
| 2.23 | 部分 | IN：retention API 全套（26 tests、30 項 HTTP 實測全 PASS）；MN：purge 排程器（CLI/背景執行緒/CronJob manifest、26 tests、全量 550 passed） | **維持部分** | infra 端 Loki/S3/CloudWatch 保留設定仍 placeholder（B8）；法規年限待確認（A5/A6）；migration 未在真 PostgreSQL 跑過 |
| 2.24 | 部分 | IN：`GET /v1/export` 含 audit_logs＋租戶自查端點（4 tests＋實測）；account-deletion.md §6 已回填 | **維持部分** | 30 天冷靜期／取消刪除／清除 worker 未實作（現為 dry-run 盤點）；備份匯出待 2.1a（B18）；B17 匯出格式待對齊 |
| 2.25 | 部分 | LA：`status_check.py`＋`status-report.html/json`，實測 23/23 🟢 | **維持部分**（本包已更新 §6 落後敘述） | SLA 數字待 A10；正式狀態頁網域／CloudFront 待 A11；支援窗口 A12、工單系統 A13 |
| 2.26 | 部分 | IN：cost-guard 三端點接線（9 tests＋實測：101GB→paused）；cost-protection.md §7 已回填 | **維持部分** | AWS Budgets 未設定（B14）；§4 三條費用異常規則未實作（B13）；用量資料來源未接入；通知管線待 B15 |
| 2.27 | 部分 | IX：runc＋Kata 實測 resize 生效、Pod 不重建；QoS 不可變、滿載 Deferred、Kata 無 vCPU hotplug；Argo CD 定案方案 A | **建議升完成**（本包已回填 evaluations/inplace-pod-resize.md §7–§8） | 產品側 resize 路徑（portal-api＋Git 回寫實作）屬後續包（IX 未解 #6）；若父任務以「產品已開放」為口徑則維持部分並記實測完成 |
| 2.28 | 部分 | IX：LoadAwareScheduler PoC 不可行（1,237 Pod 風暴）、descheduler 被建議路徑、基線問題復現；MG：descheduler labelSelector 已修並集群驗證 | **建議升完成**（評估本體；本包已回填 evaluations/load-aware-scheduling.md §7–§8） | DoD「比較搬移次數與節點用量差距」量化未完成（IX 未解 #5，需長期監控資料，非 docs 可補）；若父任務採 strict DoD 口徑則維持部分 |

**升等建議彙總**：0.6、2.27、2.28（附量化缺口註記）共 3 項建議升完成；其餘 13 項維持部分／未開始，缺口多屬「待 owner 拍板」或「對外動作」，非文件可補。

## 三、本包修改檔案（限 docs/**）

| 檔案 | 修改 | 依據 |
|---|---|---|
| `docs/evaluations/inplace-pod-resize.md` | v0.1→v0.2：§5 標已部分執行；§7 結論改實測回填；新增 §8（feature gate、runc/Kata 實測數據、QoS/Deferred 限制、Argo CD 方案 A 定案、殘餘缺口） | IX（其「建議回填摘要」指明） |
| `docs/evaluations/load-aware-scheduling.md` | v0.1→v0.2：§5 標已部分執行；§7 結論改實測回填；新增 §8（descheduler 現況＋MG 修正、PoC 風暴數據、基線復現、建議路徑、量化缺口移交） | IX＋MG |
| `docs/ops/retention-policy.md` | §6 purge 列「排程器未接」→✅已實作（CLI/背景執行緒/CronJob manifest、26 tests、550 passed）；盤點註補 MN/MZ 出處 | MN（§5.3 明確移交對齊） |
| `docs/ops/sla-and-status.md` | §6「公開狀態頁 ❌無」→⚠️最小可行版已落地（status_check.py＋status-report，23/23 實測）；盤點註補 LA/MZ 出處 | LA（其§四移交「未改文件本體」） |
| `docs/ops/plans-and-quotas.md` | §7「變更方案自動套用 ❌無 plan-controller」→⚠️已實作且集群實測（CJ→FN→HO→KD）；「映像大小上限」列補准入框架已落地（LN）但大小規則未寫入（B3）；盤點註補出處 | CJ/FN/HO/KD/LN |
| `docs/WORKPKG-MZ.md` | 新增（本檔） | — |

**未改**：`STATUS-MATRIX.md`（任務禁改）；`account-deletion.md`、`cost-protection.md`（IN 已回填、內容與證據一致，無落後敘述）；`decisions.md`（LK 已回填）；任何程式碼／集群資源。

## 四、驗證

- 本包為純文件比對與回填，無測試可跑；驗證方式為引用來源交叉核對：所有回填數字（38/437/550 passed、23/23、1,237 Pod、exit 0、cgroup 值）均直接引自 WORKPKG-HO/KD/IN/MN/LA/IX/MG 原文，未自行推算。
- 修改後 grep 確認：無簡體字殘留、無金鑰字串、16 列判定與§二表格一致。
- 移交：STATUS-MATRIX.md 16 列之狀態更新（本包無權改）請父任務依§二判定處理；0.6 升等口徑（草稿 vs 已公開）請父任務裁決。