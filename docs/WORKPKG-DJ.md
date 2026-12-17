# WORKPKG-DJ — STATUS 一致性雜查（矩陣 vs repo STATUS 矛盾清單）

> 產生：2026-12-16（WORKPKG-DJ，唯讀稽核）。
> 範圍：只比對、只寫本檔；**未修改任何既有檔案、未刪除或搬移任何檔案、未 git commit/push**。
> 比對來源：`STATUS-MATRIX.md`（309 行，含第四／五／六輪彙整）、`docs/STATUS.md`、`docs/STATUS-PHASE2-DOCS.md`、`docs/phase1-coverage.md`、`docs/phase2-coverage.md`、`docs/phase3-coverage.md`、各 repo `STATUS*.md`（charts、gitops、infra、operators、portal/backend、portal/frontend、site）、`lab/CLUSTER-STATUS.md`，並以檔案系統／原始碼實地佐證。
> 本檔未寫入任何金鑰、密碼或权杖；敏感值以〔REDACTED〕表示。

---

## 一、結論

1. **矛盾數量充足**：共整理出 **20 列**矛盾（超過驗收要求的 ≥10 列），另有 3 項「矩陣已自我裁決為時點差異、非矛盾」的註記（見 §四）。
2. **矛盾主要來源有三類**：
   - **矩陣落後於 repo／WORKPKG 交付**（矩陣盤點時點早於後續工作包，如 2.3–2.7、2.9、0.14）；
   - **repo STATUS 落後於 WORKPKG 交付**（如 `backend/STATUS.md` 記 PostgreSQL 快取未做、`frontend/STATUS.md` 記 1-D／日誌終端未做，但後继包已實作）；
   - **矩陣自身同一列前后不一致**（如 1.34 狀態欄「完成」但備註「維持部分判定」；2.9 同列並存「確認完全無文件」與「AR 裁定：無文件有誤」）。
3. **最嚴重的一組是「環境狀態矛盾」**：`STATUS-MATRIX.md` 第六版記「集群已恢復、4 節點 Ready、後端 1/1 Running、`/health` 200」，但同日 `lab/CLUSTER-STATUS.md`（06:38 CST 快照）記「3/4 節點 DiskPressure=True、Evicted 1270、rke2-traefik 全 Evicted、後端 readiness 未通過、NodePort 全部 curl `000`」。兩者皆為 2026-12-16，「Ready」與「不可服務」并存，矩陣未標記觀測時分，無從判定先后。
4. **建議**（僅建議，本包未改檔）：(a) 矩陣每列補「證據觀測時分」；(b) 以 WORKPKG 交付檔（`docs/WORKPKG-*.md`）為最高時序基準回写矩陣；(c) repo STATUS.md 加「本檔時點」標頭，避免與矩陣第六版脱節。

---

## 二、矛盾表格（20 列）

类型代碼：【完成度】完成等級不一致；【實作】宣稱未做但已做／已做但宣稱未做；【自身】同一文件或同一列前后矛盾；【環境】集群／環境狀態描述互斥；【數量】計數或基線不一致；【平台】名詞／平台記載不一致。

