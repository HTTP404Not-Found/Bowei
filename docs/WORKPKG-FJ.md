# WORKPKG-FJ：BACKLOG 文件同步類整批修（BL-001／002／011／041／057 等）

> 日期：2026-12-16（Asia/Taipei）
> 執行者：WORKPKG-FJ sub-agent
> 範圍：只寫 `docs/STATUS.md`、`STATUS-MATRIX.md`（只加註、不改統計）、`docs/WORKPKG-FJ.md`（新檔）。未刪除或搬移任何檔案；未寫入任何金鑰。
> 來源：`docs/BACKLOG.md` 文件同步類 10 條（BL-001、002、011、020、021、022、041、043、050、057）＋矩陣內新舊敘事／缺檔引用盤查。
> 上游：WORKPKG-DW（§一 #1／#13／#20）、WORKPKG-EV（§四.4）、WORKPKG-EY（BACKLOG）、WORKPKG-BS／EF、WORKPKG-FE（INDEX）、WORKPKG-ET（第八版矩陣，平行寫入）。

## 結論

**處理 10 條文件同步類 backlog 中的 7 條：5 條直接修（BL-001／002／011／041／057）、2 條查證後解除或已由平行包處理（BL-022／021）；餘 3 條受限檔單未修（BL-020／043／050），列入未解決事項。另修正矩陣內「檔不存在」與多處舊時點附註。統計數值全程未改，未刪檔、未搬檔。**

