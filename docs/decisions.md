# 開工參數決策表（任務 0.1）

> 版本：v0.1（2026-12-16）｜依據：`plan/docs/project-brief.md`〈開工前需要你決定的參數〉（第 333–359 行）、`tasks.md` 0.1 DoD
> **v0.2（2026-12-16，WORKPKG-JX）**：新增 §五——26 項逐項「已實證／已拍板／待 owner」標記，並與 `OWNER-ACTIONS.md` D1–D6、B1–B6 及 `ops/pending-decisions.md` A 類對齊。
> **v0.3（2026-12-16，WORKPKG-LK）**：新增 §六——任務 0.2 DryRun 複測、0.3 RKE2 版本決定、0.4 帳號盤點之實測回填（含 EC2 account attributes 新實測值，更新舊【推定】）。
> **v0.4（2026-12-17，WORKPKG-UA13）**：新增 §七——任務 0.2 剩餘缺口補測（Windows Server 2022 AMI＋逐 AZ DryRun，皆 ALLOWED）、0.4 盤點複核（Roles 31、account attributes 複確認）、0.5／0.6a／0.7 之待處理狀態書面化、對 0.1 矩陣狀態之影響說明。
> 狀態標記：**定案**＝已確認；**待使用者確認**＝僅為建議，尚未拍板；**Learner Lab 限制**＝受 AWS Academy Learner Lab 環境約束，與原規劃衝突時以實測為準。

## 一、環境限制（Learner Lab 已知事實）

目前開發／測試帳號為 AWS Academy Learner Lab（帳號 `175827184138`），已知限制：

- **Region 只支援 `us-west-2`**（該 Region 有 4 個可用區，滿足「3 個 AZ」需求）。
- **機型上限**：`xlarge` 等級被拒，只能用 `t3.large`、`m6i.large` 等級 → 原規劃的 `m8i.2xlarge`（控制節點）、`m8i.xlarge`（工作節點）在此環境**不可用**。
- **不能建立 IAM role**、**CloudFront 被拒** → 依賴 IAM role 與 CloudFront 的設計（介紹網站、IRSA、GitHub OIDC）在 Learner Lab 內無法驗證，需在正式帳號或調整設計。
- **Route 53 hosted zone 建立與委派尚未確定**（待實測 Learner Lab 是否允許）。
- GPU 機型：**已實證被拒**（`g4dn.xlarge` explicit deny，2026-12-16，phase0-baseline §0.2）；Graviton（t4g／c6g／c7g）DryRun 通過；巢狀虛擬化機型：DryRun 僅 `m7i.large`／`m8i.large` 通過且為 Lab 尺寸上限內唯一有 NV 支援記錄者（WORKPKG-GN 更正；未做逐機型開機實測）。Windows Server 2022 AMI 仍**未實測**，待 Lab 重啟（B4）後補測。

上述限制不影響「正式上線環境」的規劃文件，但所有【推定】值在 Learner Lab 驗證時需降級替換。

## 二、決策項目逐項表

