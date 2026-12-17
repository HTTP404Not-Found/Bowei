# STATUS：Phase 2 法遵與營運文件（0.6、2.22–2.26）

> 更新：2026-12-16｜範圍：`/home/ubuntu/hwyuan/docs/legal/`、`/home/ubuntu/hwyuan/docs/ops/`（僅新增，未覆寫既有 `STATUS.md`、`decisions.md`、`runbooks/`）
> 依據：`plan/docs/tasks.md` 第 32–33 行（0.6）、第 348–357 行（2.22–2.26）。

| 任務 | 交付物 | 狀態 | 行數 | 備註 |
|---|---|---|---|---|
| 0.6 法遵與條款草稿 | `legal/terms-of-service.md` | **草稿完成，待律師審閱** | 113 | 含服務說明、信任分級、Windows process 隔離風險、責任限制；價格／準據法【推定】 |
| 0.6 | `legal/acceptable-use-policy.md` | **草稿完成，待審閱** | 88 | 禁止挖礦、垃圾郵件、釣魚、惡意程式、網路攻擊、侵權；違規處置分級 |
| 0.6 | `legal/privacy-policy.md` | **草稿完成，待審閱** | 93 | 蒐集類別、目的、法律依據、跨境（us-west-2）、當事人權利；金流商未定案 |
| 0.6 | `legal/abuse-report-process.md` | **草稿完成，待確認** | 89 | 檢舉管道 abuse@hwyuan.uk、P1–P3 分類、處理流程、租戶申訴 7 日（【推定】） |
| 2.22 方案與配額模板 | `ops/plans-and-quotas.md` | **草稿完成 v0.2；plan-controller 已集群實測**〔WORKPKG-OD 註：CJ→FN→HO→KD，ns `t-kd22-apply` 6 方案 exit 0；reconciler 自動觸發未實作〕 | 167 | 6 方案（shared-mini/std/pro、ded-linux/gpu/win2022），ResourceQuota＋LimitRange＋映像上限＋埠數＋tier；變更自動套用流程 |
| 2.23 日誌與稽核保留 | `ops/retention-policy.md` | **草稿完成；retention API＋purge 排程器已實作**〔WORKPKG-OD 註：IN＋MN，migration `f5e6d7c8b9a0`、550 passed；法規年限待確認〕 | 180 | Loki 30d、Flow Logs 90d、CloudTrail 90d/365d、audit_logs 365d 均【推定】且標 `[待確認 法規需求]` |
| 2.24 帳號刪除與資料匯出 | `ops/account-deletion.md` | **草稿完成；匯出／刪除盤點 API 已實作**〔WORKPKG-OD 註：IN，`GET /v1/export`＋`DELETE /v1/tenants/me` dry-run；冷靜期／清除 worker 未實作〕 | 104 | 匯出內容／排除密鑰；清除 namespace、ECR、Secrets Manager、專屬節點、DNS；冷靜期 30d【推定】 |
| 2.25 SLA、支援與狀態頁 | `ops/sla-and-status.md` | **草稿完成；狀態頁最小版已落地**〔WORKPKG-OD 註：LA，`status_check.py` 23/23 🟢〕 | 91 | 單控制節點期間不承諾 SLA；3 控制節點後 99.5%／99.9%【推定】；支援管道、status.hwyuan.uk（S3+CloudFront） |
| 2.26 每租戶成本保護 | `ops/cost-protection.md` | **草稿完成；cost guard 已實作**〔WORKPKG-OD 註：IN，`cost_guard.py`＋admin 三端點；用量資料源未接入〕 | 100 | 出網流量／埠數上限、單租戶異常暫停並通知、AWS Budgets 依方案分類告警；共享池歸戶待實測 |

## 共用標記

- 所有新文件標題皆含 **【草稿】**；數值型建議皆標【推定】或 `[待確認]`。
- 對外信箱使用 placeholder：`support@hwyuan.uk`、`abuse@hwyuan.uk`、`privacy@hwyuan.uk`。
- 未寫入任何金鑰、密碼或權杖。

## 未解決事項（需使用者／法務確認）

1. 條款：營運者法律主體、價格／退款／發票、準據法與管轄（本稿推定中華民國法律）、責任上限與通知期限；律師審閱前不得對外公告。
2. 方案：價格（待 3.10 成本模型）、所有配額數值需 benchmark、專屬節點機型與 GPU 數、Windows 映像大小（待 2.13／2.21）。
3. 保留：台灣法規保存年限**不確定**（個資法、商業會計／稅務），須法務給年限回填。
4. SLA：是否承諾、目標值與補償比例、狀態頁網域與架構（Learner Lab 無法建 CloudFront）。
5. 成本保護：流量配額與異常門檻、CNI bandwidth 支援[待實測]、共享池 OpenCost 歸戶[待實測]、AWS Budgets tag 權限。
6. 0.6a PSL 提交屬對外動作，未執行（待使用者確認）。
