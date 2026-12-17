# Demo 階段決策紀錄（DECISIONS-DEMO）

> 版本 v1.0｜2026-12-17（Asia/Taipei）｜WORKPKG-RC6 建檔。
> 拍板來源：**WAI 2026-12-17 第二輪回覆**；PD 編號沿用 `docs/PENDING-DECISIONS-AND-LAB-LIMITS.md`（該檔 v1.1 已依本檔同步更新）。
> 狀態定義：**已定案**＝WAI 已拍板；**有條件核准**＝核准但附執行條件，條件未满足前不得執行。
> 紀律：本檔不改 `STATUS-MATRIX.md`（矩陣回填留整合者）；所有【推定】值不得對外承諾；本檔不含任何金鑰。

---

## 一、決策總表（12-17 第二輪）

| # | 題目 | 拍板結果 | 狀態 |
|---|---|---|---|
| PD-1 | 1.16 DoD 第 1 項（Kyverno 3 副本釘控制節點） | **(a) 修 DoD**：Kyverno **admission 2＋background 1，放 worker**（Lab 降級基準） | 已定案 |
| PD-2 | 1.16 fail-closed 主動測試（Quiet window） | **核准，但附 6 項條件**（見 §二.2） | 有條件核准 |
| PD-3 | 1.14③ 定價係數 K | **K=1.2 只當內部【推定】，不算定價**；1.14 可標「完成（係數推定）」 | 已定案 |
| PD-4 | 2.25 SLA 數字 | **不承諾**（＝問卷 A10＝①；2.29 三控制節點完成後再評估） | 已定案 |
| PD-5 | 1.14 定價 v2 六方案 | **不定價**（＝問卷 A1＝③）；**$440.87/月只是 Lab 成本參考**，非定價依據 | 已定案 |
| PD-6 | 1.4／0.22／0.23 Lab 實測 | **先實測**，但前提：**先消 `ec2:RunInstances` 權限矛盾**（見 §二.6；**第三輪更新**：矛盾已由 RC3 實測消除——隨需允許、Spot 顯式 deny） | 已定案（前提已於第三輪消除） |
| PD-7 | 1.48／1.49 告警 email 確認 | **SNS 已確認**（H1 完成） | 已定案（已完成） |
| PD-8 | 破壞性演練（3.5／3.6／3.8／3.9，含 cluster-reset） | **Demo 前不做** | 已定案 |
| A14 | 金流服務商／Demo 付款流程 | **Demo 不做付款流程，畫面標示「尚未開發」** | 已定案 |

---

## 二、逐項決策細節

### 二.1 PD-1 — 1.16 DoD 第 1 項修訂（Kyverno 拓撲）

- **原題目**：Kyverno「3 副本釘控制節點」在唯一控制節點上物理不可行（CPU requests 1585m／1600m、99%，每副本需 100m）。選項：(a) 修 DoD 接受「admission 2＋background 1、分佈 worker」；(b) 擴容控制節點後恢復 3 副本釘選；或延後。
- **12-17 拍板**：**(a)**。Kyverno **admission 2＋background 1，放 worker 節點**，定為 Lab 降級基準。
- **後續動作**：依 (a) 修訂 `plan/docs/tasks.md` 1.16 DoD 文字（原清單引用 `:146`）；1.16 升等路徑由此定。
- **來源**：12-17 第二輪拍板；WORKPKG-LU。

### 二.2 PD-2 — 1.16 fail-closed 主動測試（有條件核准）

- **原題目**：Quiet window 排定核准；窗口內 admission webhook 全掛，**全集群新資源建立會被拒**。
- **12-17 拍板**：**核准，但執行時必須同時滿足 6 項條件**：
  1. WAI（使用者）在場；
  2. Lab 剛啟動（重啟後不久、節點狀態乾淨）；
  3. 已做 etcd 快照；
  4. 測試窗口 **≤15 分鐘**；
  5. **先停其他 agent**（無平行 agent／CI／部署在跑）；
  6. **移除指令事先寫好**（還原程序於測試開始前準備完成）。
- **註記**：本次拍板未指定具體執行時段；由 owner 於 6 項條件齊備時安排；沿用「先基線存證再測」。任一條件不成立即不得執行。
- **來源**：12-17 第二輪拍板；WORKPKG-LU §三。