| # | 參數 | 建議值 | 依據 | 狀態 |
|---|---|---|---|---|
| 1 | AWS Region | `us-west-2` | Learner Lab 僅支援此 Region；有 4 個可用區，滿足「3 個 AZ」需求。**任務 0.2 已實證（2026-12-16，phase0-baseline §0.2）**：GPU（g4dn.xlarge）被 deny、Graviton（t4g／c6g／c7g）DryRun 通過；Windows 2022 AMI 未測 | 已實證（Learner Lab）；正式環境 Region **待 owner**（見 §五 #1） |
| 2 | DNS 託管 | `hwyuan.uk` 保留 Cloudflare；`apps`、`tcp`、`node` 三個子網域以 NS 紀錄委派給 Route 53；`console` 在 Cloudflare 設 CNAME（僅 DNS） | project-brief 第 337 行；Cloudflare Email Routing 需 Cloudflare 當權威 DNS；委派在 Cloudflare 免費方案即可使用 | 定案（委派子網域建立待 Route 53 權限實測，見 Learner Lab 限制） |
| 3 | 子網域委派（`apps`／`tcp`／`node`） | 在 Cloudflare 加 NS 紀錄指向 Route 53 委派 NS；委派出去的子網域不開 Cloudflare 代理 | project-brief 第 337 行 | 定案（Learner Lab hosted zone 權限待確認） |
| 4 | 子網域格式 | `<應用>-<用戶>.apps.hwyuan.uk`；用戶名稱只用 `[a-z0-9]`（不得含 `-`），以最後一個 `-` 區分應用與用戶 | project-brief 第 342 行；architecture.md 介面定義 1 | 定案 |
| 5 | 子網域回收天數 | 應用刪除後保留 **30 天**才可被他人使用 | architecture.md 介面定義 1（`[待確認 天數]`） | 待使用者確認（30 天為【推定】建議值） |
| 6 | Public Suffix List | 將 `apps.hwyuan.uk`（及 `tcp.hwyuan.uk`）提交到 PSL 私有區段；需網域續約超過 2 年＋`_psl` TXT 紀錄 | project-brief 第 341 行；tasks.md 0.6a | 定案方向；**提交動作待使用者確認**（對外提交） |
| 7 | 入口網站網域 | `console.hwyuan.uk`（獨立 ALB＋WAF）；API 走同網域 `/api/`，不另開 `api.hwyuan.uk` | project-brief 第 343 行 | 定案 |
| 8 | 介紹網站網址與名稱 | `cloud.hwyuan.uk`、平台名稱暫定「hwyuan Cloud」 | project-brief 第 338 行 | 待使用者確認（名稱）；網址為【推定】 |
| 9 | 營運後台 | `https://admin.hwyuan.uk`，Cognito 營運者帳號池＋強制 MFA；是否再加 WAF 來源 IP 白名單 | project-brief 第 344 行 | 網址與 MFA 定案；WAF IP 白名單待使用者確認 |
| 10 | 金流服務商 | 無預設建議；候選 Stripe、綠界、TapPay | project-brief 第 347 行（原文即 `[待確認]`） | **待使用者確認**（不推定） |
| 11 | Google 聯合登入 | 預設**只開 Email／密碼**，Google 聯合登入暫不開；屬外部依賴 | project-brief 第 348 行 | 待使用者確認（預設值為【推定】） |
| 12 | 方案與價格草案 | 四種方案：共享池（Kata）、專屬 Linux（x86）、專屬 GPU、專屬 Windows 2022（含授權費）；信任分級：新帳號＝最小方案、不可開 TCP/UDP 對外埠、不可用專屬節點，付款驗證後升級 | project-brief 第 350 行；architecture.md 信任分級（第 597 行） | 方案結構定案；**價格待使用者確認**（任務 3.10 成本模型產出） |
| 13 | Windows 專屬方案 | Phase 2 推出；只支援 `os.version` 10.0.20348.*（Windows Server 2022）；只有 process 隔離，VXLAN 偽造風險載明於條款；其他 Windows 版本不支援 | project-brief 第 127、156–157 行；風險 R10 | 方案邊界定案；價格與授權費待使用者確認 |
| 14 | Docker 付費訂閱 | 建議 **Team 或 Business** 等級；上遊帳號 PAT 權限 Repo Public Read-only | project-brief 第 351 行；第 238 行（避免限流與私有映像外洩） | 待使用者確認（Team／Business 為【推定】建議） |
| 15 | 前端框架 | **Next.js** | architecture.md／project-brief 原標 `[待確認]`（Next.js 或 Vue）；本表【推定】採 Next.js（生態成熟、SSR 利於行銷頁），**非使用者決定** | 待使用者確認（【推定】） |
| 16 | 控制節點機型 | 原規劃 `m8i.2xlarge` 起步；**Learner Lab 降級**（xlarge 被拒）。**2026-12-16 依 WORKPKG-GN 實測更正**：`m6i`／`t3` 不支援巢狀虛擬化（SupportedFeatures 為空），Lab 可用替代值為 `m7i.large`／`m8i.large`（DryRun ALLOWED） | project-brief 第 353 行＋phase0-baseline §0.2（已實證） | 已實證（Lab 替代值）；正式環境原值 **待 owner** |
| 17 | 工作節點機型 | 原規劃 `m8i.xlarge` 起步（依 Kata 基準測試調整）；**Learner Lab 降級**。同上更正：需 NV 支援者應選 `m7i.large`／`m8i.large`（`t3`／`m6i` 無 `/dev/kvm`，不適用 Kata） | project-brief 第 354 行＋phase0-baseline §0.2（已實證） | 已實證（Lab 替代值）；正式環境原值 **待 owner** |
| 18 | 工作節點上限 | 每 AZ 最多 3 台（合計 9 台），同時是費用上限 | project-brief 第 355 行 | 待使用者確認 |
| 19 | 何時升級為 3 台控制節點 | 有付費租戶或要承諾 SLA 時（任務 2.29） | project-brief 第 356 行 | 待使用者確認（觸發條件為【推定】） |
| 20 | 重新平衡門檻 | 低 30%／高 70%，每 10 分鐘；營運畫面可調 | project-brief 第 357 行 | 待實測後定案（數值為【推定】） |
| 21 | 自動搬移預設 | 副本數 ≥ 2 預設開啟、單副本預設關閉；租戶可在應用設定中改 | project-brief 第 358 行 | 定案方向（原文無待確認標記），細節待使用者確認 |
| 22 | 首年規模目標 | 無預設值：租戶數、同時運行應用數皆需填入 | project-brief 第 359 行 | **待使用者確認**（不推定數字） |
| 23 | compose 上限 | 每堆疊最多 10 個服務、compose 檔 256 KiB、專案壓縮檔 10 MiB，依方案調整 | project-brief 第 339 行 | 待使用者確認 |
| 24 | 堆疊之間互通 | 預設不互通（與 compose 專案預設隔離一致），租戶可開啟 | project-brief 第 340 行 | 定案方向，細節待使用者確認 |
| 25 | EIP 例外 | 預設不開放；只在租戶需要連接埠範圍且營運者核准時使用（external-dns 建 `<應用>-<用戶>.node.hwyuan.uk`） | project-brief 第 345 行；architecture.md 資料流 B | 定案方向；核准流程細節待使用者確認 |
| 26 | 自訂網域憑證（Phase 2） | 優先 ACM（租戶加 CNAME 驗證）；替代 Let's Encrypt 需營運者核可；ACM 數量配額待查 | project-brief 第 349 行 | 待使用者確認（含配額，Learner Lab ACM 配額不確定） |

