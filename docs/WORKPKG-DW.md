# WORKPKG-DW — STATUS／coverage 矛盾回填（依 WORKPKG-DJ 20 列清單）

> 執行：2026-12-16（WORKPKG-DW）。
> 範圍：依 `docs/WORKPKG-DJ.md` 矛盾表回填 repo STATUS 檔與 `docs/phase*-coverage.md`；**未修改 `STATUS-MATRIX.md`**（保留給整合包）；未刪除或搬移任何檔案；本機目錄非 git repo，未 commit/push。
> 本檔未寫入任何金鑰、密碼或權杖；敏感值以〔REDACTED〕表示。
> 回填原則（沿用 DJ §一.4）：(a) 以 WORKPKG 交付檔＋2026-12-16 實地量測為最高時序基準；(b) 每處回填以「DW 回填（2026-12-16）」標注並保留原敘述為時點記錄（以删除線或「原記」方式），不改寫歷史證據。

---

## 一、結論

1. **20 列矛盾中：14 列已回填修正、2 列以 DW 重測快照裁決（附註記）、4 列註明保留原因**，達成「至少 8 列被修（或註明保留原因）」之驗收。
2. 修正核心為三類過時敘述：
   - **實作狀態落後**：1.34 catalog router／PostgreSQL 快取（已接線、預設 postgres）、1.40 logs/terminal/attach（kubectl 串流已接）、1.43/1.43c/1.43d/1.63 前端（WS/SSE/rebalance/compose 頁已接）、1.24 CI 管線（helm.yml 已建含 unittest）、0.14/0.14a（DNS 委派＋ACM 已交付 ISSUED）、1.1 Argo CD／1.16 Kyverno（集群實測已安裝）。
   - **數量／基線落後**：backend 測試基線統一宣告 **291 passed**（DW 實跑，148→215→267→291 演進）、platform/ 子目錄 **15→26**、velero kustomize 3→**25**、SUC 4→**14**。
   - **環境狀態**：集群 DiskPressure 事故已恢復（4 節點全 Ready，DW 重測）；3.1a 暴露掃描以 AX 重跑值 **FAIL=0／WARN=0／INFO=8** 為準（首輪 WARN=8 標為事故時點舊值）。
3. **保留之 4 列**（#1、#13、#18、#20）：矛盾本體在 `STATUS-MATRIX.md`（明示不動）或需主 agent／使用者裁決（#18 平台歸屬），repo 端無可修之矛盾敘事；详见 §四。

## 二、20 列處置表