| # | 項目 | STATUS-MATRIX 記載 | repo／其他 STATUS 記載 | 實地證據 | 類型 | 判定建議 |
|---|---|---|---|---|---|---|
| 1 | 0.4 AWS 帳號基線 | 「部分」（`_aws-preflight.md` 唯讀盤點已實測） | `docs/STATUS.md`：0.4「**本機無法**」（Learner Lab 不適用 root MFA／Identity Center／CloudTrail／Budgets） | 兩檔同日（2026-12-16）并存，無誰覆蓋誰的註記 | 【完成度】 | 需裁決：盤點可作但正式基線不可作→建議記「部分（盤點）＋本機無法（正式基線）」雙標註 |
| 2 | 0.14／0.14a DNS 委派＋ACM | 「部分」＋【WORKPKG-BB】「2026-12-16 實測：apps／tcp／node 三個 Route 53 zone 已建、NS 委派經 Cloudflare API 完成（dig NOERROR）」 | `hwyuan-infra/STATUS.md`：0.14「❌ 未做…未寫任何程式碼」、0.14a「❌ 未做」，同列又註「（工作包 B 進行中：`terraform/dns/` 已由其他 agent 建立，本包未驗證。）」 | `terraform/dns/` 實測存在 5 檔（README、main.tf、outputs.tf、terraform.tfvars.example、variables.tf） | 【完成度】 | BB 有實測輸出→以矩陣為準；infra STATUS 需回填 |
| 3 | 1.1 Argo CD | 「部分」＋【WORKPKG-AU】「Argo CD 已實際部署集群（7/7 Running）」；但同列仍記「Argo CD 未實際安裝到控制節點…未 apply」 | `hwyuan-gitops/STATUS.md` 1.1：「骨架完成…**未完成：實際安裝 Argo CD 到控制節點**…repoURL 為 placeholder」；`phase1-coverage.md`／`phase2-coverage.md` 2.11：「Argo CD 未安裝」 | 矩陣同一列同時存在「未安裝」與「已部署 7/7 Running」兩段敘事 | 【自身】＋【完成度】 | AU 交付檔（`docs/WORKPKG-AU.md`）若含 apply 輸出→以 AU 為準；矩陣列內敘事需清理 |
| 4 | 1.16 Kyverno 安裝 | 主列記「Kyverno controller 未安裝（kyverno ns 無 pod）」＋【WORKPKG-AU】「Kyverno 已實際安裝（webhook endpoints 非空）」；但附註段又記「1.16 維持『未開始』」 | `hwyuan-gitops/STATUS.md`：Kyverno CLI 20/20 通過但「controller 仍未安裝於集群」；`lab/CLUSTER-STATUS.md`（06:38）：「No Kyverno pods found」 | 同一任務在矩陣內出現「未開始／未安裝／已安裝」三種記載 | 【自身】＋【環境】 | 以集群實況快照為準並標時分；三處敘事需統一 |
| 5 | 1.24 generic-app chart CI | 狀態欄「**完成**」，但同列備註記「**CI unittest 未做**」，再記【WORKPKG-AM】「CI 測試補齊 network_test(6)／ingress_test(6)／windows_test(9)，chart 端缺口消除」 | `hwyuan-charts/STATUS.md`：1.24「CI 管線未建」 | 狀態欄「完成」與備註「CI 未做」直接互斥；AM 註記又稱已補齊 | 【自身】 | AM 交付後應為完成，但矩陣列內未刪舊敘事→建議清理備註 |
| 6 | 1.31 portal-api 部署 | 「**已部署至 Lab 叢集**（hwyuan-portal ns，backend **1/1 Running**，`/health` 實測 **200**）」 | `lab/CLUSTER-STATUS.md`（同日 06:38）：「hwyuan-portal frontend Running；**backend 執行中但 readiness 未通過**」 | 同日两种結果，且無任何一方標記被覆蓋 | 【環境】 | 高優先：需重跑 `kubectl get pods -n hwyuan-portal` 裁決現在時點狀態 |
| 7 | 1.34 catalog router／快取 | 狀態欄「**完成**」，但同列備註記「DoD 要求快取於 PostgreSQL **未做、router 未接線**」；【WORKPKG-U】又裁決「router 仍為 stub（未接線），**維持部分判定**」；【WORKPKG-AK】再記「快取改 PostgreSQL 表＋router 預設 backend=postgres、新增 7 測試」 | `backend/STATUS.md`：router 接線「✅」、PostgreSQL 持久快取「❌ 未做（in-memory TTLCache【推定】）」；`backend/STATUS-CATALOG.md`：「接入 router ❌ 未做，catalog.py 仍是 stub」 | 實地 `app/routers/catalog.py` **116 行已接線**（3 端點、import `PostgresTTLCache`、`CATALOG_CACHE_BACKEND=memory` 可退回）；`tests/test_catalog_router.py` 存在 | 【自身】＋【實作】 | 四方互斥（矩陣狀態欄／矩陣備註／兩份 repo STATUS）vs 實地→以程式碼為準：router 已接線；快取是否走 PostgreSQL 需 runtime 佐證；狀態欄「完成」與 U 包「維持部分」裁決衝突需主 agent 覆核 |
| 8 | 1.38／1.40 logs／terminal／attach | 1.40 列記【WORKPKG-AK】「REST 日誌快照＋WS logs／terminal＋attach 端點授权完成；真實 k8s exec／SPDY 未接線」＋【WORKPKG-AF】「前端日誌／終端已接」 | `backend/STATUS.md` 任务表：「restart／run／logs／terminal／attach／metrics／placement ❌ 未做」；同檔工作包 L 段又記「1.40 下一步：`k8s_exec.py` 新增 `KubectlLogStreamer`…exec/attach 仍为 stub」 | `backend/STATUS.md` 同一檔內「未做」與「下一步已规划骨架」并存；AK 交付後主表未更新 | 【自身】＋【實作】 | repo STATUS 主表落後於 AK 包→建議回填 |
| 9 | 1.43c／1.43d 前端接線 | 1.43c 記【WORKPKG-AF】「rebalance 面板接 POST /v1/admin/rebalance」；1.43d 記「backend SSE 完成；**前端未接**」但同列又記【WORKPKG-M】lib/sse.ts 與【WORKPKG-AF】「前端事件串流接線並驗證」 | `frontend/STATUS.md`：1.43c「重新平衡面板僅文字佔位；全部為 mock 示意資料，**未接叢集**」；總結「未做：…SSE 串流」 | 矩陣同列「前端未接」與「AF 已接線並驗證」互斥；frontend STATUS 記未接（M／AF 包前舊資訊，矩陣第五輪已自認此模式） | 【自身】＋【實作】 | 建議：frontend STATUS.md 補時點註記；矩陣 1.43d 列內「前端未接」敘事需刪除或標 stale |
| 10 | 1.50 metrics-server／HPA | 狀態欄「**完成**」；列內又記「H 輪 cert-demo HPA 建立成功但**縮放行為未驗證**」「scale-up 驗證中斷於磁碟事件」，再記【WORKPKG-AW】「HPA 1→3 實測通過（SuccessfulRescale）」 | `phase1-coverage.md` 時期記「未開始」；第五輪【WORKPKG-U】先裁「未開始改部分」；第六版又升「完成」 | 「部分→完成」升等依据是 AW 包，但同列保留「未驗證／中斷」旧敘事未刪 | 【自身】 | 若 AW 輸出屬實→完成可留，但需刪舊敘事或標時序 |
| 11 | 2.1／2.2 Velero＋SUC manifests | 主敘事「【盤點】platform/… **無 manifests，維持未開始**」；同列又記【WORKPKG-Y】「manifests 完備、kustomize 25 資源通過」 | `hwyuan-gitops/STATUS-PHASE2.md`：2.1「🟡 骨架完成」、kustomize velero→**3 resources**；2.2→**4 resources**；`phase2-coverage.md` 記 WORKPKG-Y 已補 `manifests.yaml`（13:06–13:07） | 實地 `platform/velero/` 6 檔、`platform/system-upgrade-controller/` 7 檔，**皆含 `manifests.yaml`**；STATUS-PHASE2 的「3／4 resources」與「無 manifests」已過時 | 【數量】＋【實作】 | 以實地檔案為準；STATUS-PHASE2.md 與矩陣「無 manifests」敘事需回填 |
| 12 | 2.3–2.7 後端實作 | 矩陣各列記「部分」＋V／Z 包註記；但 `hwyuan-gitops/STATUS-PHASE2.md` 明記「**2.3／2.6／2.7 — 未開始**（不在本次子任務範圍）」 | `phase2-coverage.md`：2.3–2.7 記「部分」，證據為 `app/services/abuse.py`、`domains.py`、`usage.py`、`compose_advanced.py`、`builds.py`＋測試（215→240→267 passed） | 三份文件對同一組任務記「未開始」vs「部分（已實作）」 | 【完成度】 | phase2-coverage 有測試證據→以之為準；gitops STATUS-PHASE2 僅 describes 自己範圍，需加范围註記避免誤讀 |
| 13 | 2.9 Spot 共享池 | 同一列並存「【WORKPKG-R】**確認完全無文件**」與「【WORKPKG-W】評估文件交付（**AR 裁定：第五版『無文件』有誤**）」 | `phase2-coverage.md`：2.9 記「設計文件」，證據 `docs/evaluations/spot-shared-pool.md` | 實地 `spot-shared-pool.md` 存在（7,627 bytes，2026-12-16 11:59） | 【自身】 | AR 裁決正確→R 包敘事屬時點差異，但矩陣未刪旧句，读者仍會看到「無文件」 |
| 14 | 3.1a 外部暴露掃描 | 同一列記【WORKPKG-S】「已複掃收尾」＋【WORKPKG-U】裁決「S 包『已複掃收尾』**不採**，維持部分」＋【WORKPKG-AX】「以新 IP 重跑（限制已記）」 | `phase3-coverage.md`：3.1a 記「已實測（含限制）」，缺口「6443/9345 須由 SG 清單外 IP 複掃」；`docs/EXPOSURE-SCAN.md`「複掃待做」 | AX 包「已重跑」與 U 包「複掃待做」哪种為 final 未標時序 | 【自身】 | 需確認 `tests/exposure-scan.sh` 重跑輸出是否存在；若無→AX 敘事過度 |
| 15 | platform/ 子目錄數 | 第五輪裁決「`ls platform/ \| wc -l` → **19**，以 19 為準」 | `hwyuan-gitops/STATUS.md` 1.2：「platform/ 下 **15 個子目錄**」；QA F5 記 15、WORKPKG-E 記 18 | 本包實測 `ls hwyuan-gitops/platform/ \| wc -l` → **26**（AU／AB 包後又新增 alb-controller、kata-deploy、nvidia-device-plugin、runtimeclasses、staging、test-app 等） | 【數量】 | 矩陣 19 與 gitops STATUS 15 皆已過時→以 26 為準；ApplicationSet `path: platform/*` 會自動收-all，但文件計數需同步 |
| 16 | RKE2 版本號 | 0.3 列「Lab 叢集實際運行 **v1.37.3+rke2r1**（實測）」 | `hwyuan-gitops/STATUS-PHASE2.md`：SUC versions-configmap「版本號 **v1.30.5+rke2r1** 為【推定】範例值」；`docs/STATUS-PHASE2-DOCS.md` 亦見 v1.30.5 敘事 | `lab/CLUSTER-STATUS.md` 實測 v1.37.3+rke2r1 | 【數量】 | 已標【推定】屬可接受，但與實測版本脱節 7 個 minor→建議 SUC ConfigMap 回填 v1.37.3（本包不改） |
| 17 | backend 測試基線 | 矩陣不記總數，但各包註記散見「14 測試」「24 測試」「7 測試」等 | `backend/STATUS.md` 同檔記「全套 **129 passed**」與「全套 **215 passed**」；`STATUS-CATALOG.md` 記「**70 passed**」；`phase1-coverage.md` 引 TEST-SUMMARY 記 backend **148**；`phase2-coverage.md` 記 **267**（Z 包後） | 五個基線并存（70／129／148／150／215／267），分屬不同時點與不同測試子集，但無任何一份文件宣告「目前基線」 | 【數量】 | 非互斥但極易誤讀→建議在 backend 加一份「TEST-BASELINE」或在矩陣統一記 current baseline（本包未跑 pytest，不裁決實際值） |
| 18 | repo 平台名称 | 0.7 列「建立 **GitHub** repos」；phase1／WORKPKG-P 均以 GitHub＋`.github/workflows` 為準 | `hwyuan-infra/STATUS-1.25.md`：「變更尚未 commit/push 至 **Gitea**」 | 两种平台名并存於同 repo 群的文件中；無任何文件解釋兩者關係（mirror？命名誤用？） | 【平台】 | 需主 agent 裁決目標平台；若為 Gitea（code.hwyuan.uk 系），0.7 标题「GitHub repos」属誤載 |
| 19 | 集群可達性敘事 | 第四輪聲明「AWS Learner Lab 已撤銷（`voc-cancel-cred` explicit deny），**集群 API 超時不可達**，所有集群端實測冻结」；第六版聲明「此後**集群已恢復**（【WORKPKG-AB】4 節點 Ready）」 | `lab/CLUSTER-STATUS.md`（06:38）：kubectl 可讀（4 節點 Ready）但 **3/4 DiskPressure、Evicted 1270、NodePort 全 `000`**；`hwyuan-site/STATUS.md`：30082 外部驗證「全 200」（06:05 部署時） | 「API 不可達」「已恢復」「不可服務（curl 000）」三种敘事同日并存；site 200 與 CLUSTER-STATUS `000` 直接互斥（06:05 vs 06:38，可能為 traefik Evicted 所致） | 【環境】 | 高優先：集群現況需重測一次快照並統一標時分；「Ready ≠ 可服務」这点矩陣未區分 |
| 20 | helm-unittest 存在性 | 附註（第三輪）引 QA F6「helm-unittest **不存在**」；第五輪裁決「實測 `helm plugin list` → unittest **1.3.0 已安裝**、6 個 `*_test.yaml` → 存在」 | `hwyuan-charts/STATUS.md`：generic-app 記 helm-unittest 測試通過；`phase2-coverage.md` 2.19 引 WORKPKG-H／AD 測試 | 裁決前后互斥，但第五輪已裁「存在」且附註未更新（旧敘事仍留在附註段） | 【自身】 | 属「已裁決但未回写」：建议主 agent 把 QA F6 旧句加「已推翻」標記 |

