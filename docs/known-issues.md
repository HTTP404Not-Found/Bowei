# hwyuan 未解決事項總表（known-issues）

> 彙整日期：2026-12-16。來源：`docs/REVIEW-2026-12-16.md`（F1–F12）、`STATUS-MATRIX.md` 附註、`lab/*.md`（IMG-COMPAT／VAP-TEST／COGNITO-TEST／RDS-STATE／CLUSTER-STATUS 等）、各 repo STATUS.md「未解決／未做」段落、`docs/ISOLATION-TEST.md`、`docs/結案報告-v2-2026-12-16.md`、`hwyuan-gitops/KYVERNO-CLI-TESTS.md`。
> 分級：P0＝阻塞叢集或結案可信度，需先修；P1＝功能／驗證缺口；P2＝整潔與文件一致性；待確認＝需使用者拍板或環境限制無法在機器上驗證。

## P0（阻塞／可信度，先修）

| # | 問題 | 影響 | 建議 | 來源檔 |
|---|------|------|------|--------|
| 1 | Kyverno 叢集內 webhook 事故：`mutate/validate.kyverno.svc-fail` no endpoints／502，admission fail-closed，叢集所有 create/patch/delete 回 InternalError | 叢集寫入全阻塞；殘骸無法清理、新部署會失敗 | 修復 Kyverno controller pod（或移除故障 webhook configuration）後再清理殘骸；寫入類操作前先確認 Kyverno pod 健康 | `lab/IMG-COMPAT.md` 未解決 1、`hwyuan-gitops/STATUS.md` 未解決 7、`docs/結案報告-v2-2026-12-16.md` §9 |
| 2 | 全節點 DiskPressure（根碟 8 GiB 過小，image filesystem 86–93%、ImageGCFailed） | 隔離測試 T1/T2/T3 BLOCKED；kubelet 持續 Evict 新 pod；mongo:7 無法取得 Running 證據 | 根碟扩容（≥ 額外 2–3 GB）或清理影像；紓緩後重跑 `docs/ISOLATION-TEST.md` 腳本 | `docs/ISOLATION-TEST.md`、`lab/IMG-COMPAT.md` 未解決 3、`STATUS-MATRIX.md` 附註 |
| 3 | 653+ 個 Evicted pod 殘骸＋`img-compat` namespace 因 webhook 故障無法刪除 | 叢集骯髒、磁碟壓力延续 | 修復 #1 後 `kubectl delete ns img-compat` 一次清除 | `lab/IMG-COMPAT.md` 未解決 2 |
| 4 | STATUS-MATRIX 1.37 記「未開始／無 STATUS」，但 `dispatch-engine/STATUS.md` 存在且宣稱核心邏輯完成、30 測試通過 | 矩陣狀態直接錯誤，影響結案可信度 | 修正 `STATUS-MATRIX.md:106`：狀態改「部分」並補依據路徑 | `docs/REVIEW-2026-12-16.md` F1、優先修正清單 1 |
| 5 | 任務 1.38 跨 repo 狀態衝突：operators app-reconciler 記「完成 ✅」，矩陣與 portal backend 記「未做／部分」 | 同一任務兩處結論相反 | 裁決「完成」是否含 Argo CD 同步接線 DoD，統一三處說法 | `docs/REVIEW-2026-12-16.md` F2、優先修正清單 2 |
| 6 | Learner Lab 禁止建 IAM role/user（implicitDeny）：0.9 GitHub OIDC、0.19 節點角色、1.2a 自架 IRSA 全部不可行 | 失去 per-node 最小權限設計，多項任務本機無法 | 正式環境（非 Lab）執行；Lab 內沿用 LabRole/LabInstanceProfile 並記錄限制 | `STATUS-MATRIX.md` 硬限制 1、`hwyuan-infra/STATUS.md` |
| 7 | CloudFront 整個服務 AccessDenied（Learner Lab） | 1.65 site（S3＋CloudFront＋ACM）部署面在本帳號做不了 | 程式碼保留；正式帳號執行；1.67 自動部署連帶受阻 | `STATUS-MATRIX.md` 硬限制 2、`hwyuan-site/STATUS.md`、`docs/結案報告-v2-2026-12-16.md` §9 |

