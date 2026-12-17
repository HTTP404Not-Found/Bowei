# 決策紀錄時間線（DECISIONS-LOG）

> 版本：v1.0（2026-12-16）｜來源：`docs/decisions.md`（任務 0.1，v0.1）
> 狀態定義：**定案**＝已確認；**待確認**＝建議值或局部方向，尚未由使用者拍板。
> 本檔為摘要，完整依據與 Learner Lab 限制詳見 `decisions.md`。

## 一、決策總表（26 條）

| # | 項目 | 建議值 | 狀態 | 來源 |
|---|------|--------|------|------|
| 1 | AWS Region | `us-west-2`（Learner Lab 唯一支援；正式環境另議） | 待確認（Learner Lab 限制） | project-brief L333–359 |
| 2 | DNS 託管 | `hwyuan.uk` 留 Cloudflare；`apps`／`tcp`／`node` NS 委派 Route 53；`console` 設 CNAME | 定案（委派權限待實測） | project-brief L337 |
| 3 | 子網域委派 | Cloudflare 加 NS 紀錄指向 Route 53；委派子網域不開 Cloudflare 代理 | 定案（hosted zone 權限待確認） | project-brief L337 |
| 4 | 子網域格式 | `<應用>-<用戶>.apps.hwyuan.uk`；用戶名限 `[a-z0-9]`，以最後一個 `-` 區隔 | 定案 | project-brief L342；architecture.md 介面定義 1 |
| 5 | 子網域回收天數 | 應用刪除後保留 30 天 | 待確認（30 天為推定值） | architecture.md 介面定義 1 |
| 6 | Public Suffix List | `apps.hwyuan.uk`、`tcp.hwyuan.uk` 提交 PSL 私有區段 | 定案方向；提交動作待確認 | project-brief L341；tasks.md 0.6a |
| 7 | 入口網站網域 | `console.hwyuan.uk`（獨立 ALB＋WAF）；API 走同網域 `/api/` | 定案 | project-brief L343 |
| 8 | 介紹網站網址與名稱 | `cloud.hwyuan.uk`；平台名稱暫定「hwyuan Cloud」 | 待確認（名稱為推定，網址推定） | project-brief L338 |
| 9 | 營運後台 | `admin.hwyuan.uk`＋Cognito 營運者池＋強制 MFA；WAF 來源 IP 白名單待定 | 網址與 MFA 定案；IP 白名單待確認 | project-brief L344 |
| 10 | 金流服務商 | 無預設；候選 Stripe、綠界、TapPay | **待確認**（不推定） | project-brief L347 |
| 11 | Google 聯合登入 | 預設只開 Email／密碼，暫不开 Google 登入 | 待確認（預設值為推定） | project-brief L348 |
| 12 | 方案與價格草案 | 四方案：共享池（Kata）、專屬 Linux、專屬 GPU、專屬 Windows 2022；新帳號信任分級限制 | 結構定案；價格待確認（任務 3.10） | project-brief L350；architecture.md L597 |
| 13 | Windows 專屬方案 | Phase 2 推出；僅 10.0.20348.*；僅 process 隔離，風險載明條款 | 邊界定案；價格與授權費待確認 | project-brief L127、L156–157；風險 R10 |
| 14 | Docker 付費訂閱 | 建議 Team 或 Business 等級；PAT 權限 Repo Public Read-only | 待確認（推定） | project-brief L351、L238 |
| 15 | 前端框架 | Next.js（或 Vue 待選） | 待確認（推定，非使用者決定） | architecture.md／project-brief 原標待確認 |
| 16 | 控制節點機型 | 原規劃 `m8i.2xlarge`；Learner Lab 降級 `m6i.large`／`t3.large` | 原值待確認；替代值推定 | project-brief L353＋Learner Lab 限制 |
| 17 | 工作節點機型 | 原規劃 `m8i.xlarge`；Learner Lab 降級 `m6i.large`／`t3.large` | 原值待確認；替代值推定 | project-brief L354＋Learner Lab 限制 |
| 18 | 工作節點上限 | 每 AZ 最多 3 台（合計 9 台），即費用上限 | 待確認 | project-brief L355 |
| 19 | 升級 3 台控制節點時機 | 有付費租戶或需承諾 SLA 時（任務 2.29） | 待確認（觸發條件推定） | project-brief L356 |
| 20 | 重新平衡門檻 | 低 30%／高 70%，每 10 分鐘；營運畫面可調 | 待實測後定案（數值推定） | project-brief L357 |
| 21 | 自動搬移預設 | 副本數 ≥ 2 預設開啟、單副本預設關閉；租戶可改 | 定案方向；細節待確認 | project-brief L358 |
| 22 | 首年規模目標 | 無預設：租戶數、同時運行應用數待填 | **待確認**（不推定數字） | project-brief L359 |
| 23 | compose 上限 | 每堆疊 ≤ 10 服務、compose 檔 256 KiB、壓縮檔 10 MiB，依方案調整 | 待確認 | project-brief L339 |
| 24 | 堆疊之間互通 | 預設不互通，租戶可開啟 | 定案方向；細節待確認 | project-brief L340 |
| 25 | EIP 例外 | 預設不開放；僅租戶需要且營運者核准時（external-dns 建 `.node` 子網域） | 定案方向；核准流程待確認 | project-brief L345；architecture.md 資料流 B |
| 26 | 自訂網域憑證（Phase 2） | 優先 ACM（CNAME 驗證）；替代 Let's Encrypt 需核可；ACM 配額待查 | 待確認（含配額） | project-brief L349 |

## 二、狀態統計

- **完全定案**：#4（子網域格式）
- **定案但附帶待實測／待確認條件**：#2、#3、#6、#7、#9（局部）、#12（結構）、#13（邊界）、#21、#24、#25
- **待使用者確認**：#1、#5、#8、#10、#11、#14、#15、#16（原值）、#17（原值）、#18、#19、#20、#22、#23、#26

## 三、未解決事項（需使用者拍板，摘錄自 decisions.md 第四節）

1. 金流服務商（#10）——完全不推定。
2. 首年規模目標（#22）——租戶數與應用數。
3. 方案價格（#12）——待任務 3.10 成本模型產出。
4. 前端框架（#15）——推定 Next.js，非使用者決定。
5. PSL 提交（#6）——對外提交動作，需確認後執行。
6. Docker 訂閱等級（#14）。
7. 次要參數：工作節點上限（#18）、控制節點升級觸發（#19）、compose 上限（#23）等。

## 四、Learner Lab 環境限制（影響 #1、#16、#17 等）

| 原規劃需求 | Learner Lab 現實 | 處理方式 |
|---|---|---|
| `m8i.2xlarge`／`m8i.xlarge` 機型 | xlarge 等級被拒 | 驗證改用 `m6i.large`／`t3.large`；正式環境另行確認 |
| IAM role（IRSA、OIDC、節點角色） | 不能建 IAM role | Learner Lab 內無法驗證，待正式帳號 |
| CloudFront（介紹網站） | CloudFront 被拒 | 部署路徑無法在 Learner Lab 驗證 |
| Route 53 hosted zone 委派 | 未確定 | 任務 0.14 前實測 |
| GPU／Graviton 機型 | 不確定 | 任務 0.2 實測回填 |