## 三、Learner Lab 限制彙總（對規劃的影響）

| 原規劃需求 | Learner Lab 現實 | 處理方式 |
|---|---|---|
| `m8i.2xlarge` 控制節點 | xlarge 被拒 | 驗證環境改用 `m7i.large`／`m8i.large`（2026-12-16 更正：`m6i`／`t3` 無 NV，不適用 Kata）；正式環境另行確認 |
| IAM role（IRSA、GitHub OIDC、節點角色） | 不能建 IAM role | Learner Lab 內無法驗證；標記為待正式帳號驗證 |
| CloudFront（介紹網站、`cloud.hwyuan.uk`） | CloudFront 被拒 | 介紹網站部署路徑在 Learner Lab 無法驗證 |
| Route 53 hosted zone 委派 | 未確定 | 任務 0.14 前實測（另受 B2 Cloudflare token、B4 Lab 重啟阻塞） |
| GPU／Graviton 機型 | **已實證（0.2，2026-12-16）**：GPU（g4dn.xlarge）被 deny；Graviton（t4g／c6g／c7g）DryRun 通過 | GPU 方案在 Lab 內無法驗證；Graviton 需 arm64 AMI |
| Windows Server 2022 AMI | **未實測** | 待 Lab 重啟（B4）後補測 |

## 四、未解決事項（需使用者拍板；對齊 `OWNER-ACTIONS.md`）

1. 金流服務商（第 10 項）——完全不推定。**＝OWNER-ACTIONS D1（★最優先）**；另見 `ops/pending-decisions.md` A14、`evaluations/payment-provider.md`。
2. 首年規模目標（第 22 項）——租戶數與應用數。與 D4 定價連動（`docs/pricing.md`：價格與租戶數連動，10 租戶時 shared-std 毛利僅 ≈4%）。
3. 方案價格（第 12／13 項）——**＝D4**；`docs/pricing.md` 已有六方案建議價（shared-mini $0／std $29／pro $79／ded-linux $199／ded-gpu $799／ded-win2022 $279，全部【推定】）；`plans.yaml` 之 `price_cents` 現全 null。
4. 前端框架（第 15 項）——本表【推定】Next.js，非使用者決定（未列 D1–D6，屬次要拍板項）。
5. PSL 提交（第 6 項）——對外提交動作。**＝D3（提交確認）＋B5（網域控制權／`_psl` TXT）**；連動子網域回收天數（第 5 項，A9）。
6. Docker 訂閱等級（第 14 項）。**＝D2＋B6**（上游帳號、PAT、訂閱等級）。
7. 工作節點上限（第 18 項）、控制節點升級觸發條件（第 19 項，連動 A10 SLA 承諾）、compose 上限（第 23 項）等次要參數。
8. Google 聯合登入（第 11 項）——**＝D5**；若拍板「開」另需 **B3**（Google OAuth client）。
9. 法律文件生效前提（營運主體、準據法、律師審閱）——**＝D6（A15–A18）**；不直接對應本表 26 項，但阻塞 0.6 DoD 與對外公告。
10. 介紹網站名稱（第 8 項）、admin WAF 白名單（第 9 項細節）、重新平衡門檻（第 20 項，B 類可實測定案）、堆疊互通／EIP 流程／自訂網域憑證細節（第 24／25／26 項）。