| # | 項目 | 處置 | 回填位置（檔／列） | 依據 |
|---|---|---|---|---|
| 1 | 0.4 AWS 帳號基線 | 🕳️ 保留 | — | 矛盾本體為 `docs/STATUS.md`（不在本包範圍檔單）vs 矩陣；DJ 建議之「雙標註」需矩陣端配合→留整合包 |
| 2 | 0.14／0.14a DNS＋ACM | ✅ 已修 | `hwyuan-infra/STATUS.md` 0.14／0.14a 列 | WORKPKG-BB：3 zone 已建、NS 委派 `dig` NOERROR、ACM 兩張 ISSUED（2026-12-16→2027-07-02） |
| 3 | 1.1 Argo CD | ✅ 已修 | `hwyuan-gitops/STATUS.md` 未完成段；`docs/phase1-coverage.md` 1.1 列 | WORKPKG-AU 交付；DW 集群實測 `argocd` ns 7 pod 全 1/1 Running。root-app repoURL 仍 placeholder（如實保留缺口） |
| 4 | 1.16 Kyverno | ✅ 已修 | `docs/phase1-coverage.md` 1.16 列 | DW 集群實測 `kyverno` ns：admission-controller×2＋background／cleanup／reports 全 1/1 Running |
| 5 | 1.24 chart CI | ✅ 已修 | `hwyuan-charts/STATUS.md` 1.24 列＋未做彙總第 1 項 | `.github/workflows/helm.yml` 實存：lint＋helm-unittest 1.3.0＋template，matrix 三 chart（BE 修補） |
| 6 | 1.31 portal-api 部署 | ✅ 重測裁決 | `docs/phase1-coverage.md` 1.31 列＋備註 3；本檔 §五 | DW 集群實測：backend／frontend deployment 均 1/1 AVAILABLE；`lab/CLUSTER-STATUS.md`（06:38）標為事故時點舊快照（該檔不在範圍，未改） |
| 7 | 1.34 catalog router／快取 | ✅ 已修 | `backend/STATUS.md` 1.34 列；`backend/STATUS-CATALOG.md` router 列＋已知事項 1；`docs/phase1-coverage.md` 1.34 列 | `catalog.py` 116 行已接線、`CATALOG_CACHE_BACKEND` 預設 `postgres`（AK 包＋DW 程式碼驗證）；runtime migration 套用工況仍待環境佐證（如實保留） |
| 8 | 1.38／1.40 logs／terminal／attach | ✅ 已修 | `backend/STATUS.md` 1.38 任務表（拆分 logs/terminal/attach 與 restart/run/metrics/placement）；`docs/phase1-coverage.md` 1.40 列 | `streams.py` REST 快照＋WS logs/terminal＋attach（501）；`KubectlLogStreamer`＋`K8S_LOG_BACKEND` factory（L 包） |
| 9 | 1.43c／1.43d 前端接線 | ✅ 已修 | `frontend/STATUS.md` 1.43／1.43c／總結；`docs/phase1-coverage.md` 1.42／1.43／1.43c／1.43d／1.63 列 | `app/apps/[id]/page.tsx` WS logs/terminal＋SSE events；`lib/sse.ts`（M 包）；`app/admin/page.tsx` rebalance 接 `POST /v1/admin/rebalance`（AF 包） |
| 10 | 1.50 metrics-server／HPA | ✅ 已修 | `docs/phase1-coverage.md` 1.21b／1.50 列 | WORKPKG-AW：HPA 1→3 `SuccessfulRescale` 實測通過；scale-down 收斂觀察仍待補（如實保留） |
| 11 | 2.1／2.2 Velero＋SUC manifests | ✅ 已修 | `hwyuan-gitops/STATUS-PHASE2.md` 2.1／2.2 驗證列＋kustomize 摘要 | DW 實測：兩目錄皆含 `manifests.yaml`；`kubectl kustomize` → velero 25、SUC 14 資源 |
| 12 | 2.3–2.7 後端實作 | ✅ 已修（範圍註記） | `hwyuan-gitops/STATUS-PHASE2.md`「2.3/2.6/2.7 未開始」節加 DW 範圍註記 | 該節僅指 gitops manifest 交付；backend 端 abuse/domains/usage 已實作（phase2-coverage，267 passed） |
| 13 | 2.9 Spot 共享池 | 🕳️ 保留 | — | 矛盾本體為矩陣列內新舊敘事并存（【自身】），矩陣不動；repo 端 `phase2-coverage.md` 已正確記「設計文件」（`spot-shared-pool.md` 7,627 bytes 實存） |
| 14 | 3.1a 外部暴露掃描 | ✅ 已修 | `docs/phase3-coverage.md` 3.1a 節首 | WORKPKG-AX §2：新 IP 重跑 FAIL=0／WARN=0／INFO=8→PASS（輸出檔 `~/.hermes/profiles/mian/cache/scratch/exposure-rerun.txt`）；首輪 WARN=8 標為事故時點舊值 |
| 15 | platform/ 子目錄數 | ✅ 已修 | `hwyuan-gitops/STATUS.md` 1.2 列＋檔案結構段 | DW 實測 `ls platform/ \| wc -l` → **26**（列名全數標注）；矩陣 19 屬舊時點，留整合包 |
| 16 | RKE2 版本號 | 🔶 部分修 | `hwyuan-gitops/STATUS-PHASE2.md` SUC 列加 DW 註記 | 集群實測 v1.37.3+rke2r1；versions-configmap 屬程式碼資產，不在 STATUS 回填範圍→留整合包／實作包 |
| 17 | backend 測試基線 | ✅ 已修 | `backend/STATUS.md` 測試節加「目前測試基線」宣告 | DW 實跑 `.venv/bin/python -m pytest -q` → **291 passed, 1 warning in 24.30s**；歷史基線 114→129→148→215→267→291 列為演進 |
| 18 | repo 平台名称（GitHub vs Gitea） | 🕳️ 保留 | — | 需主 agent／使用者裁決目標平台，本包無權變更任何記載 |
| 19 | 集群可達性敘事 | ✅ 重測裁決 | `docs/phase1-coverage.md` 備註 3；本檔 §五 | DW 重測：4 節點全 Ready（v1.37.3+rke2r1）；「Ready≠可服務」已於備註 3 標注區分。`lab/CLUSTER-STATUS.md`、`hwyuan-site/STATUS.md`、矩陣未在範圍內，未改 |
| 20 | helm-unittest 存在性 | 🕳️ 保留 | — | 矛盾本體為矩陣第三輪舊附註（第五輪已裁「存在」），矩陣不動→留整合包加「已推翻」標記；repo 端 charts STATUS／phase2-coverage 記述均正確 |

**統計：✅ 已修 14（含 #6／#19 重測裁決）、🔶 部分修 1（#16）、🕳️ 保留 4（#1／#13／#18／#20，均附原因）。**

## 三、證據（DW 實地量測，2026-12-16）

