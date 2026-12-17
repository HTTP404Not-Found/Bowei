# WORKPKG-FD — 使用者待拍板清單（OWNER-ACTIONS.md）

> 日期：2026-12-16｜執行者：subagent（工作包 FD）
> 範圍：只新增 `docs/OWNER-ACTIONS.md` 與本檔。未刪除或搬移任何檔案；未寫入任何金鑰。
> 目標：把「0.6a PSL／0.5 Docker 訂閱／1.47 金流」三項待決策，連同其他阻塞下游的工程決策與需使用者親自的 blockers，整理成一頁清單。

## 結論

1. **`docs/OWNER-ACTIONS.md` 已建立（一頁）**，分三段：
   - **§一 待拍板決策 D1–D6**：每項含「要你什麼／選項／影響／不做的後果」。D1 金流商（1.47）標為最優先，選項以 `docs/evaluations/payment-provider.md` 之建議方向收斂（綠界優先、TapPay 備選、藍新比價、Stripe 現階段不宜）；D2 Docker 訂閱（0.5）、D3 PSL 提交（0.6a）為任務指定的另兩項；D4 定價、D5 Google 聯合登入、D6 法律文件為連帶阻塞項。
   - **§二 Blockers B1–B6**：需使用者親自做、工程端無法代勞的事項——SNS 確認信×2（platform-alerts＋abuse-alerts）、Cloudflare API token、Google OAuth client、AWS Academy Lab 重啟、PSL 提交確認、Docker Hub 帳號。每項附阻塞後果與出處檔。
   - **§三 建議拍板順序**：B1（5 分鐘、解鎖告警鏈路）→ D1 → D4 → D2/D3/D5 → D6（時程最長）。
2. **來源全部可追溯**：未新建任何決定；所有選項、建議值、【推定】標記均引用既有文件（pending-decisions.md 43 條、decisions.md 26 項、pricing.md、payment-provider.md、cognito-google-federation.md、WORKPKG-B/CI/DN/EM 等）。
3. **與 pending-decisions.md 的分工**：OWNER-ACTIONS 只收「阻塞下游工程或對外承諾」的關鍵項（6 決策＋6 blockers）；其餘 30+ 條指向 pending-decisions.md，不重複收錄。

## 證據（引用來源）

| 內容 | 出處 |
|---|---|
| 金流四家比較與建議方向（綠界優先） | `docs/evaluations/payment-provider.md` §2、§4 |
| Docker 訂閱 Team／Business【推定】、PAT 未建 | `docs/decisions.md` #14、`docs/phase0-baseline.md` §0.5 |
| PSL 提交屬對外動作、需 `_psl` TXT＋續約 2 年 | `docs/decisions.md` #6、`docs/STATUS.md`、`docs/WORK-PACKAGE-PLAN.md` |
| 六方案建議價（0／29／79／199／799／279）與 plans.yaml 全 null | `docs/pricing.md`（WORKPKG-CV）、`docs/WORKPKG-CL.md` §5 |
| Google 聯合登入預設不開；OAuth client 只有人能建（R2）；pool domain 等硬前置 | `docs/cognito-google-federation.md` §2 D1、§7 R1–R4 |
| SNS 兩顆 topic 訂閱皆 PendingConfirmation、需收件匣點連結 | `docs/WORKPKG-CI.md` 未解決事項 #1、`docs/WORKPKG-EM.md` 未解決事項 #1 |
| Cloudflare API token 阻塞 0.14 | `docs/WORKPKG-B.md` §二 |
| Lab session 結束、重啟需使用者登入 AWS Academy | `docs/WORKPKG-DN.md` §研判 |
| 43 條待確認總表（A 21 條使用者拍板／B 22 條可工程收斂） | `docs/ops/pending-decisions.md` |

## 未解決事項

1. **D1–D6 全部待使用者拍板**：本包不定案任何項目；拍板後需回填對應文件之【待確認】標記與 pending-decisions.md（按其「使用規則」第 1 條）。
2. **B1 依賴 B4**：若 Lab session 已結束，AWS 側操作（含確認後補跑送達驗證）需先重啟 Lab；但「點確認信」本身只需收件匣，不受 Lab 影響。
3. **藍新／TapPay 費率【待查】**：payment-provider.md 標注官方費率頁擋爬；若使用者選藍新或 TapPay，簽約前需直接向業者索取報價。
4. **OWNER-ACTIONS 為快照**：pending-decisions.md 或各 WORKPKG 後續更新時，本頁 §二 blockers 表需同步（建議主 agent 在每次有新「需使用者」事項時回填）。
5. **未更新 STATUS-MATRIX／STATUS.md**：超出本包寫入範圍（只寫兩新檔）；STATE 矩陣落後問題已知（WORKPKG-CL 未解決事項 #4）。

## 遵守事項

- 只新增兩檔（OWNER-ACTIONS.md、本檔）；未刪除或搬移任何檔案。
- 未寫入任何金鑰；文件僅含 email endpoint、topic 名稱、檔案路徑。
- 繁體中文台灣用字；【推定】【不確定】【待查】標記保留。
- 同一步驟失敗未達 3 次（寫入均一次成功）。
