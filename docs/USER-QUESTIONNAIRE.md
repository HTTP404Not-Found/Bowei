# WAI 決策問卷（完整版 v2）— 2026-12-16

> 用途：一次收齊所有「要你決定」與「Lab 不可能」的事項。
> 這份完整收錄 `docs/ops/pending-decisions.md` 的 A 類 21 條，加上 `docs/OWNER-ACTIONS.md` 的 2 條（A22 Google 登入、A23 Docker Hub 訂閱），共 23 條；另附「需要你親手做的」6 條 和「Learner Lab 做不到的」7 條。
> 回覆方式：逐題一行，例如「A14=綠界，A10=Phase 1 不承諾，…」；不回的代表維持【推定】不定案。

---

## 第一部分：需要你拍板（A 類，23 條）

| # | 題目 | 選項 | 建議 |
|---|---|---|---|
| **A1** | 各方案價格與計費單位（= 六方案建議價） | ① 接受 shared-mini $0／std $29／pro $79／ded-linux $199／ded-gpu $799／ded-win2022 $279　② 要改　③ 不定價 | ①（全為【推定】，見 docs/pricing.md） |
| **A2** | 方案命名與分級（是否保留 shared-mini/std/pro 三級） | ① 保留三級　② 整併兩級 | ① |
| **A3** | 專屬節點機型與 GPU 數量 | ① 依成本模型選型　② 另定 | 待 3.10 成本模型（Lab 降級值不可作正式依據） |
| **A4** | 單租戶是否允許多 namespace | ① 不允許（每租戶一個 ns）　② 允許 | ① |
| **A5** | 保留期限之法規需求（個資法、商業會計、稅務） | 30 天／90 天／1 年／3 年／5 年（各類別分別定） | 需法務確認；帳務紀錄建議至少 3 年 |
| **A6** | 帳務紀錄保存年限是否需 5 年或更久 | 3 年／5 年／其他 | 待法務 |
| **A7** | CloudTrail S3 是否加 Object Lock（WORM） | ① 加　② 不加 | ② 不加（成本與複雜度高） |
| **A8** | 刪除帳號之冷靜期天數 | 7／14／30 天 | 30 天 |
| **A9** | 子網域回收天數（與 PSL 0.6a 連動） | 7／30／60 天 | 30 天 |
| **A10** | 是否承諾 SLA、目標值與補償比例 | ① Phase 1 不承諾　② 99.5%＋99.9%　③ 其他 | ①（等 2.29 三控制節點後再公告） |
| **A11** | 狀態頁網域與靜態頁架構 | ① status.hwyuan.uk＋CloudFront　② Cloudflare Pages　③ Route 53＋S3 | ①；Lab 期間暫緩 |
| **A12** | 支援窗口與是否 24×7 付費支援 | ① 僅工作日 09:00–18:00（Asia/Taipei）　② 24×7 | ①；abuse 收件 24×7（自動收件） |
| **A13** | 是否建置 console 工單系統與檢舉表單 | ① 建置　② email only | ② |
| **A14** | 金流服務商（1.47） | ① 綠界 ECPay　② TapPay　③ 藍新　④ Stripe　⑤ 暫不決定 | ① 綠界（詳見 docs/evaluations/payment-provider.md） |
| **A15** | 營運者法律主體名稱、統一編號、地址 | 請提供 | — |
| **A16** | 準據法與管轄法院 | ① 中華民國法律＋臺北地院　② 其他 | ① |
| **A17** | 責任上限／條款變更通知期（14 日）／18 歲門檻 | ① 接受草稿值：12 個月費用上限／14 日／18 歲　② 要改 | ①（需律師確認） |
| **A18** | 律師審閱排程（4 份 legal 草稿） | ① 排　② 暫不排 | ① 上線公告前完成 |
| **A19** | Tor relay／公開 resolver 等高風險用途 | ① 一律禁止　② 個案核准 | ② |
| **A20** | 濫用案件時限、申訴期限（7 日）、覆核時限（10 工作日） | ① 接受草稿：24h／3 工作日／5 工作日初判；7 日申訴；10 工作日覆核　② 要改 | ① |
| **A21** | 介紹網站是否使用分析 cookie | ① 使用（需同意機制）　② 不使用 | ② |
| **A22** | Google 聯合登入（0.18） | ① 開　② 暫不開 | ② 暫不開（要開需另做 H3） |
| **A23** | Docker Hub 訂閱等級（0.5） | ① Team　② Business　③ 先用免費層　④ 不決定 | ① |

> 另有 **B 類 22 條**（B1–B22：配額數值、備份保留天數、SLA 量測方法、費用異常門檻…），是我們可自行實測定案的，**不需要你逐項拍板**，全文見 `docs/ops/pending-decisions.md` §B。