- `cd hwyuan-portal/backend && .venv/bin/python -m pytest -q` → **291 passed, 1 warning in 24.30s**。
- `app/routers/catalog.py`：L29 `import PostgresTTLCache`、L47 `CATALOG_CACHE_BACKEND` 預設 `"postgres"`、L53 建構 `PostgresTTLCache(...)`（116 行）。
- `app/routers/streams.py`：`GET/WS /v1/apps/{id}/logs`、`WS /terminal`、`POST /attach`（真實 k8s exec 未接線→501）；`services/k8s_exec.py`：`KubectlLogStreamer`（L166）＋factory（L227）。
- `frontend/app/apps/[id]/page.tsx`：WS logs/terminal＋SSE events；`frontend/lib/sse.ts` 存在；`frontend/app/admin/page.tsx`：rebalance 接 `POST /v1/admin/rebalance`；`frontend/app/compose/page.tsx` 存在。
- `hwyuan-charts/.github/workflows/helm.yml`：lint＋helm-unittest 1.3.0（`helm plugin list` 實測已裝）＋template。
- `ls hwyuan-gitops/platform/ | wc -l` → **26**；`kubectl kustomize platform/velero` → 25 kinds、`platform/system-upgrade-controller` → 14 kinds。
- 集群：`kubectl get nodes` → 4 節點全 Ready，v1.37.3+rke2r1；`kyverno` ns 5 controller pod 全 Running；`argocd` ns 7 pod 全 Running；`hwyuan-portal` deployment backend／frontend 均 1/1 AVAILABLE。
- WORKPKG-BB §0.14／0.14a：NS 委派 `dig NOERROR`、ACM 兩張 ISSUED（ARN／zone ID 為非秘密識別符，見該檔；token〔REDACTED〕）。
- WORKPKG-AX §2：3.1a 重跑 FAIL=0／WARN=0／INFO=8（輸出檔 `~/.hermes/profiles/mian/cache/scratch/exposure-rerun.txt`）。
- `docs/evaluations/spot-shared-pool.md` 實存（7,627 bytes）。

## 四、未解決事項（保留列與後續建議）

1. **#1（0.4）**：`docs/STATUS.md`「本機無法」vs 矩陣「部分」之雙標註，需連同 `docs/STATUS.md` 一起修→建议整合包處理。
2. **#13／#20**：矩陣列內新舊敘事并存（2.9「無文件」舊句、helm-unittest QA F6 舊附註）→留整合包加「已推翻／時點差異」標記；repo 端無需修改。
3. **#16**：SUC `versions-configmap.yaml` 回填 v1.37.3 屬程式碼變更，不在本包（STATUS／coverage 回填）範圍→留實作包。
4. **#18**：GitHub vs Gitea 平台歸屬需裁決（`hwyuan-infra/STATUS-1.25.md` 記 Gitea；矩陣 0.7 記 GitHub）。
5. **集群端檔未改**：`lab/CLUSTER-STATUS.md`（06:38 事故快照）、`hwyuan-site/STATUS.md` 不在本包範圍檔單→建議整合包加時點標頭。
6. **#7 runtime 佐證**：PostgreSQL 快取 migration 是否已套用到運行中後端（程式碼層已確認預設 postgres）→需 runtime 或 migration 狀態佐證。
7. **#10 scale-down**：AW 包僅記 scale-up 1→3；HPA 縮回收斂觀察未記→可於下次集群視窗補測。
8. `docs/phase0-coverage.md` 與 11 份子 operator STATUS.md 未逐一比對（承 DJ §五.6；工作量限制）。operators Go 測試計數口径差异（node-attestor 12 vs 18）属 phase1-coverage 备註 1 已記之口径問題，非 20 列之一，未改。
9. NodePort 外部可達性：DW 環境無法直連集群 internal IP（curl 全 fail），30080／30090 現況依 AX 重跑（全 OPEN）推定，未於本環境直接複驗。

## 五、修改檔案清單（僅新增 1 檔、修改 8 檔；無刪除／搬移）

| 檔案 | 修改內容摘要 |
|---|---|
| `hwyuan-portal/backend/STATUS.md` | 檔首時點標注；1.34 PG 快取→✅（AK）；1.38 任務表拆分 logs/terminal/attach→🔶；測試節加「目前基線 291 passed」宣告 |
| `hwyuan-portal/backend/STATUS-CATALOG.md` | router 接入→✅ 已接線；已知事項 1 更新 |
| `hwyuan-portal/frontend/STATUS.md` | 1.43 日誌/終端/attach/事件→✅；1.43c rebalance→🔶 已接；1-D compose→其後已做；總結回填 |
| `hwyuan-infra/STATUS.md` | 0.14／0.14a→✅（BB 交付，dig NOERROR＋ACM ISSUED） |
| `hwyuan-gitops/STATUS.md` | 1.1 Argo CD 已安裝；1.2 platform 15→26（含檔案結構段） |
| `hwyuan-gitops/STATUS-PHASE2.md` | 2.1 velero 3→25、2.2 SUC 4→14；2.3/2.6/2.7 加範圍註記；SUC 版本號加 v1.37.3 實測註記 |
| `hwyuan-charts/STATUS.md` | 1.24 CI 管線→✅ 已建；未做彙總第 1 項更新 |
| `docs/phase1-coverage.md` | 檔首 DW 回填總注；1.1／1.2／1.16／1.21b／1.31／1.34／1.40／1.42／1.43／1.43c／1.43d／1.50／1.63 列回填；備註 3 集群已恢復 |
| `docs/phase3-coverage.md` | 3.1a 節首加 AX 重跑回填（FAIL=0／WARN=0／INFO=8） |
| `docs/WORKPKG-DW.md` | **新增**（本檔） |