---

## 三、證據（關鍵出處索引）

- `STATUS-MATRIX.md`：0.3／0.4／0.7／0.14／1.1／1.16／1.21／1.24／1.31／1.34／1.35／1.38／1.40／1.43c／1.43d／1.50／2.1／2.2／2.3–2.7／2.9／2.11／3.1／3.1a／3.10 各列；第四輪「AWS Learner Lab 撤銷事件」段；第五輪「矛盾裁決 6 條」；第六版聲明（AS 包）。
- `docs/STATUS.md`（52 行）：0.4「本機無法」、0.1「草稿完成」、待辦 9 條。
- `docs/phase2-coverage.md`（56 行）：「與 STATUS-MATRIX v5 的矛盾裁決」6 條（矩陣盤點過時、記法差異非矛盾、旧缺口已解、外部阻塞、Lab 硬限制、測試基線演進 215→240→267）。
- `docs/phase3-coverage.md`（259 行）：3.1 BLOCKED、3.1a 已實測含限制、「STATUS-MATRIX.md 落後：3.1／3.1a／3.2–3.10／3.12 記未開始產生於 phase3 文件建立之前」。
- `hwyuan-portal/backend/STATUS.md`（150 行）：1.34 router ✅／PostgreSQL 快取 ❌；1.38「restart/run/logs/terminal/attach ❌ 未做」；L 包段「全套 215 passed」。
- `hwyuan-portal/backend/STATUS-CATALOG.md`（51 行）：「接入 router ❌ 未做（stub）」「70 passed」。
- `hwyuan-portal/frontend/STATUS.md`（40 行）：1.43c mock 未接叢集；總結「未做：…SSE 串流」。
- `hwyuan-gitops/STATUS.md`（77 行）：1.1 未完成實際安裝；1.2「15 個子目錄」；未解決事項 8 條。
- `hwyuan-gitops/STATUS-PHASE2.md`（61 行）：2.1 velero→3 resources、2.2 SUC→4 resources、v1.30.5【推定】、「2.3／2.6／2.7 未開始」。
- `hwyuan-infra/STATUS.md`（50 行）：0.14／0.14a「❌ 未做」＋「terraform/dns/ 已由其他 agent 建立」註記。
- `hwyuan-infra/STATUS-1.25.md`（49 行）：「尚未 commit/push 至 Gitea」。
- `hwyuan-charts/STATUS.md`（99 行）：1.24「CI 管線未建」；helm-unittest 通過記述。
- `hwyuan-site/STATUS.md`（90 行）：RKE2 替代部署 30082「全 200」（06:05）；1.65 apply 未做。
- `lab/CLUSTER-STATUS.md`（96 行，06:38 CST）：3/4 DiskPressure、Evicted 887→1270、backend readiness 未通過、NodePort 全 `000`、No Kyverno pods。
- 實地指令佐證（本包執行，唯讀）：`ls hwyuan-gitops/platform/ | wc -l` → 26；`ls hwyuan-gitops/platform/velero/`、`platform/system-upgrade-controller/` → 皆含 `manifests.yaml`；`wc -l backend/app/routers/catalog.py` → 116；`ls frontend/app/compose/` → `page.tsx` 存在；`ls docs/evaluations/spot-shared-pool.md` → 7,627 bytes；`ls terraform/dns/` → 5 檔；`ls backend/tests/ | grep catalog` → `test_catalog_router.py` 存在。

