# OPEN-QUESTIONS：待確認／待實測總表

> 產生：2026-12-16｜來源：`hwyuan-plan/hwyuan-cloud-plan-v0.11/docs/`（architecture.md、project-brief.md、tasks.md、ui-plan.md）以「待確認／待實測／費用待估」全文掃描（160 處比對，去重後選列 40 項）。
> 查核依據：`docs/decisions.md`（任務 0.1 決策表）、`docs/STATUS.md`。**注意：目標 docs/ 目錄目前不存在 STATUS-MATRIX.md**，本表以 STATUS.md 取代其查核角色。
> 類型定義：**決策**＝[待確認] 需使用者拍板；**實測**＝[待實測] 需實際環境驗證；**費用**＝[費用待估]。

## 一、決策類（[待確認]）

| # | 項目 | 所在檔／行 | 類型 | 目前有沒有答案 | 待辦 |
|---|------|-----------|------|----------------|------|
| 1 | 金流服務商（Stripe／綠界／TapPay） | project-brief.md:67,263,283,347；tasks.md:240 | 決策 | ❌ 無。decisions.md #10 明示「不推定」，列未解決事項第 1 項 | 使用者選定服務商；任務 1.47 串接 |
| 2 | Google 聯合登入是否開放 | project-brief.md:239,283,348；architecture.md:53,1194；tasks.md:65 | 決策 | ⚠️ 有預設方向（預設只開 Email／密碼，暫不開），但仍待使用者確認（decisions.md #11） | 使用者拍板；若開則加 Cognito 聯合登入設定 |
| 3 | 前端框架 Next.js 或 Vue | project-brief.md:242,352；architecture.md:88；ui-plan.md:544 | 決策 | ⚠️ 【推定】Next.js，非使用者決定（decisions.md #15） | 使用者確認；ui-plan 視覺風格一併定 |
| 4 | 平台名稱與介紹網站網址 | project-brief.md:338 | 決策 | ⚠️ 網址 `cloud.hwyuan.uk` 為【推定】；名稱「hwyuan Cloud」待確認（decisions.md #8） | 使用者定名；改名只需改 Terraform 變數 |
| 5 | AWS Region | project-brief.md:346 | 決策 | ⚠️ Learner Lab 僅 `us-west-2`（decisions.md #1）；正式環境仍待確認，GPU／Graviton 供應待任務 0.2 實測 | 正式帳號確認 Region；0.2 實測回填 |
| 6 | 控制節點機型（原 m8i.2xlarge） | project-brief.md:353；architecture.md:1012 | 決策 | ⚠️ 原值待確認；Learner Lab xlarge 被拒，降級 m6i.large／t3.large 為【推定】（decisions.md #16） | 正式環境依基準測試定案 |
| 7 | 工作節點機型（原 m8i.xlarge） | project-brief.md:354；architecture.md:1012 | 決策 | ⚠️ 同上，Learner Lab 替代值【推定】（decisions.md #17） | 依 Kata 基準測試（任務 1.14）調整 |
| 8 | 工作節點上限（每 AZ 3 台／合計 9 台） | project-brief.md:355；architecture.md:1011 | 決策 | ⚠️ 待使用者確認（decisions.md #18），同時是費用上限 | 使用者拍板 |
| 9 | 何時升級為 3 台控制節點 | project-brief.md:356 | 決策 | ⚠️ 觸發條件（有付費租戶或承諾 SLA）為【推定】（decisions.md #19） | 使用者確認觸發條件；任務 2.29 |
| 10 | compose／堆疊上限（10 服務、256 KiB、10 MiB、壓縮檔內單檔 1 MiB） | project-brief.md:339；architecture.md:639,1128；tasks.md:275 | 決策 | ⚠️ 待使用者確認（decisions.md #23）；architecture 639 行另標「上限待確認」 | 使用者拍板；依方案分級調整 |
| 11 | 方案與價格 | project-brief.md:350 | 決策 | ⚠️ 方案結構（共享／專屬 Linux／GPU／Windows）定案；價格待 3.10 成本模型（decisions.md #12） | 完成 3.10 估算後定價 |
| 12 | 首年規模目標（租戶數、應用數） | project-brief.md:359 | 決策 | ❌ 無預設值（decisions.md #22 明示不推定） | 使用者填入目標數字 |
| 13 | 子網域回收天數（30 天） | architecture.md:661 | 決策 | ⚠️ 30 天為【推定】建議值（decisions.md #5） | 使用者確認天數 |
| 14 | EIP 例外是否開放（連接埠範圍） | project-brief.md:190,345；architecture.md:557 | 決策 | ⚠️ 定案方向：預設不開放、需營運者核准；核准流程細節待確認（decisions.md #25） | 使用者確認核准流程 |
| 15 | 自訂網域憑證（ACM 優先／Let's Encrypt 替代） | project-brief.md:349；architecture.md:664 | 決策 | ⚠️ 待使用者確認，含 ACM 配額（Learner Lab 配額不確定；decisions.md #26） | 查 ACM 配額；使用者核可替代方案 |
| 16 | 營運後台是否加 WAF 來源 IP 白名單 | project-brief.md:344；architecture.md:633,1071；ui-plan.md:548 | 決策 | ⚠️ admin 網址＋MFA 定案；白名單待確認（decisions.md #9） | 使用者決定 |
| 17 | 租戶申訴流程（濫用停用後） | architecture.md:598 | 決策 | ❌ 無 | 設計申訴流程並寫入條款 |
| 18 | Docker 付費訂閱等級（Team／Business） | project-brief.md:255 | 決策 | ⚠️ 【推定】Team 或 Business（decisions.md #14） | 使用者確認等級；R4 搜尋條款一併審 |
| 19 | KubeSphere 現況與 Sealos 商業授權備案 | project-brief.md:202,205 | 決策 | ❌ 無（2025-08 曾停發開源版，後續狀態待查） | 查證現況；向 Sealos 詢價 |
| 20 | 法遵與條款草稿 | tasks.md:32（任務 0.6） | 決策 | ❌ 無 | 撰寫條款（含 Windows VXLAN 風險載明、金流與發票流程） |
| 21 | 日誌保留期與刪除規則（法規需求） | tasks.md:351 | 決策 | ❌ 無 | 確認法規需求後定案並設定 |
| 22 | SLA、支援與狀態頁 | tasks.md:354；project-brief.md:329（可用性 99.9%、RPO/RTO） | 決策 | ❌ 無（SLA 目標值亦待確認） | 定 SLA 目標與頁面 |
| 23 | 幣別與欠費寬限期（示意 $10） | ui-plan.md:5,445,546,547 | 決策 | ❌ 無 | 定幣別、費率顯示精度、寬限期天數 |
| 24 | 外部滲透測試預算 | tasks.md:374（任務 3.2） | 決策／費用 | ❌ 無 | 使用者編列預算 |
| 25 | 正式環境費用估算（控制 1＋工作 3 節點全天計費） | project-brief.md:270（R19）；tasks.md:51（VPC endpoints 費用） | 費用 | ❌ 無。decisions.md 指向任務 3.10 成本模型 | 完成 3.10 估算（COST-ESTIMATE-CURRENT.md 為目前版本） |