## P1（功能／驗證缺口）

| # | 問題 | 影響 | 建議 | 來源檔 |
|---|------|------|------|--------|
| 8 | `hwyuan-operators/STATUS.md` 嚴重過時：宣稱純 Go、漏列 11 個已存在之 Python 元件目錄 | 文件與實況矛盾，誤導後續任務 | 改寫反映 Python 現況，刪除「尚未實作」清單中已存在者 | `docs/REVIEW-2026-12-16.md` F3、優先修正清單 3 |
| 9 | Kyverno 未安裝到叢集（1.16 未開始）；CEL 型 tenant-images 與其余政策僅經 CLI 實測，未在真叢集 webhook 驗證 | 准入政策實際 enforcing 狀態未知 | 安裝 Kyverno 後補叢集 webhook 驗證（先解 #1） | `STATUS-MATRIX.md` 1.16／1.18、`hwyuan-gitops/KYVERNO-CLI-TESTS.md` 未解決 5 |
| 10 | tcp-gateway ServiceAccount 建立 NodePort/LB Service 的例外機制未定案（Kyverno 與 VAP 皆難以按 SA 排除） | 專屬池 TCP 入口可能全被拒 | 改由 chart 產生層／AppProject 處理，或補 binding matchConditions 細部政策 | `hwyuan-gitops/STATUS.md` 未解決 3、`lab/VAP-TEST.md` 未解決 2 |
| 11 | operators 無 pyproject/requirements：pytest 從 repo 根跑會 ModuleNotFoundError；`go.mod` 寫 go 1.24 但根 STATUS 宣稱 go1.27.1 | 測試無統一入口、版本敘述矛盾 | 加 pyproject.toml 或各元件 conftest.py sys.path；校正 Go 版本敘述 | `docs/REVIEW-2026-12-16.md` F7、優先修正清單 7 |
| 12 | gitops 混入無附檔名殘留檔 `policies/kyverno/yaml`（835 bytes，未被 kustomization 引用） | repo 髒檔，git init 會誤納入 | 刪除或移入 `tests/` | `docs/REVIEW-2026-12-16.md` F4、優先修正清單 4 |
| 13 | gitops STATUS 與結案報告宣稱 platform/ 只有 10 個子目錄，實際 14 個（velero、system-upgrade-controller、external-dns、usage-dashboard 未列入清單） | 文件不一致 | 更新兩處目錄數與清單 | `docs/REVIEW-2026-12-16.md` F5、優先修正清單 5 |
| 14 | 結案報告宣稱 charts 含 helm-unittest，實際不存在（generic-app STATUS-FOLLOWUP 自承未做） | 結案報告浮誇 | 移除宣稱或補做 helm-unittest 測試檔 | `docs/REVIEW-2026-12-16.md` F6、優先修正清單 6 |
| 15 | gitops repoURL 佔位符（REPLACE_OWNER/ACCOUNT/REGION）未回填；repo 未 push、root-app 未 apply | GitOps 鏈未真正打通 | 建 GitHub repo／ECR 後回填並 apply | `hwyuan-gitops/STATUS.md` 未解決 1、8 |
| 16 | chart／元件層「需叢集實測」項目（1.19 連通性、1.22 持久卷、1.23 dind、2.19 Windows 等）本輪未在叢集實測（demo 用 plain manifest、portal 用 lab-override，皆非 chart 產物） | 這些項目只能維持「部分」 | 叢集 restores healthy 後用 chart 實際部署一輪驗證 | `STATUS-MATRIX.md` 附註、`hwyuan-charts/charts/STATUS-tenant-stack.md` 未解決 3 |
| 17 | portal backend 未對接真實 Cognito（骨架用 X-Test-Sub 模擬）；ECR/Argo CD CI 未做 | 租戶首次登入流程（1.33 DoD）未打通 | 接 Lab 已建之 `hwyuan-tenants` 池；CI 另立任務 | `hwyuan-portal/backend/STATUS.md` 1.33、未解決 3 |
| 18 | 前端多處未做：Cognito 登入僅文字、部署精靈步驟 4「解析」按鈕無功能、1-D compose 部署未做、我的應用的日誌／終端／attach／重啟／刪除僅佔位、CSV 匯出無下載、營運總覽數字未接 kubectl | UI 為 mock 骨架 | 依 backend API 就緒程度逐項接線 | `hwyuan-portal/frontend/STATUS.md` 1.41–1.43c |
| 19 | site 未部署（無 apply、無 push）、OIDC 角色未建、Cloudflare CNAME 未做、手機與桌面截圖未做 | 1.66–1.68 僅本機就緒 | 待 #7 解除後正式帳號執行 | `hwyuan-site/STATUS.md`、`STATUS-MATRIX.md` 1.65–1.68 |
| 20 | 〈介面定義 10〉`system:nodes` node-role 防偽造 VAP 未實作（需 cluster-scoped binding 到 nodes 資源） | 節點標籤偽造防護缺一條規則 | 補 cluster-scoped ValidatingAdmissionPolicyBinding | `hwyuan-gitops/STATUS.md` 未解決 4、`STATUS-MATRIX.md` 1.17a |
| 21 | 控制節點 DiskPressure 仍 True（87%、剩餘約 949M）；demo／hwyuan-portal ns 有 Evicted／Error 歷史 pod（遵守「不得刪除任何資源」刻意未清） | 潛在排程風險；teardown 前殘留 | 使用者同意後清理歷史 pod＋扩容根碟 | `STATUS-MATRIX.md` EC2 殘留段、`docs/結案報告-v2` §9 |
| 22 | chart 已知 bug 未回寫：generic-app hostname 含點、example wget 問題（已記錄、未修檔） | chart 產物有缺陷 | 回寫 chart 檔並補 example | `docs/結案報告-v2-2026-12-16.md` §9 |