## 五、26 項 status 對齊表（WORKPKG-JX，2026-12-16）

> 標記定義：**已實證**＝有 DryRun／部署／量測證據支持（註明證據來源與環境邊界）；**已拍板**＝決策方向已定案（含「方向定案、細節待定」）；**待 owner**＝需使用者拍板或親自執行（標 D／B／A 編號）。
> 證據出處：`phase0-baseline.md` §0.2（DryRun 實測）、`docs/pricing.md`、`evaluations/payment-provider.md`、`ops/pending-decisions.md`、`OWNER-ACTIONS.md`。

| # | 參數 | Status | 證據／依據 | OWNER-ACTIONS 對齊 |
|---|---|---|---|---|
| 1 | AWS Region | **已實證**（Learner Lab）；正式環境待 owner | 0.2 DryRun：僅 us-west-2、4 AZ；GPU deny、Graviton 通過（phase0-baseline §0.2） | —（未列 D1–D6） |
| 2 | DNS 託管 | **已拍板**（方向定案；落地受 blockers 阻塞） | project-brief 337；委派 NS 方案 | B2（Cloudflare token）、B4（Lab 重啟） |
| 3 | 子網域委派 | **已拍板**（同上） | 同 #2 | B2、B4 |
| 4 | 子網域格式 | **已拍板** | project-brief 342；architecture.md 介面定義 1 | — |
| 5 | 子網域回收天數 | **待 owner**（30 天【推定】） | architecture.md `[待確認]` | A9；連動 D3/B5 |
| 6 | Public Suffix List | **待 owner**（對外提交） | project-brief 341；tasks 0.6a | **D3**＋B5 |
| 7 | 入口網站網域 | **已拍板** | project-brief 343（console 獨立 ALB＋WAF、API 同網域） | — |
| 8 | 介紹網站網址與名稱 | **待 owner**（名稱；網址【推定】） | project-brief 338；CloudFront 在 Lab 被拒，部署路徑無法實證 | —（次要） |
| 9 | 營運後台 | **已拍板**（網址＋MFA）；WAF 白名單**待 owner** | project-brief 344 | —（次要） |
| 10 | 金流服務商 | **待 owner**（不推定） | project-brief 347 原文 `[待確認]`；比較見 evaluations/payment-provider.md | **D1★**；A14 |
| 11 | Google 聯合登入 | **待 owner**（預設只開 Email／密碼為【推定】） | project-brief 348；cognito-google-federation.md §7 | **D5**；若開→B3 |
| 12 | 方案與價格草案 | 結構**已拍板**；價格**待 owner** | project-brief 350；pricing.md 六方案建議價全【推定】；plans.yaml price_cents 全 null | **D4**；A1 |
| 13 | Windows 專屬方案 | 邊界**已拍板**；價格／授權費**待 owner** | project-brief 127、156–157；R10；GPU/Windows AMI 在 Lab 無法實證 | **D4**（ded-win2022 $279【推定】） |
| 14 | Docker 付費訂閱 | **待 owner** | project-brief 351、238 | **D2**＋B6 |
| 15 | 前端框架 | **待 owner**（【推定】Next.js） | architecture／brief 原標 `[待確認]` | —（次要） |
| 16 | 控制節點機型 | **已實證**（Lab 替代值 m7i／m8i.large）；正式原值**待 owner** | 0.2 DryRun＋WORKPKG-GN NV 更正（t3／m6i 無 NV）；xlarge 全 deny | — |
| 17 | 工作節點機型 | **已實證**（Lab 替代值，同上）；正式原值**待 owner** | 同 #16；Kata 需 NV | — |
| 18 | 工作節點上限 | **待 owner**（每 AZ 3 台【推定】） | project-brief 355 | —（次要） |
| 19 | 3 控制節點升級觸發 | **待 owner**（觸發條件【推定】） | project-brief 356；任務 2.29 | A10（SLA 承諾連動） |
| 20 | 重新平衡門檻 | **待實測**（B 類，可工程收斂，不需 owner 逐項拍板） | project-brief 357（數值【推定】） | —（pending-decisions B 類口徑） |
| 21 | 自動搬移預設 | **已拍板**（方向定案；細節可調） | project-brief 358 原文無待確認標記 | — |
| 22 | 首年規模目標 | **待 owner**（不推定數字） | project-brief 359；pricing.md：價格與租戶數連動 | 連動 D4 |
| 23 | compose 上限 | **待 owner** | project-brief 339 | —（次要） |
| 24 | 堆疊之間互通 | **已拍板**（預設不互通；細節可調） | project-brief 340 | — |
| 25 | EIP 例外 | **已拍板**（方向定案）；核准流程細節**待 owner** | project-brief 345；architecture 資料流 B | —（次要） |
| 26 | 自訂網域憑證 | **待 owner**（含 ACM 配額；Lab 配額不確定） | project-brief 349 | —（次要；配額待 B4 後實測） |