---

## 第二部分：需要你親自動手（H 類，6 條）

| # | 做什麼 | 阻塞什麼 |
|---|---|---|
| **H1** | 到 `112021004@live.asia.edu.tw` 點 **2 封** AWS SNS 訂閱確認信（`hwyuan-platform-alerts`＋`hwyuan-abuse-alerts`） | 告警完全送不到人 |
| **H2** | 提供 Cloudflare API token（用 `TF_VAR_cloudflare_api_token` 傳，不入庫） | DNS／0.14 委派 |
| **H3** | 建 Google OAuth client（只有 A22=① 才需要） | Google 登入 |
| **H4** | 進 AWS Academy 重啟 Lab（你先前訊息提到每 3 小時會刷新一次） | 所有 AWS 側操作 |
| **H5** | 建 Docker Hub 帳號＋PAT（設定 Docker Hub 訂閱後） | pull-through／catalog |
| **H6** | 送出 PSL PR（需 `_psl` TXT 記錄） | 0.6a |

---

## 第三部分：Learner Lab 做不到的（N 類，7 條，需正式 AWS 帳號）

| # | 項目 | 原因／證據 |
|---|---|---|
| **N1** | 0.9 GitHub OIDC IAM 角色、0.19 IAM 節點角色、1.2a 自架 IRSA | `iam:CreateRole` implicitDeny（STATUS-MATRIX「本機無法」3 列；WORKPKG-A.md:141、WORKPKG-AI.md:64） |
| **N2** | 1.29 GPU 節點（g4dn／g5） | Lab 機型 explicit deny（WORKPKG-I.md:24、WORKPKG-BW.md:62） |
| **N3** | 2.13–2.21 Windows 節點 | Lab 無 Windows 節點（WORKPKG-AG.md:68） |
| **N4** | 1.65 CloudFront | `cloudfront:ListDistributions`／`CreateDistribution` 回 AccessDenied（WORKPKG-KY.md:11,33–34） |
| **N5** | Route 53 Resolver DNS Firewall、GuardDuty Runtime Monitoring、SES | DNS Firewall：`route53resolver` AccessDenied（WORKPKG-ID.md:27）；SES：`ses:GetAccount`／`ListEmailIdentities` AccessDenied（WORKPKG-HB.md:46）；Runtime Monitoring：detector 狀態 DISABLED、未嘗試啟用（非 deny，WORKPKG-ID.md:28） |
| **N6** | 2.1b 跨帳號 AWS Backup、0.29 三控制節點（選做）、1.4 Cluster Autoscaler 實跑 | 【推定】需 apply／多帳號／多節點 |
| **N7** | 0.22／0.23 ASG 自動復原實演 | 目前只做到 terraform validate／plan（WORKPKG-HJ.md）；未試 apply，是否被 Lab 拒【不確定】 |

---

**回覆格式**：`A1=①，A14=①，A10=①，A4=①，A15=…`；H 類做到哪個回哪個即可。

---

## 第二輪拍板同步（2026-12-17，WORKPKG-RC6）

> 以下題目已於 WAI 12-17 第二輪回覆拍板；本問卷保留為原題目記錄，完整決策記錄見 `docs/DECISIONS-DEMO.md`，待決清單（`docs/PENDING-DECISIONS-AND-LAB-LIMITS.md` v1.1）已同步更新。

| 題目 | 12-17 第二輪拍板 |
|---|---|
| A1（各方案價格） | ＝PD-5：**不定價**；$440.87/月只是 Lab 成本參考，非定價依據 |
| A10（SLA） | ＝PD-4：**不承諾**；2.29 三控制節點完成後再評估 |
| A14（金流服務商） | **Demo 不做付款流程，畫面標示「尚未開發」**；服務商選擇仍暫緩至營運主體決定（原建議綠界僅列候選） |
| H1（SNS 訂閱確認） | ＝PD-7：**已確認**（2 封 SNS 訂閱確認完成）；1.48／1.49 告警確認阻塞解除 |
| N6／N7（ASG／CA 實測） | ＝PD-6：**先實測**；前提為先消 `ec2:RunInstances` 權限矛盾（JO deny vs KH／NA DryRun 通過），重測確認後才啟動（**已於第三輪 RC3 重測消除**：隨需允許、Spot 顯式 deny；0.22 實測通過，見 `docs/WORKPKG-RC3.md`） |

其他拍板（PD-1 Kyverno 拓撲修 DoD、PD-2 fail-closed 有條件核准、PD-3 K＝1.2 只當內部【推定】、PD-8 破壞性演練 Demo 前不做）非本問卷題目，見 `docs/DECISIONS-DEMO.md`。
