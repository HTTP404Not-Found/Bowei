# WORKPKG-DA1 — README 流程圖入口＋`docs/ARCHITECTURE.md`（2026-12-18）

> 包名：DA1（使用者口頭指派）。目標：GitHub `HTTP404Not-Found/Bowei` 的 README 看不到流程圖 —
> 把 `hwyuan-site/diagrams/*.mmd` 的 15 張 Mermaid 流程圖編進文件，並補一份架構總覽。
> 鐵律：本檔與所有產出**不含任何金鑰／token／密碼值**；節點 IP／帳號 ID 不寫入（權威見 `lab/AWS_RESOURCES.md`）。

## 做了什麼

### 1. 新增 `docs/ARCHITECTURE.md`（約 35.7 KB）

- **系統總覽**：四層面表（AWS 環境／RKE2 平台／多租戶隔離／商店與控制層）＋14 個主要元件表
  （portal frontend/backend、Argo CD、Traefik、ALB＋WAF、NLB、RKE2、Kata、ECR、Cognito、Kyverno＋VAP、
  node-attestor/broker、image/compose 工具鏈、CA/descheduler/metrics-server、external-secrets）＋Lab 現況。
- **圖索引表**：15 列（編號、標題、類型、來源規格、原始檔），錨點連結經腳本驗證全數可解析。
- **15 張圖詳解**：每張含類型／來源／原始檔／SVG 連結＋一兩句說明＋**嵌入 ```mermaid 區塊**
  （內容與 `hwyuan-site/diagrams/*.mmd` 位元組一致，腳本比對通過）。
- 開頭註明：圖源與權威規格（`plan/docs/architecture.md` v0.11、`ui-plan.md`、`tasks.md`）、「改圖請兩邊一起改」、secrets 鐵律。

### 2. 更新 `README.md`（7,541 → 約 14.9 KB）

- 開頭 blockquote：移除 12-16 過時敘述「所有 repo 尚未 push 到 GitHub／GitOps repo 仍為骨架」，
  改為現況（2026-12-18）：`Bowei`（monorepo 快照）與 `hwyuan-gitops` 已上 GitHub、
  Argo CD 接管（root app + ApplicationSet，30 餘個 platform Application）、6 節點（2 台 t3.large 已 drain／cordon）。
- 新增「**架構與流程圖**」節：指向 `docs/ARCHITECTURE.md` ＋嵌入三張核心圖
  （`aws-overview`、`deploy-from-store`、`tenant-isolation`）的 mermaid 區塊。
- 目錄結構表：`hwyuan-gitops`（已 push、Argo CD 接管）、`hwyuan-site`（diagrams 索引）、`docs`（ARCHITECTURE.md）、
  `lab`（6 節點）四列更新；順手修兩處既有簡體字（「见」改「見」、「换成」改「換成」）。
- 「如何看目前狀態」新增第 1 項（架構與流程圖）；快速入口表、文件索引各加一列。
- Lab 部署現況摘要：日期 2026-12-17→2026-12-18；五節點→6 節點（kvm-2 加入；worker-2/worker-3 drain 中，
  參照 `docs/INCIDENT-CY1-repetition-loop-2026-12-18.md`）；portal backend 因節點 drain 暫時 Pending 如實標註。
- 「下一步」：第 2 項（建 repo 並 push）、第 3 項（GitOps 落地）標記已 done 並附剩餘事項。

### 3. 同步 `.upload-bowei` 並 push

- 同步 `README.md`、`docs/ARCHITECTURE.md`、`docs/WORKPKG-DA1.md` 進 `.upload-bowei`
  （`diagrams/` 與 `site/assets/diagrams/` 兩樹本來就與工作區完全相同，diff 為空，無需更動）。
- commit → push main；push 結果見下方「驗證」。

## 改了哪些檔

| 檔 | 動作 |
|---|---|
| `docs/ARCHITECTURE.md` | 新增（工作區＋`.upload-bowei`） |
| `README.md` | 更新（工作區＋`.upload-bowei`） |
| `docs/WORKPKG-DA1.md` | 新增（本檔；工作區＋`.upload-bowei`） |
| `.upload-bowei`（git） | commit ＋ push main |

## 驗證

- [x] `docs/ARCHITECTURE.md`：15 個 ```mermaid 區塊、15 個 `### N.` 章節、索引錨點 15/15 可解析（腳本檢查）。
- [x] 嵌入的 15 張圖內容與 `hwyuan-site/diagrams/*.mmd` 位元組一致（腳本比對）。
- [x] 兩個檔案無簡體字殘留（腳本掃描；README 順手修正既有兩處）。
- [x] 無敏感值：新檔不含 token／密碼／kubeconfig 內容／帳號 ID／節點公網 IP（只引用權威檔路徑）。
- [x] push 結果：commit `e14580e`（`docs: architecture & workflow diagrams index`，3 files changed, 911 insertions(+), 23 deletions(-)）
  已推送 `0ccc3b9..e14580e main -> main`；`git ls-remote origin refs/heads/main` 回傳 `e14580ee3fb812319df19ef3860ebaac70ee9a09`，與本地 HEAD 一致。
  推送前敏感值掃描：commit 內三檔無帳號 ID／節點 IP／token／密碼（僅文字性警告如「kubeconfig 含 client token，勿提交」）。

## CZ1 等待與處置

任務指示「CZ1 可能正在跑（正在 push 最新工作樹）→ 先等它完成」。實際勘查（2026-12-18 03:2x）：

- `.upload-bowei` 全程無新 commit（HEAD 維持 `0ccc3b9`，與 origin/main 同步）、working tree clean。
- 系統上唯一進行中的 `git push` 程序 cwd 為 `/home/ubuntu/backup-repo`（remote 為 Gitea 備份 repo），與 Bowei 無關。
- 沒有任何程序 cwd 指向 `.upload-bowei`。
- 處置：03:33–03:36 輪詢 6 次（每 30 秒）無新 commit、沒有程序 cwd 指向 `.upload-bowei` → 依任務的 timeout 條款
  直接執行同步＋push。push 為增量 fast-forward（`0ccc3b9..e14580e`），未使用 force、未被拒。
- 注意：`.upload-bowei` 工作樹另有約 100 檔 modified/untracked（mtime 多為 2026-12-17 19:xx，另有
  `docs/WORKPKG-CY2.md`、`lab/ki-git-local/...` 等 12-18 凌晨新檔）— 屬 CZ1「push 最新工作樹」范疇，
  本包未提交、未更動（`git add` 僅限本包三檔）。

## 遗留事项（给后续包）

1. `.upload-bowei/docs/` 仍缺工作區的 22 份文件（WORKPKG-BR1…CQ1、INCIDENT-CY1、REBUILD-BX1 等）—
   屬「push 最新工作樹」範疇（CZ1）；本包只同步 DA1 相關檔，未越權全量同步。
2. README 的「portal backend Pending」「2 節點 drain 中」為 2026-12-18 03:2x 實測快照；CY2 完成後應更新。
3. 若未來要拆獨立 repo（`docs/git-strategy.md`），本包的 ARCHITECTURE.md 應隨 hwyuan-site 或 root 一併遷移。