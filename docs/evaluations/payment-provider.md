# 評估：金流服務商比較（decisions.md 第 10 項）

> 版本：v0.1（2026-12-16）｜對應 tasks 1.47「金流服務商 `[待確認]`」（project-brief 第 347 行）。
> 狀態標記：【未實測】＝未在環境中驗證；【推定】＝依公開資料之建議值；本文件僅供使用者拍板，**不構成決定**（decisions.md 明定此項「不推定」）。

## 1. 目的

比較 Stripe、綠界 ECPay、TapPay、藍新 NewebPay 四家在本平台（hwyuan portal 租戶計費）的適用性，
涵蓋：台灣在地支援、手續費、訂閱／儲值能力、API 介面、稅務／電子發票，作為 decisions.md 第 10 項的決策輸入。

## 2. 比較總表

| 面向 | Stripe | 綠界 ECPay | TapPay | 藍新 NewebPay |
|---|---|---|---|---|
| 公司／主體 | Stripe, Inc.（美國） | 綠界科技（台灣，統一集團體系） | Cherri Tech（台灣） | 藍新科技（台灣） |
| 信用卡手續費（國內） | 無公開台灣費率頁（stripe.com/tw/pricing 404）【待查】 | 2.75% 未稅＋每筆 1 元處理費；特約賣家 1.85%–2.75% 議定 | 2.75% 未稅（另收開辦費 NT$5,000＋會員年費 NT$11,000/年） | 約 2.8% 含稅（第三方整理，官方頁擋爬【待查】） |
| 國外卡 | 國際強項，多幣別 | 限特約賣家 | 3.5% 未稅 | 有國外卡收款服務 |
| ATM 虛擬帳號／超商代碼 | ✗ 不支援 | ATM 1%（最低 15 元）；超商代碼 31 元、條碼 16 元 | 線上 ATM 1%（最低 15 元，上限 49,999）；無超商代碼繳費 | ATM／網路 ATM 約 1%；超商代碼 28 元 |
| 行動支付 | 多（視地區） | Apple Pay 2.75%；TWQR、街口、iPASS（部分限特約） | Apple Pay／Google Pay／LINE Pay／街口／悠遊付／全盈+Pay／全支付／一卡通／AFTEE（LINE Pay 等過閘道 0.3%/筆） | Apple Pay、Google Pay、LINE Pay 等 |
| 訂閱／定期定額 | 原生 Billing（subscription＋webhook，業界標竿） | 支援信用卡定期定額交易（官網首頁明示） | 支援信用卡定期定額（限 TapPay 收單；另有「信用卡效期自動更新」加值 NT$3,000/月） | 支援定期定額（官方服務頁明示） |
| API 介面 | REST＋官方 SDK（Node/Python/Ruby/Java/Go/PHP），webhook 完善 | Hash 驗證（HashKey/HashIV/加密）串接，回呼 Notify/ClientBack | Direct Pay JS SDK 嵌入式（不轉址），REST API，開發者文件完整（docs.tappaysdk.com） | HTTP API＋Hash 驗證，回呼機制類似綠界 |
| 電子發票（台灣） | ✗ 無在地電子發票；僅 Stripe Tax（跨境稅務計算） | 有：電子發票服務，首年優惠 0 元 20,000 張，其後 5,000 張 $3,600／年 | 有：電子發票加值服務（費率【待查】） | 有：電子發票整合服務【待查官方費率】 |
| 撥款／結算 | 依地區（TW 待查） | 付款後 10 日內撥款；跨行提領 15 元（永豐戶頭 0 元） | 依商店規模議定【待查】 | 提領每筆 10 元，每月前 5 次免（第三方整理【待查】） |
| 開辦成本 | 無月費、無設定費（按交易抽成） | 無設定費（一般賣家 30 日收款額度：個人 20 萬、商務 50 萬） | 開辦費 NT$5,000＋年費 NT$11,000 | 無年費、無設定費（第三方整理） |
| 申請門檻（在岸個人／公司） | 需海外公司主體，無法以在地身分直接申請 | 可（公司或個人，個人有收款額度限制） | 可 | 可 |

## 3. 各商摘要與來源

### 3.1 綠界 ECPay
- 官網：https://www.ecpay.com.tw/ ；費率表：https://www.ecpay.com.tw/Business/Payment_Fees
- 國內信用卡 2.75%＋每筆 1 元處理費（未稅，另加 5% 營業稅）；ATM 虛擬帳號 1%（最低 15 元）；超商代碼 31 元。
- 一般賣家付款後 10 日內撥款；有電子發票加值服務（首年 20,000 張 0 元優惠）。
- 支援信用卡一次付清、分期、定期定額、Apple Pay、TWQR（來源：官網首頁與費率表）。

### 3.2 TapPay（Cherri Tech）
- 費率頁：https://www.tappaysdk.com/taiwan-zhtw/help/pricing
- 系統開辦費 NT$5,000（一次性）＋會員年費 NT$11,000/年；國內卡 2.75%、國外卡 3.5%（未稅）。
- 特色為嵌入式結帳（不轉址），對訂閱制／自訂結帳流程友善；定期定額限 TapPay 收單（第三方：https://neticrm.tw/resources/255 ，該頁擋爬未能全文核實【待查】）。
- 開發者文件：https://docs.tappaysdk.com/tutorial/zh/documents.html ；範例：https://github.com/TapPay/