## P2（整潔／一致性）

| # | 問題 | 影響 | 建議 | 來源檔 |
|---|------|------|------|--------|
| 23 | operators 內部結構不一致：扁平佈局（dispatch-engine 等）vs 套件佈局；`__pycache__` 散落 | 維護一致性差 | 統一目錄結構 | `docs/REVIEW-2026-12-16.md` F8 |
| 24 | abuse-worker 是唯一無 STATUS.md／VERIFY.md 的元件；矩陣 1.49 記「無專屬 STATUS」漏記其已實作（28 測試通過） | 文件缺口 | 補 STATUS.md／VERIFY.md，並補記矩陣 1.49 依據 | `docs/REVIEW-2026-12-16.md` F8、F9 |
| 25 | operators／gitops／charts 無 `.gitignore`；portal 樹內含 `.venv/`、`dev.db`、`.pytest_cache/`、`.next/` | git init 會納入垃圾檔 | 補 .gitignore 並清理產物 | `docs/REVIEW-2026-12-16.md` F10 |
| 26 | portal 兩個 router 共用 `/v1/admin` prefix（admin.py 與 events.py） | 未來易撞路徑 | 合併或拆分 prefix | `docs/REVIEW-2026-12-16.md` F11 |
| 27 | charts 根 STATUS.md 路徑基準混用（VERIFY.md 在 repo 根非 chart 目錄內） | 指引易誤讀 | 統一路徑基準 | `docs/REVIEW-2026-12-16.md` F12 |
| 28 | SSE bus 為 single-process in-memory【推定】；多 replica 部署需共享 store；RateLimit 對長連 SSE 計數未實測 | 水平扩展受限 | 部署多 replica 前改共享 store 並實測 | `hwyuan-portal/backend/STATUS.md` 未解決 7 |
| 29 | runbook 8 份的 `[待實測]` 標記未回填（--cluster-reset 實際旗標、attestor 日誌路徑、Windows 服務名、降版可行性等） | 3.11 DoD 未完全達成 | 叢集可用時逐一驗證回填 | `docs/STATUS.md` 待辦、`STATUS-MATRIX.md` 3.11 |
| 30 | RDS：psql 登入測試未做（control 無 psql、密碼由 AWS 管理）；orderable options 查詢逾時 | DB 連通性證據缺一 | 装 psql 或用應用側驗證；記錄 db.t3.micro 成本去留 | `lab/RDS-STATE.md` |