| BL | 事項 | 本包處理 | 狀態 |
|---|---|---|---|
| BL-001 | `docs/STATUS.md`「本機無法」vs 矩陣「部分」雙標註不一致 | `docs/STATUS.md` 檔首加時點／口徑註記；兩檔 0.4 列互加註（STATUS.md「本機無法」＝正式帳號 DoD 口徑；矩陣「部分」＝`_aws-preflight.md` 唯讀盤點已實測口徑） | 已修 |
| BL-002 | 矩陣列內新舊敘事並存（2.9「無文件」舊句、helm-unittest QA F6 舊附註） | 2.9 列、QA F6 附註加「已推翻／時點差異」註記；並補 F5 目錄數（15→第五輪 19→DW 實測 26）、第三輪 Kyverno「未安裝」、第四輪③④「未裁決」、任務索引「無 STATUS 檔」等舊敘述 | 已修 |
| BL-011 | 背景引用 `docs/WORKPKG-BL.md` 不存在 | 查證：實檔在 `hwyuan-gitops/docs/WORKPKG-BL.md`（14:50，5909 bytes，監控堆疊 1.9／1.10）；EV §四.4 引用路徑漏 repo 前綴，非缺檔；於矩陣 FJ 註記節記錄 | 已修（查證） |
| BL-041 | velero CRD 計數 14 vs 13 | 核對：`hwyuan-gitops/platform/velero/manifests.yaml` 實有 13 個 `kind: CustomResourceDefinition`；EF 叢集實測 13；BS 記「14」屬計數誤差；矩陣 2.1 列加註 | 已修 |
| BL-057 | kubectl 節點 EXTERNAL-IP annotation 與 AWS 實況不符 | 矩陣 EC2 表前加註：引用節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` annotation 曾殘留舊 IP | 已修 |
| BL-022 | `docs/INDEX.md` 未收錄 DELIVERABLES.md 與 WORKPKG-EX.md | 查證：INDEX 已由 WORKPKG-FE 於 15:45 更新，收錄 `DELIVERABLES.md`、`WORKPKG-EX.md` | 已解除（驗證） |
| BL-021 | DELIVERABLES 統計截止第七版矩陣（15:20） | 平行包 WORKPKG-ET 已於 15:52 寫入第八版矩陣（完成 21／部分 135／未開始 7／本機無法 3）；本包於統計區加時點註記。DELIVERABLES.md 仍引第七版數字，待下一文件治理包同步 | 部分（矩陣已重算，DELIVERABLES 未同步） |
| BL-020 | `docs/OWNER-ACTIONS.md` 快照易與 pending-decisions 脫節 | 目標檔不在本包可寫範圍，未修 | 未解 |
| BL-043 | `RKE2-FINAL-DECISION.md` §6 taint 描述未更新 | 目標檔不在本包可寫範圍；且 BL-042 taint 尚未實際施加 | 未解 |
| BL-050 | `hwyuan-operators/README.md` 元件清單未更新；CI 未加 `live_smoke.py --check` | 目標檔不在本包可寫範圍 | 未解 |

### 其他文件同步修正（矩陣內「缺檔／舊敘事」）

1. **WORKPKG-BC.md 存在性**：`docs/WORKPKG-BC.md` 14:24 產出（6996 bytes），內容為 VAP tenant-image-source 佔位字修正＋system:nodes 防偽造 VAP `system-nodes-create-only`；矩陣第六／七版「BC 檔不存在」已於統計說明、1.17a 列、第六版声明、第七輪彙整加註並指向實檔。
2. **CP／CX／CD／CO 存在性**：`CP`（15:27）、`CX`（15:17）、`CD`（15:29）、`CO`（15:50）均實際存在；第七版「查無檔案／CO 無新檔」已加時點註記（第八版 WORKPKG-ET 亦已更正 CP／CX／CD 敘述）。
3. **`docs/STATUS.md` 內部時點**：文件索引列「90 份 `.md`」、`docs/ops/`「5 份」、runbook「8 份」均為工作包 O 時點；已加註現況（docs/ 已逾 220 份 `.md`、ops 6 檔、runbooks 9 檔、INDEX 已於 15:45 更新）。

### 檔案變更摘要

| 檔案 | 變更 | 統計 |
|---|---|---|
| `docs/STATUS.md` | 檔首加時點／口徑註記；0.4 列、2.22–2.26 列、文件索引列、Runbook 清單加註 | 無統計變更 |
| `STATUS-MATRIX.md` | 0.4、1.17a、2.1、2.9、EC2 表、統計區、附註、第六／七版說明等加註；文末新增「WORKPKG-FJ 文件同步類註記」節 | 統計維持第八版（ET 15:52）21／135／7／3＝166，本包未改 |
| `docs/WORKPKG-FJ.md` | 本檔（新檔） | — |

## 證據

1. **檔頭註記落地**：`grep -c "WORKPKG-FJ" docs/STATUS.md` → 5；`grep -c "WORKPKG-FJ" STATUS-MATRIX.md` → 15。`docs/STATUS.md` 第 4 行為「時點／口徑註記（WORKPKG-FJ，2026-12-16）」。
2. **BL-001**：`docs/STATUS.md` 0.4 列（「**本機無法**」）與 `STATUS-MATRIX.md` 0.4 列（「部分」）現均含「WORKPKG-FJ」口徑註記；狀態值與統計數字未動。
3. **BL-002**：矩陣 2.9 列末尾含「【WORKPKG-FJ 時點註記（BL-002）】…已由 WORKPKG-W 評估文件交付推翻」；QA F6 附註（REVIEW 12 findings 條）含「F6『helm-unittest 不存在』…已由第五輪實測推翻（`helm plugin list` 見 unittest 1.3.0 已安裝；`hwyuan-charts` 內 6 個 `*_test.yaml` 存在）」。
4. **BL-011**：`ls -la hwyuan-gitops/docs/WORKPKG-BL.md` → `-rw-rw-r-- … 5909 Dec 16 14:50`；首行 `# WORKPKG-BL：監控堆疊上叢集（1.9 kube-prometheus-stack ＋ 1.10 Loki）`；`docs/WORKPKG-EV.md` 第 101 行即 BL-011 原文（引用 `docs/WORKPKG-BL.md` 不存在）。
5. **BL-041**：`grep -c "kind: CustomResourceDefinition" hwyuan-gitops/platform/velero/manifests.yaml` → **13**（backuprepositories／backups／backupstoragelocations／datadownloads／datauploads／deletebackuprequests／downloadrequests／podvolumebackups／podvolumerestores／restores／schedules／serverstatusrequests／volumesnapshotlocations）；`docs/WORKPKG-EF.md` 第 51 列記「`*.velero.io` 實測 13 個（BS 文件記 14，以本次實測為準）」；`docs/WORKPKG-BS.md` 第 19 行記「CRD 14 個」。
6. **BL-057**：`STATUS-MATRIX.md` EC2 表上方新增「〔WORKPKG-FJ 註記（BL-057）〕引用節點位址以 `aws ec2 describe-instances` 為準…」。
7. **BL-022**：`docs/INDEX.md` 第 3 行記更新 2026-12-16 15:45（WORKPKG-FE）；內文第 26 行收 `DELIVERABLES.md`、第 319 行收 `WORKPKG-EX.md`。
8. **BL-021**：`STATUS-MATRIX.md` 統計區保留第六／七／八版沿革；第八版更新行（【WORKPKG-ET】）記「統計重算為第八版（完成 21／部分 135／未開始 7／本機無法 3＝166）」；統計表目前為 21／135／7／3；本包未改這些數字。`ls -la docs/DELIVERABLES.md` 仍以第七版矩陣統計引用（EX 產出，未改）。
9. **檔案存在性**：`ls -la docs/WORKPKG-BC.md docs/WORKPKG-CP.md docs/WORKPKG-CX.md docs/WORKPKG-CD.md docs/WORKPKG-CO.md` → BC 14:24（6996 bytes）、CP 15:27、CX 15:17、CD 15:29、CO 15:50，皆存在。
10. **現況計數（工作包 FJ 註記時點）**：`ls docs/*.md | wc -l` → 226（本包量測瞬間；持續增加中）；`ls docs/ops | wc -l` → 6；`ls docs/runbooks | wc -l` → 9。
11. **限制遵守**：本包僅以 Python／patch 寫入上列 3 檔；未執行 rm／mv；未寫入任何金鑰或 token。同一步驟無連續失敗 3 次情事。