### 3.3 藍新 NewebPay
- 官網：https://www.newebpay.com/ （費率頁 www.newebpay.com/FeeRate 有 AntiBot 阻擋，無法直接引用官方數字【待查】）。
- 信用卡收款、國外卡、分期、定期定額、快速結帳（來源：https://cwww.newebpay.com/website/Page/content/service_creditcard ，搜尋快照）。
- 費率約信用卡 2.8% 含稅、ATM 約 1%、超商代碼 28 元、無年費設定費（第三方比較文：https://www.design-hu.com.tw/woocommerce/woocommerce-indro/woocommerce-payment-gateway-comparison.html ，2026-10 更新；屬非官方，簽約前需向藍新確認）。

### 3.4 Stripe
- 無公開的 Stripe 台灣費率頁（https://stripe.com/tw/pricing 與 /tw/pricing-local 均 404）；全球費率見 https://stripe.com/pricing ，TW 實際費率【待查】。
- 不支援 ATM 虛擬帳號、超商代碼等在地支付方式；且第三方指出「台灣個人或公司無法直接以本地身分申請，通常需透過海外公司主體註冊」（來源：同上 design-hu 比較文）。
- 強項：Subscription Billing、完善 REST/SDK、webhook、跨境多幣別、Stripe Tax（https://docs.stripe.com/tax/supported-countries/asia-pacific ）。
- 無台灣電子發票整合。

### 3.5 第三方比較文（費用旁證）
- 鵠學苑 WooCommerce 金流比較（2026-08 發布、2026-10 更新）：https://www.design-hu.com.tw/woocommerce/woocommerce-indro/woocommerce-payment-gateway-comparison.html

## 4. 建議（供使用者拍板，非最終決定）

**建議方向：以一家「在地金流」為主，Stripe 僅作為跨境／海外主體時的補充選項。**

理由：
1. 本平台租戶以台灣用戶為主（privacy-policy.md 已聲明「付款工具由金流商處理，平台不儲存完整卡號」），ATM 虛擬帳號與超商代碼是本地用戶常見付款方式，只有綠界、藍新、TapPay 支援；Stripe 不支援。
2. 電子發票是租戶（B2B 租戶）可能需求；Stripe 無發票整合，綠界／TapPay／藍新皆有。
3. 若選單一主力：
   - **綠界 ECPay**：費率低且無年費、支付方式最全（含超商代碼）、發票體系成熟、申請門檻低；適合「先求有、覆蓋廣」。
   - **TapPay**：嵌入式結帳與訂閱體驗最好、API 最現代，但有 NT$16,000 首年固定成本（開辦費＋年費），交易量小時攤銷不划算；適合「訂閱制比重大、工程資源充足」。
   - **藍新**：費用結構與綠界相近、無固定成本，定期定額亦支援；可作為綠界的備選比價對象。
4. Stripe 只有在平台以海外主體（如美國公司）收款、或未來做跨境 SaaS 時才值得引入；現階段作為唯一金流不可行（在地支付方式與發票缺位、申請門檻高）。

**決策所需補充資料（待查）**：藍新與 TapPay 官方簽約費率、各商撥款天期與退款規則、Stripe TW 實際費率（若評估海外主體）。

## 5. 對 portal 的介面影響

無論選哪家，`hwyuan-portal`（backend/frontend）需實作以下共通介面（與 decisions.md 第 10 項聯動）：

1. **計費抽象層**：backend 定義 `PaymentProvider` 介面（create_charge / verify_callback / refund / query_status），四家 API 形態不同（綠界藍新為 Hash 簽名＋轉址回呼；TapPay 為嵌入式 SDK；Stripe 為 REST＋webhook），抽象層可讓未來換商不動上層。
2. **回呼端點**：backend 需暴露 `POST /api/payments/callback`（綠界 Notify/CheckCode、藍新 回呼、TapPay webhook、Stripe webhook），並做簽名驗證與幂等處理；前端結帳頁依 provider 切換「轉址」或「嵌入式」流程。
3. **訂閱／餘額模型**：若走訂閱制（定期定額），需 `subscriptions` 表記錄周期與下次扣款日；若走儲值／額度（plans-and-quotas.md 的額度控管），需 `balance` 與交易流水表——兩條路線對 DB schema 影響不同，選定 provider 後才能定稿。
4. **敏感資料邊界**：維持 privacy-policy.md 聲明——平台不落地完整卡號；TapPay／綠界卡號由金流商端 tokenization，Stripe 同理（token），但需確認各家 PCI 等級與個資條款後更新 privacy-policy 的「金流商」欄位。
5. **發票流程**：若選綠界/TapPay/藍新，電子發票開立（載具、獎項）由金流商 API 處理，portal 只需記錄發票號碼於訂單；若選 Stripe 則發票需另接在地方案（如雙軌：金流＋會計軟體）。
6. **環境**：各商皆有 sandbox/測試環境，launch-checklist.md 5 節要求的「真實測試交易＋退款／作帳正確」需在生產環境驗收，金鑰一律走 K8s Secret，不寫入 repo（全域規則）。

## 6. 未解決事項

- [ ] 使用者拍板金流商（decisions.md 第 10 項、本文件第 4 節僅供參）。
- [ ] 藍新官方費率頁被 AntiBot 擋，簽約前需直接向藍新索取報價單【待查】。
- [ ] TapPay 定期定額的正式文件條目未能在官網完整核實【待查】。
- [ ] Stripe TW 實際費率與申請資格（若考慮海外主體）【待查】。
- [ ] 各家退款時限與爭議款處理條款需於簽約時核對。
