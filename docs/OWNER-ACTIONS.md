# 使用者待拍板清單（OWNER-ACTIONS）

> 版本 v1.0｜2026-12-16｜工作包 FD 產出。
> 用途：一頁看清「需要你決定什麼」與「需要你親自做什麼」。完整 43 條待確認項目見 `docs/ops/pending-decisions.md`；本頁只收**阻塞下游工程或對外承諾**的關鍵項。
> 規則：未拍板前，相關文件維持【草稿】；任何【推定】值不得對外承諾。

## 一、待拍板決策（選一個，或裁示）

### D1｜金流服務商（1.47，decisions.md #10）★最優先
- **要你什麼**：選定一家金流商，授權簽約／申請。
- **選項**（比較見 `docs/evaluations/payment-provider.md`）：
  - **綠界 ECPay**（建議優先）：在地支付方式最全（信用卡／ATM 虛擬帳號／超商代碼）、有電子發票、無年費、申請門檻低；信用卡 2.75%＋每筆 1 元。
  - **TapPay**（備選）：嵌入式結帳、訂閱體驗最好；但首年固定成本 NT$16,000（開辦 5,000＋年費 11,000），交易量小時不划算。
  - **藍新 NewebPay**：費用結構近似綠界、無固定成本；官方費率頁擋爬，簽約前需索取報價。
  - **Stripe**：不支援 ATM／超商代碼、無台灣電子發票、需海外主體——現階段不宜作唯一金流。
- **影響**：計費抽象層、回呼端點、訂閱／儲值 DB schema、ToS 第 4.6 條與 privacy-policy 金流欄位全部等這個決定。
- **不做的後果**：1.47 金流串接無法開工；launch-checklist §5「金流與計費」4 項全 ❌；無法正式收費。

### D2｜Docker 訂閱等級（0.5，decisions.md #14）
- **要你什麼**：拍板 Docker Hub 訂閱等級（Team／Business 為【推定】建議），並決定由誰建立上游帳號。
- **選項**：Team／Business／先用免費層（有限流風險）。
- **影響**：上游帳號 PAT（限縮 Repo Public Read-only）存入 Secrets Manager；0.15 ECR pull-through、1.34 catalog 映像搜尋的上游來源。
- **不做的後果**：映像拉取受 Docker Hub 匿名限流；1.34／0.15 無穩定上游；租戶部署成功率與速度無保障。

### D3｜PSL 提交（0.6a，decisions.md #6）
- **要你什麼**：確認是否正式將 `apps.hwyuan.uk`／`tcp.hwyuan.uk` 提交 Public Suffix List 私有區段（對外動作）。
- **前置條件**：網域續約剩餘超過 2 年＋`_psl` TXT 紀錄（提交前需先補）。
- **影響**：萬用子網域 `<應用>-<用戶>.apps.hwyuan.uk` 的 cookie 隔離與安全邊界；子網域回收天數（A9，建議 30 天）連動。
- **不做的後果**：租戶子網域對上層網域來說仍是「同站」，跨租戶 cookie／安全隔離弱化；多租戶隔離承諾打折。

### D4｜方案定價（3.10／pending-decisions A1）
- **要你什麼**：確認 `docs/pricing.md` 六方案建議價（shared-mini $0／std $29／pro $79／ded-linux $199／ded-gpu $799／ded-win2022 $279，全部【推定】）。
- **影響**：`plans.yaml` 之 `price_cents` 回填（現全 null）；信任分級「付款驗證後升級」機制。
- **不做的後果**：無法正式收費；ToS 第 4.2 條「正式價格公告前不據以收費」持續生效。

### D5｜Google 聯合登入（0.18，decisions.md #11）
- **要你什麼**：拍板租戶池是否開放 Google 登入（預設：只開 Email／密碼，暫不开）。
- **影響**：若開——需在 Google Console 建 OAuth client（只有人能建，見 blockers B3）＋Cognito pool domain 等 4 個硬前置（`docs/cognito-google-federation.md` §7）。
- **不做的後果**：租戶只能用 Email／密碼；0.18 的 Google 部分凍結（不阻塞上線）。

### D6｜法律文件生效前提（A15–A18）
- **要你什麼**：提供營運者法律主體名稱、統一編號、地址；確認準據法（建議：中華民國法律＋臺北地院）；排程律師審閱 4 份 legal 草稿。
- **不做的後果**：ToS／privacy／AUP／檢舉流程 4 份文件無法生效對外公告；0.6 DoD 卡住。

> 其餘 30+ 條（保留期限、SLA、支援窗口、刪除冷靜期等）見 `docs/ops/pending-decisions.md`，多可在 B 類實測後回填，不逐項阻塞工程。

## 二、Blockers：需要你親自做（工程端無法代勞）

| # | 事項 | 你做什麼 | 阻塞後果 | 出處 |
|---|---|---|---|---|
| B1 | **SNS 確認信 ×2** | 到 `112021004@live.asia.edu.tw` 收件匣，點兩封「AWS Notification - Subscription Confirmation」連結（`hwyuan-platform-alerts` 與 `hwyuan-abuse-alerts` 各一封，需各自確認）。若收不到，改用其他可收信信箱重新訂閱 | GuardDuty 告警與濫用告警**完全送不到人**（訂閱確認前 AWS 不投遞，非故障）；告警分級、租戶停權流程全阻塞 | `docs/WORKPKG-CI.md`、`docs/WORKPKG-EM.md` |
| B2 | **Cloudflare API token** | 提供 Cloudflare API token（以 `TF_VAR_cloudflare_api_token` 傳入，**不入庫**） | 0.14 委派記錄與萬用 DNS 無法 plan/apply | `docs/WORKPKG-B.md` |
| B3 | **Google OAuth client**（若 D5 拍板「開」） | 在 Google Auth Platform 建 Web application client，取得 client id＋secret（secret 只顯示一次，當場存 Secrets Manager） | Google 聯合登入整條鏈路無法落地 | `docs/cognito-google-federation.md` §7 R2 |
| B4 | **AWS Academy Lab 重啟** | Lab session 已結束、憑證撤銷；重啟需你登入 AWS Academy 入口操作 | 所有 AWS 側操作（含 B1 確認後補跑送達驗證）暫時不可執行 | `docs/WORKPKG-DN.md` |
| B5 | **PSL 提交確認**（若 D3 拍板「送」） | 確認送出＋補 `_psl` TXT 紀錄所需的網域控制權 | 0.6a 無法執行（對外動作，需使用者確認） | `docs/STATUS.md`、decisions.md #6 |
| B6 | **Docker Hub 帳號／訂閱**（若 D2 拍板） | 建立上游帳號、建 PAT、決定訂閱等級 | 0.5 未開始，pull-through／catalog 無上游 | `docs/phase0-baseline.md` §0.5 |

## 三、建議拍板順序

1. **B1（SNS 確認信）**——5 分鐘即可完成，解鎖告警鏈路，成本最低。
2. **D1（金流商）**——建議綠界優先、TapPay 備選；決定後才能排 1.47 工程。
3. **D4（定價）**——與 D1 連動（定價＋金流＝可收費）。
4. **D2／B6（Docker 訂閱）**、**D3／B5（PSL）**、**D5／B3（Google 登入）**——可批次處理。
5. **D6（法律主體＋律師）**——上線公告前的硬前提，時程最長，宜早啟動。