## 未解決事項

1. **BL-020**（OWNER-ACTIONS 快照 vs pending-decisions）：`docs/OWNER-ACTIONS.md` 不在本包可寫範圍；建議下一文件治理包或主 agent 回填 §二 blockers 表。
2. **BL-043**（RKE2-FINAL-DECISION §6 taint 描述）：`docs/RKE2-FINAL-DECISION.md` 不在可寫範圍；待 BL-042 的 taint 包定案後一併更新 §6。
3. **BL-050**（operators README＋CI `live_smoke.py --check`）：`hwyuan-operators/README.md` 與 CI 設定不在可寫範圍。
4. **BL-021 後續**：`docs/DELIVERABLES.md` 仍引用第七版統計（21／134／8／3），未同步 WORKPKG-ET 的第八版（21／135／7／3）；且其後仍有新的 WORKPKG 持續產出，下一版矩陣回收時需再核。
5. **BACKLOG 本體未改**：`docs/BACKLOG.md` 不在本包可寫範圍；已修的 BL 條目需由主 agent 或下一文件治理包在 BACKLOG 標記結案／註記本檔。
6. **INDEX 未收錄本檔**：`docs/INDEX.md` 不在可寫範圍；`WORKPKG-FJ.md` 待下一文件治理包補收。
7. **平行寫入**：本包寫入期間 WORKPKG-ET 於 15:52 平行新增第八版統計與第八輪彙整（同一 `STATUS-MATRIX.md`）。本包保留其內容並使註記與之並存；若之後同檔再有他包增量，請以「WORKPKG-FJ」字樣定位本包範圍。
8. 矩陣其餘第三～五輪歷史敘述未逐一重寫（僅按 BL-002 加註 2.9／F6 與相關附註）；屬下一輪文件治理可選工作。