### 統計

| Status | 項數 | 項號 |
|---|---|---|
| 已實證（含 Lab 邊界） | 3 | #1、#16、#17（皆為「Lab 已實證＋正式環境待 owner」之混合狀態） |
| 已拍板（整項） | 6 | #2、#3、#4、#7、#21、#24 |
| 已拍板（結構定案＋細節待 owner） | 4 | #9（WAF 白名單）、#12（價格）、#13（價格／授權費）、#25（核准流程） |
| 待 owner（整項） | 12 | #5、#6、#8、#10、#11、#14、#15、#18、#19、#22、#23、#26 |
| 待實測（B 類，可工程收斂） | 1 | #20 |

> 驗算（每一項只計一次）：已實證混合 3（#1、#16、#17）＋已拍板整項 6（#2、#3、#4、#7、#21、#24）＋結構定案但細節待 owner 4（#9、#12、#13、#25）＋待 owner 整項 12（#5、#6、#8、#10、#11、#14、#15、#18、#19、#22、#23、#26）＋待實測 1（#20）＝ **26**。

### 與 D1–D6 之雙向覆蓋檢查

- **D1→#10、D2→#14、D3→#6、D4→#12／#13（＋#22 連動）、D5→#11、D6→無直接對應項**（D6 為法律文件前提，屬 0.6 DoD，不在 26 項參數內；已在 §四.9 註明）。
- 26 項中**未被 D1–D6 涵蓋**但需 owner 拍板者：#5（A9）、#8、#15、#18、#19（A10）、#23、#26——屬次要拍板項，見 `WORKPKG-O.md` §二「建議確認」清單，不阻塞下游工程。

## 六、實測回填（WORKPKG-LK，2026-12-16）

> 目的：把任務 0.2（DryRun）、0.3（RKE2 版本決定）、0.4（帳號盤點）的實測結果回填至本表與 `STATUS.md`，消除矩陣 0.1–0.4「部分（待確認／未回填）」狀態中可由工程收斂的部分。
> 證據來源：本輪直接執行之 AWS CLI／kubectl 指令輸出（2026-12-16，帳號 `175827184138`、region `us-west-2`、profile `hwyuan`）；基線比對 `phase0-baseline.md` §0.2–§0.4、`_aws-preflight.md`、`RKE2-FINAL-DECISION.md`、`lab/DEPLOY_STATE.md`。
> 範圍限制：僅寫入 `docs/decisions.md`、`docs/STATUS.md`、`docs/WORKPKG-LK.md`；未刪除或搬移任何檔案；未寫入任何金鑰、密碼、權杖。

### 6.1 任務 0.2：DryRun 機型供應複測（2026-12-16 本輪實測）

以 `aws ec2 run-instances --dry-run`（Ubuntu 24.04 amd64 AMI `ami-07c8d811e6ed3823c`；Graviton 用 arm64 AMI `ami-04b89bf604c0781ec`）複測，結果與 `_aws-preflight.md`／`phase0-baseline.md` §0.2 一致：

| 機型 | DryRun 結果 | 備註 |
|---|---|---|
| `t3.large` | ✅ ALLOWED | 無巢狀虛擬化（WORKPKG-GN 更正：SupportedFeatures 為空） |
| `m6i.large` | ✅ ALLOWED | 同上，無 NV，不適用 Kata |
| `m7i.large` | ✅ ALLOWED | **有 NV 支援**；Lab 尺寸上限內可用 |
| `m8i.large` | ✅ ALLOWED | **有 NV 支援**；Lab 尺寸上限內可用 |
| `g4dn.xlarge` | ❌ DENIED | `UnauthorizedOperation`，`Pvoclabs2` identity policy explicit deny（GPU 方案 Lab 內無法驗證） |
| `t4g.large` | ✅ ALLOWED（arm64 AMI） | 用 amd64 AMI 時回 `InvalidParameterValue`（架構不符、非權限問題） |