## 待確認（需使用者拍板或本機無法驗證）

| # | 問題 | 影響 | 建議 | 來源檔 |
|---|------|------|------|--------|
| 31 | Go 測試（node-attestor 12、compose-converter 17）：本機無 `go` binary，僅核對測試檔存在，無法重跑；compose-converter 測試數 17 vs 16＋fixture 不確定 | 「測試通過」宣稱未重驗 | 有 Go 環境後重跑 | `docs/REVIEW-2026-12-16.md` 未解決事項、`docs/結案報告-v2` §9 |
| 32 | Kyverno CLI 測試宣稱部分未重驗（無 kyverno CLI 之輪次）；1.17 已通過但其余以 CLI-only 為準 | 驗證強度受限 | 以 KYVERNO-CLI-TESTS.md 為準，叢集 webhook 驗證補強 | `docs/REVIEW-2026-12-16.md` 未解決事項 |
| 33 | Lab 叢集部署狀態（4 節點 Ready、:30090 回 200）QA 輪未連叢集重驗（第二輪矩陣已重驗 12/12 全 200） | 時效性 | 以 `STATUS-MATRIX.md` 第二輪重驗為準 | `docs/REVIEW-2026-12-16.md` 未解決事項、`STATUS-MATRIX.md` 附註 |
| 34 | 0.1 decisions.md 多項待使用者拍板（金流服務商、規模目標、價格、前端框架、Docker Hub 訂閱等）；0.6a PSL 提交、租戶通知等對外動作待確認 | 下游任務（1.47 金流、1.34 catalog、定價）阻塞 | 使用者逐項拍板 | `docs/STATUS.md` 待辦、`STATUS-MATRIX.md` 0.1／0.6／1.34／1.47 |
| 35 | Cognito client 未啟用 `ALLOW_USER_PASSWORD_AUTH`（僅 SRP 可過）；是否加開屬設定變更，待使用者確認 | 一般密碼登入路徑未驗證 | 使用者確認後加開 flow | `lab/COGNITO-TEST.md`、`docs/結案報告-v2` §9 |
| 36 | 殘留 pod 清理、teardown 腳本執行、RDS 刪除與否——待使用者確認（本輪遵「不得刪除任何資源」） | 成本與叢集整潔 | 使用者決定後執行 `lab/teardown*.sh` 等 | `docs/結案報告-v2` §9、`STATUS-MATRIX.md` 撤銷腳本段 |
| 37 | Route 53 hosted zone 可建性不確定（simulate allowed 但不評估 SCP）；Learner Lab 計費方案不確定 | 0.14 DNS／1.65 上線第一步有風險 | 正式執行第一步先建一個 zone 驗證 | `STATUS-MATRIX.md` 硬限制 4、`docs/結案報告-v2` §9 |
| 38 | 多處【推定】值未確認：TrustLevel 三階命名、subdomains 回收 30 天、保留字清單、ResourceQuota／費率數值、rebalance 標籤名、1.53/1.54 語義；plan 原文 tasks.md 本機找不到，部分 DoD 無法逐字比對 | 與 plan 原文可能有偏差 | 取得 plan v0.11 原文或運營確認後回填 | `hwyuan-portal/backend/STATUS.md` 未解決 1/2/4/5/6、`hwyuan-charts/charts/STATUS-tenant-stack.md` 未解決 5 |
| 39 | 叢集無 kata RuntimeClass（只有 crun/nvidia）；要跑 kata 工作負載需先裝 kata＋建 RuntimeClass；1.58「generic-app 拆可重用範本」偏離為等價實作，待主代理決定 | kata 相關任務（1.12–1.15）無法驗證；chart 重用性未定 | 裝 kata-deploy；主代理裁決是否改 library chart | `lab/VAP-TEST.md` 未解決 3、`hwyuan-charts/charts/STATUS-tenant-stack.md` 未解決 1 |

---

統計：P0 ×7、P1 ×15、P2 ×8、待確認 ×9，共 **39 條**。