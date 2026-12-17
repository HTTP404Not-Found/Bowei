# 工作包 O：docs 決策、法遵與文件回填

> 日期：2026-12-16｜範圍：`/home/ubuntu/hwyuan/docs/`｜依據：`WORK-BREAKDOWN-REMAIN.md` §O（7 項、18h）

## 一、工作包範圍與完成度

| 項目 | 內容 | 狀態 |
|---|---|---|
| ① 盤點現況 | 0.1、0.6、2.22–2.26（含 0.2／0.4／0.5／0.6a／3.11 對照） | ✅ 完成，見 §三 |
| ② INDEX 更新 | `docs/INDEX.md` 收錄全部 `.md` | ✅ 90/90 覆蓋（見 §五） |
| ③ STATUS 更新 | `docs/STATUS.md` 補 0.1、0.2、0.4、0.5、0.6、0.6a、2.22–2.26、3.11、索引列 | ✅ 完成 |
| ④ 工作包紀錄 | 本檔 `docs/WORKPKG-O.md` | ✅ 完成 |

- 僅寫入 docs/（`INDEX.md`、`STATUS.md`、`WORKPKG-O.md`），未動其他 repo、未執行對外動作。
- 未寫入任何金鑰、密碼、權杖。

## 二、待拍板清單（給使用者一次確認，解 0.1）

> 來源：`decisions.md` §四 與各列狀態；價格類待 `cost-model.md`。勾選後回填 decisions.md 即完成 0.1。

### 必要決策（無法由文件推定）

- [ ] **金流服務商**（第 10 項）：Stripe／綠界／TapPay，或維持未定（見 `evaluations/payment-provider.md`）。
- [ ] **首年規模目標**（第 22 項）：租戶數、同時運行應用數。
- [ ] **方案價格**（第 12／13 項）：共享池／專屬 Linux／GPU／Windows 2022 定價與 Windows 授權費（待 3.10 成本模型）。
- [ ] **前端框架**（第 15 項）：目前【推定】Next.js（替代：Vue）。
- [ ] **Docker 付費訂閱**（第 14 項）：Team／Business（建議）＋上游 PAT 建立（0.5）。
- [ ] **PSL 提交**（0.6a／第 6 項）：是否正式提交 `apps.hwyuan.uk`／`tcp.hwyuan.uk`（對外動作）。

### 建議確認（有預設值或【推定】）

- [ ] 子網域回收天數（第 5 項，建議 30 天）。
- [ ] 介紹網站名稱與網址（第 8 項，暫定 hwyuan Cloud／cloud.hwyuan.uk）。
- [ ] admin 後台 WAF 來源 IP 白名單（第 9 項）。
- [ ] Google 聯合登入（第 11 項，預設只開 Email／密碼）。
- [ ] 控制節點／工作節點機型（第 16／17 項，正式環境原值 vs Learner Lab 降級值）。
- [ ] 每 AZ 工作節點上限（第 18 項，建議 3 台）與 3 控制節點升級觸發條件（第 19 項）。
- [ ] 重新平衡門檻（第 20 項，低 30%／高 70%）、compose 上限（第 23 項）。
- [ ] 堆疊互通（第 24 項）、EIP 例外核准流程（第 25 項）、自訂網域憑證（第 26 項）細節。
- [ ] 自動搬移預設（第 21 項）細節。

### 法遵／營運數值（0.6、2.22–2.26）

- [ ] **營運者法律主體**、價格／退款／發票、準據法與管轄、責任上限與通知期限（`legal/` 四份經律師審閱前不得對外公告）。
- [ ] **法規保存年限**（個資法、商業會計／稅務）→ 回填 `ops/retention-policy.md` 的 `[待確認 法規需求]`。
- [ ] **方案配額數值**與專屬機型規格（`ops/plans-and-quotas.md`，需 benchmark）。
- [ ] **SLA 目標值／補償比例／支援時限**（`ops/sla-and-status.md`，3 控制節點後才有 99.5%／99.9% 建議）。
- [ ] **成本保護門檻**（出網流量、埠數、異常暫停閾值；`ops/cost-protection.md`）。
- [ ] 對外信箱是否啟用：`support@hwyuan.uk`、`abuse@hwyuan.uk`、`privacy@hwyuan.uk`（現為 placeholder）。

## 三、現況盤點（0.1、0.6、2.22–2.26 及鄰近項目）