**結論（回填 #1、#16、#17 狀態）**：
- Region 僅 `us-west-2`（4 AZ）維持不變；「3 個 AZ 皆有可巢狀虛擬化 Intel 機型」在 Lab 內以 `m7i.large`／`m8i.large` 收斂（DryRun ALLOWED＋NV 支援記錄）。
- 控制節點（#16）／工作節點（#17）：Lab 替代值定案為 `m7i.large`／`m8i.large`（需 NV 者）；正式環境原值 `m8i.2xlarge`／`m8i.xlarge` 仍**待 owner**。
- Windows Server 2022 AMI：**仍未實測**（本輪未測；待 Lab 重啟 B4 後補測，維持原標記）。
- 逐 AZ DryRun（`--placement AvailabilityZone=`）仍未做；4 節點落 2a/2b/2c 均成功啟動屬間接證據（`DEPLOY_STATE.md`）。

### 6.2 任務 0.3：RKE2 版本決定（本輪 kubectl 實測）

`kubectl get nodes -o wide`（2026-12-16 本輪）：**5 台全 Ready，全部 `v1.37.3+rke2r1`**（1 控制 `ip-172-31-8-178`／control-plane,etcd＋4 工作，含新節點 `hwyuan-worker-kvm` `ip-172-31-6-23`），Ubuntu 24.04.5 LTS、containerd 2.3.7-k3s1；CNI 為 `rke2-canal`（4 組 DaemonSet Pod 2/2 Running）。

**版本決定回填**：
- 定案值 **v1.37.3+rke2r1** 滿足 DoD 門檻「≥ v1.37.2+rke2r1」（`cloud-provider-name: external` 自動停用內建 CCM 之版本需求）→ 與 `RKE2-FINAL-DECISION.md` §1 文件層定案一致，且本輪叢集實測再次確認（節點數由 4 台增至 5 台，版本未變）。
- 0.3 DoD 其餘六小項（bootstrap token 只加 agent、etcd-s3 instance profile、calico values 路徑、system-default-registry 指 ECR、NodeRestriction、service-account-issuer S3）**仍未逐項實測**，維持 `[待實測]`（見 `RKE2-FINAL-DECISION.md` §3）；本包未執行這些項目（超出回填範圍）。
- CNI 偏差（canal 非 calico）維持 `RKE2-FINAL-DECISION.md` §4 偏差記錄口徑。

### 6.3 任務 0.4：帳號盤點（本輪 AWS CLI 實測）

| 項目 | 本輪實測值（2026-12-16） | 與舊盤點之比對 |
|---|---|---|
| 身分 | `arn:aws:sts::175827184138:assumed-role/voclabs/user3871534=112021004@live.asia.edu.tw`（`sts get-caller-identity`） | 與 `_aws-preflight.md` 一致 |
| IAM Users／Roles／InstanceProfiles | Users=0、Roles=**30**、InstanceProfiles=2（`LabInstanceProfile`、`EMR_EC2_DefaultRole`） | Roles 由盤點時 24 增至 30（其間工作包新建，如 Cognito/ALB 相關）；結構仍為 Lab 角色制 |
| CloudTrail | CloudWatch Logs `describe-log-groups` 回 **0 個 log group** | 維持「未啟用」結論 |
| Service Quotas | `service-quotas get-service-quota`（ec2/L-1216C4A1）回 `AccessDeniedException` | 維持「API 無法讀配額」結論 |
| EC2 account attributes | `describe-account-attributes` 本輪**回傳實際值**：`max-instances=20`、`max-elastic-ips=5`、`vpc-max-elastic-ips=5`、`vpc-max-security-groups-per-interface=5`、`supported-platforms=VPC`、`default-vpc=vpc-054b65e2735f9464e` | **更新舊【推定】**：preflight 時回 `null`、舊文件記「9 instances／32 vCPU 屬【推定】」；本輪實測上限為 **20 instances**（EIP 5、每 ENI SG 5）。vCPU 總量仍未由 API 取得（service-quotas 被拒），維持未實測 |
| root MFA／Identity Center／Budgets | Learner Lab 角色制不適用；本輪未測 `sso-admin`／`budgets`（預期被拒，留待正式帳號補證據） | 維持 `phase0-baseline.md` §0.4 口徑 |

**結論（回填 0.4 狀態）**：帳號盤點（唯讀）已實測且本輪複測更新（Roles 30、account attributes 有值）；0.4 DoD 之治理項（root MFA、Identity Center、CloudTrail、Budgets、Service Quotas 檢查）在 Learner Lab **不適用或被拒**，需正式帳號執行——矩陣 0.4「部分」與 `STATUS.md`「本機無法」為口徑差異（BL-001），本輪維持雙註記不改寫。