## 二、實測類（[待實測]）

| # | 項目 | 所在檔／行 | 類型 | 目前有沒有答案 | 待辦 |
|---|------|-----------|------|----------------|------|
| 26 | RKE2 細節定案（kube-apiserver-arg、IRSA、kubelet-arg 保留資源、etcd S3、system-default-registry 路徑、NodeRestriction 檢查） | architecture.md:815,820,826,829,832；tasks.md:26（任務 0.3） | 實測 | ❌ 無。注意 Learner Lab 不能建 IAM role，IRSA 無法在 Lab 驗證（decisions.md 一節） | 任務 0.3 於實際環境驗證回填 |
| 27 | 控制節點自動復原（ASG 補機＋--cluster-reset＋NLB 固定位址重連；RTO） | architecture.md:387；project-brief.md:103,105；tasks.md:80（任務 0.23） | 實測 | ❌ 無 | 實測 RTO 與旗標；runbook 回填 |
| 28 | Calico 驗證（VXLAN、WireGuard 51820、GlobalNetworkPolicy、MTU 8951） | architecture.md:64,857；tasks.md:84（任務 0.25） | 實測 | ❌ 無 | 任務 0.25 驗證 |
| 29 | Kata 系列驗證：privileged、卷語意、客體核心能力、overhead 校準、效能基準、EBS＋Calico 相容性 | architecture.md 多處；tasks.md:130–144（任務 1.12–1.15） | 實測 | ❌ 無 | 依任務順序實測 |
| 30 | Kata 支援矩陣：In-Place Pod Resize、cgroup v2、linux/386、arm/v7v6、vm.maxmapcount、--init、/dev/fuse、privileged DinD、systemd PID1、GPU | project-brief.md:110,124,151,153,168–179；architecture.md:756–777 | 實測 | ⚠️ 多為「有條件」推論，無實測數據 | 任務 1.13b／2.27／2.8 實測回填 |
| 31 | PTC 以 digest 拉取行為＋repository lifecycle（30 天未拉取即刪，天數待確認） | architecture.md:569,573 | 實測＋決策 | ❌ 無 | 實測 PTC digest 行為；定 lifecycle 天數 |
| 32 | 容器進階選項（-w/-u 用戶名轉 UID、--sysctl、--ulimit LimitNOFILE、--init shareProcessNamespace、--device、dind socket 共享） | architecture.md:756–777 | 實測 | ❌ 無 | 任務 1.23／1.13 系列驗證 |
| 33 | GuardDuty／EC2 Runtime Monitoring 對 Kata 客體能見度；出網頻寬與連線數上限 | architecture.md:595,596；tasks.md:245 | 實測 | ❌ 無 | 任務 1.44 前後實測 |
| 34 | kubectl 經 SSM 通道連 https://127.0.0.1:6443 憑證檢查 | architecture.md:636 | 實測 | ❌ 無 | 實測驗證 |
| 35 | h2 經 NLB 解密後明文 HTTP/2 進 Traefik；gRPC 可呼叫 | architecture.md:543；tasks.md:117 | 實測 | ❌ 無 | 任務 1.7 前後實測 |
| 36 | 堆疊轉換語意：具名卷共用 podAffinity、相對路徑 ConfigMap＋volume-seed、networkmode sidecar、prestart Job／poststart hook | architecture.md:1098–1112；tasks.md:270,273 | 實測 | ⚠️ 已對應設計（標「已調整／已對應」），但未經實機驗證 | 任務 1.59 驗證 |
| 37 | descheduler 欄位（v0.37）、與 Cluster Autoscaler 拉扯門檻、重新平衡門檻（低 30%／高 70%） | architecture.md:1023；project-brief.md:269,357；tasks.md:252 | 實測＋決策 | ⚠️ 門檻值為【推定】（decisions.md #20：待實測後定案） | 任務 1.51 觀察驅逐／縮減次數並調門檻 |
| 38 | 專屬節點憑證盤點與攻擊面測試（Calico 憑證、VXLAN） | project-brief.md:264（R13）；tasks.md:182（任務 1.27b） | 實測 | ❌ 無 | 任務 1.27b；Linux 啟用 Calico WireGuard 一併實測 |
| 39 | metrics-server 實際資料間隔、descheduler 事件格式、Kata Pod kubectl top 用量 | ui-plan.md:477,481,549；tasks.md:251 | 實測 | ❌ 無 | 任務 1.50 前後回填 |
| 40 | Phase 2 Windows 系列：映像匯入、Calico on Windows、Windows ECR 拉取、監控日誌 | tasks.md:328–342；project-brief.md:261（R10 映像大、拉取方式待確認） | 實測＋決策 | ❌ 無 | Phase 2 任務群執行 |

## 三、統計與備註

- 總表條目：**40 項**（決策 25＋實測 15，部分跨類型已合併）。
- 已有部分答案者：約 14 項（多在 decisions.md 有【推定】或定案方向）；完全無答案者約 26 項。
- decisions.md「未解決事項」7 項（金流、規模目標、價格、前端框架、PSL 提交、Docker 訂閱、次要參數）全部反映在上表。
- 原始掃描共 160 處標記，含重複與純說明性文字（如各檔開頭的標記定義行）；本表已去重選列。
- 待補查：`STATUS-MATRIX.md` 不存在於 docs/；若後續建立，需回填本表「目前有沒有答案」欄。
- Runbooks（docs/runbooks/ 8 份）內另有 `[待實測]` 步驟（--cluster-reset 旗標、attestor 日誌路徑等），見 STATUS.md 待辦，不在本表重複計數。