| 項目 | 交付物 | 現況 | 缺口 |
|---|---|---|---|
| 0.1 開工參數 | `decisions.md`（26 項）、`STATUS.md`、`evaluations/payment-provider.md` | 草稿完成；≥18 列已滿足；Learner Lab 限制獨立成節 | 多項「待使用者確認」／【推定】；未拍板不算 DoD 完成；缺「待拍板清單」（本檔 §二 補上） |
| 0.2 Region 機型 | `phase0-baseline.md` §0.2 | DryRun 實測：large／medium、Graviton 允許，xlarge／GPU 被拒 | Windows 2022 AMI 未測、未逐 AZ、decisions 第 1 項未回填 |
| 0.4 帳號基線 | `phase0-baseline.md` §0.4 | 僅帳號盤點已實測 | Learner Lab 不適用 root MFA／Identity Center／CloudTrail／Budgets／Service Quotas |
| 0.5 映像上游權杖 | `phase0-baseline.md` §0.5 | 未開始 | Docker 訂閱待拍板、PAT 未建、Secrets Manager 未實測 |
| 0.6 法遵條款 | `legal/` 4 份＋`STATUS-PHASE2-DOCS.md` | 4 份草稿完成（ToS 111 行、AUP 86、隱私 91、濫用流程 87） | 待律師審閱；營運者主體、價格／退款、準據法、責任上限【推定】；金流商未定 |
| 0.6a PSL | — | 未開始 | 對外提交需使用者確認 |
| 2.22 方案配額 | `ops/plans-and-quotas.md` | 草稿完成（6 方案、Quota/LimitRange/映像/埠/tier、變更自動套用流程） | 數值皆【推定】待 benchmark 與定價 |
| 2.23 保留政策 | `ops/retention-policy.md` | 草稿完成（Loki 30d、Flow Logs 90d、CloudTrail 90d/365d、audit_logs 365d） | 全部標 `[待確認 法規需求]` |
| 2.24 帳號刪除 | `ops/account-deletion.md` | 草稿完成（匯出內容、清除範圍、30d 冷靜期【推定】） | API 端點待實作 |
| 2.25 SLA／狀態頁 | `ops/sla-and-status.md` | 草稿完成（單控制節點不承諾 SLA；3 控制節點後 99.5%／99.9%【推定】） | SLA 數字、補償、支援時限待確認；無法在 Learner Lab 建 CloudFront |
| 2.26 成本保護 | `ops/cost-protection.md` | 草稿完成（出網／埠上限、異常暫停、AWS Budgets 依方案） | 門檻、CNI bandwidth、OpenCost 共享池歸戶待實測 |
| 3.11 Runbooks | `runbooks/` 8 份 | 草稿完成，每份 ≥30 行含驗證／回滾 | `[待實測]` 待叢集驗證後回填 |

### 文件一致性觀察

- `phase0-coverage.md` 第 0.6 列仍記「未開始／條款草稿無 STATUS」，與現況（4 份草稿＋`STATUS-PHASE2-DOCS.md`）不符；屬覆蓋率表歷史快照，未在本包改動（範圍限 INDEX／STATUS／WORKPKG-O），建議後續重產覆蓋率表時更新。
- 根目錄舊版 `INDEX.md` 漏列 55+ 份文件（含 `legal/`／`ops/` 路徑未帶資料夾前綴、`evaluations/` 少 2 份、`phase3/` 少 4 份、缺 `STATUS-PHASE2-DOCS.md` 以外大量文件）；已全面改寫。
- `STATUS.md` 原僅列 0.1 與 3.11，未反映 0.2／0.4／0.5／0.6／0.6a／2.22–2.26；已補齊並交叉引用 `STATUS-PHASE2-DOCS.md`。

## 四、本次變更

1. **`docs/INDEX.md`**：改寫為 8 個分區（入口/狀態/決策、架構/開發/上手、營運/安全/排障、測試/審查/覆蓋率、legal、ops、runbooks、evaluations、phase3、windows），收錄全部 90 份 `.md`（含並行產出的 `WORKPKG-S.md`）；修正舊版子目錄路徑缺少 `legal/`、`ops/`、`runbooks/` 等前綴與漏列問題；捨去舊版簡體混字與未翻譯英文（如「舉報」「檢查表」「disaster」）。
2. **`docs/STATUS.md`**：表格擴充為 0.1、0.2、0.4、0.5、0.6、0.6a、2.22–2.26、3.11、文件索引共 9 列；新增 0.6／2.22–2.26 明細表；待辦清單補齊；指向本檔 §二 待拍板清單。
3. **`docs/WORKPKG-O.md`**：本檔（範圍、待拍板清單、盤點、變更、驗證）。

## 五、驗證

- INDEX 覆蓋檢查：以 `find docs -name '*.md'` 產生清單逐項比對 `INDEX.md`，結果 **90/90 全部出現**（含 `INDEX.md`／`STATUS.md`／`WORKPKG-O.md`／`WORKPKG-S.md` 自身與 4 個子目錄全部檔案）。
- 無新增金鑰／密碼／權杖字串。
- 未修改 docs/ 以外檔案；未執行任何對外動作（PSL、律師聯繫、公告）。

## 六、建議下一步（依賴其他工作包）

1. 使用者回覆 §二 → 回填 `decisions.md` 狀態欄，0.1 轉「完成」。
2. C／S 包叢集實測後回填 `runbooks/` 的 `[待實測]`，以及 `ops/cost-protection.md` 的 CNI／OpenCost 標記。
3. 3.10 成本模型定案後回填 `ops/plans-and-quotas.md`、`ops/cost-protection.md`、`ops/sla-and-status.md` 數值。
4. 法務回覆保留年限與主體資訊後，更新 `ops/retention-policy.md` 與 `legal/` 四份文件，再送律師審閱。
5. 重產 `phase0-coverage.md` 等覆蓋率表以反映 0.6 現況。