### 6.4 對 0.1 矩陣狀態的影響

- 0.2 之「未回填 decisions.md」缺口：**本輪已回填**（§6.1＋#1／#16／#17 狀態栏佐證）；剩餘缺口僅 Windows AMI 未測、逐 AZ 未測（外部條件阻塞）。
- 0.3 之「版本選定」已有雙重證據（文件層 `RKE2-FINAL-DECISION.md`＋本輪 kubectl 實測）；DoD 六小項待實測不變。
- 0.4 之「帳號盤點已實測」本輪複測更新；治理項待正式帳號。
- 0.1 本身（26 項拍板）仍待使用者確認 `WORKPKG-O.md` §二清單——**本包無法代拍板**，矩陣 0.1「部分」維持。

---

## 七、UA13 回填（WORKPKG-UA13，2026-12-17）

> 範圍：Phase 0 文件收尾包 UA13 之七列（0.1／0.2／0.4／0.5／0.7／0.10／0.6a）。**只動 `docs/*.md`**；`STATUS-MATRIX.md` 未改（sha256 `349ac944…47ff2` 比對通過）。本輪證據皆為 2026-12-17 AWS CLI／gh CLI 唯讀實測；DryRun 通過判讀字樣＝`An error occurred (DryRunOperation) … Request would have succeeded, but DryRun flag is set.`

### 7.1 任務 0.2：剩餘缺口補測（Windows AMI＋逐 AZ）——兩項閉環

§六.4 記「剩餘缺口僅 Windows AMI 未測、逐 AZ 未測」。本輪補測（皆 DryRun，未啟動任何執行個體）：

| 補測項 | 指令要旨 | 結果 |
|---|---|---|
| Windows Server 2022 AMI 身分 | `describe-images --owners amazon --filters Name=name,Values=*Windows_Server-2022*Base*`（us-west-2） | 符合 filter 共 **147 張**；最新 **`ami-05f22be9d69060583`**＝`TPM-Windows_Server-2022-English-Full-Base-2026.12.10`（CreationDate 2026-12-11T10:49:06Z、Public=true） |
| Windows AMI × 機型 DryRun | `run-instances --dry-run`（`ami-05f22be9d69060583`） | `m7i.large` ✅ ALLOWED；`t3.large` ✅ ALLOWED |
| 逐 AZ DryRun | `run-instances --dry-run`＋`--placement AvailabilityZone=us-west-2a/b/c/d`（Ubuntu `ami-07c8d811e6ed3823c` × `m7i.large`） | **四 AZ 全 ✅ ALLOWED**（2a／2b／2c／2d） |

**結論**：0.2 文件層之「Windows AMI 未測、逐 AZ 未測」兩項缺口**已於 DryRun 層面閉環**（回填此處＋`phase0-baseline.md` §0.2 待補事項已同步標記）。**仍未閉環**：巢狀虛擬化逐機型**開機**實測（`--cpu-options NestedVirtualization=enabled` 開機後 `grep -c vmx /proc/cpuinfo`）——需實際啟動執行個體，超出本包「只動 docs」範圍，維持待處理。

### 7.2 任務 0.4：帳號盤點複核（2026-12-17）

| 項目 | UA13 複核值 | 與 §六.3（LK，2026-12-16）之比對 |
|---|---|---|
| IAM Roles | **31**（`iam list-roles`） | 30→31（+1，Lab 環境漂移；結構仍為 Lab 角色制） |
| EC2 account attributes | `describe-account-attributes`（us-west-2）：**`max-instances=20`、`max-elastic-ips=5`、`vpc-max-security-groups-per-interface=5`** | **與 §六.3 一致**（中間一次查詢因欄位名誤用回傳空值，更正後複確認，非值變動） |
| Secrets Manager | `list-secrets`（us-west-2）可讀，現 **5 筆**：`rds!db-28770060-…`、`hwyuan/cloudflare-dns-token`、`hwyuan/cognito-ops-admin-client`、`hwyuan/traefik-admin-basic-auth`、`hwyuan/eso-iy-test`（**只列名稱，內容未讀、未記錄**） | §六.3 未測 list；本輪證明存放端可讀，且已有其他工作包寫入成功之既存 secret（間接證明寫入路徑可用）；`ecr-pullthroughcache/docker-hub` **尚不存在** |
| 治理項（root MFA／Identity Center／CloudTrail／Budgets／Service Quotas） | 未測（維持） | Learner Lab 不適用或被拒，需正式帳號——狀態不變 |