---

## 四、非矛盾但易誤讀之註記（矩陣已自我裁決，僅列供主 agent 參考）

1. **1.63 compose 頁**：`frontend/STATUS.md`「1-D 未做」— 矩陣第五輪已裁「屬 M 包前舊資訊，未開始改部分」，非新矛盾。
2. **1.35 範本**：WORKPKG-P 盤點表「未開始」— 第五輪已裁「屬誤記，維持完成」（STATUS-CATALOG 70 passed 為一手證據）。
3. **platform 目錄數 15／18／19**：第五輪已裁「時點差異，以 19 為準」— 但本包實測已達 **26**，故矩陣 19 與 gitops STATUS 15 又成新矛盾（見表 #15）。

---

## 五、未解決事項

1. 集群現況（表 #6、#19）需重測一次唯讀快照（`kubectl get pods -A`＋NodePort curl）才能裁決「1/1 Running vs readiness 未通過」「30082 全 200 vs 全 `000`」何者為当前時點；本包未連集群（避免與他包觀測混淆，且快照時分不同）。
2. 表 #7（1.34）四方互斥的最後一步：PostgreSQL 快取是否真為 default（需 runtime 或 migration 套用工資佐證）；本包僅確認程式碼層已接線。
3. 表 #17 測試基線：本包未跑 pytest（超出唯讀稽核範圍且耗時），267 是否為当前全庫基線未驗證。
4. 表 #14（3.1a）：AX 包「以新 IP 重跑」是否有輸出檔可佐證，未查（需搜 `docs/` 或 `lab/` 下重跑記錄）。
5. 表 #18（GitHub vs Gitea）：目標平台需主 agent／使用者裁決，本包無權變更任何記載。
6. `docs/phase0-coverage.md` 與 11 份子 operator STATUS.md 未逐一比對（工作量限制於 ≤25 次呼叫）；若需完整覆蓋，建議加發一個工作包。
7. 本檔所有「判定建議」均未回写任何來源檔（符合「不改其他檔」範圍限制）。