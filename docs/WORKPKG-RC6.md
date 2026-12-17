# WORKPKG-RC6 — 文件：決策落地＋待決清單更正（12-17 第二輪拍板）

> 版本 v1.0｜2026-12-17（Asia/Taipei）｜執行者：sub-agent（RC6）
> 任務來源：WAI 12-17 第二輪回覆（PD-1～PD-8＋A14 拍板）
> 範圍：僅文件。不改 STATUS-MATRIX.md；不含任何金鑰；【推定】值不得對外承諾。

## 一、做了什麼

1. **新建 `docs/DECISIONS-DEMO.md`**（v1.0）：Demo 階段決策記錄，含決策總表（PD-1～PD-8＋A14，共 9 列）與逐項決策細節：
   - PD-1＝(a) 修 1.16 DoD：Kyverno admission 2＋background 1 放 worker（**Lab 降級**，商業化須改回）；
   - PD-2 fail-closed 測試**有條件核准**（在場、Lab 剛啟動、etcd 快照、≤15 分鐘、先停其他 agent、移除指令事先寫好）；
   - PD-3 K＝1.2 只當內部【推定】、**不算定價**；1.14 可標「完成（係數推定）」；
   - PD-4 已定案：A10 不承諾 SLA（2.29 後再評估）；
   - PD-5 已定案：A1 不定價；$440.87/月只是 Lab 成本參考；
   - PD-6 已定案：先實測，**前提為先消 `ec2:RunInstances` 權限矛盾**（JO deny vs KH／NA DryRun 通過）；
   - PD-7 已定案：SNS 已確認（H1）；
   - PD-8 已定案：破壞性演練 Demo 前不做；
   - A14：**Demo 不做付款流程，畫面標示「尚未開發」**。
   - 連動註記：0.23 之 cluster-reset 部分是否亦依 PD-8 延後，本次拍板未處理，留待 owner／後續工作包指明。
2. **修正 `docs/PENDING-DECISIONS-AND-LAB-LIMITS.md`**（v1.0→v1.1），7 處指示更正全部落地：
   1. **A13 非「與原建議相反」**：快速總覽改為「與原建議相反者為 A1／A4／A14／A18／A19」，並註明 A13 之答與原建議②一致；
   2. **PD-4 影響欄 A19→B19**：§A.1-bis PD-4 列改「B19（B 類）量測方法待實作」，並註明原為誤植；
   3. **PD-4／PD-5／PD-6 移到已定案**：自 §A.1 待拍板表移除，新增 **§A.1-bis 已定案**（含 12-17 拍板、原選項、影響、來源）；A.1 表新增 PD-8 列與 PD-1／2／3／7 拍板結果註；
   4. **A14 說法更新**：§A.2 A14 列改為「Demo 不做付款流程，畫面標示『尚未開發』」，原「金流商測試環境」說法作廢；
   5. **hop limit=2 與公網 6443 改列待修安全問題**：hop limit 列自 B.2 移出（原列留註）、公網 6443 於 B.4 加交叉註記，新增 **§C 待修安全問題**（C.1 hop limit、C.2 公網 6443，各含現況／修正方向／來源，C.1 附 CA 需 hop ≥2 之連動註記）；
   6. **B.5 cluster-reset 改 PD-8 風險取捨**：B.5 標題加「PD-8：Demo 前不做」＋導言；3.9 列改為「PD-8 拍板 Demo 前不做（風險取捨；原記『Lab 不允許』屬未驗證）」；
   7. **B.3 RunInstances 矛盾標【待實測】**：B.3 該列加【待實測】標記、JO vs KH／NA（E18／E19）矛盾說明、PD-6 先重測前提；快速總覽 B 節同步標「待實測」（其後因 RC3 第三輪結果出爐，已連同上述跨包對齊更新為「已由 RC3 消除」）。
   - **跨包對齊（RC3）**：WORKPKG-RC3（12-17 第三輪）已以 7 組 dry-run 矩陣重測消除 RunInstances 矛盾（**隨需允許、Spot 遭 `Pvoclabs2` 顯式 deny**；JO「全 deny」屬誤判——ASG 失敗實因 `aws autoscaling` CLI 無 `--dry-run` 旗標）。本包已將 B.3、快速總覽、PD-6 敘述、DECISIONS-DEMO §二.6 與問卷同步列更新為「已由 RC3 消除」（第二輪【待實測】標記保留為歷史記錄），避免文件矛盾；RC3 之註記（A.1-bis 下方註、WORKPKG-JO 更正註記）內容照實保留，僅將 RC3 註記中三個簡體字（显式／触及／允许）轉為繁體。
   - 另：版本號 v1.1＋變更記錄、彙整來源加 DECISIONS-DEMO、A.5 owner 待決 4 件加已拍板註、使用規則 1 指向 DECISIONS-DEMO.md。
3. **同步 `docs/USER-QUESTIONNAIRE.md`**（只改必要）：文末新增「第二輪拍板同步」一節（A1／A10／A14／H1／N6／N7 對應拍板），原題目全部保留。
4. 本檔 `docs/WORKPKG-RC6.md`：工作包記錄。

## 二、改了哪些檔

| 檔案 | 動作 |
|---|---|
| `docs/DECISIONS-DEMO.md` | **新建**（最終 112 行／10,554 bytes，含 typo 修訂與 PD-6 第三輪更新註） |
| `docs/PENDING-DECISIONS-AND-LAB-LIMITS.md` | 修改（v1.0→v1.1；7 處更正＋一致性修訂） |
| `docs/USER-QUESTIONNAIRE.md` | 修改（文末新增第二輪拍板同步一節；原題目未動） |
| `docs/WORKPKG-RC6.md` | 新建（本檔） |
| `STATUS-MATRIX.md` | **未改**（指令禁止；以 md5 驗證） |

## 三、驗證

- `md5sum STATUS-MATRIX.md`＝`1d395b485e3840719ee2f1db7b45077a`（與 RC6 動筆前基線一致 → 未改）。
- 簡體字掃蕩：本次新增／修改之行無簡體字；PENDING:30「条款」、PENDING:125「註记」、PENDING:164「萬事俱备」為 v1.0 既有文字，非本次範圍，未動。
- 表格完整性：B.2（Spot Fleet 列曾誤刪、已還原）、B.3、A.1／A.1-bis、§C 各表結構完整。
- 交叉引用一致性：DECISIONS-DEMO ↔ PENDING（§A.1-bis／§C／B.3，含 RC3 對齊註）↔ USER-QUESTIONNAIRE（第二輪拍板同步）三檔互指一致。
- 未碰 STATUS-MATRIX、未觸碰任何 lab 狀態或憑證；矩陣回填（1.14「完成（係數推定）」、1.16 等）留整合者。