### 7.3 任務 0.5：Docker 帳號／PAT——**待處理（待 owner 拍板）**

- Docker 訂閱等級（本表 #14／`OWNER-ACTIONS.md` D2／B6）**仍待 owner 拍板**；PAT 未建立（不得代拍、不得預建）。
- 存放端：Secrets Manager 可讀已證（§7.2，5 筆既存）；`ecr-pullthroughcache/docker-hub` 尚無——待 owner 拍板等級→建帳號→建 PAT（權限限縮 Repo Public Read-only）→存入。
- Owner 操作指南已備妥：`docs/owner-actions/0.5-dockerhub.md`（WORKPKG-FG）。

### 7.4 任務 0.6a：PSL 申請——**待處理（對外動作，不送）**

- PSL（本表 #6／D3／B5）之提交屬**對外動作**，且僅網域擁有者可執行；本包與所有工程包**不送**。
- 前置條件（見 `docs/owner-actions/0.6a-psl.md`）：網域續約 ≥ 2 年＋新增 `_psl` TXT 記錄（RFC 8553）；目標 `apps.hwyuan.uk`、`tcp.hwyuan.uk`。
- 矩陣 0.6a「未開始」維持；指南已就緒，待 owner 執行。

### 7.5 任務 0.7：GitHub repos——**待處理（不能 push，原因書面化）**

- 實測：`gh repo view HTTP404Not-Found/<repo>` 對 6 個 repo（hwyuan-infra／gitops／charts／operators／portal／site）**全回 `Could not resolve to a Repository`**→ GitHub 上**不存在**任何 hwyuan-* repo。
- 本機：6 個產品 repo **無 `.git`**（實測 count=0）；git 初始化策略已定案未執行（`docs/git-strategy.md` BL-075：7-repo 邊界、root `.gitignore` 需先補 6 行）。
- **不能 push 之理由**：(1) push 屬對外動作，需 owner 核准；(2) 平台歸屬矛盾 **BL-004**（`hwyuan-infra/STATUS-1.25.md` 記 Gitea、矩陣 0.7 記 GitHub）待 owner 裁決；(3) repo 尚未建立、git 尚未初始化。
- Workflow 檔案本機已備（9 個 yml，語法全過，見 `docs/CI.md` UA13 驗證節）；`gh` CLI 已登入（`HTTP404Not-Found`，scopes 含 repo）但**本包不使用**。

### 7.6 任務 0.10：Terraform CI——文件層閉環，執行層待 0.7／0.9

- `hwyuan-infra/.github/workflows/terraform.yml` 檔案齊備（check／plan placeholder／apply 綁 `environment: production`）。
- 本輪本機驗證（詳見 `docs/CI.md`）：`terraform fmt -check -recursive` exit 0；`terraform validate`（`terraform/lab`）`valid=true, errors=0`；9 個 workflow `yaml.safe_load` 全過；yamllint（default profile）8/9 檔有**風格級** findings（line-length 等；repo 內無 `.yamllint` 設定檔）——非語法錯誤，CI 未以 yamllint 為 gate，列為 finding。
- **執行層阻塞**：GitHub Actions 需 repo 建立＋push（0.7，待 owner BL-004）；OIDC 需 `iam:CreateRole`（Learner Lab deny；替代＝LabRole／LabInstanceProfile，WORKPKG-RC3 已證）。plan job 維持 placeholder。

### 7.7 對 0.1 矩陣狀態之影響說明

- 12-17 第二輪 PD 決策（`docs/DECISIONS-DEMO.md` v1.0，WORKPKG-RC6）為 **Demo 階段**決策，對本表部分項提供過渡方向但**不取代 owner 拍板**：
  - **#10 金流服務商**：A14 定 Demo 無金流（顯示「尚未開放」）；正式服務商仍待 owner（D1★）。
  - **#12／#13 方案與價格**：PD-5 定 Demo 階段不報價；正式價格數字仍待 owner（D4），【推定】值不得對外承諾。
  - **#16／#17 機型**：PD-6／WORKPKG-RC3 證 on-demand RunInstances 允許、Spot 被 `policy/Pvoclabs2` 拒絕——強化「Lab 替代值」證據；正式環境原值仍待 owner。
- 26 項中 **12 項仍待 owner 拍板**（#5／#6／#8／#10／#11／#14／#15／#18／#19／#22／#23／#26）——0.1 矩陣「部分」**維持**，本包無法代拍板。