### 二.3 PD-3 — 1.14③ 定價係數 K

- **原題目**：Kata overhead 以 RC 帳面 320Mi／250m × 成本模型推算；選項① 採 K＝1.2＋tier 表（shared-mini 1.5／shared-std 1.2／shared-pro 1.1）＋兩附加條款；② 改 bare metal 路線。
- **12-17 拍板**：**K＝1.2 只當內部【推定】值，不算定價**。1.14 可標「**完成（係數推定）**」。
- **註記**：連動 PD-5（A1＝③ 不定價），任何價格數字（含 tier 表與附加條款值）一律不作為對外定價；K＝1.2 僅供內部容量／密度估算使用。bare metal 路線不改（Lab 無 bare metal、`pricing:GetProducts` 遭拒、量測皆 NV L1 語境）。
- **來源**：12-17 第二輪拍板；WORKPKG-LP。

### 二.4 PD-4 — 2.25 SLA 數字

- **12-17 拍板**：**已定案：不承諾**（再確認問卷 A10＝①）。理由：只有一台控制節點、Lab 階段 EC2 可能被停；待 2.29 三控制節點完成後再評估是否承諾與數字。
- **影響**：ToS 第 9 條；任何對外可用性承諾的法律責任；**B19（B 類）SLA 量測方法**待實作（原待決清單誤植「A19」，已於 v1.1 更正——A19 為 A 類 Tor relay 題，與 SLA 量測無關）。
- **來源**：12-17 第二輪拍板（再確認問卷 A10）；WORKPKG-LA §四.1；`docs/ops/pending-decisions.md` A10／B19。

### 二.5 PD-5 — 1.14 定價 v2 六方案

- **12-17 拍板**：**已定案：不定價**（再確認問卷 A1＝③；Demo 不收費、3.10 成本模型未完成）。**$440.87／月只是 Lab 成本參考**，不是定價依據。
- **影響**：`plans.yaml` `price_cents` 全 null；ToS 4.2「正式價格公告前不據以收費」持續生效；原建議價（shared-mini $0／std $49／pro $99／ded-linux $219／ded-gpu $869／ded-win2022 $299）全部維持【推定】，不公告、不承諾；專屬方案機型（HO 綁定）拍板後價格必須重算。
- **來源**：12-17 第二輪拍板（再確認問卷 A1）；WORKPKG-LR。

### 二.6 PD-6 — 1.4／0.22／0.23 Lab 實測

- **12-17 拍板**：**先實測**（維持原建議①：ASG 啟動範本用 Lab 預建 profile `LabInstanceProfile`，不必建新角色；服務連結角色可建），但**前提：先消 `ec2:RunInstances` 權限矛盾**：
  - WORKPKG-JO 實測：`ec2:RunInstances` **explicit deny**（identity policy `Pvoclabs2`，連 `--dry-run` 都拒）；
  - WORKPKG-KH／NA 實測：**LT／RunInstances DryRun 通過**（E18／E19，「EC2 啟動權限存在」）。
  - 兩組結論矛盾，須**重測**（重跑 DryRun 探針）確認現行實際授權後，才啟動 0.22／0.23／1.4 實測；待決清單 B.3 第二輪標記【待實測】。
- **第三輪更新（WORKPKG-RC3 實測，12-17）**：矛盾已消除——7 組 dry-run 矩陣證實**隨需 RunInstances 允許、Spot 遭 `policy/Pvoclabs2` 顯式 deny**；JO 之「全 deny」為誤判（其 ASG 失敗實因 `aws autoscaling` CLI 無 `--dry-run` 旗標，未觸及授權層）。CA manifests 已 apply、端到端 scale-up 實測完成；0.22 ASG 自動補機實測通過；`--cluster-reset`（0.23 本體）依 PD-8 維持不做。細節見 `docs/WORKPKG-RC3.md`。
- **既有證據**：SSM 實測確認 LabRole 已具 Cluster Autoscaler 全部 8 項 autoscaling 動作＋ec2 describe（JO）；「Lab 是否允許建 ASG」尚未驗證（JO 的 dry-run 因 CLI 語法三次失敗停手，未觸及授權層）。
- **連動註記**：0.23 含 `--cluster-reset` 還原驗證，而 PD-8 拍板「破壞性演練 Demo 前不做」；0.23 之 cluster-reset 部分是否亦依 PD-8 延後，**本次拍板未處理，留待 owner／後續工作包指明**。
- **來源**：12-17 第二輪拍板；問卷回覆 N6／N7；WORKPKG-JO、WORKPKG-LH、WORKPKG-HJ。

### 二.7 PD-7 — 1.48／1.49 告警 email 確認

- **12-17 拍板**：**SNS 已確認**（H1 完成）：2 封 SNS 訂閱確認（`hwyuan-platform-alerts`＋`hwyuan-abuse-alerts`）已完成確認程序。
- **影響**：告警送達鏈路解除阻塞；1.48／1.49 之「owner email 確認未做」前提消失；矩陣狀態回填留整合者（本包不改矩陣）。
- **來源**：12-17 第二輪拍板；OWNER-ACTIONS B1；WORKPKG-KJ §2.3、§3.1。

### 二.8 PD-8 — 破壞性演練 Demo 前不做

- **題目**：破壞性演練（3.5 真實停機、3.6 真 AZ 故障演練、3.8 真重建、3.9 資料還原含完整 `--cluster-reset` 還原）是否於 Demo 前執行。（本項為 12-17 第二輪新增之決策項，原待決清單無對應編號與選項文字。）
- **12-17 拍板**：**Demo 前不做**。
- **影響**：DoD 強度判準（3.5–3.9）維持未驗證，矩陣維持「部分／未做」並列為風險；`PENDING-DECISIONS-AND-LAB-LIMITS.md` B.5 之「未做」由「Lab 權限限制」改列「**風險取捨**」（cluster-reset 權限面是否被 Lab 允許實屬未驗證，非已證實之限制）；Demo 後或正式環境再評估。
- **來源**：12-17 第二輪拍板。

### 二.9 A14 — Demo 付款流程

- **原題目**：金流服務商（問卷 A14＝⑤ 暫不決定；原建議綠界 ECPay 優先）。
- **12-17 拍板**：**Demo 不做付款流程，畫面標示「尚未開發」**。原「Demo 展示付款流程用金流商測試環境」之說法作廢。
- **影響**：1.47 付款整合於 Demo 不實作；console 付款相關畫面以「尚未開發」提示；金流服務商選擇仍暫緩至營運主體決定（原建議綠界僅列候選、非承諾）；計費抽象層／回呼端點／ToS 4.6 全等此決定鏈。
- **來源**：12-17 第二輪拍板；OWNER-ACTIONS D1；WORKPKG-RC6。

---

## 三、與其他文件的關係

- `docs/PENDING-DECISIONS-AND-LAB-LIMITS.md` **v1.1**：PD-1～PD-8 狀態依本檔更新；PD-4／PD-5／PD-6 移至 §A.1-bis（已定案）；A14 說法更新；hop limit=2 與公網 6443 自 B 節移至 §C（待修安全問題）；B.5 cluster-reset 改列 PD-8 風險取捨；B.3 RunInstances 矛盾標【待實測】。
- `docs/USER-QUESTIONNAIRE.md`：僅於末尾新增「第二輪拍板同步（2026-12-17）」註記（A1／A10／A14／H1／N6・N7），問卷本文保留為原題目記錄。
- `docs/DECISIONS-LOG.md`：**未改**（該檔為 project-brief 級 26 條決策之時間線；本檔為 Demo 階段 PD 拍板，其整併留待後續整合者）。
- `STATUS-MATRIX.md`：**未改**（本包紀律）；1.14「完成（係數推定）」等矩陣回填留整合者。

## 四、使用規則

1. 本檔摘述自 WAI 12-17 第二輪回覆；若與回覆原文不盡一致，**以原文為準**（摘述：WORKPKG-RC6）。
2. 任何【推定】值（K＝1.2、tier 表、$440.87、SLA 數字、原建議價）在商業化拍板前不得對外承諾。
3. PD-2 測試執行前，§二.2 之 6 項條件須逐項確認成立；任一不成立即不得執行。
4. PD-3 之 K＝1.2 僅供內部容量／密度估算；PD-5 不定價，$440.87 只是 Lab 成本。
5. PD-8：破壞性演練 Demo 前不做；如需提前執行，須 WAI 重新拍板。